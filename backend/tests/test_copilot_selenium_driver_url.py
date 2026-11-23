from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from selenium.webdriver import Chrome as SeleniumChrome

from app.core.config import Settings
from app.core.exceptions import TogroupCopilotLimiteDiarioError
from app.services import copilot_selenium_driver as mod
from app.services.copilot_selenium_driver import SeleniumCopilotDriver


class _WebDriver:
    def __init__(self) -> None:
        self.current_url = "https://m365.cloud.microsoft/chat"

    def execute_script(self, _js: str) -> str:
        return ""


def test_url_de_conversacion_puede_aparecer_despues_de_30_segundos(monkeypatch):
    reloj = {"ahora": 0.0}
    fake_webdriver = _WebDriver()
    settings = Settings(EXCEL_PATH=Path("x.xlsm"), ZK_PATH=Path("z.xlsx"), SESSION_SECRET="pytest")
    driver = SeleniumCopilotDriver(settings)
    driver._webdriver = cast(SeleniumChrome, fake_webdriver)

    def dormir(segundos: float) -> None:
        reloj["ahora"] += segundos
        if reloj["ahora"] >= 31:
            fake_webdriver.current_url = (
                "https://m365.cloud.microsoft/chat/conversation/"
                "67f18a66-e868-458e-972d-741ff2d9fff2"
            )

    monkeypatch.setattr(mod.time, "monotonic", lambda: reloj["ahora"])
    monkeypatch.setattr(mod.time, "sleep", dormir)

    assert driver.esperar_url_conversacion_especifica() == fake_webdriver.current_url


# --- límite diario de Copilot Chat (2026-11-23) ---------------------------

AVISO = "Has usado tu límite diario de chats. Inténtelo de nuevo mañana."


class _WebDriverConAviso(_WebDriver):
    def __init__(self, texto: str) -> None:
        super().__init__()
        self.texto = texto

    def execute_script(self, _js: str) -> str:
        return self.texto


def _driver_con_aviso(monkeypatch, texto: str) -> SeleniumCopilotDriver:
    driver = SeleniumCopilotDriver(Settings(EXCEL_PATH=Path("x.xlsm"), ZK_PATH=Path("z.xlsx"), SESSION_SECRET="pytest"))
    driver._webdriver = cast(SeleniumChrome, _WebDriverConAviso(texto))
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    return driver


def test_linea_aviso_limite_diario_solo_reconoce_el_aviso():
    assert mod.linea_aviso_limite_diario(f"Copilot\n  {AVISO}  \nNuevo chat") == AVISO
    assert mod.linea_aviso_limite_diario("You've reached your daily chat limit.") is not None
    assert mod.linea_aviso_limite_diario("Copilot\n¿En qué puedo ayudarte?") is None


def test_esperar_url_corta_en_cuanto_aparece_el_aviso_de_limite(monkeypatch):
    driver = _driver_con_aviso(monkeypatch, AVISO)
    with pytest.raises(TogroupCopilotLimiteDiarioError, match="límite diario"):
        driver.esperar_url_conversacion_especifica(timeout=480)


def test_esperar_respuesta_corta_con_el_aviso_si_copilot_no_empezo_a_responder(monkeypatch):
    driver = _driver_con_aviso(monkeypatch, AVISO)
    monkeypatch.setattr(mod, "_localizar_todos", lambda wd, sel: [object()] if sel is mod.CAJA_MENSAJE else [])
    with pytest.raises(TogroupCopilotLimiteDiarioError):
        driver.esperar_respuesta()
