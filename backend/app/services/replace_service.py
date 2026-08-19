"""Reemplazo atómico y rollback (Etapa 5, secciones 14 y 23 del encargo).

Genérico sobre cualquier par (temporal, destino) -- NO sabe si `destination`
es el XLSM original o una fixture de prueba; esa decisión (si el reemplazo
está permitido) vive en `safe_save_service`/configuración
(`WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`), nunca aquí, para poder
probar este módulo con fixtures normales sin ninguna bandera especial.

`os.replace()` es atómico tanto en POSIX como en Windows CUANDO origen y
destino están en el MISMO volumen -- por eso `temp_file_service`/
`safe_save_service` deben crear el temporal en el mismo volumen que el
destino final antes de llamar a `atomic_replace`. Nunca se usa
"borrar + copiar" como sustituto: eso deja una ventana real sin archivo.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.services import integrity_service


class ReplaceError(RuntimeError):
    """Error de dominio del reemplazo/rollback. Mensaje siempre en español."""


class ReplaceUncertainError(ReplaceError):
    """Fase de endurecimiento SMB (2026-08-06, sección 5 del encargo):
    subclase específica para el momento en que el resultado real de
    `os.replace()` (o de `rollback_from_backup`) NO puede determinarse con
    certeza -- p. ej. una desconexión de red justo durante/después de la
    llamada al sistema operativo sobre un recurso SMB. A diferencia de
    `ReplaceError` "normal" (que siempre ocurre ANTES de tocar el destino --
    hash no coincide, temporal no existe -- y por tanto es seguro asumir que
    el destino sigue intacto), esta subclase señala que NO se puede asumir
    nada sobre el estado del destino sin verificarlo de nuevo.
    `safe_save_service` la trata de forma distinta: nunca la reintenta
    automáticamente y marca la operación como
    `UNCERTAIN_REQUIRES_RECONCILIATION` en vez de `FAILED`/`ROLLED_BACK`
    normal, bloqueando nuevos commits sobre ese mismo `EXCEL_PATH` hasta que
    una reconciliación administrativa explícita lo libere (ver
    `safe_save_service.check_pending_reconciliation`/`mark_reconciled`)."""


@dataclass
class ReplaceResult:
    destination: Path
    previous_hash: str
    new_hash: str


@dataclass
class RollbackResult:
    destination: Path
    evidence_path: Optional[Path]
    restored_hash: str


def _fsync_best_effort(path: Path) -> None:
    """Best-effort: fuerza el flush de páginas sucias a disco antes del
    reemplazo. Algunos sistemas de archivos de red no soportan fsync de
    forma confiable -- se ignora ese caso puntual (no es lo que hace atómico
    al reemplazo; `os.replace` lo sigue siendo sin esto), se documenta como
    ponytail: fsync es defensa en profundidad, no la garantía principal."""
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def atomic_replace(
    *, temp_path: Path, destination: Path, expected_destination_hash: str, expected_temp_hash: Optional[str] = None,
) -> ReplaceResult:
    """Flujo (sección 14): verificación final de hash del destino ->
    verificación del temporal -> flush -> `os.replace` atómico ->
    verificación inmediata del nuevo destino. Lanza `ReplaceError` sin haber
    tocado `destination` si cualquier verificación previa falla."""
    if not temp_path.exists():
        raise ReplaceError(f"El archivo temporal no existe: '{temp_path}'.")
    if not destination.exists():
        raise ReplaceError(f"El destino no existe: '{destination}'.")
    if temp_path.resolve() == destination.resolve():
        raise ReplaceError("El temporal y el destino no pueden ser la misma ruta.")

    current_dest_hash = integrity_service.compute_sha256(destination)
    if current_dest_hash != expected_destination_hash:
        raise ReplaceError(
            f"El destino '{destination}' cambió desde la última verificación de integridad "
            f"(esperado={expected_destination_hash[:16]}..., actual={current_dest_hash[:16]}...). "
            "Reemplazo abortado antes de tocar el destino -- posible CONCURRENT_SOURCE_CHANGE."
        )

    if expected_temp_hash is not None:
        current_temp_hash = integrity_service.compute_sha256(temp_path)
        if current_temp_hash != expected_temp_hash:
            raise ReplaceError(
                f"El temporal '{temp_path}' no coincide con el hash esperado "
                f"(esperado={expected_temp_hash[:16]}..., actual={current_temp_hash[:16]}...)."
            )

    _fsync_best_effort(temp_path)

    try:
        os.replace(temp_path, destination)
    except OSError as exc:
        # Justo en la llamada al sistema operativo (a diferencia de las
        # verificaciones de arriba, que SIEMPRE ocurren antes de tocar
        # `destination`) -- sobre un recurso SMB no puede asumirse que el
        # destino sigue intacto solo porque Python recibió una excepción; el
        # servidor pudo haber completado el rename justo antes de que se
        # perdiera la confirmación de red. Ver `ReplaceUncertainError`.
        raise ReplaceUncertainError(
            f"Fallo del sistema operativo al reemplazar '{destination}' con '{temp_path}': {exc}. "
            "El estado real del destino NO puede darse por sabido tras este error -- requiere verificación."
        ) from exc

    new_hash = integrity_service.compute_sha256(destination)
    return ReplaceResult(destination=destination, previous_hash=current_dest_hash, new_hash=new_hash)


def rollback_from_backup(*, destination: Path, backup_path: Path, expected_backup_hash: str) -> RollbackResult:
    """Restaura `destination` desde `backup_path` (sección 23). Nunca mueve
    el respaldo (permanece como evidencia); si `destination` existe en un
    estado sospechoso, se copia primero a un archivo `_DEFECTUOSO_<ts>` antes
    de sobrescribirlo, para no perder la evidencia de qué había quedado."""
    if not backup_path.exists():
        raise ReplaceError(f"El respaldo no existe: '{backup_path}'. No se puede restaurar sin un respaldo verificado.")

    backup_hash = integrity_service.compute_sha256(backup_path)
    if backup_hash != expected_backup_hash:
        raise ReplaceError(
            f"El respaldo '{backup_path}' no coincide con el hash esperado "
            f"(esperado={expected_backup_hash[:16]}..., actual={backup_hash[:16]}...). "
            "No se restaura con un respaldo cuya integridad no se puede confirmar."
        )

    evidence_path: Optional[Path] = None
    if destination.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        evidence_path = destination.with_name(f"{destination.stem}_DEFECTUOSO_{ts}{destination.suffix}")
        shutil.copy2(destination, evidence_path)

    shutil.copy2(backup_path, destination)
    restored_hash = integrity_service.compute_sha256(destination)
    if restored_hash != backup_hash:
        raise ReplaceUncertainError(
            f"La restauración de '{destination}' no coincide con el respaldo tras copiar "
            f"(esperado={backup_hash[:16]}..., actual={restored_hash[:16]}...) -- estado inconsistente, "
            "requiere intervención manual inmediata."
        )
    return RollbackResult(destination=destination, evidence_path=evidence_path, restored_hash=restored_hash)
