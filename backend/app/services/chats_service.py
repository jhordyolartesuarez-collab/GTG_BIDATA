"""Lista de chats (2026-12-02, docs/CHATS.md): los de los packings y los de las solicitudes de repuestos, juntos, con el
último mensaje, lo que falta leer y cómo los personalizó cada quien. Solo lectura; quién ve qué chat
(`exigir_acceso`, también para sus fotos y archivos) es la regla de siempre: packings, los roles que escriben en ellos; solicitudes, `almacen_repuestos_service.condicion_visibles`."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Callable, Optional

from app.core.config import Settings
from app.core.exceptions import AuthorizationError, DomainError
from app.services import (
    almacen_repuestos_service, auth_service, chat_adjuntos_service, chat_mensajes_service, foto_fuentes_service, history_db,
    mis_avisos_service, packing_chat_service,
)

ROLES_CHAT_PACKING = auth_service.ROLES_CHAT_PACKING
_MAX_CHATS = 200
#: Un chat que nunca se abrió desde que se guarda lo leído: solo cuenta lo de estos días, no toda su historia.
_DIAS_SIN_MARCA = timedelta(days=7)

_SIN_LEER = (
    "SELECT m.{clave} AS clave, COUNT(*) AS n FROM {tabla} m "
    "LEFT JOIN chat_ajustes a ON a.usuario = :yo AND a.chat = '{tipo}:' || m.{clave} "
    "WHERE m.usuario <> :yo AND m.id > COALESCE(a.leido_hasta, 0) "
    "AND (COALESCE(a.leido_hasta, 0) > 0 OR m.creado_at > :corte) {extra} GROUP BY m.{clave}"
)


def exigir_acceso(conn: sqlite3.Connection, user: dict, chat: str) -> str:
    """El id del chat tal como se guarda, o un error si esa persona no conversa en él."""
    m = mis_avisos_service.validar_chat(chat)
    if m["solicitud"]:
        if user["role"] not in almacen_repuestos_service.ROLES_CON_ALMACEN:
            raise AuthorizationError("Tu usuario no entra al almacén de repuestos.")
        return f"solicitud:{almacen_repuestos_service._solicitud(conn, user, int(m['solicitud']))['id']}"
    if user["role"] not in ROLES_CHAT_PACKING:
        raise AuthorizationError("Tu usuario no conversa en los packings.")
    return f"packing:{foto_fuentes_service._packing_carpeta_id(m['prefijo'], int(m['numero']))}"


def _contar_adjuntos(conn: sqlite3.Connection, chats: list[dict], usuario: str) -> None:
    """El último mensaje en una línea, también si es solo una foto, editado o eliminado."""
    ids = [c["ultimo"]["id"] for c in chats]
    adjuntos: dict[tuple[str, int], list[dict]] = {}
    for f in conn.execute("SELECT chat, mensaje_id, foto, nombre FROM chat_adjuntos "
                          f"WHERE mensaje_id IN ({', '.join('?' * len(ids))}) ORDER BY orden", ids):
        adjuntos.setdefault((f["chat"], f["mensaje_id"]), []).append(dict(f))
    for c in chats:
        u = c["ultimo"]
        editados, todos, mios = chat_mensajes_service.capas(conn, c["chat"], [u["id"]], usuario)
        u["texto"] = editados.get(u["id"], u["texto"])
        u["texto"] = chat_mensajes_service.resumen({**u, "adjuntos": adjuntos.get((c["chat"], u["id"]), []),
                                                    "eliminado": u["id"] in todos | mios})
        del u["tarjeta"]


def _instante(creado_at: str) -> datetime:
    """Los packings guardan UTC con zona y el almacén la hora local sin zona: así se ordenan juntos."""
    return datetime.fromisoformat(creado_at).astimezone()


def _sin_leer(conn: sqlite3.Connection, usuario: str, tipo: str, tabla: str, clave: str, extra: str = "") -> dict[Any, int]:
    corte = (datetime.now() - _DIAS_SIN_MARCA).isoformat(timespec="seconds")
    return {f["clave"]: f["n"] for f in conn.execute(
        _SIN_LEER.format(tipo=tipo, tabla=tabla, clave=clave, extra=extra), {"yo": usuario, "corte": corte})}


def _packings(conn: sqlite3.Connection, user: dict) -> list[dict]:
    if user["role"] not in ROLES_CHAT_PACKING:
        return []
    filas = conn.execute(
        "SELECT * FROM packing_mensajes WHERE id IN (SELECT MAX(id) FROM packing_mensajes GROUP BY packing_id) "
        "ORDER BY id DESC LIMIT ?", (_MAX_CHATS,)).fetchall()
    sin_leer = _sin_leer(conn, user["username"], "packing", "packing_mensajes", "packing_id")
    return [{
        "chat": f"packing:{f['packing_id']}", "tipo": "packing", "titulo": f"Packing {f['packing_id']}", "detalle": None,
        "ultimo": {"id": f["id"], "tipo": "MENSAJE", "modelo": f["modelo"],
                   **{c: f[c] for c in ("usuario", "texto", "creado_at", "tarjeta")}},
        "sin_leer": sin_leer.get(f["packing_id"], 0),
    } for f in filas]


def _solicitudes(conn: sqlite3.Connection, user: dict) -> list[dict]:
    if user["role"] not in almacen_repuestos_service.ROLES_CON_ALMACEN:  # p. ej. quien pidió repuestos antes de cambiar de rol
        return []
    donde, params = almacen_repuestos_service.condicion_visibles(conn, user, todas=True)
    filas = conn.execute(
        "SELECT m.*, s.estado, s.solicitante, (SELECT r.descripcion FROM repuesto_solicitud_lineas l "
        "  JOIN repuestos r ON r.codigo = l.codigo WHERE l.solicitud_id = s.id ORDER BY r.descripcion LIMIT 1) AS repuesto "
        "FROM repuesto_solicitudes s JOIN repuesto_mensajes m "
        "  ON m.id = (SELECT MAX(id) FROM repuesto_mensajes WHERE solicitud_id = s.id) "
        + (f"WHERE {donde} " if donde else "") + "ORDER BY m.id DESC LIMIT ?", (*params, _MAX_CHATS)).fetchall()
    sin_leer = _sin_leer(conn, user["username"], "solicitud", "repuesto_mensajes", "solicitud_id", "AND m.tipo = 'MENSAJE'")
    return [{
        "chat": f"solicitud:{f['solicitud_id']}", "tipo": "solicitud",
        "titulo": f"Solicitud #{f['solicitud_id']}" + (f" · {f['repuesto']}" if f["repuesto"] else ""),
        "detalle": f["estado"],
        "ultimo": {"modelo": None, **{c: f[c] for c in ("id", "tipo", "usuario", "texto", "creado_at", "tarjeta")}},
        "sin_leer": sin_leer.get(f["solicitud_id"], 0),
    } for f in filas]


def listar(settings: Settings, user: dict) -> list[dict]:
    """Los fijados primero y, dentro de cada grupo, el que tuvo movimiento más reciente."""
    with history_db.session(settings.META_DB_PATH) as conn:
        chats = _packings(conn, user) + _solicitudes(conn, user)
        _contar_adjuntos(conn, chats, user["username"])
        ajustes = mis_avisos_service.ajustes_de_chats(conn, user["username"])
    for c in chats:
        c.update(ajustes.get(c["chat"]) or mis_avisos_service.SIN_AJUSTES)
    chats.sort(key=lambda c: (c["fijado"], _instante(c["ultimo"]["creado_at"])), reverse=True)
    return chats[:_MAX_CHATS]


def leidos(settings: Settings, chat: str) -> dict[str, int]:
    """Hasta qué mensaje leyó cada persona del chat (0 = nada). Quien llama ya comprobó que puede verlo."""
    with history_db.session(settings.META_DB_PATH) as conn:
        tipo, clave = chat.split(":", 1)
        if tipo == "packing":
            personas = {f["username"] for f in conn.execute(
                f"SELECT username FROM users WHERE active = 1 AND role IN ({', '.join('?' * len(ROLES_CHAT_PACKING))})",
                ROLES_CHAT_PACKING)}
        else:
            personas = set(almacen_repuestos_service.encargados(conn)) | {f["u"] for f in conn.execute(
                "SELECT solicitante AS u FROM repuesto_solicitudes WHERE id = :id "
                "UNION SELECT username FROM repuesto_menciones WHERE solicitud_id = :id "
                "UNION SELECT usuario FROM repuesto_mensajes WHERE solicitud_id = :id AND tipo = 'MENSAJE'", {"id": clave})}
            personas &= set(almacen_repuestos_service.mencionables(conn))  # solo quienes siguen activos
        marcas = {f["usuario"]: f["leido_hasta"] for f in conn.execute(
            "SELECT usuario, leido_hasta FROM chat_ajustes WHERE chat = ?", (chat,))}
    return {p: marcas.get(p, 0) for p in sorted(personas)}


def destacados(settings: Settings, user: dict) -> list[dict]:
    """Los mensajes que esta persona destacó, del más reciente al más antiguo; solo de chats que todavía ve."""
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute("SELECT chat, mensaje_id FROM chat_destacados WHERE usuario = ? "
                             "ORDER BY creado_at DESC, rowid DESC LIMIT ?", (user["username"], _MAX_CHATS)).fetchall()
        por_chat: dict[str, list[int]] = {}
        for f in filas:
            por_chat.setdefault(f["chat"], []).append(f["mensaje_id"])
        mensajes: dict[tuple[str, int], dict] = {}
        for chat, ids in por_chat.items():
            try:
                exigir_acceso(conn, user, chat)
            except DomainError:
                continue
            mensajes.update({(chat, m["id"]): m for m in chat_mensajes_service.buscar(conn, chat, ids)})
        nombres = {c: a["nombre"] for c, a in mis_avisos_service.ajustes_de_chats(conn, user["username"]).items()}
    salida = []
    for f in filas:
        m = mensajes.get((f["chat"], f["mensaje_id"]))
        if m and not m["eliminado"]:
            tipo, clave = f["chat"].split(":", 1)
            salida.append({
                "chat": f["chat"], "titulo": nombres.get(f["chat"]) or (f"Packing {clave}" if tipo == "packing" else f"Solicitud #{clave}"),
                "id": m["id"], "usuario": m["usuario"], "creado_at": m["creado_at"], "texto": chat_mensajes_service.resumen(m),
            })
    return salida


def reenviar(settings: Settings, user: dict, origen: str, mensaje_id: int, destino: str,
             cliente_id: Optional[str]) -> Optional[Callable[[], None]]:
    """Manda a `destino` una copia del mensaje de `origen`; hay que poder entrar a los dos. Sale como cualquier mensaje:
    devuelve el aviso que falta mandar (después de responder)."""
    with history_db.session(settings.META_DB_PATH) as conn:
        origen, destino = exigir_acceso(conn, user, origen), exigir_acceso(conn, user, destino)
        m = chat_mensajes_service.uno(conn, origen, mensaje_id)
        copia = {"cliente_id": cliente_id, "tarjeta": m["tarjeta"], "reenviado": True,
                 "adjuntos": chat_adjuntos_service.copiar(conn, user["username"], destino, [a["id"] for a in m["adjuntos"]])}
    partes = mis_avisos_service.validar_chat(destino)
    if partes["solicitud"]:
        _, avisos = almacen_repuestos_service.enviar_mensaje(settings, user, int(partes["solicitud"]), m["texto"], **copia)
        return partial(avisos.enviar_push, settings)
    prefijo, numero = partes["prefijo"], int(partes["numero"])
    mensaje, nuevo = packing_chat_service.enviar(settings, prefijo, numero, usuario=user["username"], texto=m["texto"], **copia)
    return partial(packing_chat_service.avisar, settings, prefijo, numero, mensaje) if nuevo else None
