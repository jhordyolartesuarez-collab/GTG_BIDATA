"""Bloqueo de aplicación entre procesos para el flujo de guardado seguro
(Etapa 5, sección 9 del encargo).

Mecanismo: un archivo de lock por recurso (`source_path`), creado de forma
ATÓMICA con `os.open(..., O_CREAT | O_EXCL)` -- esta combinación de flags
falla con `FileExistsError` si el archivo ya existe, en Windows y en POSIX
por igual, sin necesitar una librería adicional. Esto cubre "varios workers"
y "varias solicitudes simultáneas" del mismo proceso o de procesos distintos,
porque la atomicidad la garantiza el sistema de archivos, no una variable de
Python.

ponytail: staleness se decide solo por TTL (expiration), no por verificar si
el PID sigue vivo -- `os.kill(pid, 0)` no es un test de vida fiable en
Windows. Si se necesita detección de PID muerto sin esperar el TTL, agregar
`psutil` cuando el caso real lo justifique.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional


class LockError(RuntimeError):
    """Error de dominio del servicio de lock. Mensaje siempre en español."""


class LockHeldError(LockError):
    """El recurso ya está bloqueado por una operación activa (no expirada)."""

    def __init__(self, message: str, existing: "LockInfo"):
        super().__init__(message)
        self.existing = existing


@dataclass
class LockInfo:
    operation_id: str
    pid: int
    hostname: str
    user: str
    source_path: str
    source_hash: Optional[str]
    created_at: str
    expiration: str
    heartbeat: str

    def is_expired(self, now: Optional[datetime] = None) -> bool:
        now = now or datetime.now()
        return now >= datetime.fromisoformat(self.expiration)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @staticmethod
    def from_json(text: str) -> "LockInfo":
        return LockInfo(**json.loads(text))


def _lock_path(lock_dir: Path, source_path: Path) -> Path:
    """Un archivo de lock por recurso -- la ruta resuelta del origen determina
    el nombre, así dos operaciones sobre el MISMO archivo compiten por el
    MISMO lock, y operaciones sobre archivos distintos (p.ej. una prueba de
    dry-run sobre una fixture) nunca se bloquean entre sí."""
    digest = hashlib.sha256(str(source_path.resolve()).encode("utf-8")).hexdigest()[:24]
    return lock_dir / f"{digest}.lock"


def acquire(
    lock_dir: Path,
    source_path: Path,
    *,
    operation_id: str,
    user: str,
    source_hash: Optional[str] = None,
    ttl_seconds: int = 300,
) -> LockInfo:
    """Adquiere el lock de `source_path` de forma atómica. Si ya existe un
    lock activo (no expirado), lanza `LockHeldError` con la información del
    lock existente para que el orquestador decida (reintentar, esperar,
    abortar). Si el lock existente está expirado, se reclama: se conserva
    evidencia (`<lock>.stale.<ts>.json`) antes de sobrescribirlo -- nunca se
    borra en silencio un lock ajeno."""
    lock_dir.mkdir(parents=True, exist_ok=True)
    path = _lock_path(lock_dir, source_path)
    now = datetime.now()
    info = LockInfo(
        operation_id=operation_id,
        pid=os.getpid(),
        hostname=socket.gethostname(),
        user=user,
        source_path=str(source_path.resolve()),
        source_hash=source_hash,
        created_at=now.isoformat(),
        expiration=(now + timedelta(seconds=ttl_seconds)).isoformat(),
        heartbeat=now.isoformat(),
    )

    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(info.to_json())
        return info
    except FileExistsError:
        pass  # ver reclamo de lock obsoleto abajo

    try:
        existing = LockInfo.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise LockError(f"El archivo de lock '{path}' existe pero no se pudo leer/interpretar: {exc}") from exc

    if not existing.is_expired(now):
        raise LockHeldError(
            f"El recurso '{source_path}' ya está bloqueado por la operación '{existing.operation_id}' "
            f"(usuario '{existing.user}', PID {existing.pid} en '{existing.hostname}'), "
            f"expira en {existing.expiration}.",
            existing=existing,
        )

    # Lock obsoleto: se conserva evidencia y se reclama.
    stale_evidence = lock_dir / f"{path.stem}.stale.{now.strftime('%Y%m%d_%H%M%S_%f')}.json"
    try:
        path.replace(stale_evidence)
    except OSError as exc:
        raise LockError(f"No se pudo reclamar el lock obsoleto en '{path}': {exc}") from exc

    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(info.to_json())
    return info


def heartbeat(lock_dir: Path, source_path: Path, operation_id: str, ttl_seconds: int = 300) -> LockInfo:
    """Renueva `heartbeat`/`expiration` de un lock que YA es nuestro (mismo
    operation_id). No crea el lock si no existe -- eso es responsabilidad de
    `acquire`."""
    path = _lock_path(lock_dir, source_path)
    if not path.exists():
        raise LockError(f"No existe un lock para '{source_path}' -- no se puede renovar.")
    existing = LockInfo.from_json(path.read_text(encoding="utf-8"))
    if existing.operation_id != operation_id:
        raise LockError(
            f"El lock de '{source_path}' pertenece a la operación '{existing.operation_id}', "
            f"no a '{operation_id}' -- no se renueva un lock ajeno."
        )
    now = datetime.now()
    existing.heartbeat = now.isoformat()
    existing.expiration = (now + timedelta(seconds=ttl_seconds)).isoformat()
    path.write_text(existing.to_json(), encoding="utf-8")
    return existing


def release(lock_dir: Path, source_path: Path, operation_id: str) -> bool:
    """Libera el lock SOLO si sigue siendo nuestro (mismo operation_id).
    Devuelve True si se liberó, False si no había lock o pertenecía a otra
    operación (nunca se borra un lock ajeno)."""
    path = _lock_path(lock_dir, source_path)
    if not path.exists():
        return False
    try:
        existing = LockInfo.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    if existing.operation_id != operation_id:
        return False
    path.unlink(missing_ok=True)
    return True


def read_lock(lock_dir: Path, source_path: Path) -> Optional[LockInfo]:
    path = _lock_path(lock_dir, source_path)
    if not path.exists():
        return None
    try:
        return LockInfo.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def new_operation_id() -> str:
    return uuid.uuid4().hex
