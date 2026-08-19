"""Categoría A del plan de pruebas: configuración."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import ConfigurationError, Settings, validate_settings


def test_variables_correctas_cargan(settings):
    assert settings.APP_PORT == 8000
    assert settings.APP_HOST == "127.0.0.1"
    assert settings.EXCEL_PATH.exists()
    assert settings.ZK_PATH.exists()


def test_ruta_con_espacios_y_acentos(settings):
    assert "Información de datos técnicos" in str(settings.EXCEL_PATH)
    assert settings.EXCEL_PATH.exists()


def test_ruta_inexistente_lanza_configuration_error(tmp_path, settings):
    fake = Settings(EXCEL_PATH=tmp_path / "no_existe.xlsm", ZK_PATH=settings.ZK_PATH)
    with pytest.raises(ConfigurationError):
        validate_settings(fake)


def test_extension_incorrecta_lanza_configuration_error(tmp_path, settings):
    bogus = tmp_path / "archivo_con_extension_mala.xlsx"
    bogus.write_bytes(b"contenido de prueba")
    fake = Settings(EXCEL_PATH=bogus, ZK_PATH=settings.ZK_PATH)
    with pytest.raises(ConfigurationError):
        validate_settings(fake)


def test_preparacion_para_ruta_unc():
    """No hay servidor UNC real disponible en pruebas; se verifica que pathlib
    interpreta correctamente una ruta UNC sin necesitar tratamiento especial."""
    p = Path(r"\\192.168.2.30\Productos SAFARI - Informacion\ZK_ORDENAMIENTO.xlsx")
    assert p.suffix == ".xlsx"
    assert p.name == "ZK_ORDENAMIENTO.xlsx"


def test_cors_origins_se_parsean_como_lista(settings):
    assert isinstance(settings.cors_origins_list, list)
    assert all(isinstance(o, str) for o in settings.cors_origins_list)
