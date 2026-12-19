"""Notificaciones in-app + push real (fase 2026-09-04).

`enviar()` es el único punto de entrada que deben usar los servicios que
generan un evento notificable: escribe la fila in-app (siempre) y, si hay
suscripciones push registradas, intenta empujarlas -- mejor esfuerzo, sin
cola de reintentos, coherente con cómo el proyecto ya trata otros resultados
inciertos (loguear y seguir, nunca reintentar solo). Una suscripción que
responde 404/410 (expiró o el usuario revocó el permiso) se borra; cualquier
otro error se loguea y no bloquea las demás.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import datetime
from typing import Callable, Iterable, Optional, Union
from urllib.parse import urlsplit

import requests
from pywebpush import WebPushException, webpush

from app.core.config import Settings
from app.core.logging import get_logger
from app.services import auth_service, history_db, mis_avisos_service

logger = get_logger()

# Notificaciones cuyo `referencia` apunta a un estado externo que puede
# resolverse solo -- `_resuelta()` decide, por tipo, si ese estado ya cambió.
_TIPOS_CON_ESTADO_EXTERNO = frozenset({"RECONCILIACION_PENDIENTE", "COPILOT_ESPERANDO_AUDITORIA"})


def _ahora() -> str:
    return datetime.now().isoformat()


def crear(conn: sqlite3.Connection, tipo: str, mensaje: str,
          enlace: Optional[str] = None, referencia: Optional[str] = None,
          destinatario: Optional[str] = None) -> sqlite3.Row:
    """`destinatario` (Fase 4, 2026-10-06): None = notificación global de
    administración (la de siempre); un usuario = solo para esa persona."""
    id_ = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO notifications (id, tipo, mensaje, enlace, referencia, creado_at, destinatario) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (id_, tipo, mensaje, enlace, referencia, _ahora(), destinatario),
    )
    return conn.execute("SELECT * FROM notifications WHERE id = ?", (id_,)).fetchone()


def _filtro_destinatario(usuario: Optional[str], rol: Optional[str]) -> tuple[str, tuple]:
    """Quién ve qué: sin usuario, solo las globales (comportamiento de antes);
    un administrador, las globales + las suyas; cualquier otro rol, SOLO las
    suyas (el equipo de calidad nunca ve las de administración)."""
    if usuario is None:
        return "destinatario IS NULL", ()
    if rol == "ADMINISTRADOR":
        return "(destinatario IS NULL OR destinatario = ?)", (usuario,)
    return "destinatario = ?", (usuario,)


def existe_referencia(conn: sqlite3.Connection, referencia: str) -> bool:
    """`crear()`/`enviar()` no evitan duplicados por sí solas -- un llamador
    que quiera enviar una notificación una sola vez por evento (p. ej. un
    lote que puede quedar "listo" visto por más de un worker a la vez, ver
    `togroup_pipeline_service.avisar_si_lote_listo`) debe comprobar esto
    ANTES de llamar a `enviar()`, con el MISMO `conn`/transacción que ya
    tiene el lock de escritura -- nunca con una conexión nueva, que no
    cerraría la ventana de carrera entre workers."""
    fila = conn.execute(
        "SELECT 1 FROM notifications WHERE referencia = ? LIMIT 1", (referencia,)
    ).fetchone()
    return fila is not None


def listar(conn: sqlite3.Connection, *, usuario: Optional[str] = None, rol: Optional[str] = None) -> list[sqlite3.Row]:
    """Filtro de LECTURA, idempotente (nunca escribe -- mismo espíritu que
    `diagnose()` de conciliación): oculta las notificaciones cuya
    `referencia` ya no está en el estado que las generó. La fila sigue en
    `notifications` para auditoría/historial -- `operations`/
    `togroup_batch_items` son la fuente de verdad real, esto solo decide qué
    se lista/cuenta acá.

    Solo las `MAX_LISTADO` más recientes (Fase 2 de rendimiento,
    docs/RENDIMIENTO_FASE2.md): la campana sondea cada 15 s y devolvía la
    tabla ENTERA en cada vuelta -- 441 KB con 2.000 filas --, que crece
    para siempre. Las anteriores siguen guardadas (auditoría), solo no viajan.
    Excepción: las de tipos con estado externo (una conciliación o una
    auditoría todavía pendientes) se incluyen SIEMPRE, por viejas que sean, y
    después las filtra `_resuelta` como siempre -- un estado incierto nunca
    desaparece de la campana por antigüedad."""
    marcadores = ",".join("?" * len(_TIPOS_CON_ESTADO_EXTERNO))
    filtro, params = _filtro_destinatario(usuario, rol)
    filas = conn.execute(
        f"SELECT * FROM notifications WHERE {filtro} AND (id IN "
        f"(SELECT id FROM notifications WHERE {filtro} ORDER BY creado_at DESC LIMIT ?) "
        f"OR tipo IN ({marcadores})) ORDER BY creado_at DESC",
        (*params, *params, MAX_LISTADO, *sorted(_TIPOS_CON_ESTADO_EXTERNO)),
    ).fetchall()
    return [f for f in filas if not _resuelta(conn, f)]


#: Notificaciones que devuelve `listar` como máximo (las más recientes).
MAX_LISTADO = 200


def _resuelta(conn: sqlite3.Connection, fila: sqlite3.Row) -> bool:
    referencia = fila["referencia"]
    if fila["tipo"] not in _TIPOS_CON_ESTADO_EXTERNO or not referencia:
        return False
    if fila["tipo"] == "RECONCILIACION_PENDIENTE":
        operacion = history_db.get_operation(conn, referencia)
        return operacion is None or operacion["estado"] != "UNCERTAIN_REQUIRES_RECONCILIATION"
    # COPILOT_ESPERANDO_AUDITORIA: referencia = "{batch_id}:{codigo_ingresado}".
    batch_id, _, codigo_ingresado = referencia.partition(":")
    item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    return item is None or item["estado"] != "ESPERANDO_AUDITORIA"


def marcar_leida(conn: sqlite3.Connection, id_: str, *, usuario: str, rol: Optional[str] = "ADMINISTRADOR") -> Optional[sqlite3.Row]:
    """Solo sobre una notificación que `usuario` puede ver (ver
    `_filtro_destinatario`); sobre otra no hace nada."""
    filtro, params = _filtro_destinatario(usuario, rol)
    conn.execute(
        f"UPDATE notifications SET leido_at = ?, leido_por = ? WHERE id = ? AND leido_at IS NULL AND {filtro}",
        (_ahora(), usuario, id_, *params),
    )
    return conn.execute("SELECT * FROM notifications WHERE id = ?", (id_,)).fetchone()


def descartar(conn: sqlite3.Connection, id_: str, *, usuario: Optional[str] = None,
              rol: Optional[str] = "ADMINISTRADOR") -> None:
    """Borra la fila de `notifications`. Idempotente (un id que no existe no
    es error) -- solo toca esta tabla, nunca `operations` ni el estado de
    conciliación/Copilot que la haya originado. Con `usuario`, solo una que
    esa persona puede ver."""
    if usuario is None:
        conn.execute("DELETE FROM notifications WHERE id = ?", (id_,))
        return
    filtro, params = _filtro_destinatario(usuario, rol)
    conn.execute(f"DELETE FROM notifications WHERE id = ? AND {filtro}", (id_, *params))


def notificar_usuario(
    conn: sqlite3.Connection, destinatario: str, tipo: str, mensaje: str,
    enlace: Optional[str], *, referencia: str,
) -> sqlite3.Row:
    """Notificación IN-APP para UNA persona (Fase 4: menciones y "te toca" en
    los casos de Fotos de fuentes). El push va aparte (`push_a_usuario`),
    DESPUÉS de confirmar la transacción: una llamada de red nunca debe
    alargar una escritura en la base (ver docs/RENDIMIENTO_FASE2.md).

    Sin duplicación excesiva: si ya tiene una SIN LEER con la misma
    `referencia` (p. ej. el mismo caso), se actualiza esa (mensaje nuevo,
    vuelve arriba) en vez de apilar otra."""
    existente = conn.execute(
        "SELECT id FROM notifications WHERE destinatario = ? AND referencia = ? AND leido_at IS NULL "
        "ORDER BY creado_at DESC LIMIT 1",
        (destinatario, referencia),
    ).fetchone()
    if existente is not None:
        conn.execute(
            "UPDATE notifications SET tipo = ?, mensaje = ?, enlace = ?, creado_at = ? WHERE id = ?",
            (tipo, mensaje, enlace, _ahora(), existente["id"]),
        )
        fila = conn.execute("SELECT * FROM notifications WHERE id = ?", (existente["id"],)).fetchone()
    else:
        fila = crear(conn, tipo, mensaje, enlace, referencia, destinatario=destinatario)
    return fila


def _payload(titulo: str, mensaje: str, enlace: Optional[str], chat: Optional[dict] = None) -> str:
    """Lo que recibe el service worker (`frontend/src/sw.ts`). `chat` (2026-12-02) agrupa los avisos de una misma
    conversación y habilita «Responder»/«Marcar leído»; un service worker anterior lo ignora y usa lo demás.
    Sin `ensure_ascii`: un push cifrado no puede pasar de ~4 KB y cada emoji escapado ocupa 12 bytes."""
    datos: dict = {"titulo": titulo, "mensaje": mensaje, "enlace": enlace}
    if chat is not None:
        datos["chat"] = chat
    return json.dumps(datos, ensure_ascii=False)


def _empujar(settings: Settings, conn: sqlite3.Connection, subs: list, categoria: Optional[str], titulo: str,
             mensaje: str, enlace: Optional[str], chat: Optional[dict] = None, participan: Iterable[str] = ()) -> None:
    """Todo push pasa por aquí: respeta «Mis avisos» (`mis_avisos_service.filtrar`) y, a quien pidió esconder el texto,
    le manda lo mismo sin decir quién ni qué."""
    subs, ocultos = mis_avisos_service.filtrar(conn, subs, categoria, chat=chat["id"] if chat else None, participan=participan)
    normal = _payload(titulo, mensaje, enlace, chat)
    tapado = chat and {**chat, "quien": None, "texto": "Mensaje nuevo", "foto": None, "oculto": True}
    oculto = _payload(titulo, "Mensaje nuevo" if chat else "Tienes un aviso nuevo.", enlace, tapado)
    llegaron = _push(settings, conn, subs, lambda sub: oculto if sub["usuario"] in ocultos else normal)
    if chat and chat.get("mensaje_id"):  # para poder quitarlo si se lee en otro equipo (`cerrar_avisos`)
        conn.executemany("INSERT INTO push_avisos_chat (endpoint, chat, mensaje_id) VALUES (?, ?, ?) "
                         "ON CONFLICT(endpoint, chat) DO UPDATE SET mensaje_id = excluded.mensaje_id",
                         [(e, chat["id"], chat["mensaje_id"]) for e in llegaron])


def cerrar_avisos(settings: Settings, usuario: str, chat: str, hasta: int, salvo: Optional[str] = None) -> None:
    """Leído en un equipo: el aviso de ese chat se va de los demás, como en WhatsApp (2026-12-18). Solo a los que lo
    tienen a la vista (`push_avisos_chat`) y nunca a un iPhone: Safari le quita los avisos a quien manda pushes que no
    muestran nada. Mejor esfuerzo, después de responder y sin la base bloqueada durante el envío."""
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            subs = conn.execute(
                "SELECT s.* FROM push_avisos_chat p JOIN web_push_subscriptions s ON s.endpoint = p.endpoint "
                "WHERE s.usuario = ? AND p.chat = ? AND p.mensaje_id <= ?", (usuario, chat, hasta)).fetchall()
            conn.executemany("DELETE FROM push_avisos_chat WHERE endpoint = ? AND chat = ? AND mensaje_id <= ?",
                             [(s["endpoint"], chat, hasta) for s in subs])
        subs = [s for s in subs if s["endpoint"] != salvo and urlsplit(s["endpoint"]).hostname != "web.push.apple.com"]
        if not subs:
            return
        # titulo/mensaje: lo que mostraría un service worker anterior, que no sabe cerrar.
        datos = json.dumps({"cerrar": chat, "hasta": hasta, "titulo": "GTG.BIDATA", "mensaje": "Leído en otro equipo."},
                           ensure_ascii=False)
        with history_db.session(settings.META_DB_PATH) as conn:
            _push(settings, conn, subs, datos, urgencia="normal")
    except Exception as exc:  # noqa: BLE001 -- un push caído nunca rompe nada
        logger.warning("No se pudo quitar el aviso de %s en otros equipos: %s", chat, type(exc).__name__)


def push_a_usuario(settings: Settings, destinatario: str, titulo: str, mensaje: str, enlace: Optional[str],
                   chat: Optional[dict] = None, *, categoria: Optional[str] = "almacen") -> None:
    """Push a los dispositivos de UNA persona, con su propia conexión y a
    mejor esfuerzo (para BackgroundTasks, después de responder)."""
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            subs = conn.execute("SELECT * FROM web_push_subscriptions WHERE usuario = ?", (destinatario,)).fetchall()
            _empujar(settings, conn, subs, categoria, titulo, mensaje, enlace, chat)
    except Exception as exc:  # noqa: BLE001 -- un push caído nunca rompe nada
        logger.warning("Push a %s no se pudo enviar: %s", destinatario, type(exc).__name__)


def guardar_suscripcion(
    conn: sqlite3.Connection, endpoint: str, p256dh: str, auth: str,
    usuario: Optional[str] = None, rol: Optional[str] = None,
) -> None:
    """`usuario`/`rol`: de quién es el dispositivo (2026-10-02). NULL = de un
    administrador (las suscripciones anteriores a esa fecha)."""
    conn.execute(
        "INSERT INTO web_push_subscriptions (endpoint, p256dh, auth, creado_at, usuario, rol) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth, "
        "usuario = excluded.usuario, rol = excluded.rol",
        (endpoint, p256dh, auth, _ahora(), usuario, rol),
    )


def borrar_suscripcion(conn: sqlite3.Connection, endpoint: str) -> None:
    conn.execute("DELETE FROM web_push_subscriptions WHERE endpoint = ?", (endpoint,))


def enviar(settings: Settings, conn: sqlite3.Connection, tipo: str, mensaje: str,
           enlace: Optional[str] = None, *, referencia: Optional[str] = None) -> sqlite3.Row:
    fila = crear(conn, tipo, mensaje, enlace, referencia)
    # Las notificaciones de administración nunca llegan al celular del equipo de calidad.
    subs = conn.execute(
        "SELECT * FROM web_push_subscriptions WHERE rol IS NULL OR rol = 'ADMINISTRADOR'"
    ).fetchall()
    # Un guardado incierto bloquea a todos: ese aviso no se puede apagar.
    categoria = None if tipo == "RECONCILIACION_PENDIENTE" else "administracion"
    _empujar(settings, conn, subs, categoria, "GTG.BIDATA", mensaje, enlace)
    return fila


def push_equipo(settings: Settings, conn: sqlite3.Connection, titulo: str, mensaje: str, enlace: str,
                *, excluir_usuario: str, chat: Optional[dict] = None, participan: Iterable[str] = (),
                tambien_excluir: Iterable[str] = ()) -> None:
    """Push a TODOS los dispositivos suscritos de quienes conversan en los packings
    (`ROLES_CHAT_PACKING`) menos los de `excluir_usuario`. Nunca a un SOLICITANTE
    (técnicos de otras áreas, solo almacén de repuestos). Sin notificación
    in-app: el mensaje ya vive en el chat."""
    subs = conn.execute(
        "SELECT * FROM web_push_subscriptions WHERE (usuario IS NULL OR usuario != ?) "
        f"AND (rol IS NULL OR rol IN ({', '.join('?' * len(auth_service.ROLES_CHAT_PACKING))}))",
        (excluir_usuario, *auth_service.ROLES_CHAT_PACKING),
    ).fetchall()
    fuera = set(tambien_excluir)  # los mencionados: a ellos les llega su propio aviso
    subs = [s for s in subs if s["usuario"] not in fuera]
    _empujar(settings, conn, subs, "packing", titulo, mensaje, enlace, chat, participan)


# Incidente 2026-10-21: `webpush` sin `timeout` espera para siempre un endpoint que no responde, y `_push` corre
# con la transaccion de escritura de quien llamo abierta (INSERT de la notificacion sin confirmar) -> toda la base
# auxiliar quedo bloqueada 5 h (todo POST 504 por "database is locked"). El tope por envio y el presupuesto total
# acotan cuanto tiempo puede retener el candado una red caida.
PUSH_TIMEOUT_S = 4
PUSH_PRESUPUESTO_S = 10
# Cuánto guarda Google/Apple un aviso para un celular sin conexión. Sin `ttl`, pywebpush manda 0 y RFC 8030 §5.2 dice
# que entonces el aviso se descarta y nunca llega (así se perdían). Apple rechaza un 0.
PUSH_TTL_S = 24 * 3600
# Quién manda el aviso (RFC 8292 §2.1). Con un dominio que no existe (antes, `@gtg-bidata.local`) Apple contesta 403
# BadJwtToken y ningún aviso llega a un iPhone; Google no lo mira.
PUSH_REMITENTE = "https://app.gtgbidata.org"


def _push(settings: Settings, conn: sqlite3.Connection, subs: list,
          payload: Union[str, Callable[[sqlite3.Row], str]], urgencia: str = "high") -> list[str]:
    """Devuelve a qué dispositivos llegó."""
    llegaron = []
    limite = time.monotonic() + PUSH_PRESUPUESTO_S
    for sub in subs:
        if time.monotonic() > limite:
            logger.warning("Push: presupuesto de %s s agotado, se omiten las suscripciones restantes", PUSH_PRESUPUESTO_S)
            break
        try:
            webpush(
                subscription_info={
                    "endpoint": sub["endpoint"],
                    "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
                },
                data=payload(sub) if callable(payload) else payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": PUSH_REMITENTE},
                timeout=PUSH_TIMEOUT_S,
                ttl=PUSH_TTL_S,
                headers={"Urgency": urgencia},  # high: llega al momento aunque el celular esté en reposo
            )
            llegaron.append(sub["endpoint"])
        except WebPushException as exc:
            status = exc.status_code
            if status in (404, 410):
                borrar_suscripcion(conn, sub["endpoint"])
            else:
                logger.warning("Push a %s falló (%s): %s", sub["endpoint"], status, exc)
        except requests.RequestException as exc:  # red caida / sin respuesta: mejor esfuerzo, nunca revierte la notificacion
            logger.warning("Push a %s sin respuesta (%s)", sub["endpoint"], type(exc).__name__)
    return llegaron
