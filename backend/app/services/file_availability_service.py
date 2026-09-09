"""Precheck NO destructivo de disponibilidad del archivo productivo.

Motivo (incidente real del 2026-08-24, ver docs/FILE_LOCK_PRECHECK.md): el
XLSM estaba abierto en Microsoft Excel. La LECTURA funcionaba perfectamente
-- el preview se validó, el respaldo se creó, el temporal se escribió y se
verificó -- y solo falló `os.replace()`, ya con todo el pipeline consumido.
Peor: Windows devuelve ahí `[WinError 5] Acceso denegado`, que PARECE un
problema de permisos y no lo es (un renombrado sobre un destino abierto sin
compartir DELETE devuelve ACCESS_DENIED, no SHARING_VIOLATION). El rollback
falló por lo mismo y la operación quedó en
`UNCERTAIN_REQUIRES_RECONCILIATION`.

La comprobación de este módulo se hace ANTES de tocar nada, y usa una sonda
que sí distingue el caso: abrir el archivo para LECTURA/ESCRITURA
(`os.O_RDWR`) sin escribir ni un byte y cerrarlo de inmediato. Excel mantiene
el libro con `FILE_SHARE_READ` únicamente, así que:

  - abrir para lectura   -> funciona (por eso la lectura nunca dio pistas);
  - abrir para escritura -> `ERROR_SHARING_VIOLATION` (32), inequívoco;
  - sin permisos NTFS/SMB -> `ERROR_ACCESS_DENIED` (5), distinto;
  - share caído          -> `ERROR_BAD_NETPATH`/`ERROR_BAD_NET_NAME` (53/67).

Nunca escribe, nunca renombra, nunca reemplaza, nunca crea archivos de
prueba, nunca cierra Excel ni termina procesos (sección 30 del encargo).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

#: Estados posibles del precheck (sección 11 del encargo).
AvailabilityStatus = Literal[
    "AVAILABLE",
    "OPEN_IN_EXCEL",
    "LOCKED_BY_OTHER_PROCESS",
    "PERMISSION_DENIED",
    "SOURCE_UNAVAILABLE",
    "NETWORK_PATH_UNAVAILABLE",
    "INDETERMINATE",
]

# Códigos de error de Windows relevantes. Se comparan contra `OSError.winerror`
# (presente solo en Windows); en otras plataformas se cae a `errno`, que no
# distingue tan fino -- ahí el resultado honesto es LOCKED_BY_OTHER_PROCESS o
# PERMISSION_DENIED según el errno, nunca una afirmación más precisa de la que
# el sistema operativo permite (sección 12: no mostrar causas falsas).
_ERROR_FILE_NOT_FOUND = 2
_ERROR_PATH_NOT_FOUND = 3
_ERROR_ACCESS_DENIED = 5
_ERROR_SHARING_VIOLATION = 32
_ERROR_LOCK_VIOLATION = 33
_ERROR_NETWORK_ERRORS = frozenset({53, 54, 55, 59, 64, 67, 1231})


@dataclass(frozen=True)
class AvailabilityResult:
    """Resultado del precheck. Nunca contiene la ruta completa: quien la
    necesite (logs técnicos) la tiene aparte. `alias` es el nombre del archivo,
    que es lo único que la interfaz puede mostrar (sección 1 del encargo)."""

    status: AvailabilityStatus
    alias: str
    exists: bool
    readable: bool
    writable: bool
    #: Marcador `~$nombre.xlsm` que Office crea junto al libro abierto. Es la
    #: única evidencia POSITIVA de "abierto en Excel" (frente a "bloqueado por
    #: algún proceso"), y por eso se consulta -- pero su AUSENCIA no prueba lo
    #: contrario: Excel lo borra al cerrar y algunas configuraciones de red no
    #: lo crean. Solo se usa para AFINAR el mensaje, nunca para permitir nada.
    office_lock_marker: bool
    size_bytes: Optional[int]
    mtime: Optional[str]
    #: Detalle crudo del sistema operativo -- para logs, NUNCA para la interfaz.
    technical_detail: Optional[str] = None
    checked_at: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def can_proceed(self) -> bool:
        """Única puerta que el pipeline debe consultar. Conservadora por
        diseño: cualquier estado que no sea AVAILABLE detiene el guardado,
        INDETERMINATE incluido."""
        return self.status == "AVAILABLE"


def _office_lock_marker_path(path: Path) -> Path:
    """Office crea `~$<nombre>` junto al archivo abierto. Con nombres largos
    recorta el principio del nombre, pero el prefijo `~$` y el sufijo del
    nombre se conservan -- se busca por patrón, no por igualdad exacta."""
    return path.with_name(f"~${path.name}")


def _has_office_lock_marker(path: Path) -> bool:
    try:
        if _office_lock_marker_path(path).exists():
            return True
        # Nombres largos: Office recorta el principio (`~$mbre largo.xlsm`).
        # Se acepta cualquier `~$*` cuyo sufijo coincida con el final del
        # nombre real; barato porque la carpeta productiva tiene pocos archivos.
        stem_tail = path.name[-8:]
        return any(p.name.endswith(stem_tail) for p in path.parent.glob("~$*"))
    except OSError:
        # No poder listar la carpeta no es evidencia de nada -- se ignora.
        return False


def _classify_oserror(exc: OSError) -> tuple[AvailabilityStatus, str]:
    code = getattr(exc, "winerror", None)
    if code is None:
        # POSIX / plataformas sin winerror: el errno no distingue "abierto por
        # otro proceso" de "sin permiso", así que se responde lo más preciso
        # que se puede demostrar, no lo más probable.
        if exc.errno in (13,):  # EACCES
            return "PERMISSION_DENIED", f"errno={exc.errno}"
        if exc.errno in (2,):  # ENOENT
            return "SOURCE_UNAVAILABLE", f"errno={exc.errno}"
        return "INDETERMINATE", f"errno={exc.errno}"

    detail = f"WinError {code}"
    if code in (_ERROR_SHARING_VIOLATION, _ERROR_LOCK_VIOLATION):
        return "LOCKED_BY_OTHER_PROCESS", detail
    if code == _ERROR_ACCESS_DENIED:
        return "PERMISSION_DENIED", detail
    if code == _ERROR_FILE_NOT_FOUND:
        return "SOURCE_UNAVAILABLE", detail
    if code == _ERROR_PATH_NOT_FOUND or code in _ERROR_NETWORK_ERRORS:
        return "NETWORK_PATH_UNAVAILABLE", detail
    return "INDETERMINATE", detail


def check_availability(path: Path) -> AvailabilityResult:
    """Comprueba si `path` puede ser reemplazado ahora mismo, sin tocarlo.

    Orden deliberado: primero `stat` (¿existe?, ¿el share responde?), luego
    lectura (¿se puede leer?), luego la sonda de escritura (¿alguien lo tiene
    tomado?). Así un share caído nunca se reporta como "abierto en Excel"."""
    alias = path.name
    marker = _has_office_lock_marker(path)

    try:
        stat = path.stat()
    except OSError as exc:
        status, detail = _classify_oserror(exc)
        if status == "INDETERMINATE":
            # `stat` fallando sin un código conocido es, casi siempre, la ruta
            # de red que no responde -- pero "casi siempre" no es "seguro".
            detail = f"{detail} (stat)"
        return AvailabilityResult(
            status=status, alias=alias, exists=False, readable=False, writable=False,
            office_lock_marker=marker, size_bytes=None, mtime=None, technical_detail=detail,
        )

    size = stat.st_size
    mtime = datetime.fromtimestamp(stat.st_mtime).isoformat()

    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError as exc:
        status, detail = _classify_oserror(exc)
        return AvailabilityResult(
            status=status, alias=alias, exists=True, readable=False, writable=False,
            office_lock_marker=marker, size_bytes=size, mtime=mtime,
            technical_detail=f"{detail} (lectura)",
        )
    os.close(fd)

    # Sonda de ESCRITURA: `O_RDWR` sin `O_TRUNC`, `O_CREAT` ni escritura alguna.
    # Abrir y cerrar no modifica el contenido ni el mtime del archivo.
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError as exc:
        status, detail = _classify_oserror(exc)
        if status == "LOCKED_BY_OTHER_PROCESS" and marker:
            # El marcador `~$` lo crea Office, no cualquier proceso: con
            # SHARING_VIOLATION *y* marcador presente sí se puede afirmar
            # "abierto en Excel" sin adivinar.
            status = "OPEN_IN_EXCEL"
        return AvailabilityResult(
            status=status, alias=alias, exists=True, readable=True, writable=False,
            office_lock_marker=marker, size_bytes=size, mtime=mtime,
            technical_detail=f"{detail} (escritura)",
        )
    os.close(fd)

    return AvailabilityResult(
        status="AVAILABLE", alias=alias, exists=True, readable=True, writable=True,
        office_lock_marker=marker, size_bytes=size, mtime=mtime,
    )
