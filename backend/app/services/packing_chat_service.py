"""Chat del packing (2026-10-02): el equipo de calidad conversa dentro del
visor, como un grupo de WhatsApp por packing; cada mensaje puede ir sobre un
modelo. En la base auxiliar (`packing_mensajes`; las fotos y los archivos,
en `chat_adjuntos_service`). El cliente lo
sondea con `desde` (último id que ya tiene), igual que los borradores.

Cada mensaje avisa por push al celular del resto del equipo (`avisar`). Un @USUARIO (2026-12-04, como WhatsApp)
además le deja el aviso en la campana y le llega al celular aunque haya silenciado el chat.
ponytail: con la ventana abierta, sondeo corto en vez de SSE/WebSocket."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional, Sequence
from urllib.parse import quote, urlencode

from app.core.config import Settings
from app.services import foto_fuentes_service as ff
from app.services import chat_adjuntos_service as adj, chat_mensajes_service as cm, history_db, mis_avisos_service
from app.services import auth_service, notification_service
from app.services.almacen_repuestos_service import _MENCION  # el mismo @ que las solicitudes

logger = logging.getLogger(__name__)

_MAX_TEXTO = 1000
_MAX_LISTA = 500
_COLUMNAS = "id, modelo, usuario, texto, creado_at, responde_a, reenviado, tarjeta"


def _mencionados(conn, texto: str, autor: str) -> list[str]:
    """@USUARIO sin distinguir mayúsculas: solo quienes conversan en los packings y siguen activos. Otro @ es texto."""
    pedidos = {t.lower() for t in _MENCION.findall(texto or "")}
    if not pedidos:
        return []
    roles = auth_service.ROLES_CHAT_PACKING
    return [f["username"] for f in conn.execute(
        f"SELECT username FROM users WHERE active = 1 AND role IN ({', '.join('?' * len(roles))}) ORDER BY username", roles)
        if f["username"].lower() in pedidos and f["username"] != autor]


def _enlace(prefijo: str, numero: int) -> str:
    return "/fotos-fuentes/plantilla?" + urlencode({"prefijo": prefijo, "numero": numero, "chat": 1})


def listar(settings: Settings, prefijo: str, numero: int, desde: int = 0, usuario: Optional[str] = None) -> list[dict]:
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(
            # Los ÚLTIMOS: con el tope al revés, pasado ese número los mensajes nuevos no se verían nunca.
            "SELECT * FROM (SELECT " + _COLUMNAS + " FROM packing_mensajes"
            " WHERE packing_id = ? AND id > ? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (packing_id, desde, _MAX_LISTA),
        ).fetchall()
        return cm.completar(conn, usuario, f"packing:{packing_id}", [dict(f) for f in filas])


def enviar(
    settings: Settings, prefijo: str, numero: int, *, usuario: str, texto: str, modelo: Optional[str] = None,
    cliente_id: Optional[str] = None, adjuntos: Sequence[str] = (), responde_a: Optional[int] = None,
    tarjeta: Optional[str] = None, reenviado: bool = False,
) -> tuple[dict, bool]:
    """`usuario` es SIEMPRE el de la sesión (lo pone la ruta). Devuelve (mensaje, nuevo): con un `cliente_id` ya
    usado por esa persona (el mismo mensaje mandado dos veces) devuelve el que ya existe. `adjuntos`: ids ya subidos.
    `tarjeta`: la que arma `chat_tarjetas_service.resolver`, nunca la del navegador."""
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    texto = (texto or "").strip()
    if not texto and not adjuntos and not tarjeta:
        raise ff.FotoFuenteError("El mensaje está vacío.")
    if len(texto) > _MAX_TEXTO:
        raise ff.FotoFuenteError(f"El mensaje no puede pasar de {_MAX_TEXTO} caracteres.")
    modelo = ff._validar_modelo(modelo) if modelo else None
    ahora, chat = datetime.now(timezone.utc).isoformat(), f"packing:{packing_id}"
    with history_db.session(settings.META_DB_PATH) as conn:
        if responde_a is not None:
            cm.uno(conn, chat, responde_a)
        cur = conn.execute(
            "INSERT INTO packing_mensajes (packing_id, modelo, usuario, texto, creado_at, cliente_id, responde_a, tarjeta,"
            " reenviado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (packing_id, modelo, usuario, texto, ahora, cliente_id, responde_a, tarjeta, int(reenviado)),
        )
        if cur.rowcount == 0:
            donde, valores = "usuario = ? AND cliente_id = ?", (usuario, cliente_id)
        else:
            donde, valores = "id = ?", (cur.lastrowid,)
            adj.enlazar(conn, usuario, chat, cur.lastrowid, adjuntos)
            # En la misma transacción que el mensaje: la campana nunca queda sin el aviso. Un @ reenviado no avisa.
            for nombre in [] if reenviado else _mencionados(conn, texto, usuario):
                notification_service.notificar_usuario(
                    conn, nombre, "MENCION_CHAT", f"{usuario} te mencionó en el packing {packing_id[1:]}: {_corto(texto)}",
                    _enlace(prefijo, numero), referencia=f"mencion:{chat}")
        mensaje = dict(conn.execute(f"SELECT {_COLUMNAS} FROM packing_mensajes WHERE {donde}", valores).fetchone())
        return cm.completar(conn, usuario, chat, [mensaje])[0], cur.rowcount > 0


def _corto(texto: str, tope: int = 120) -> str:
    return texto if len(texto) <= tope else texto[:tope - 1] + "…"


def avisar(settings: Settings, prefijo: str, numero: int, mensaje: dict) -> None:
    """Push del mensaje al celular de todo el equipo menos quien lo escribió.
    Corre después de responder (BackgroundTasks) y a mejor esfuerzo: un push
    caído nunca rompe el chat. Tocar el aviso abre el packing con el chat."""
    try:
        packing_id = ff._packing_carpeta_id(prefijo, numero)
        sobre = f" · {mensaje['modelo']}" if mensaje.get("modelo") else ""
        texto = _corto(cm.resumen(mensaje), 140)
        chat_id = f"packing:{prefijo}-{numero}"
        chat = {
            "id": chat_id, "nombre": f"Packing {packing_id}",
            "quien": mensaje["usuario"] + sobre, "texto": texto, "mensaje_id": mensaje["id"], "modelo": mensaje.get("modelo"),
            "responder": f"/api/fotos-fuentes/packing/{quote(prefijo, safe='')}/{numero}/chat",
            "leer": mis_avisos_service.url_leido(chat_id, mensaje["id"]),
        }
        with history_db.session(settings.META_DB_PATH) as conn:
            chat["foto"] = mis_avisos_service.url_foto(conn, mensaje["usuario"])
            participan = [f["usuario"] for f in conn.execute(
                "SELECT DISTINCT usuario FROM packing_mensajes WHERE packing_id = ?", (packing_id,))]
            mencionados = [] if mensaje.get("reenviado") else _mencionados(conn, mensaje["texto"], mensaje["usuario"])
            notification_service.push_equipo(
                settings, conn, f"💬 Packing {packing_id}", f"{mensaje['usuario']}{sobre}: {texto}",
                _enlace(prefijo, numero), excluir_usuario=mensaje["usuario"], chat=chat,
                participan=participan, tambien_excluir=mencionados,
            )
        # Al mencionado le llega aparte y sin `chat`: así pasa aunque haya silenciado el packing o sus avisos.
        for nombre in mencionados:
            notification_service.push_a_usuario(
                settings, nombre, f"💬 {mensaje['usuario']} te mencionó", f"Packing {packing_id}{sobre}: {texto}",
                _enlace(prefijo, numero), categoria=None)
    except Exception as exc:  # noqa: BLE001 -- mejor esfuerzo, ver docstring
        logger.warning("No se pudo avisar el mensaje del chat de %s-%s: %s", prefijo, numero, exc)
