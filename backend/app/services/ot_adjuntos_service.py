"""Bandeja de las OT de Garantías (2026-11-30, docs/OT_ADJUNTOS.md).

El técnico busca su OT en el celular y adjunta fotos y videos. Todo queda aquí, en un
espacio temporal por OT; nada se escribe en Garantías (ese sistema solo se lee, ver
`garantias_service`). Después Calidad elige qué va al informe.

Mismas reglas que las evidencias de los casos: el nombre del archivo lo genera el servidor,
la foto se valida, se orienta y se recodifica (`ff._normalizar`), el video se reconoce por
sus primeros bytes y se guarda sin recodificar, y el `cliente_id` del celular hace que un
reintento nunca duplique.
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import foto_fuentes_service as ff
from app.services import history_db

MAX_VIDEO_BYTES = 500 * 1024 * 1024  # un video de la OT dura segundos: 500 MB sobra
_MAXIMOS = {"FOTO": 100, "VIDEO": 20}
_TIPOS_VIDEO = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}


class OtAdjuntoError(DomainError):
    codigo = "OT_ADJUNTO_INVALIDO"
    status_code = 400


class OtAdjuntoNoEncontradoError(DomainError):
    codigo = "OT_ADJUNTO_NO_ENCONTRADO"
    status_code = 404


def numero_ot(texto: str | int) -> int:
    """"3107", "OT3107" u "OT-3107" -> 3107. Mismo tope que `garantias_service` (10 dígitos)."""
    digitos = re.sub(r"\D", "", str(texto))
    if not digitos or len(digitos) > 10 or int(digitos) == 0:
        raise OtAdjuntoError("Número de OT no válido.")
    return int(digitos)


def _cliente_id(cliente_id: Optional[str]) -> Optional[str]:
    if cliente_id is not None and not re.fullmatch(r"[A-Za-z0-9_\-]{8,64}", cliente_id):
        raise OtAdjuntoError("Identificador de envío no válido.")
    return cliente_id


def _carpeta(settings: Settings, ot: int) -> Path:
    return settings.BIGDATA_DIR / "OT_ADJUNTOS" / str(ot)


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _repetido(conn: sqlite3.Connection, usuario: str, cliente_id: Optional[str]) -> Optional[int]:
    if not cliente_id:
        return None
    fila = conn.execute(
        "SELECT id FROM ot_adjuntos WHERE subido_por = ? AND cliente_id = ?", (usuario, cliente_id),
    ).fetchone()
    return fila["id"] if fila else None


def _guardar(
    settings: Settings, user, ot: int, tipo: str, extension: str, tamano: int, sha256: str,
    cliente_id: Optional[str], escribir: Callable[[Path], None],
) -> dict:
    """Escribe el archivo y lo registra; si el registro falla, el archivo no queda huérfano.
    ponytail: el tope por OT se cuenta sin candado; dos subidas a la vez pueden pasarlo por uno."""
    usuario = user["username"]
    carpeta = _carpeta(settings, ot)
    archivo = f"{uuid.uuid4().hex}{extension}"
    escrito = False
    try:
        with history_db.session(settings.META_DB_PATH) as conn:
            ya = _repetido(conn, usuario, cliente_id)
            if ya is not None:
                return {"id": ya, "repetida": True}
            hay = conn.execute("SELECT COUNT(*) FROM ot_adjuntos WHERE ot = ? AND tipo = ?", (ot, tipo)).fetchone()[0]
            if hay >= _MAXIMOS[tipo]:
                raise OtAdjuntoError(f"La OT ya tiene el máximo de {_MAXIMOS[tipo]} {tipo.lower()}s.")
            carpeta.mkdir(parents=True, exist_ok=True)
            escribir(carpeta / archivo)
            escrito = True
            cur = conn.execute(
                "INSERT INTO ot_adjuntos (ot, tipo, archivo, bytes, sha256, subido_por, subido_at, cliente_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ot, tipo, archivo, tamano, sha256, usuario, _ahora(), cliente_id),
            )
            return {"id": int(cur.lastrowid), "repetida": False}
    except Exception:
        if escrito:
            (carpeta / archivo).unlink(missing_ok=True)
        raise


def agregar_foto(settings: Settings, user, ot: str | int, datos: bytes, *, cliente_id: Optional[str] = None) -> dict:
    ot, cliente_id = numero_ot(ot), _cliente_id(cliente_id)
    if not datos:
        raise OtAdjuntoError("La foto llegó vacía.")
    jpeg = ff._normalizar(datos)  # FotoFuenteError (400) si no es una imagen
    return _guardar(settings, user, ot, "FOTO", ".jpg", len(jpeg), hashlib.sha256(jpeg).hexdigest(),
                    cliente_id, lambda destino: ff._reemplazar(destino, jpeg))


async def agregar_video(settings: Settings, user, ot: str | int, trozos, *, cliente_id: Optional[str] = None) -> dict:
    """Por trozos a un temporal del disco local (nunca entero en memoria) y, completo, a la bandeja."""
    ot, cliente_id = numero_ot(ot), _cliente_id(cliente_id)
    subidas = settings.DATA_DIR / "subidas_video"
    subidas.mkdir(parents=True, exist_ok=True)
    tmp = subidas / f"ot-{uuid.uuid4().hex}.tmp"
    try:
        suma, total = hashlib.sha256(), 0
        with tmp.open("wb") as f:
            async for trozo in trozos:
                total += len(trozo)
                if total > MAX_VIDEO_BYTES:
                    raise OtAdjuntoError(f"Video demasiado grande (máximo {MAX_VIDEO_BYTES // 2**20} MB).")
                suma.update(trozo)
                f.write(trozo)
        with tmp.open("rb") as f:
            extension = ff._extension_video(f.read(12))
        if extension is None:
            raise OtAdjuntoError("El archivo no es un video MP4, MOV o WebM.")
        return await asyncio.to_thread(
            _guardar, settings, user, ot, "VIDEO", extension, total, suma.hexdigest(), cliente_id,
            lambda destino: shutil.copyfile(tmp, destino),
        )
    finally:
        tmp.unlink(missing_ok=True)


def listar(settings: Settings, ot: str | int) -> list[dict]:
    ot = numero_ot(ot)
    with history_db.session(settings.META_DB_PATH) as conn:
        return [dict(f) for f in conn.execute(
            "SELECT id, tipo, bytes, subido_por, subido_at FROM ot_adjuntos WHERE ot = ? ORDER BY id", (ot,),
        )]


def ruta(settings: Settings, ot: str | int, adjunto_id: int) -> tuple[Path, str, str]:
    """(archivo, tipo, media type). Nunca sale de la carpeta de la bandeja."""
    ot = numero_ot(ot)
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = conn.execute(
            "SELECT tipo, archivo FROM ot_adjuntos WHERE id = ? AND ot = ?", (adjunto_id, ot),
        ).fetchone()
    if fila is None:
        raise OtAdjuntoNoEncontradoError("El adjunto no existe.")
    archivo = (_carpeta(settings, ot) / fila["archivo"]).resolve()
    if settings.BIGDATA_DIR.resolve() not in archivo.parents or not archivo.is_file():
        raise OtAdjuntoNoEncontradoError("El adjunto no está disponible.")
    media = "image/jpeg" if fila["tipo"] == "FOTO" else _TIPOS_VIDEO.get(archivo.suffix, "application/octet-stream")
    return archivo, fila["tipo"], media
