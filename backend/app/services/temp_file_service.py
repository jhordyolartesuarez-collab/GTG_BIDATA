"""Servicio de ARCHIVO TEMPORAL -- diseño seguro para el futuro flujo de
escritura real (origen -> respaldo -> temporal -> escritura -> verificación
-> sustitución atómica -> registro). En esta etapa solo se implementan los
componentes seguros y se prueban con fixtures; NO se conecta a ningún
endpoint de escritura real (sección 25 del encargo).
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

ALLOWED_SUFFIXES = {".xlsm", ".xlsx"}


class TempFileError(RuntimeError):
    """Error de dominio del servicio de archivo temporal. Mensaje en español."""


def _sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def build_temp_name(base_name: str, suffix: str) -> str:
    if suffix.lower() not in ALLOWED_SUFFIXES:
        raise TempFileError(f"Extensión no permitida para archivo temporal: '{suffix}'. Se esperaba .xlsm o .xlsx.")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_base = "".join(c for c in base_name if c.isalnum() or c in ("-", "_")) or "archivo"
    return f"{safe_base}_tmp_{ts}{suffix}"


def resolve_within_allowed_dir(temp_dir: Path, filename: str) -> Path:
    """Resuelve `filename` dentro de `temp_dir` y garantiza que el resultado
    sigue DENTRO de `temp_dir` -- previene path traversal vía '..' o rutas
    absolutas inyectadas en `filename`."""
    temp_dir_resolved = temp_dir.resolve()
    candidate = (temp_dir_resolved / filename).resolve()
    try:
        candidate.relative_to(temp_dir_resolved)
    except ValueError as exc:
        raise TempFileError(
            f"Ruta fuera del directorio temporal permitido ('{filename}' resolvió a '{candidate}', "
            f"fuera de '{temp_dir_resolved}'). Posible intento de path traversal."
        ) from exc
    return candidate


def validate_extension(path: Path) -> None:
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise TempFileError(f"Extensión no permitida: '{path.suffix}'. Se esperaba una de {sorted(ALLOWED_SUFFIXES)}.")


def ensure_no_overwrite(path: Path) -> None:
    """Un nombre temporal recién generado con microsegundos no debería
    existir ya; si existe, es señal de colisión o de un intento de
    sobrescribir algo que no corresponde a esta operación."""
    if path.exists():
        raise TempFileError(f"Ya existe un archivo en la ruta temporal calculada: '{path}'. No se sobrescribe.")


def compute_hash(path: Path) -> str:
    if not path.exists():
        raise TempFileError(f"No se puede calcular el hash: el archivo no existe ('{path}').")
    return _sha256(path)


def verify_can_open(path: Path) -> bool:
    """Verificación mínima y barata: todo .xlsx/.xlsm es un paquete ZIP, que
    siempre empieza con la firma 'PK'. No usa openpyxl a propósito, para que
    esta verificación no dependa de lógica de negocio."""
    try:
        with open(path, "rb") as fh:
            header = fh.read(4)
        return header[:2] == b"PK"
    except OSError:
        return False


def cleanup(path: Path) -> bool:
    """Limpieza controlada. Devuelve True si se borró, False si no existía
    (borrar algo que ya no está no es un error)."""
    if not path.exists():
        return False
    path.unlink()
    return True
