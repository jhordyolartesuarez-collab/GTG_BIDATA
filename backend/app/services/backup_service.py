"""Servicio de RESPALDO -- diseño seguro para una etapa FUTURA de escritura
real. En esta etapa NO se conecta a ningún endpoint ni se ejecuta sobre el
Excel principal: solo se prueba con fixtures/archivos temporales (sección 24
del encargo). No reemplaza el original, no se invoca desde ningún router.
"""
from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class BackupError(RuntimeError):
    """Error de dominio del servicio de respaldo. Mensaje siempre en español."""


@dataclass
class BackupResult:
    source_path: Path
    backup_path: Path
    source_hash: str
    backup_hash: str
    source_size: int
    backup_size: int
    verified: bool


def _sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _timestamped_name(source: Path, suffix_n: int = 0) -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    extra = f"_{suffix_n}" if suffix_n else ""
    return f"{source.stem}_backup_{ts}{extra}{source.suffix}"


def create_backup(source: Path, backup_dir: Path) -> BackupResult:
    """Copia binaria exacta de `source` dentro de `backup_dir`, nombrada con
    fecha/hora + microsegundos, verificada por hash tras la copia.

    Compatible con rutas locales y UNC sin tratamiento especial: pathlib
    resuelve ambas de la misma forma para mkdir/copy.
    """
    if not source.exists():
        raise BackupError(f"El archivo origen no existe: '{source}'.")
    if not source.is_file():
        raise BackupError(f"El origen no es un archivo: '{source}'.")

    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(f"No se pudo crear/acceder al directorio de respaldo '{backup_dir}': {exc}") from exc

    source_hash = _sha256(source)
    source_size = source.stat().st_size

    backup_path = backup_dir / _timestamped_name(source)
    suffix_n = 1
    while backup_path.exists():  # colisión (poco probable con microsegundos, pero se maneja)
        backup_path = backup_dir / _timestamped_name(source, suffix_n)
        suffix_n += 1

    try:
        shutil.copy2(source, backup_path)
    except OSError as exc:  # incluye falta de espacio en disco (Errno 28) y otros fallos de E/S
        if backup_path.exists():
            backup_path.unlink(missing_ok=True)
        raise BackupError(f"No se pudo copiar el respaldo a '{backup_path}': {exc}") from exc

    backup_hash = _sha256(backup_path)
    backup_size = backup_path.stat().st_size
    verified = backup_hash == source_hash and backup_size == source_size
    if not verified:
        raise BackupError(
            f"El respaldo creado en '{backup_path}' NO coincide con el original "
            f"(hash origen={source_hash[:16]}... hash respaldo={backup_hash[:16]}...). El respaldo no es confiable."
        )

    return BackupResult(
        source_path=source, backup_path=backup_path, source_hash=source_hash, backup_hash=backup_hash,
        source_size=source_size, backup_size=backup_size, verified=verified,
    )


def list_backups(backup_dir: Path, pattern: str = "*_backup_*") -> list[Path]:
    if not backup_dir.exists():
        return []
    return sorted(backup_dir.glob(pattern))


def cleanup_policy_preview(backup_dir: Path, keep_last: int, pattern: str = "*_backup_*") -> list[Path]:
    """PROPUESTA de política de limpieza futura: devuelve qué archivos se
    BORRARÍAN si solo se conservaran los `keep_last` más recientes. No borra
    nada -- es una vista previa para revisión humana. No se ejecuta contra
    respaldos reales en esta etapa (instrucción explícita del encargo)."""
    backups_sorted = sorted(list_backups(backup_dir, pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    return backups_sorted[keep_last:]
