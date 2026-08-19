"""Pruebas del validador centralizado de rutas de destino/origen de
escritura (fase de endurecimiento previo a producción SMB, 2026-08-06).
Todas sobre `tmp_path` -- nunca toca la ruta UNC real ni los Excel reales."""
from __future__ import annotations

import os

import pytest

from app.core.config import Settings
from app.services.production_path_guard import ProductionPathError, validate_write_target


#: Campos que estas pruebas controlan siempre de forma explícita. Se neutralizan
#: por defecto porque `Settings()` lee el `.env` real para todo lo que no se le
#: pase: desde el despliegue productivo (2026-08-07) ese `.env` trae
#: PRODUCTION_ROOT/LEGACY_EXCEL_PATH/ENFORCE_PRODUCTION_PATH_GUARD con valores
#: reales, y sin esta neutralización las pruebas cambiarían de resultado según
#: cómo esté desplegada la aplicación -- que es justo lo que una prueba unitaria
#: del validador no debe hacer.
_CAMPOS_CONTROLADOS = {
    "PRODUCTION_ROOT": None,
    "LEGACY_EXCEL_PATH": None,
    "ENFORCE_PRODUCTION_PATH_GUARD": False,
}


def _settings(tmp_path, **overrides) -> Settings:
    excel = overrides.pop("EXCEL_PATH", tmp_path / "excel.xlsm")
    if not excel.exists():
        excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    campos = {**_CAMPOS_CONTROLADOS, **overrides}
    return Settings(EXCEL_PATH=excel, ZK_PATH=zk, **campos)


def test_ruta_local_normal_sin_produccion_configurada_pasa(tmp_path):
    """Modo desarrollo/pruebas normal (PRODUCTION_ROOT/LEGACY_EXCEL_PATH sin
    configurar, valor por defecto real de .env hoy) -- no debe bloquear nada."""
    settings = _settings(tmp_path)
    validate_write_target(settings.EXCEL_PATH, settings, operation="test")  # no debe lanzar


def test_rechaza_ruta_legacy_exacta(tmp_path):
    legacy = tmp_path / "legacy" / "Información de datos técnicos.xlsm"
    legacy.parent.mkdir()
    legacy.write_bytes(b"x")
    settings = _settings(tmp_path, LEGACY_EXCEL_PATH=legacy)
    with pytest.raises(ProductionPathError, match="LEGACY"):
        validate_write_target(legacy, settings, operation="test")


def test_rechaza_ruta_legacy_sin_distinguir_mayusculas(tmp_path):
    legacy = tmp_path / "legacy" / "Archivo.xlsm"
    legacy.parent.mkdir()
    legacy.write_bytes(b"x")
    settings = _settings(tmp_path, LEGACY_EXCEL_PATH=legacy)
    variante = legacy.parent / "ARCHIVO.XLSM"
    with pytest.raises(ProductionPathError, match="LEGACY"):
        validate_write_target(variante, settings, operation="test")


def test_legacy_no_configurado_no_bloquea_nada_parecido(tmp_path):
    settings = _settings(tmp_path)  # LEGACY_EXCEL_PATH=None por defecto
    parecido = tmp_path / "Información de datos técnicos.xlsm"
    parecido.write_bytes(b"x")
    validate_write_target(parecido, settings, operation="test")  # no debe lanzar


def test_rechaza_extension_incorrecta(tmp_path):
    settings = _settings(tmp_path)
    destino = tmp_path / "archivo.xlsx"
    destino.write_bytes(b"x")
    with pytest.raises(ProductionPathError, match="extensión"):
        validate_write_target(destino, settings, operation="test")


@pytest.mark.parametrize("nombre", [
    "archivo_backup_20260806.xlsm",
    "archivo_tmp_20260806.xlsm",
    "archivo_defectuoso_20260806.xlsm",
    "archivo_rollback_evidencia.xlsm",
])
def test_rechaza_nombres_con_forma_de_archivo_intermedio(tmp_path, nombre):
    settings = _settings(tmp_path)
    destino = tmp_path / nombre
    destino.write_bytes(b"x")
    with pytest.raises(ProductionPathError, match="temporal/backup/evidencia"):
        validate_write_target(destino, settings, operation="test")


def test_rechaza_fuera_de_production_root_cuando_es_el_excel_path_oficial(tmp_path):
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    fuera = tmp_path / "fuera_de_bd_mejorada.xlsm"
    fuera.write_bytes(b"x")
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    settings = _settings(
        tmp_path, EXCEL_PATH=fuera, PRODUCTION_ROOT=prod_root, ENFORCE_PRODUCTION_PATH_GUARD=True,
        LEGACY_EXCEL_PATH=legacy,
    )
    with pytest.raises(ProductionPathError, match="fuera de la carpeta productiva"):
        validate_write_target(settings.EXCEL_PATH, settings, operation="test")


def test_acepta_dentro_de_production_root(tmp_path):
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    dentro = prod_root / "Información de datos técnicos.xlsm"
    dentro.write_bytes(b"x")
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    settings = _settings(
        tmp_path, EXCEL_PATH=dentro, PRODUCTION_ROOT=prod_root, ENFORCE_PRODUCTION_PATH_GUARD=True,
        LEGACY_EXCEL_PATH=legacy,
    )
    validate_write_target(settings.EXCEL_PATH, settings, operation="test")  # no debe lanzar


def test_rechaza_subcarpeta_dentro_de_production_root(tmp_path):
    """No basta con estar "bajo" PRODUCTION_ROOT en sentido amplio -- debe
    ser HIJO DIRECTO, nunca una subcarpeta (p. ej. un intento de organizar
    por año/mes que nadie autorizó)."""
    prod_root = tmp_path / "BD_MEJORADA"
    sub = prod_root / "2027"
    sub.mkdir(parents=True)
    destino = sub / "Información de datos técnicos.xlsm"
    destino.write_bytes(b"x")
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    settings = _settings(
        tmp_path, EXCEL_PATH=destino, PRODUCTION_ROOT=prod_root, ENFORCE_PRODUCTION_PATH_GUARD=True,
        LEGACY_EXCEL_PATH=legacy,
    )
    with pytest.raises(ProductionPathError, match="fuera de la carpeta productiva"):
        validate_write_target(settings.EXCEL_PATH, settings, operation="test")


def test_produccion_root_configurado_no_bloquea_copia_aislada_de_dry_run(tmp_path):
    """Hallazgo real de esta fase: la regla "debe vivir dentro de
    PRODUCTION_ROOT" NO debe aplicarse a rutas que no sean el EXCEL_PATH
    oficial -- de lo contrario bloquearía el propio mecanismo de dry-run
    (DRY_RUN_TARGET_PATH vive deliberadamente FUERA de PRODUCTION_ROOT)."""
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    excel_oficial = prod_root / "Información de datos técnicos.xlsm"
    excel_oficial.write_bytes(b"x")
    dry_run_target = tmp_path / "dry_run_target.xlsm"
    dry_run_target.write_bytes(b"x")
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    settings = _settings(
        tmp_path, EXCEL_PATH=excel_oficial, PRODUCTION_ROOT=prod_root, ENFORCE_PRODUCTION_PATH_GUARD=True,
        LEGACY_EXCEL_PATH=legacy,
    )

    validate_write_target(settings.EXCEL_PATH, settings, operation="preview")  # dentro -- pasa
    validate_write_target(dry_run_target, settings, operation="dry-run")  # fuera pero NO es EXCEL_PATH -- pasa


def test_produccion_root_no_configurado_permite_cualquier_carpeta_local(tmp_path):
    """No acopla desarrollo/pruebas normales a una UNC obligatoria."""
    otra_carpeta = tmp_path / "cualquier_lugar"
    otra_carpeta.mkdir()
    destino = otra_carpeta / "excel.xlsm"
    destino.write_bytes(b"x")
    settings = _settings(tmp_path, EXCEL_PATH=destino)  # PRODUCTION_ROOT=None
    validate_write_target(settings.EXCEL_PATH, settings, operation="test")  # no debe lanzar


def test_normalizacion_de_separadores_y_mayusculas_en_production_root(tmp_path):
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    dentro = prod_root / "Información de datos técnicos.xlsm"
    dentro.write_bytes(b"x")
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    # Construir la misma ruta con separadores/mayúsculas distintas -- debe
    # seguir considerándose "dentro" (Windows/SMB no distinguen ninguno).
    variante_root = type(prod_root)(str(prod_root).upper())
    settings = _settings(
        tmp_path, EXCEL_PATH=dentro, PRODUCTION_ROOT=variante_root, ENFORCE_PRODUCTION_PATH_GUARD=True,
        LEGACY_EXCEL_PATH=legacy,
    )
    validate_write_target(settings.EXCEL_PATH, settings, operation="test")  # no debe lanzar


def test_production_root_configurado_sin_el_interruptor_explicito_no_bloquea(tmp_path):
    """Regresión crítica encontrada de verdad en esta fase (no hipotética):
    el `.env` REAL del proyecto ya tenía `PRODUCTION_ROOT` configurado desde
    una fase anterior (documentado como "no usar todavía"), con EXCEL_PATH
    apuntando al archivo LOCAL -- si esta barrera se activara solo por la
    presencia de PRODUCTION_ROOT, habría bloqueado inmediatamente la
    aplicación real (todo preview/prepare/commit local habría fallado con
    'fuera de la carpeta productiva'). Confirmado reproduciendo el escenario
    exacto aquí: PRODUCTION_ROOT configurado, ENFORCE_PRODUCTION_PATH_GUARD
    NUNCA configurado (su valor por defecto real) -- debe pasar sin lanzar."""
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    excel_local = tmp_path / "excel_local.xlsm"  # fuera de prod_root, como el EXCEL_PATH real hoy
    excel_local.write_bytes(b"x")
    settings = _settings(tmp_path, EXCEL_PATH=excel_local, PRODUCTION_ROOT=prod_root)  # sin ENFORCE_*
    assert settings.ENFORCE_PRODUCTION_PATH_GUARD is False
    validate_write_target(settings.EXCEL_PATH, settings, operation="test")  # NO debe lanzar


def test_todas_las_barreras_se_evaluan_en_orden_sin_debilitarse(tmp_path):
    """Una ruta que viola VARIAS reglas a la vez debe rechazarse por la
    primera que aplique -- nunca "pasar" por casualidad de orden."""
    legacy = tmp_path / "legacy.xlsm"
    legacy.write_bytes(b"x")
    settings = _settings(tmp_path, LEGACY_EXCEL_PATH=legacy)
    with pytest.raises(ProductionPathError):
        validate_write_target(legacy, settings, operation="test")


# --- Corrección 2 (revisión previa al primer despliegue, 2026-08-06):
# fallo cerrado -- con ENFORCE_PRODUCTION_PATH_GUARD=true, la protección del
# legacy y de la carpeta productiva no puede depender de que alguien se
# acuerde de configurar cada variable por separado. ------------------------

def test_enforce_true_requiere_legacy_excel_path_configurado(tmp_path):
    """La protección del legacy no puede depender de una variable opcional
    cuando el modo productivo protegido está activo -- sin LEGACY_EXCEL_PATH,
    debe bloquear incondicionalmente, nunca caer silenciosamente al
    EXCEL_PATH local."""
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    dentro = prod_root / "Información de datos técnicos.xlsm"
    dentro.write_bytes(b"x")
    settings = _settings(tmp_path, EXCEL_PATH=dentro, PRODUCTION_ROOT=prod_root, ENFORCE_PRODUCTION_PATH_GUARD=True)
    assert settings.LEGACY_EXCEL_PATH is None
    with pytest.raises(ProductionPathError, match="LEGACY_EXCEL_PATH_NO_CONFIGURADO"):
        validate_write_target(settings.EXCEL_PATH, settings, operation="test")


def test_enforce_true_requiere_production_root_configurado(tmp_path):
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    # EXCEL_PATH con el nombre productivo exacto, pero PRODUCTION_ROOT nunca
    # configurado -- no debe evaluarse "por defecto" contra ningún lugar.
    excel = tmp_path / "Información de datos técnicos.xlsm"
    excel.write_bytes(b"x")
    settings = _settings(
        tmp_path, EXCEL_PATH=excel, ENFORCE_PRODUCTION_PATH_GUARD=True, LEGACY_EXCEL_PATH=legacy,
        PRODUCTION_ROOT=None,  # override explícito -- el .env real de esta máquina ya trae un valor
    )
    assert settings.PRODUCTION_ROOT is None
    with pytest.raises(ProductionPathError, match="PRODUCTION_ROOT_NO_CONFIGURADO"):
        validate_write_target(settings.EXCEL_PATH, settings, operation="test")


def test_enforce_true_rechaza_excel_path_igual_al_archivo_local(tmp_path):
    """No debe caer silenciosamente al EXCEL_PATH local -- si alguien activa
    el modo productivo protegido pero EXCEL_PATH sigue apuntando al archivo
    local de siempre, debe rechazarse con una causa específica, no con el
    mensaje genérico de "fuera de la carpeta productiva"."""
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    local = tmp_path / "Información de datos técnicos.xlsm"
    local.write_bytes(b"x")
    settings = _settings(
        tmp_path, EXCEL_PATH=local, PROJECT_ROOT=tmp_path, PRODUCTION_ROOT=prod_root,
        ENFORCE_PRODUCTION_PATH_GUARD=True, LEGACY_EXCEL_PATH=legacy,
    )
    with pytest.raises(ProductionPathError, match="EXCEL_PATH_ES_ARCHIVO_LOCAL"):
        validate_write_target(settings.EXCEL_PATH, settings, operation="test")


def test_enforce_true_rechaza_nombre_incorrecto(tmp_path):
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    nombre_incorrecto = prod_root / "informacion_de_datos_tecnicos.xlsm"
    nombre_incorrecto.write_bytes(b"x")
    settings = _settings(
        tmp_path, EXCEL_PATH=nombre_incorrecto, PRODUCTION_ROOT=prod_root, ENFORCE_PRODUCTION_PATH_GUARD=True,
        LEGACY_EXCEL_PATH=legacy,
    )
    with pytest.raises(ProductionPathError, match="NOMBRE_ARCHIVO_INCORRECTO"):
        validate_write_target(settings.EXCEL_PATH, settings, operation="test")


def test_enforce_true_rechaza_archivo_productivo_inexistente(tmp_path):
    """Corrección 1: escenario real encontrado -- BD_MEJORADA existe en la
    red pero está vacía, el XLSM nuevo todavía no fue incorporado. Debe
    bloquear con causa ARCHIVO_PRODUCTIVO_NO_INCORPORADO, nunca pasar en
    silencio ni caer al EXCEL_PATH local."""
    prod_root = tmp_path / "BD_MEJORADA"
    prod_root.mkdir()  # carpeta productiva existe, VACÍA -- como en el hallazgo real
    legacy = tmp_path / "legacy" / "legacy.xlsm"
    legacy.parent.mkdir()
    excel_no_incorporado = prod_root / "Información de datos técnicos.xlsm"
    assert not excel_no_incorporado.exists()
    settings = Settings(
        EXCEL_PATH=excel_no_incorporado, ZK_PATH=tmp_path / "zk.xlsx",
        PRODUCTION_ROOT=prod_root, ENFORCE_PRODUCTION_PATH_GUARD=True, LEGACY_EXCEL_PATH=legacy,
    )
    with pytest.raises(ProductionPathError, match="ARCHIVO_PRODUCTIVO_NO_INCORPORADO"):
        validate_write_target(settings.EXCEL_PATH, settings, operation="test")
