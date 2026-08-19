"""Publicación selectiva de los DOS Excel oficiales hacia la carpeta productiva
(sección 16 del encargo del 2026-08-07).

Responde a una sola pregunta: **¿qué hay que copiar hacia la red, y qué no?**

    XLSM local cambió, ZK no  -> publicar solo el XLSM
    ZK local cambió, XLSM no  -> publicar solo ZK
    cambiaron los dos         -> operación coordinada (ZK primero, luego XLSM)
    no cambió ninguno         -> "DATA ya se encuentra actualizada", no se copia nada

Nunca sincroniza ningún otro archivo hacia la red: solo estos dos.

DIVERGENCIA ADMINISTRADA -- la parte que NO es una copia ciega
==============================================================
Desde el primer commit productivo (2026-08-07) el XLSM de la red **ya no es
una copia del local**: GTG.BIDATA lo edita. Su hash actual es el resultado de
las operaciones `COMPLETED` del historial, no del archivo local, que quedó
congelado en el snapshot desde el que se incorporó.

Por eso "el local cambió" NO implica "hay que copiarlo encima": hacerlo
descartaría en silencio todo lo que la aplicación haya guardado. Este servicio
distingue los dos casos consultando el historial externo:

  * el hash productivo coincide con el `source_hash_after` de alguna operación
    `COMPLETED` -> el archivo de red contiene cambios ADMINISTRADOS por
    GTG.BIDATA -> publicar encima sería destructivo -> se BLOQUEA y se entrega
    la auditoría, sin escribir nada;
  * el hash productivo coincide con el local -> son el mismo archivo, la
    publicación es una copia limpia y segura.

La fusión de ambos lados (un XLSM local nuevo del equipo SAFARI + los cambios
ya administrados en red) NO se automatiza aquí: no existe una regla de negocio
confirmada para resolver ese conflicto, y este proyecto no inventa reglas.

ZK_ORDENAMIENTO.xlsx no tiene esta ambigüedad: GTG.BIDATA solo lo LEE (fuente
de VIGENTE y de ACTUALIZAR DATA), nunca lo escribe, así que el local siempre
es la autoridad y su publicación es inequívoca.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from app.core.config import Settings
from app.services import (
    backup_service,
    history_db,
    integrity_service,
    lock_service,
    production_path_guard,
    replace_service,
)

#: Nombres EXACTOS de los dos archivos oficiales. `production_path_guard` ya es
#: la única fuente de verdad para el del XLSM -- no se repite el literal aquí.
EXPECTED_XLSM_FILENAME = production_path_guard.EXPECTED_PRODUCTION_FILENAME
EXPECTED_ZK_FILENAME = "ZK_ORDENAMIENTO.xlsx"

Estado = Literal[
    "SIN_CAMBIO",                        # local y productivo son el mismo archivo
    "PUBLICAR",                          # local cambió y el productivo NO tiene cambios administrados
    "BLOQUEADO_DIVERGENCIA_ADMINISTRADA",  # publicar descartaría commits de GTG.BIDATA
    "BLOQUEADO_ORIGEN_AUSENTE",
    "BLOQUEADO_DESTINO_AUSENTE",
]


class PublicationError(RuntimeError):
    """Error de dominio de la publicación. Mensaje siempre en español."""


@dataclass
class ArchivoPlan:
    nombre: str
    origen: Path
    destino: Path
    hash_origen: Optional[str]
    hash_destino: Optional[str]
    estado: Estado
    motivo: str
    operacion_administrada: Optional[str] = None  # operation_id que explica la divergencia


@dataclass
class PublicationPlan:
    archivos: list[ArchivoPlan]
    generado_en: str

    @property
    def a_publicar(self) -> list[ArchivoPlan]:
        return [a for a in self.archivos if a.estado == "PUBLICAR"]

    @property
    def bloqueados(self) -> list[ArchivoPlan]:
        return [a for a in self.archivos if a.estado.startswith("BLOQUEADO")]

    @property
    def sin_cambio(self) -> list[ArchivoPlan]:
        return [a for a in self.archivos if a.estado == "SIN_CAMBIO"]

    @property
    def resumen(self) -> str:
        if self.bloqueados:
            return "BLOQUEADO: " + "; ".join(f"{a.nombre} ({a.motivo})" for a in self.bloqueados)
        if not self.a_publicar:
            return "DATA ya se encuentra actualizada"
        return "PUBLICAR: " + ", ".join(a.nombre for a in self.a_publicar)


@dataclass
class PublicationResult:
    publicados: list[str] = field(default_factory=list)
    backups: dict[str, str] = field(default_factory=dict)
    hashes_finales: dict[str, str] = field(default_factory=dict)
    operation_id: Optional[str] = None
    mensaje: str = ""


def _hash_si_existe(path: Path) -> Optional[str]:
    return integrity_service.compute_sha256(path) if path.exists() else None


def _hash_administrado(settings: Settings, destino: Path, hash_destino: str) -> Optional[str]:
    """`operation_id` de la operación COMPLETED cuyo resultado es exactamente el
    contenido que hoy tiene `destino` -- es decir, la prueba de que ese archivo
    lo escribió GTG.BIDATA y no una copia del local. `None` si ninguna coincide.
    """
    if not settings.META_DB_PATH.exists():
        return None
    with history_db.session(settings.META_DB_PATH) as conn:
        row = conn.execute(
            "SELECT operation_id FROM operations "
            "WHERE estado = 'COMPLETED' AND replacement_performed = 1 "
            "AND UPPER(source_hash_after) = ? AND source_path = ? "
            "ORDER BY rowid DESC LIMIT 1",
            (hash_destino.upper(), str(destino)),
        ).fetchone()
    return row["operation_id"] if row else None


def _plan_archivo(settings: Settings, *, nombre: str, origen: Path, destino: Path,
                  administrable: bool) -> ArchivoPlan:
    """`administrable=True` para el XLSM (GTG.BIDATA lo escribe) y False para ZK
    (solo lectura), que es lo único que diferencia el análisis de los dos."""
    h_origen = _hash_si_existe(origen)
    h_destino = _hash_si_existe(destino)

    if h_origen is None:
        return ArchivoPlan(nombre, origen, destino, h_origen, h_destino, "BLOQUEADO_ORIGEN_AUSENTE",
                           f"el archivo local autorizado no existe en '{origen}'")
    if h_destino is None:
        return ArchivoPlan(nombre, origen, destino, h_origen, h_destino, "BLOQUEADO_DESTINO_AUSENTE",
                           f"el archivo productivo no existe todavía en '{destino.parent.name}' -- "
                           "la incorporación inicial es una operación distinta de una actualización")
    if h_origen == h_destino:
        return ArchivoPlan(nombre, origen, destino, h_origen, h_destino, "SIN_CAMBIO",
                           "local y productivo son byte a byte idénticos")

    if administrable:
        op = _hash_administrado(settings, destino, h_destino)
        if op is not None:
            return ArchivoPlan(
                nombre, origen, destino, h_origen, h_destino, "BLOQUEADO_DIVERGENCIA_ADMINISTRADA",
                "el archivo productivo contiene cambios guardados por GTG.BIDATA "
                f"(operación {op}) que una copia del local descartaría; se requiere decisión explícita",
                operacion_administrada=op,
            )
    return ArchivoPlan(nombre, origen, destino, h_origen, h_destino, "PUBLICAR",
                       "el local cambió y el productivo no tiene cambios administrados")


def plan(settings: Settings) -> PublicationPlan:
    """Compara los dos pares local/productivo. NO escribe absolutamente nada."""
    if settings.PRODUCTION_ROOT is None:
        raise PublicationError("PRODUCTION_ROOT no está configurado: no hay carpeta productiva a la que publicar.")

    archivos = [
        # ZK primero: es el orden fijo de la operación coordinada (sección 16).
        _plan_archivo(
            settings, nombre=EXPECTED_ZK_FILENAME,
            origen=settings.PROJECT_ROOT / EXPECTED_ZK_FILENAME,
            destino=settings.ZK_PATH, administrable=False,
        ),
        _plan_archivo(
            settings, nombre=EXPECTED_XLSM_FILENAME,
            origen=settings.PROJECT_ROOT / EXPECTED_XLSM_FILENAME,
            destino=settings.EXCEL_PATH, administrable=True,
        ),
    ]
    return PublicationPlan(archivos=archivos, generado_en=datetime.now().isoformat())


def _publicar_uno(settings: Settings, archivo: ArchivoPlan, operation_id: str,
                  result: PublicationResult) -> None:
    """Respaldo -> temporal en el MISMO recurso del destino -> reemplazo
    atómico -> verificación por hash. Reutiliza los servicios del pipeline de
    guardado, no reimplementa ninguno."""
    backup = backup_service.create_backup(archivo.destino, settings.BACKUP_DIR)
    result.backups[archivo.nombre] = str(backup.backup_path)

    settings.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    temporal = settings.TEMP_DIR / f"publicacion_tmp_{marca}_{archivo.destino.name}"
    shutil.copy2(archivo.origen, temporal)

    hash_temporal = integrity_service.compute_sha256(temporal)
    if hash_temporal != archivo.hash_origen:
        temporal.unlink(missing_ok=True)
        raise PublicationError(
            f"La copia temporal de '{archivo.nombre}' no coincide con el origen local "
            "inmediatamente después de copiarla -- publicación abortada sin tocar el destino."
        )

    replaced = replace_service.atomic_replace(
        temp_path=temporal, destination=archivo.destino,
        expected_destination_hash=archivo.hash_destino,
        expected_temp_hash=hash_temporal,
    )
    if replaced.new_hash != archivo.hash_origen:
        raise PublicationError(
            f"'{archivo.nombre}' quedó publicado con un hash distinto al del origen local "
            f"(esperado={archivo.hash_origen[:16]}..., actual={replaced.new_hash[:16]}...)."
        )
    result.publicados.append(archivo.nombre)
    result.hashes_finales[archivo.nombre] = replaced.new_hash


def publish(settings: Settings, publication_plan: PublicationPlan, *, usuario: str) -> PublicationResult:
    """Ejecuta el plan. Se niega si hay cualquier archivo BLOQUEADO -- nunca
    publica "lo que se pueda" dejando el resto a medias.

    Orden fijo de locks y de publicación: ZK primero (fuente de VIGENTE), XLSM
    después, para que el XLSM nunca quede publicado contra un ZK viejo.
    """
    result = PublicationResult()
    if publication_plan.bloqueados:
        raise PublicationError(
            "Publicación abortada, no se copió nada: " +
            "; ".join(f"{a.nombre} -> {a.motivo}" for a in publication_plan.bloqueados)
        )

    pendientes = publication_plan.a_publicar
    if not pendientes:
        result.mensaje = "DATA ya se encuentra actualizada"
        return result

    operation_id = lock_service.new_operation_id()
    result.operation_id = operation_id
    tomados: list[Path] = []
    try:
        for archivo in pendientes:  # el plan ya viene en el orden fijo ZK -> XLSM
            lock_service.acquire(
                settings.LOCK_DIR, archivo.destino, operation_id=operation_id,
                user=usuario, ttl_seconds=settings.LOCK_EXPIRE_SECONDS,
            )
            tomados.append(archivo.destino)
        for archivo in pendientes:
            _publicar_uno(settings, archivo, operation_id, result)
    finally:
        for destino in tomados:
            lock_service.release(settings.LOCK_DIR, destino, operation_id)

    result.mensaje = "Publicado: " + ", ".join(result.publicados)
    return result
