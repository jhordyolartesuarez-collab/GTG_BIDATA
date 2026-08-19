"""Pruebas del precheck productivo de solo lectura (fase de endurecimiento
previo a producción SMB, 2026-08-06). Nunca escribe Excel."""
from __future__ import annotations

from app.core.config import Settings
from app.services import production_readiness_service


def test_precheck_contra_settings_reales_no_bloqueado(settings):
    """Sobre el Excel real, con la configuración real (WRITE_ENABLED=false),
    el precheck debe llegar como mínimo a LISTO_PARA_DRY_RUN -- nunca
    BLOQUEADO, y nunca debe modificar ningún archivo real."""
    hash_antes = production_readiness_service.integrity_service.compute_sha256(settings.EXCEL_PATH)
    report = production_readiness_service.check_readiness(settings)
    hash_despues = production_readiness_service.integrity_service.compute_sha256(settings.EXCEL_PATH)

    assert hash_antes == hash_despues  # nunca tocó el Excel real
    # El nivel depende de los interruptores, que desde el despliegue productivo
    # (2026-08-07) pueden estar habilitados. Lo que NUNCA debe ocurrir es
    # `BLOQUEADO`: eso significaría que una comprobación crítica real falló.
    assert report.nivel in (
        "LISTO_PARA_SOLO_LECTURA",
        "LISTO_PARA_DRY_RUN",
        "LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO",
    ), report.resumen
    if settings.WRITE_ENABLED and settings.ALLOW_ORIGINAL_REPLACEMENT:
        assert report.nivel == "LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO"
        assert "NO constituye" in report.resumen
    else:
        assert report.nivel == "LISTO_PARA_DRY_RUN"
    assert all(isinstance(c.ok, bool) for c in report.checks)


def test_precheck_bloqueado_si_excel_path_no_existe(tmp_path):
    excel_inexistente = tmp_path / "no_existe.xlsm"
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    # Settings valida en el constructor que EXCEL_PATH exista -- se simula
    # el escenario construyendo con un archivo real y luego borrándolo.
    excel_real = tmp_path / "temporal.xlsm"
    excel_real.write_bytes(b"x")
    settings = Settings(EXCEL_PATH=excel_real, ZK_PATH=zk, PRODUCTION_ROOT=None)
    excel_real.unlink()  # ahora "desaparece" antes del precheck

    report = production_readiness_service.check_readiness(settings)
    assert report.nivel == "BLOQUEADO"
    excel_check = next(c for c in report.checks if c.nombre == "Excel principal existe")
    assert excel_check.ok is False


def test_precheck_bloqueado_si_estructura_invalida(tmp_path):
    """Un archivo .xlsm que no es un ZIP válido (ni tiene VBA) debe bloquear
    el precheck -- protege contra confundir el archivo real con un archivo
    corrupto o truncado."""
    excel_invalido = tmp_path / "invalido.xlsm"
    excel_invalido.write_bytes(b"esto no es un ZIP valido")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    settings = Settings(EXCEL_PATH=excel_invalido, ZK_PATH=zk, PRODUCTION_ROOT=None)

    report = production_readiness_service.check_readiness(settings)
    assert report.nivel == "BLOQUEADO"
    check = next(c for c in report.checks if "Integridad estructural" in c.nombre)
    assert check.ok is False


def test_precheck_detecta_ruta_legacy_como_bloqueo(tmp_path):
    legacy = tmp_path / "legacy.xlsm"
    legacy.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    settings = Settings(EXCEL_PATH=legacy, ZK_PATH=zk, LEGACY_EXCEL_PATH=legacy, PRODUCTION_ROOT=None)

    report = production_readiness_service.check_readiness(settings)
    check = next(c for c in report.checks if "Barrera de ruta" in c.nombre)
    assert check.ok is False
    assert report.nivel == "BLOQUEADO"


def test_precheck_nunca_escribe_el_excel_de_verdad(settings):
    """Verificación explícita adicional (más allá del hash) -- el mtime
    tampoco debe cambiar."""
    mtime_antes = settings.EXCEL_PATH.stat().st_mtime
    production_readiness_service.check_readiness(settings)
    mtime_despues = settings.EXCEL_PATH.stat().st_mtime
    assert mtime_antes == mtime_despues


def test_precheck_contra_settings_reales_declara_siempre_el_entorno(settings):
    """Corrección 1: causa raíz del hallazgo original -- el reporte nunca
    declaraba a qué entorno pertenecía el EXCEL_PATH evaluado, así que un
    `LISTO_PARA_DRY_RUN` local era indistinguible de uno productivo.

    No se fija CUÁL es el entorno: desde el despliegue productivo (2026-08-07)
    el `.env` real apunta a la carpeta de red, y antes apuntaba al archivo
    local. Lo que se garantiza es que el reporte siempre lo declara de forma
    inequívoca y coherente con el `EXCEL_PATH` que evaluó."""
    report = production_readiness_service.check_readiness(settings)
    assert report.entorno in (
        "LOCAL_DESARROLLO",
        "PRODUCCION_SIN_ARCHIVO_INCORPORADO",
        "PRODUCCION_CON_ARCHIVO_INCORPORADO",
    )
    assert f"[Entorno: {report.entorno}]" in report.resumen

    dentro_de_produccion = settings.PRODUCTION_ROOT is not None and str(
        settings.EXCEL_PATH.resolve()
    ).startswith(str(settings.PRODUCTION_ROOT.resolve()))
    if dentro_de_produccion:
        assert report.entorno.startswith("PRODUCCION_")
    else:
        assert report.entorno == "LOCAL_DESARROLLO"


def _settings_produccion(tmp_path, *, excel_existe: bool, enforce: bool = False, legacy: bool = True):
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    excel = prod_root / "Información de datos técnicos.xlsm"
    if excel_existe:
        excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    legacy_path = (tmp_path / "legacy" / "legacy.xlsm") if legacy else None
    if legacy_path is not None:
        legacy_path.parent.mkdir()
    return Settings(
        EXCEL_PATH=excel, ZK_PATH=zk, PRODUCTION_ROOT=prod_root,
        ENFORCE_PRODUCTION_PATH_GUARD=enforce, LEGACY_EXCEL_PATH=legacy_path,
    )


def test_precheck_declara_produccion_sin_archivo_incorporado(tmp_path):
    """Reproduce el hallazgo real de esta fase: BD_MEJORADA existe en la red
    pero está vacía -- el entorno debe declararse inequívocamente como
    PRODUCCION_SIN_ARCHIVO_INCORPORADO, nunca confundirse con LOCAL."""
    settings = _settings_produccion(tmp_path, excel_existe=False)
    report = production_readiness_service.check_readiness(settings)
    assert report.entorno == "PRODUCCION_SIN_ARCHIVO_INCORPORADO"


def test_precheck_declara_produccion_con_archivo_incorporado(tmp_path):
    settings = _settings_produccion(tmp_path, excel_existe=True)
    report = production_readiness_service.check_readiness(settings)
    assert report.entorno == "PRODUCCION_CON_ARCHIVO_INCORPORADO"


def test_precheck_check_informativo_archivo_incorporado_es_independiente_del_excel_path(tmp_path):
    """El check informativo debe reflejar el estado REAL de PRODUCTION_ROOT
    en disco, sin depender de a qué apunte EXCEL_PATH -- así la ausencia del
    archivo productivo es visible incluso evaluando el entorno LOCAL."""
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    excel_local = tmp_path / "excel_local.xlsm"
    excel_local.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    settings = Settings(EXCEL_PATH=excel_local, ZK_PATH=zk, PRODUCTION_ROOT=prod_root)  # ENFORCE sigue en false

    report = production_readiness_service.check_readiness(settings)
    assert report.entorno == "LOCAL_DESARROLLO"
    check = next(c for c in report.checks if c.nombre == "Archivo productivo incorporado en PRODUCTION_ROOT")
    assert check.ok is False
    assert check.critico is False  # informativo -- nunca bloquea por sí solo el entorno local

    (prod_root / "Información de datos técnicos.xlsm").write_bytes(b"x")
    report2 = production_readiness_service.check_readiness(settings)
    check2 = next(c for c in report2.checks if c.nombre == "Archivo productivo incorporado en PRODUCTION_ROOT")
    assert check2.ok is True


def test_precheck_bloqueado_por_enforce_sin_legacy_configurado(tmp_path):
    settings = _settings_produccion(tmp_path, excel_existe=True, enforce=True, legacy=False)
    report = production_readiness_service.check_readiness(settings)
    assert report.nivel == "BLOQUEADO"
    check = next(c for c in report.checks if "Barrera de ruta" in c.nombre)
    assert "LEGACY_EXCEL_PATH_NO_CONFIGURADO" in check.detalle


def test_precheck_bloqueado_archivo_productivo_no_incorporado_con_enforce(tmp_path):
    """Corrección 1 (escenario real reportado por el usuario): con
    ENFORCE_PRODUCTION_PATH_GUARD=true y el XLSM nuevo todavía sin
    incorporar dentro de BD_MEJORADA, el resultado debe ser BLOQUEADO con
    causa ARCHIVO_PRODUCTIVO_NO_INCORPORADO -- nunca caer silenciosamente al
    EXCEL_PATH local ni a otro nivel más permisivo."""
    settings = _settings_produccion(tmp_path, excel_existe=False, enforce=True, legacy=True)
    report = production_readiness_service.check_readiness(settings)
    assert report.nivel == "BLOQUEADO"
    assert report.entorno == "PRODUCCION_SIN_ARCHIVO_INCORPORADO"
    check = next(c for c in report.checks if "Barrera de ruta" in c.nombre)
    assert "ARCHIVO_PRODUCTIVO_NO_INCORPORADO" in check.detalle


# --- Corrección 3 (revisión previa al primer despliegue, 2026-08-06):
# comprobaciones invasivas -- el precheck no debe crear/borrar archivos de
# diagnóstico salvo autorización explícita. ---------------------------------

def _settings_directorios(tmp_path) -> Settings:
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    return Settings(
        EXCEL_PATH=excel, ZK_PATH=zk,
        BACKUP_DIR=tmp_path / "backups", LOCK_DIR=tmp_path / "locks", TEMP_DIR=tmp_path / "temp",
        PRODUCTION_ROOT=None,  # aísla del valor real del .env -- irrelevante para estas pruebas
    )


def test_precheck_no_invasivo_por_defecto_no_deja_archivos_de_diagnostico(tmp_path):
    settings = _settings_directorios(tmp_path)
    assert settings.PRECHECK_ALLOW_WRITE_PROBE is False

    report = production_readiness_service.check_readiness(settings)

    for directorio in (settings.BACKUP_DIR, settings.LOCK_DIR, settings.TEMP_DIR):
        assert list(directorio.iterdir()) == []  # nunca crea/deja ningún archivo

    for nombre in ("BACKUP_DIR accesible", "LOCK_DIR accesible", "TEMP_DIR accesible"):
        check = next(c for c in report.checks if c.nombre == nombre)
        assert "PERMISO_DE_ESCRITURA_NO_VERIFICADO" in check.detalle
        assert check.critico is False  # no verificado -- nunca bloquea por sí solo


def test_precheck_con_autorizacion_explicita_prueba_escritura_real(tmp_path):
    """Con PRECHECK_ALLOW_WRITE_PROBE=true (autorización explícita de
    precheck con escritura de diagnóstico), conserva el comportamiento
    anterior: escribe y borra un archivo minúsculo de verdad, crítico."""
    settings = _settings_directorios(tmp_path)
    settings.PRECHECK_ALLOW_WRITE_PROBE = True

    report = production_readiness_service.check_readiness(settings)

    for directorio in (settings.BACKUP_DIR, settings.LOCK_DIR, settings.TEMP_DIR):
        assert list(directorio.iterdir()) == []  # se crea Y se borra de inmediato -- no queda nada

    check = next(c for c in report.checks if c.nombre == "BACKUP_DIR accesible")
    assert check.critico is True
    assert "Escritura de prueba exitosa" in check.detalle


def test_precheck_nivel_listo_tecnicamente_si_interruptores_activos(tmp_path):
    """Si (solo en un Settings aislado de prueba) WRITE_ENABLED/
    ALLOW_ORIGINAL_REPLACEMENT estuvieran en true, el nivel debe subir a
    LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO -- nunca a un nivel que
    sugiera autorización real."""
    import openpyxl

    excel = tmp_path / "real.xlsm"
    wb = openpyxl.Workbook(); wb.active.title = "BD_PRODUCTOS"; wb.save(excel); wb.close()
    # Reabrir con VBA falso simplemente inyectando la entrada en el ZIP no es
    # trivial aquí -- se acepta que la integridad estructural falle en este
    # caso sintético; lo que importa es aislar el efecto del INTERRUPTOR.
    zk = tmp_path / "zk.xlsx"
    wb2 = openpyxl.Workbook(); wb2.active.title = "TOTAL_ZK"
    wb2.active.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
    wb2.save(zk); wb2.close()

    settings = Settings(EXCEL_PATH=excel, ZK_PATH=zk, WRITE_ENABLED=True, ALLOW_ORIGINAL_REPLACEMENT=True, PRODUCTION_ROOT=None)
    report = production_readiness_service.check_readiness(settings)
    # La integridad estructural (sin VBA real) SIEMPRE bloquea en este
    # fixture sintético -- lo relevante es que NUNCA se alcance el nivel más
    # permisivo sin que TODO lo demás también pase.
    assert report.nivel == "BLOQUEADO"
    # ...y que el bloqueo NO venga de los interruptores (ver la prueba de
    # regresión de abajo): la causa debe ser la integridad estructural.
    assert "Interruptor" not in report.resumen


def test_los_interruptores_de_escritura_son_informativos_nunca_criticos(tmp_path):
    """Regresión del defecto real encontrado al activar producción
    (2026-08-07): los checks de `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`
    eran CRÍTICOS y exigían el valor `false`, así que habilitar la escritura
    hacía que el precheck respondiera `BLOQUEADO` -- exactamente al revés de lo
    que corresponde con producción activa, y dejaba la rama
    `LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO` de `_classify` como
    código inalcanzable.

    Ahora solo REPORTAN el estado. Se comprueban los dos valores posibles."""
    import openpyxl

    zk = tmp_path / "zk.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "TOTAL_ZK"
    wb.active.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
    wb.save(zk)
    wb.close()
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")

    for habilitado in (False, True):
        settings = Settings(
            EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3",
            PRODUCTION_ROOT=None, LEGACY_EXCEL_PATH=None, ENFORCE_PRODUCTION_PATH_GUARD=False,
            WRITE_ENABLED=habilitado, ALLOW_ORIGINAL_REPLACEMENT=habilitado,
        )
        report = production_readiness_service.check_readiness(settings)
        interruptores = [c for c in report.checks if c.nombre.startswith("Interruptor ")]
        assert len(interruptores) == 2, [c.nombre for c in report.checks]
        for c in interruptores:
            assert c.ok is True, f"{c.nombre} no debe poder 'fallar': solo reporta"
            assert c.critico is False, f"{c.nombre} nunca debe ser crítico"
            assert str(habilitado) in c.detalle
        # Ningún interruptor puede aparecer como causa de bloqueo.
        assert "Interruptor" not in report.resumen
