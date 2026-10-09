from __future__ import annotations

from pathlib import Path
from typing import cast

from selenium.webdriver import Chrome as SeleniumChrome

from app.core.config import Settings
from app.services import copilot_selenium_driver as mod
from app.services.copilot_selenium_driver import SeleniumCopilotDriver


class _WebDriver:
    def __init__(self) -> None:
        self.current_url = "https://m365.cloud.microsoft/chat"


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
