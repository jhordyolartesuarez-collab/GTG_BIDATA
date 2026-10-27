"""Apertura del Chrome de Copilot (2026-10-27): nunca dejar una ventana huérfana
reteniendo el perfil, nunca lanzar un segundo Chrome sobre un perfil en uso."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.exceptions import TogroupCopilotOcupadoError
from app.services import copilot_selenium_driver as mod


class _ChromeFalso:
    def __init__(self, options=None, service=None, falla_get=False):
        self.argumentos = list(options.arguments)
        self.falla_get = falla_get
        self.cerrado = False

    def get(self, url):
        if self.falla_get:
            raise TimeoutError("Copilot no cargó")

    def quit(self):
        self.cerrado = True


def _settings(tmp_path, **extra):
    return Settings(
        EXCEL_PATH=Path("x.xlsm"), ZK_PATH=Path("z.xlsx"), SESSION_SECRET="pytest",
        COPILOT_CHROME_PROFILE_DIR=tmp_path / "perfil", LOG_DIR=tmp_path / "logs", **extra,
    )


def _abrir(monkeypatch, settings, **kw):
    creados = []

    def chrome(options=None, service=None):
        creados.append(_ChromeFalso(options, service, **kw))
        return creados[-1]

    monkeypatch.setattr(mod.webdriver, "Chrome", chrome)
    monkeypatch.setattr(mod.RemoteConnection, "set_timeout", lambda *_: None)
    driver = mod.SeleniumCopilotDriver(settings)
    return driver, creados


def test_si_copilot_no_carga_cierra_el_chrome_antes_de_fallar(tmp_path, monkeypatch):
    driver, creados = _abrir(monkeypatch, _settings(tmp_path), falla_get=True)

    with pytest.raises(TimeoutError):
        driver.abrir_sesion()

    assert creados[0].cerrado and driver._webdriver is None


def test_modo_liviano_solo_si_se_enciende(tmp_path, monkeypatch):
    driver, creados = _abrir(monkeypatch, _settings(tmp_path))
    driver.abrir_sesion()
    assert "--disable-extensions" not in creados[0].argumentos

    driver, creados = _abrir(monkeypatch, _settings(tmp_path, COPILOT_CHROME_LIVIANO=True))
    driver.abrir_sesion()
    assert "--disable-extensions" in creados[0].argumentos


@pytest.mark.skipif(sys.platform != "win32", reason="bloqueo de archivo sin compartir de Windows")
def test_perfil_retenido_por_otro_chrome_no_lanza_otro(tmp_path, monkeypatch):
    import ctypes
    from ctypes import wintypes

    perfil = tmp_path / "perfil"
    perfil.mkdir()
    assert mod.perfil_en_uso(perfil) is False
    (perfil / "lockfile").write_bytes(b"")
    assert mod.perfil_en_uso(perfil) is False  # lockfile viejo, sin Chrome vivo

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    # Como Chrome: abierto sin compartir (dwShareMode=0).
    handle = kernel32.CreateFileW(str(perfil / "lockfile"), 0x40000000, 0, None, 3, 0x80, None)
    try:
        assert mod.perfil_en_uso(perfil) is True
        driver, creados = _abrir(monkeypatch, _settings(tmp_path))
        with pytest.raises(TogroupCopilotOcupadoError):
            driver.abrir_sesion()
        assert creados == []
    finally:
        kernel32.CloseHandle(handle)
