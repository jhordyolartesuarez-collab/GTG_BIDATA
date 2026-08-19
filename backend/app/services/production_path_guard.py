"""Validador centralizado de rutas de destino/origen de escritura (fase de
endurecimiento previo a producción SMB, 2026-08-06). Único punto de verdad
que distingue la ruta productiva autorizada (dentro de
`settings.PRODUCTION_ROOT`) de la ruta LEGACY protegida y de cualquier otro
destino inesperado -- ningún servicio debe reimplementar esta lógica por su
cuenta (sección 2 del encargo: "evita duplicar lógica en varios servicios").

Modo local/desarrollo (`settings.ENFORCE_PRODUCTION_PATH_GUARD=False`, valor
por defecto de `Settings` -- y del `.env` real hoy): la comprobación "dentro
de la carpeta productiva" NO se activa. Importante: esto es DELIBERADAMENTE
un interruptor EXPLÍCITO independiente, no basta con que
`settings.PRODUCTION_ROOT` tenga un valor -- esa variable ya vivía en el
`.env` real como referencia informativa desde una fase anterior ("no usar
todavía"), así que activar esta barrera solo por su presencia habría
bloqueado la aplicación real hoy mismo (`EXCEL_PATH` sigue siendo local, no
vive dentro de `PRODUCTION_ROOT`) -- confirmado con una prueba real antes de
fijar este diseño. El rechazo de la ruta LEGACY sí es incondicional en
cualquier modo, siempre que `settings.LEGACY_EXCEL_PATH` esté configurado
(por defecto no lo está, así que tampoco se activa hoy).

Ninguna ruta absoluta ni secreto se hardcodea en este módulo -- todo llega
por `Settings` (config centralizada, ver `.env.example`).
"""
from __future__ import annotations

import os
from pathlib import Path

from app.core.config import Settings


class ProductionPathError(RuntimeError):
    """Error de dominio: un destino/origen de escritura no es seguro. Mensaje
    siempre en español, nunca revela contenido del archivo ni secretos."""


# Marcadores de nombre que delatan un archivo INTERMEDIO del propio pipeline
# (backup/temporal/evidencia de rollback) -- nunca válidos como EXCEL_PATH
# oficial, aunque sí sean nombres legítimos que el propio pipeline genera
# puertas adentro (backup_service/temp_file_service/replace_service).
_FORBIDDEN_NAME_MARKERS = ("_tmp_", "_backup_", "_defectuoso_", "_rollback_")

# Nombre EXACTO del archivo productivo nuevo dentro de PRODUCTION_ROOT
# (decisión definitiva del usuario, ver docs/PRIMER_DESPLIEGUE_PRODUCCION.md).
# Único lugar de verdad -- production_readiness_service lo reutiliza en vez
# de repetir el literal.
EXPECTED_PRODUCTION_FILENAME = "Información de datos técnicos.xlsm"


def _normalize(path: Path) -> str:
    """Compara de forma robusta: ruta absoluta normalizada (resuelve `.`/`..`
    y separadores equivalentes sin exigir que el archivo exista todavía) y
    sin distinguir mayúsculas/minúsculas -- ni Windows ni SMB lo hacen."""
    resolved = os.path.normpath(os.path.abspath(str(path)))
    return os.path.normcase(resolved)


def is_same_path(a: Path, b: Path) -> bool:
    """Comparación pública reutilizable (mismo criterio de normalización que
    el resto de este módulo) -- para que otros servicios (p. ej.
    `production_readiness_service`) no reimplementen la normalización."""
    return _normalize(a) == _normalize(b)


def _is_unexpected_reparse_point(path: Path) -> bool:
    """Mejor esfuerzo: si el padre YA existe como symlink/junction, algo no
    cuadra -- ninguna carpeta legítima de este proyecto debería serlo. Nunca
    falla la validación por no poder determinarlo (p. ej. la ruta padre
    todavía no existe, caso normal antes de la primera incorporación)."""
    try:
        if path.is_symlink():
            return True
        attrs = os.stat(path, follow_symlinks=False).st_file_attributes  # type: ignore[attr-defined]
        return bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except (OSError, AttributeError):
        return False


def validate_write_target(path: Path, settings: Settings, *, operation: str) -> None:
    """Aborta con `ProductionPathError` si `path` no es un origen/destino
    seguro para `operation` (texto libre solo para el mensaje de error, p.
    ej. "preview", "dry-run", "commit"). Se debe llamar con
    `settings.EXCEL_PATH` antes de: crear un preview de auditoría, iniciar
    un dry-run, iniciar un commit (que a su vez cubre backup/temporal/
    reemplazo/rollback, todos con el mismo `source_path` ya validado al
    entrar). No escribe nada -- es una comprobación pura."""
    normalized = _normalize(path)

    # 1) Ruta LEGACY protegida -- incondicional, en cualquier modo, si está configurada.
    if settings.LEGACY_EXCEL_PATH is not None and normalized == _normalize(settings.LEGACY_EXCEL_PATH):
        raise ProductionPathError(
            f"[{operation}] BLOQUEADO (CAUSA: EXCEL_PATH_ES_LEGACY): '{path.name}' coincide con el "
            "archivo LEGACY protegido -- nunca puede ser origen ni destino de ninguna operación de "
            "escritura de GTG.BIDATA."
        )

    # 2) Extensión.
    if path.suffix.lower() != ".xlsm":
        raise ProductionPathError(
            f"[{operation}] BLOQUEADO: extensión '{path.suffix}' no permitida como EXCEL_PATH (se exige '.xlsm')."
        )

    # 3) Nombre con forma de archivo intermedio del propio pipeline (backup/temporal/evidencia).
    lower_name = path.name.lower()
    if any(marker in lower_name for marker in _FORBIDDEN_NAME_MARKERS):
        raise ProductionPathError(
            f"[{operation}] BLOQUEADO: '{path.name}' tiene forma de archivo temporal/backup/evidencia -- "
            "no puede configurarse como EXCEL_PATH oficial."
        )

    # 4) Reparse point/junction inesperado en el directorio contenedor.
    if _is_unexpected_reparse_point(path.parent):
        raise ProductionPathError(
            f"[{operation}] BLOQUEADO: '{path.parent}' es un symlink/junction -- resolución inesperada, "
            "no se procede sin confirmar manualmente."
        )

    # 5) Modo producción de red (requiere el interruptor EXPLÍCITO
    #    ENFORCE_PRODUCTION_PATH_GUARD=true, ver docstring del módulo -- la
    #    sola presencia de PRODUCTION_ROOT en `.env` nunca basta). Aplica
    #    SOLO cuando `path` es realmente `settings.EXCEL_PATH` (el destino
    #    oficial configurado) -- copias aisladas legítimas (p. ej.
    #    `DRY_RUN_TARGET_PATH`, siempre FUERA de PRODUCTION_ROOT a
    #    propósito) deben seguir pasando por aquí sin bloquearse.
    #
    #    Corrección 2 (revisión previa al primer despliegue, 2026-08-06):
    #    fallo cerrado -- con el interruptor activo, TODA la configuración
    #    productiva debe ser obligatoria y coherente. La protección del
    #    legacy no puede depender de que alguien se acuerde de configurar
    #    LEGACY_EXCEL_PATH; si el modo productivo protegido está activo pero
    #    la config está incompleta, se bloquea explícitamente en vez de
    #    caer silenciosamente al comportamiento de EXCEL_PATH local.
    if settings.ENFORCE_PRODUCTION_PATH_GUARD and normalized == _normalize(settings.EXCEL_PATH):
        if not settings.LEGACY_EXCEL_PATH:
            raise ProductionPathError(
                f"[{operation}] BLOQUEADO (CAUSA: LEGACY_EXCEL_PATH_NO_CONFIGURADO): con "
                "ENFORCE_PRODUCTION_PATH_GUARD=true, LEGACY_EXCEL_PATH es obligatorio -- la protección "
                "del archivo legacy no puede depender de una variable opcional cuando el modo "
                "productivo protegido está activo."
            )
        if settings.PRODUCTION_ROOT is None:
            raise ProductionPathError(
                f"[{operation}] BLOQUEADO (CAUSA: PRODUCTION_ROOT_NO_CONFIGURADO): con "
                "ENFORCE_PRODUCTION_PATH_GUARD=true, PRODUCTION_ROOT es obligatorio."
            )
        local_default = _normalize(settings.PROJECT_ROOT / EXPECTED_PRODUCTION_FILENAME)
        if normalized == local_default:
            raise ProductionPathError(
                f"[{operation}] BLOQUEADO (CAUSA: EXCEL_PATH_ES_ARCHIVO_LOCAL): EXCEL_PATH apunta al "
                "archivo local de desarrollo -- no puede usarse como destino productivo protegido "
                "mientras ENFORCE_PRODUCTION_PATH_GUARD=true."
            )
        allowed_dir = _normalize(settings.PRODUCTION_ROOT)
        actual_parent = _normalize(path.parent)
        if actual_parent != allowed_dir:
            raise ProductionPathError(
                f"[{operation}] BLOQUEADO (CAUSA: EXCEL_PATH_FUERA_DE_PRODUCTION_ROOT): '{path.name}' "
                f"está fuera de la carpeta productiva autorizada ('{settings.PRODUCTION_ROOT.name}')."
            )
        if path.name != EXPECTED_PRODUCTION_FILENAME:
            raise ProductionPathError(
                f"[{operation}] BLOQUEADO (CAUSA: NOMBRE_ARCHIVO_INCORRECTO): el nombre '{path.name}' "
                f"no coincide exactamente con '{EXPECTED_PRODUCTION_FILENAME}'."
            )
        if not path.exists():
            raise ProductionPathError(
                f"[{operation}] BLOQUEADO (CAUSA: ARCHIVO_PRODUCTIVO_NO_INCORPORADO): el archivo "
                f"productivo todavía no existe dentro de '{settings.PRODUCTION_ROOT.name}' -- no se "
                "cae silenciosamente al EXCEL_PATH local."
            )
