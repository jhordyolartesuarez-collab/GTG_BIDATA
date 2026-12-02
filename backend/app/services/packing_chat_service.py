"""Chat del packing (2026-10-02): el equipo de calidad conversa dentro del
visor, como un grupo de WhatsApp por packing; cada mensaje puede ir sobre un
modelo. Solo texto, en la base auxiliar (`packing_mensajes`). El cliente lo
sondea con `desde` (último id que ya tiene), igual que los borradores.

Cada mensaje avisa por push al celular del resto del equipo (`avisar`).
ponytail: con la ventana abierta, sondeo corto en vez de SSE/WebSocket."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote, urlencode

from app.core.config import Settings
from app.services import foto_fuentes_service as ff
from app.services import history_db, mis_avisos_service, notification_service

logger = logging.getLogger(__name__)

_MAX_TEXTO = 1000
_MAX_LISTA = 500


def listar(settings: Settings, prefijo: str, numero: int, desde: int = 0) -> list[dict]:
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(
            # Los ÚLTIMOS: con el tope al revés, pasado ese número los mensajes nuevos no se verían nunca.
            "SELECT * FROM (SELECT id, modelo, usuario, texto, creado_at FROM packing_mensajes"
            " WHERE packing_id = ? AND id > ? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (packing_id, desde, _MAX_LISTA),
        ).fetchall()
    return [dict(f) for f in filas]


def enviar(
    settings: Settings, prefijo: str, numero: int, *, usuario: str, texto: str, modelo: Optional[str] = None,
    cliente_id: Optional[str] = None,
) -> tuple[dict, bool]:
    """`usuario` es SIEMPRE el de la sesión (lo pone la ruta). Devuelve (mensaje, nuevo): con un `cliente_id` ya
    usado por esa persona (una respuesta desde el aviso que se mandó dos veces) devuelve el que ya existe."""
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    texto = (texto or "").strip()
    if not texto:
        raise ff.FotoFuenteError("El mensaje está vacío.")
    if len(texto) > _MAX_TEXTO:
        raise ff.FotoFuenteError(f"El mensaje no puede pasar de {_MAX_TEXTO} caracteres.")
    modelo = ff._validar_modelo(modelo) if modelo else None
    ahora = datetime.now(timezone.utc).isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO packing_mensajes (packing_id, modelo, usuario, texto, creado_at, cliente_id)"
            " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (packing_id, modelo, usuario, texto, ahora, cliente_id),
        )
        if cur.rowcount == 0:
            return dict(conn.execute(
                "SELECT id, modelo, usuario, texto, creado_at FROM packing_mensajes WHERE usuario = ? AND cliente_id = ?",
                (usuario, cliente_id),
            ).fetchone()), False
        return {"id": cur.lastrowid, "modelo": modelo, "usuario": usuario, "texto": texto, "creado_at": ahora}, True


def avisar(settings: Settings, prefijo: str, numero: int, mensaje: dict) -> None:
    """Push del mensaje al celular de todo el equipo menos quien lo escribió.
    Corre después de responder (BackgroundTasks) y a mejor esfuerzo: un push
    caído nunca rompe el chat. Tocar el aviso abre el packing con el chat."""
    try:
        packing_id = ff._packing_carpeta_id(prefijo, numero)
        sobre = f" · {mensaje['modelo']}" if mensaje.get("modelo") else ""
        texto = mensaje["texto"] if len(mensaje["texto"]) <= 140 else mensaje["texto"][:139] + "…"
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
