"""Chat del packing (2026-10-02): el equipo de calidad conversa dentro del
visor, como un grupo de WhatsApp por packing; cada mensaje puede ir sobre un
modelo. En la base auxiliar (`packing_mensajes`; las fotos y los archivos,
en `chat_adjuntos_service`). El cliente lo
sondea con `desde` (último id que ya tiene), igual que los borradores.

Cada mensaje avisa por push al celular del resto del equipo (`avisar`).
ponytail: con la ventana abierta, sondeo corto en vez de SSE/WebSocket."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional, Sequence
from urllib.parse import quote, urlencode

from app.core.config import Settings
from app.services import foto_fuentes_service as ff
from app.services import chat_adjuntos_service as adj, chat_mensajes_service as cm, history_db, mis_avisos_service
from app.services import notification_service

logger = logging.getLogger(__name__)

_MAX_TEXTO = 1000
_MAX_LISTA = 500
_COLUMNAS = "id, modelo, usuario, texto, creado_at, responde_a, reenviado, tarjeta"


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
        mensaje = dict(conn.execute(f"SELECT {_COLUMNAS} FROM packing_mensajes WHERE {donde}", valores).fetchone())
        return cm.completar(conn, usuario, chat, [mensaje])[0], cur.rowcount > 0


def avisar(settings: Settings, prefijo: str, numero: int, mensaje: dict) -> None:
    """Push del mensaje al celular de todo el equipo menos quien lo escribió.
    Corre después de responder (BackgroundTasks) y a mejor esfuerzo: un push
    caído nunca rompe el chat. Tocar el aviso abre el packing con el chat."""
    try:
        packing_id = ff._packing_carpeta_id(prefijo, numero)
        sobre = f" · {mensaje['modelo']}" if mensaje.get("modelo") else ""
        texto = cm.resumen(mensaje)
        texto = texto if len(texto) <= 140 else texto[:139] + "…"
        consulta = {"prefijo": prefijo, "numero": numero, "chat": 1}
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
            notification_service.push_equipo(
                settings, conn, f"💬 Packing {packing_id}", f"{mensaje['usuario']}{sobre}: {texto}",
                "/fotos-fuentes/plantilla?" + urlencode(consulta), excluir_usuario=mensaje["usuario"], chat=chat,
                participan=participan,
            )
    except Exception as exc:  # noqa: BLE001 -- mejor esfuerzo, ver docstring
        logger.warning("No se pudo avisar el mensaje del chat de %s-%s: %s", prefijo, numero, exc)
