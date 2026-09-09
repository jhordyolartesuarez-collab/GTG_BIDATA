"""Pruebas de `backend/scripts/prueba_envio_real_controlada.py` -- SOLO
lo estático/estructural y los prechecks que abortan ANTES de abrir Chrome.
Nunca abre Selenium ni Copilot real (ver ALCANCE ESTRICTO del proyecto).

No es una suite exhaustiva (script temporal, de un solo uso): el propósito
es dejar UN chequeo runnable que falle si el script pierde alguna de sus
barreras antes de la ejecución real (Fase B, autorización aparte).
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prueba_envio_real_controlada as prueba  # noqa: E402

_DRIVER_PATH = Path(__file__).resolve().parents[1] / "app" / "services" / "copilot_selenium_driver.py"
_FUENTE = Path(__file__).resolve().parents[1] / "scripts" / "prueba_envio_real_controlada.py"


def test_hash_autorizado_coincide_con_el_driver_real_actual():
    """Canario: si alguien toca `copilot_selenium_driver.py` sin actualizar
    `HASH_DRIVER_AUTORIZADO`, este test falla ANTES de que alguien intente
    correr la prueba real contra un driver distinto del validado."""
    hash_real = hashlib.sha256(_DRIVER_PATH.read_bytes()).hexdigest()
    assert hash_real == prueba.HASH_DRIVER_AUTORIZADO


def test_sin_flag_no_hace_nada(capsys):
    codigo = prueba.main([])
    assert codigo == 0
    assert "no se abrió" in capsys.readouterr().out


def test_nunca_hace_click_submit_ni_adjunta_archivos():
    """Estático: el script nunca reimplementa el envío -- delega TODO en
    `SeleniumCopilotDriver.enviar_prompt`, nunca llama `.click()`/`.submit()`
    ni `adjuntar_archivo` por su cuenta."""
    fuente = _FUENTE.read_text(encoding="utf-8")
    assert ".click(" not in fuente
    assert ".submit(" not in fuente
    assert "adjuntar_archivo(" not in fuente  # solo la LLAMADA -- el docstring sí lo menciona


def test_nunca_escribe_en_sqlite():
    """Estático: las únicas funciones de base de datos que usa
    (`hay_item_activo`, `calcular_huella_bd`) son de solo lectura, y la
    conexión se abre siempre con `conexion_solo_lectura` -- nunca
    `sqlite3.connect` directo, nunca INSERT/UPDATE/DELETE."""
    fuente = _FUENTE.read_text(encoding="utf-8")
    assert "sqlite3.connect" not in fuente
    for verbo in ("INSERT ", "UPDATE ", "DELETE "):
        assert verbo not in fuente


def test_precheck_hash_aborta_antes_de_abrir_chrome(monkeypatch, tmp_path):
    monkeypatch.setattr(prueba, "HASH_DRIVER_AUTORIZADO", "0" * 64)

    def _no_debia_llamarse(*a, **k):
        raise AssertionError("no debía intentar abrir Chrome con el hash desactualizado")

    monkeypatch.setattr(prueba, "get_settings", _no_debia_llamarse)
    codigo = prueba.main(["--confirmar-envio-real"])
    assert codigo == 1


def test_precheck_ram_aborta_antes_de_abrir_chrome(monkeypatch):
    monkeypatch.setattr(prueba, "ram_libre_gb", lambda: 0.1)

    class _SettingsFalsas:
        COPILOT_CHROME_PROFILE_DIR = Path("C:/perfil-falso")

    monkeypatch.setattr(prueba, "get_settings", lambda: _SettingsFalsas())

    def _no_debia_llamarse(*a, **k):
        raise AssertionError("no debía intentar abrir Chrome con RAM insuficiente")

    monkeypatch.setattr(prueba.diag, "hay_chrome_usando_perfil", _no_debia_llamarse)
    codigo = prueba.main(["--confirmar-envio-real"])
    assert codigo == 1


def test_precheck_perfil_en_uso_aborta_antes_de_adquirir_el_candado(monkeypatch):
    class _SettingsFalsas:
        COPILOT_CHROME_PROFILE_DIR = Path("C:/perfil-falso")

    monkeypatch.setattr(prueba, "get_settings", lambda: _SettingsFalsas())
    monkeypatch.setattr(prueba, "ram_libre_gb", lambda: 99.0)
    monkeypatch.setattr(prueba.diag, "hay_chrome_usando_perfil", lambda ruta: True)

    def _no_debia_llamarse(*a, **k):
        raise AssertionError("no debía intentar adquirir el candado con el perfil ya en uso")

    monkeypatch.setattr(prueba.copilot_process_lock, "ruta_lock", _no_debia_llamarse)
    codigo = prueba.main(["--confirmar-envio-real"])
    assert codigo == 1


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
