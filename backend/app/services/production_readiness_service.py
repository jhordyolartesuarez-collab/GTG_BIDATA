"""Precheck productivo de solo lectura (fase de endurecimiento previo a
producción SMB, 2026-08-06, sección 6 del encargo). NUNCA escribe nada --
solo lee metadatos, calcula espacio disponible, intenta crear y borrar un
archivo de prueba pequeño (para "posibilidad aparente de escribir" sin
tocar el XLSM) y consulta procesos externos de solo lectura (Tailscale).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import openpyxl

from app.core.config import Settings
from app.models.production_readiness import EnvironmentKind, ProductionReadinessReport, ReadinessCheck, ReadinessLevel
from app.services import excel_reader, integrity_service, lock_service, vigente_service
from app.services.production_path_guard import (
    EXPECTED_PRODUCTION_FILENAME,
    ProductionPathError,
    is_same_path,
    validate_write_target,
)

TAILSCALE_EXE = r"C:\Program Files\Tailscale\tailscale.exe"


def _check(nombre: str, ok: bool, detalle: str, *, critico: bool = True) -> ReadinessCheck:
    return ReadinessCheck(nombre=nombre, ok=ok, critico=critico, detalle=detalle)


def _same_volume(path_a: Path, path_b: Path) -> bool:
    """Compara "mismo recurso/volumen" para UNC (mismo `\\\\servidor\\recurso`)
    y para rutas locales (misma unidad). No garantiza atomicidad por sí solo
    -- solo informa si `os.replace()` tiene la MEJOR chance de serlo."""
    a, b = str(path_a.parent), str(path_b.parent)
    if a.startswith("\\\\") and b.startswith("\\\\"):
        # \\servidor\recurso\... -- toma los dos primeros componentes.
        parts_a = a.strip("\\").split("\\")[:2]
        parts_b = b.strip("\\").split("\\")[:2]
        return [p.lower() for p in parts_a] == [p.lower() for p in parts_b]
    drive_a = os.path.splitdrive(a)[0].lower()
    drive_b = os.path.splitdrive(b)[0].lower()
    if a.startswith("\\\\") != b.startswith("\\\\"):
        return False
    return drive_a == drive_b


def _detect_environment(settings: Settings) -> tuple[EnvironmentKind, str]:
    """Corrección 1 (revisión previa al primer despliegue, 2026-08-06):
    determina a qué entorno pertenece el EXCEL_PATH REALMENTE evaluado --
    nunca se infiere solo de que PRODUCTION_ROOT/ENFORCE_PRODUCTION_PATH_GUARD
    existan en la configuración. Causa raíz del hallazgo original: el reporte
    nunca declaraba esto, así que un LISTO_PARA_DRY_RUN calculado sobre el
    archivo LOCAL podía confundirse con uno calculado sobre el productivo."""
    if settings.PRODUCTION_ROOT is not None:
        try:
            dentro = is_same_path(settings.EXCEL_PATH.parent, settings.PRODUCTION_ROOT)
        except OSError:
            dentro = False
        if dentro:
            if settings.EXCEL_PATH.exists():
                return "PRODUCCION_CON_ARCHIVO_INCORPORADO", (
                    f"EXCEL_PATH evaluado: '{settings.EXCEL_PATH.name}', dentro de la carpeta "
                    f"productiva ('{settings.PRODUCTION_ROOT.name}'), archivo presente."
                )
            return "PRODUCCION_SIN_ARCHIVO_INCORPORADO", (
                f"EXCEL_PATH evaluado: '{settings.EXCEL_PATH.name}', dentro de la carpeta "
                f"productiva ('{settings.PRODUCTION_ROOT.name}'), pero el archivo TODAVÍA NO EXISTE."
            )
    return "LOCAL_DESARROLLO", (
        f"EXCEL_PATH evaluado: '{settings.EXCEL_PATH.name}' -- entorno LOCAL de desarrollo (fuera "
        "de PRODUCTION_ROOT, o PRODUCTION_ROOT sin configurar). Este precheck NO está evaluando la "
        "incorporación del archivo productivo -- ver el check "
        "'Archivo productivo incorporado en PRODUCTION_ROOT'."
    )


def _check_production_file_incorporated(settings: Settings) -> tuple[bool, str]:
    """Informativo, SIEMPRE no crítico aquí -- el bloqueo real (cuando
    ENFORCE_PRODUCTION_PATH_GUARD=true) lo produce la barrera de ruta al
    validar EXCEL_PATH. Independiente de a qué apunte EXCEL_PATH hoy: prueba
    directamente si el archivo productivo nuevo ya existe dentro de
    PRODUCTION_ROOT, para que la ausencia sea visible incluso en modo local
    (Corrección 1 -- nunca más una respuesta ambigua sobre esto)."""
    assert settings.PRODUCTION_ROOT is not None
    esperado = settings.PRODUCTION_ROOT / EXPECTED_PRODUCTION_FILENAME
    try:
        existe = esperado.exists()
    except OSError as exc:
        return False, f"No se pudo verificar (¿recurso de red no disponible?): {exc}"
    if existe:
        return True, f"'{EXPECTED_PRODUCTION_FILENAME}' presente dentro de '{settings.PRODUCTION_ROOT.name}'."
    return False, f"'{EXPECTED_PRODUCTION_FILENAME}' NO existe todavía dentro de '{settings.PRODUCTION_ROOT.name}'."


def _check_write_access(label: str, directory: Path, *, critico: bool, allow_probe: bool) -> ReadinessCheck:
    """Corrección 3 (revisión previa al primer despliegue, 2026-08-06): por
    defecto (`allow_probe=False`, `settings.PRECHECK_ALLOW_WRITE_PROBE` sin
    activar) el precheck deja de crear/borrar archivos de diagnóstico -- usa
    `os.access` (solo lectura de permisos, nunca escribe) y marca el
    resultado como no verificado en vez de asumirlo. Con autorización
    explícita (`allow_probe=True`) conserva el comportamiento anterior
    (escritura real, más confiable sobre ACLs/SMB complejas)."""
    if not directory.exists():
        return _check(label, False, f"El directorio no existe: '{directory.name}'.", critico=critico)
    if allow_probe:
        ok, detalle = _probe_write_access(directory)
        return _check(label, ok, detalle, critico=critico)
    accesible = os.access(directory, os.W_OK)
    detalle = (
        f"PERMISO_DE_ESCRITURA_NO_VERIFICADO -- os.access() sugiere "
        f"{'SÍ' if accesible else 'NO'}, sin confirmarlo escribiendo (modo no invasivo por defecto). "
        "Activa PRECHECK_ALLOW_WRITE_PROBE=true para una verificación real con escritura de diagnóstico."
    )
    return _check(label, accesible, detalle, critico=False)


def _probe_write_access(directory: Path) -> tuple[bool, str]:
    """Crea y borra INMEDIATAMENTE un archivo minúsculo con nombre
    inequívoco -- nunca toca ni se acerca al nombre del XLSM real. Único
    propósito: confirmar permisos de escritura reales en el directorio."""
    if not directory.exists():
        return False, f"El directorio no existe: '{directory.name}'."
    probe = directory / f"PRUEBA_DESCARTABLE_NO_USAR_precheck_{uuid.uuid4().hex[:8]}.tmp"
    try:
        probe.write_bytes(b"precheck")
        probe.unlink()
        return True, "Escritura de prueba exitosa (archivo creado y eliminado de inmediato)."
    except OSError as exc:
        return False, f"No se pudo escribir en el directorio: {exc}"
    finally:
        if probe.exists():
            try:
                probe.unlink()
            except OSError:
                pass


def _check_structural_integrity(path: Path) -> tuple[bool, str]:
    try:
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None:
                return False, "ZIP corrupto (testzip detectó una entrada dañada)."
            names = z.namelist()
            if "xl/vbaProject.bin" not in names:
                return False, "No se encontró xl/vbaProject.bin -- ¿es realmente un .xlsm con macros?"
        wb = openpyxl.load_workbook(path, read_only=True, keep_vba=True, data_only=False)
        try:
            if "BD_PRODUCTOS" not in wb.sheetnames:
                return False, f"No existe la hoja BD_PRODUCTOS. Hojas encontradas: {wb.sheetnames}"
            if len(wb.sheetnames) < 1:
                return False, "El libro no tiene hojas."
        finally:
            wb.close()
        return True, f"ZIP válido, VBA presente, hoja BD_PRODUCTOS presente ({len(names)} entradas ZIP)."
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        return False, f"No se pudo verificar la estructura: {exc}"


def _tailscale_status() -> tuple[bool, str]:
    if not Path(TAILSCALE_EXE).exists():
        return False, "Tailscale no está instalado en la ruta oficial esperada."
    try:
        proc = subprocess.run([TAILSCALE_EXE, "funnel", "status"], capture_output=True, text=True, timeout=10)
        out = (proc.stdout or proc.stderr or "").strip()
        activo = "tailnet only" not in out and out != "" and "https://" in out and "(off)" not in out.lower()
        return True, f"Funnel: {'ACTIVO -- recuérdese apagarlo si no se usa' if activo else 'apagado (esperado en esta fase)'}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"No se pudo consultar el estado de Tailscale: {exc}"


def check_readiness(settings: Settings) -> ProductionReadinessReport:
    checks: list[ReadinessCheck] = []

    # --- Configuración básica ---
    checks.append(_check("EXCEL_PATH configurado", settings.EXCEL_PATH is not None, str(bool(settings.EXCEL_PATH))))
    checks.append(_check("ZK_PATH configurado", settings.ZK_PATH is not None, str(bool(settings.ZK_PATH))))

    if settings.PRODUCTION_ROOT is not None:
        checks.append(_check(
            "PRODUCTION_ROOT configurado", True, f"Carpeta productiva declarada (nombre: '{settings.PRODUCTION_ROOT.name}').",
            critico=False,
        ))
    else:
        checks.append(_check(
            "PRODUCTION_ROOT configurado", False,
            "No configurado -- la barrera de carpeta productiva no puede aplicarse todavía.", critico=False,
        ))

    # --- Entorno evaluado (Corrección 1) ---
    entorno, entorno_detalle = _detect_environment(settings)
    checks.append(_check("Entorno detectado", True, entorno_detalle, critico=False))
    if settings.PRODUCTION_ROOT is not None:
        incorporado_ok, incorporado_detalle = _check_production_file_incorporated(settings)
        checks.append(_check(
            "Archivo productivo incorporado en PRODUCTION_ROOT", incorporado_ok, incorporado_detalle, critico=False,
        ))

    try:
        validate_write_target(settings.EXCEL_PATH, settings, operation="precheck")
        checks.append(_check("Barrera de ruta (legacy/carpeta productiva)", True, "EXCEL_PATH pasa todas las comprobaciones de production_path_guard."))
    except ProductionPathError as exc:
        checks.append(_check("Barrera de ruta (legacy/carpeta productiva)", False, str(exc)))

    # --- Excel principal ---
    excel_health = integrity_service.check_source_health(settings.EXCEL_PATH, compute_hash=False)
    checks.append(_check("Excel principal existe", excel_health.disponible, "Disponible." if excel_health.disponible else (excel_health.error or "No disponible.")))
    if excel_health.disponible:
        checks.append(_check(
            "Excel principal no bloqueado por otro proceso", not excel_health.bloqueado_por_otro_proceso,
            "Sin bloqueo detectado." if not excel_health.bloqueado_por_otro_proceso else "Bloqueado -- probablemente abierto en Excel u otra app.",
            critico=False,
        ))
        ok_estructura, detalle_estructura = _check_structural_integrity(settings.EXCEL_PATH)
        checks.append(_check("Integridad estructural (ZIP/VBA/hoja BD_PRODUCTOS)", ok_estructura, detalle_estructura))
    else:
        checks.append(_check("Excel principal no bloqueado por otro proceso", False, "No aplica -- el archivo no está disponible.", critico=False))
        checks.append(_check("Integridad estructural (ZIP/VBA/hoja BD_PRODUCTOS)", False, "No aplica -- el archivo no está disponible."))

    # --- ZK / VIGENTE ---
    zk_health = integrity_service.check_source_health(settings.ZK_PATH, compute_hash=False)
    checks.append(_check("ZK_ORDENAMIENTO.xlsx existe", zk_health.disponible, "Disponible." if zk_health.disponible else (zk_health.error or "No disponible.")))
    if zk_health.disponible:
        try:
            zk_cache = vigente_service.get_zk_cache(settings)
            checks.append(_check("VIGENTE disponible (ZK cargable)", True, f"{zk_cache.total_filas} filas en TOTAL_ZK."))
        except Exception as exc:  # noqa: BLE001
            checks.append(_check("VIGENTE disponible (ZK cargable)", False, f"No se pudo cargar: {exc}"))
    else:
        checks.append(_check("VIGENTE disponible (ZK cargable)", False, "No aplica -- ZK no disponible."))

    # --- Directorios operativos ---
    for label, directory, critico in (
        ("BACKUP_DIR accesible", settings.BACKUP_DIR, True),
        ("LOCK_DIR accesible", settings.LOCK_DIR, True),
        ("TEMP_DIR accesible", settings.TEMP_DIR, True),
    ):
        directory.mkdir(parents=True, exist_ok=True)
        checks.append(_check_write_access(label, directory, critico=critico, allow_probe=settings.PRECHECK_ALLOW_WRITE_PROBE))

    mismo_volumen = _same_volume(settings.TEMP_DIR, settings.EXCEL_PATH)
    checks.append(_check(
        "TEMP_DIR en el mismo recurso que EXCEL_PATH (atomicidad)", mismo_volumen,
        "Mismo recurso/volumen -- os.replace() tiene la mejor chance de ser atómico." if mismo_volumen
        else "TEMP_DIR y EXCEL_PATH están en recursos distintos -- os.replace() puede NO ser atómico entre ellos.",
    ))

    # --- SQLite local ---
    try:
        settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
        sqlite_ok = os.access(settings.META_DB_PATH.parent, os.W_OK)
        checks.append(_check("SQLite local (META_DB_PATH) accesible", sqlite_ok, str(settings.META_DB_PATH.name), critico=False))
    except OSError as exc:
        checks.append(_check("SQLite local (META_DB_PATH) accesible", False, str(exc), critico=False))

    # --- Espacio disponible ---
    try:
        usage = shutil.disk_usage(settings.EXCEL_PATH.parent if settings.EXCEL_PATH.exists() else Path("."))
        gb_libres = usage.free / (1024 ** 3)
        checks.append(_check("Espacio en disco disponible", gb_libres > 1.0, f"{gb_libres:.1f} GB libres.", critico=False))
    except OSError as exc:
        checks.append(_check("Espacio en disco disponible", False, str(exc), critico=False))

    # --- Locks activos (no debe haber uno vigente sobre este EXCEL_PATH) ---
    lock_info = lock_service.read_lock(settings.LOCK_DIR, settings.EXCEL_PATH)
    checks.append(_check("Sin lock activo sobre EXCEL_PATH", lock_info is None, "Sin lock." if lock_info is None else f"Lock activo: operación '{lock_info.operation_id}'."))

    # --- frontend/dist ---
    dist_ok = settings.FRONTEND_DIST_DIR.exists() and (settings.FRONTEND_DIST_DIR / "index.html").exists()
    checks.append(_check("frontend/dist presente", dist_ok, str(settings.FRONTEND_DIST_DIR.name), critico=False))

    # --- Autenticación / hosts / proxy ---
    checks.append(_check(
        "SESSION_SECRET configurado", bool(settings.SESSION_SECRET) or settings.APP_ENV in ("development", "test"),
        "Configurado explícitamente." if settings.SESSION_SECRET else "Vacío -- se genera uno efímero (solo aceptable en development/test).",
        critico=settings.APP_ENV not in ("development", "test"),
    ))
    checks.append(_check("API_DOCS_ENABLED (política)", True, str(settings.API_DOCS_ENABLED), critico=False))
    checks.append(_check("ALLOWED_HOSTS configurado", bool(settings.allowed_hosts_list), ", ".join(settings.allowed_hosts_list), critico=False))

    # --- Interruptores de escritura (INFORMATIVOS, nunca críticos) ---
    #
    # Hasta el primer despliegue productivo (2026-08-07) estos dos checks eran
    # CRÍTICOS y exigían el valor `false`. Eso tenía sentido mientras la
    # escritura real nunca debía habilitarse, pero convertía la rama
    # `LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO` de `_classify` en
    # código INALCANZABLE: habilitar los interruptores hacía que el precheck
    # respondiera `BLOQUEADO` -- exactamente al revés de lo que corresponde con
    # producción activa. Defecto real, encontrado al activar producción.
    #
    # Ahora solo REPORTAN el estado; es `_classify` quien decide el nivel
    # (`LISTO_PARA_DRY_RUN` si falta alguno, `LISTO_TECNICAMENTE_PARA_COMMIT_
    # PERO_NO_AUTORIZADO` si están los dos). El precheck nunca autoriza un
    # commit: solo describe si el pipeline podría ejecutarlo.
    checks.append(_check(
        "Interruptor WRITE_ENABLED", True,
        f"{settings.WRITE_ENABLED}"
        f"{' -- la escritura real está HABILITADA' if settings.WRITE_ENABLED else ' -- escritura real bloqueada'}",
        critico=False,
    ))
    checks.append(_check(
        "Interruptor ALLOW_ORIGINAL_REPLACEMENT", True,
        f"{settings.ALLOW_ORIGINAL_REPLACEMENT}"
        f"{' -- el reemplazo del original está HABILITADO' if settings.ALLOW_ORIGINAL_REPLACEMENT else ' -- reemplazo bloqueado'}",
        critico=False,
    ))

    # --- Tailscale (informativo, nunca crítico) ---
    ts_ok, ts_detalle = _tailscale_status()
    checks.append(_check("Estado de Tailscale Funnel", ts_ok, ts_detalle, critico=False))

    nivel, resumen = _classify(checks, settings, entorno)
    return ProductionReadinessReport(
        entorno=entorno, nivel=nivel, checks=checks, resumen=resumen,
        generado_en=datetime.now(timezone.utc).isoformat(),
    )


def _classify(checks: list[ReadinessCheck], settings: Settings, entorno: EnvironmentKind) -> tuple[ReadinessLevel, str]:
    prefijo = f"[Entorno: {entorno}] "
    criticos_fallidos = [c for c in checks if c.critico and not c.ok]
    if criticos_fallidos:
        nombres = ", ".join(c.nombre for c in criticos_fallidos)
        return "BLOQUEADO", f"{prefijo}Bloqueado -- {len(criticos_fallidos)} comprobación(es) crítica(s) fallaron: {nombres}."

    if not settings.WRITE_ENABLED or not settings.ALLOW_ORIGINAL_REPLACEMENT:
        return (
            "LISTO_PARA_DRY_RUN",
            f"{prefijo}Todas las comprobaciones críticas pasaron. WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT "
            "siguen en false (correcto para esta fase) -- listo técnicamente para solo lectura y dry-run "
            "SOBRE EL EXCEL_PATH EVALUADO ARRIBA, pero ningún commit real puede ejecutarse todavía.",
        )

    return (
        "LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO",
        f"{prefijo}Todas las comprobaciones críticas pasaron y los interruptores de escritura están "
        "activos -- técnicamente el pipeline podría ejecutar un commit real. Esto NO constituye "
        "autorización: un commit real requiere una decisión explícita y separada del usuario para esta "
        "operación concreta, nunca se infiere de que el precheck haya pasado.",
    )
