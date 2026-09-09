"""Lectura de solo lectura de la conversación real creada por
`prueba_envio_real_controlada.py` (e92cca7b-9605-48eb-acaa-54fd909a68d7) --
NUNCA envía nada nuevo, solo reabre la URL y extrae el texto de la última
respuesta de Copilot con `_extraer_texto_respuesta_final` (misma primitiva
que usa el driver productivo). Script temporal, de un solo uso.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

from app.core import copilot_process_lock  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.services.copilot_selectors import MENSAJE_COPILOT_ULTIMO  # noqa: E402
from app.services.copilot_selenium_driver import (  # noqa: E402
    SeleniumCopilotDriver,
    _localizar_todos,
)

CHAT_URL = "https://m365.cloud.microsoft/chat/conversation/e92cca7b-9605-48eb-acaa-54fd909a68d7"


def main() -> int:
    settings = get_settings()
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with copilot_process_lock.adquirir(
        lock_path, proposito="leer_respuesta_conversacion_prueba",
        timeout_seconds=settings.COPILOT_LOAD_TIMEOUT_SECONDS,
    ):
        driver = SeleniumCopilotDriver(settings)
        driver.abrir_sesion()
        try:
            driver.abrir_chat(CHAT_URL)
            if not driver.sesion_iniciada():
                print("RESULTADO: NO_CARGO_LA_PAGINA -- la caja de mensaje nunca apareció.")
                return 1
            try:
                WebDriverWait(driver._webdriver, settings.COPILOT_LOAD_TIMEOUT_SECONDS).until(
                    lambda d: _localizar_todos(d, MENSAJE_COPILOT_ULTIMO)
                )
            except Exception:
                print(f"RESULTADO: SIN_TURNOS_COPILOT -- URL actual: {driver.url_actual()!r}")
                return 1
            turnos = _localizar_todos(driver._webdriver, MENSAJE_COPILOT_ULTIMO)
            texto = driver._extraer_texto_respuesta_final(turnos[-1])
            salida = Path(__file__).resolve().parent / "respuesta_prueba_envio_real.txt"
            salida.write_text(texto, encoding="utf-8")
            print("RESULTADO: OK")
            print(f"Respuesta guardada en: {salida}")
            return 0
        finally:
            driver.cerrar()


if __name__ == "__main__":
    raise SystemExit(main())
