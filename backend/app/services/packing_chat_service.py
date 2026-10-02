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
from urllib.parse import urlencode

from app.core.config import Settings
from app.services import foto_fuentes_service as ff
from app.services import history_db, notification_service

logger = logging.getLogger(__name__)

_MAX_TEXTO = 1000
_MAX_LISTA = 500


def listar(settings: Settings, prefijo: str, numero: int, desde: int = 0) -> list[dict]:
    packing_id = ff._packing_carpeta_id(prefijo, numero)
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(
            "SELECT id, modelo, usuario, texto, creado_at FROM packing_mensajes"
            " WHERE packing_id = ? AND id > ? ORDER BY id LIMIT ?",
            (packing_id, desde, _MAX_LISTA),
        ).fetchall()
    return [dict(f) for f in filas]


def enviar(
    settings: Settings, prefijo: str, numero: int, *, usuario: str, texto: str, modelo: Optional[str] = None,
) -> dict:
    """`usuario` es SIEMPRE el de la sesión (lo pone la ruta)."""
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
            "INSERT INTO packing_mensajes (packing_id, modelo, usuario, texto, creado_at) VALUES (?, ?, ?, ?, ?)",
            (packing_id, modelo, usuario, texto, ahora),
        )
        return {"id": cur.lastrowid, "modelo": modelo, "usuario": usuario, "texto": texto, "creado_at": ahora}


def avisar(settings: Settings, prefijo: str, numero: int, mensaje: dict) -> None:
    """Push del mensaje al celular de todo el equipo menos quien lo escribió.
    Corre después de responder (BackgroundTasks) y a mejor esfuerzo: un push
    caído nunca rompe el chat. Tocar el aviso abre el packing con el chat."""
    try:
        packing_id = ff._packing_carpeta_id(prefijo, numero)
        sobre = f" · {mensaje['modelo']}" if mensaje.get("modelo") else ""
        texto = mensaje["texto"] if len(mensaje["texto"]) <= 140 else mensaje["texto"][:139] + "…"
        consulta = {"prefijo": prefijo, "numero": numero, "chat": 1}
        with history_db.session(settings.META_DB_PATH) as conn:
            notification_service.push_equipo(
                settings, conn, f"💬 Packing {packing_id}", f"{mensaje['usuario']}{sobre}: {texto}",
                "/fotos-fuentes/plantilla?" + urlencode(consulta), excluir_usuario=mensaje["usuario"],
            )
    except Exception as exc:  # noqa: BLE001 -- mejor esfuerzo, ver docstring
        logger.warning("No se pudo avisar el mensaje del chat de %s-%s: %s", prefijo, numero, exc)
