"""Integridad de los dos Excel: hash SHA-256, tamaño, fecha, disponibilidad.

El intento de apertura 'r+b' es solo diagnóstico (¿otro proceso tiene el
archivo bloqueado para escritura, como Excel?) y se cierra de inmediato sin
escribir ni un byte. Un bloqueo de escritura NO se trata como error de
lectura -- si 'rb' funciona, el archivo se considera disponible.
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from app.models.metadata import SourceHealth


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def check_source_health(path: Path, compute_hash: bool = True) -> SourceHealth:
    if not path.exists():
        return SourceHealth(
            ruta=str(path), disponible=False, error="El archivo no existe en la ruta configurada."
        )

    try:
        stat = path.stat()
    except OSError as exc:
        return SourceHealth(ruta=str(path), disponible=False, error=str(exc))

    bloqueado = False
    try:
        with open(path, "r+b"):
            pass
    except OSError:
        bloqueado = True

    disponible = True
    error = None
    hash_value = None
    try:
        if compute_hash:
            hash_value = compute_sha256(path)
        else:
            with open(path, "rb") as fh:
                fh.read(4)
    except OSError as exc:
        disponible = False
        error = f"El archivo existe pero no se pudo leer: {exc}"

    return SourceHealth(
        ruta=str(path),
        disponible=disponible,
        bloqueado_por_otro_proceso=bloqueado,
        tamano_bytes=stat.st_size,
        fecha_modificacion=datetime.fromtimestamp(stat.st_mtime).isoformat(),
        hash_sha256=hash_value,
        error=error,
    )
