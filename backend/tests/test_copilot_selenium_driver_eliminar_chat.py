"""Regresión de `SeleniumCopilotDriver.eliminar_chat` (fase 2026-09-15):
borra de la lista lateral el chat de una conversación específica, siempre
escopado por su id real (nunca "la primera fila" ni por título -- se repiten,
ver `copilot_selectors.py`). Nunca abre Chrome ni Selenium real: mismo patrón
de fakes que `test_copilot_selenium_driver_enviar_prompt.py`.
"""
from __future__ import annotations

import pytest

from app.core.config import Settings
from app.services import copilot_selectors as sel
from app.services import copilot_selenium_driver as mod
from app.services.copilot_selenium_driver import SeleniumCopilotDriver

UUID_VALIDO = "550e8400-e29b-41d4-a716-446655440000"
CHAT_URL = f"https://m365.cloud.microsoft/chat/conversation/{UUID_VALIDO}"

eventos: list[tuple] = []


class _BotonFalso:
    def __init__(self, nombre: str):
        self._nombre = nombre

    def click(self):
        eventos.append((f"click:{self._nombre}",))


class _FilaFalsa:
    """Fila real de la lista de chats -- expone su propio `find_element`,
    igual que un `WebElement` de Selenium (búsqueda relativa a la fila,
    nunca a toda la página)."""

    def __init__(self, boton_mas: _BotonFalso | None):
        self._boton_mas = boton_mas

    def find_element(self, by, valor):
        if self._boton_mas is not None and valor in (c.valor for c in sel.BOTON_MAS_CHAT.candidatos):
            return self._boton_mas
        raise Exception("botón 'Más' no encontrado en la fila")


class _DriverListaFalso:
    def __init__(self, *, fila: _FilaFalsa | None, opcion_eliminar: _BotonFalso | None):
        self._fila = fila
        self._opcion_eliminar = opcion_eliminar

    def find_element(self, by, valor):
        candidatos_fila = [c.valor for c in sel.fila_chat_por_id(UUID_VALIDO).candidatos]
        if self._fila is not None and valor in candidatos_fila:
            eventos.append(("driver.find_fila", valor))
            return self._fila
        candidatos_eliminar = [c.valor for c in sel.OPCION_ELIMINAR_CHAT.candidatos]
        if self._opcion_eliminar is not None and valor in candidatos_eliminar:
            eventos.append(("driver.find_opcion_eliminar", valor))
            return self._opcion_eliminar
        raise Exception("no encontrado")

    def find_elements(self, by, valor):
        return []


class _FakeActionChains:
    def __init__(self, driver):
        self._ops: list[tuple] = []

    def move_to_element(self, elemento):
        self._ops.append(("move_to_element", elemento))
        return self

    def perform(self):
        eventos.append(("action_chain", tuple(self._ops)))


def _driver(monkeypatch, *, timeout: float = 30.0, **kwargs) -> SeleniumCopilotDriver:
    eventos.clear()
    monkeypatch.setattr(mod, "ActionChains", _FakeActionChains)
    settings = Settings(
        EXCEL_PATH="x.xlsm", ZK_PATH="z.xlsx", SESSION_SECRET="pytest",
        COPILOT_LOAD_TIMEOUT_SECONDS=timeout,
    )
    driver = SeleniumCopilotDriver(settings)
    driver._webdriver = _DriverListaFalso(**kwargs)
    return driver


def test_eliminar_chat_hace_hover_y_clickea_mas_y_eliminar_en_orden(monkeypatch):
    boton_mas = _BotonFalso("mas")
    opcion_eliminar = _BotonFalso("eliminar")
    fila = _FilaFalsa(boton_mas)
    driver = _driver(monkeypatch, fila=fila, opcion_eliminar=opcion_eliminar)

    driver.eliminar_chat(CHAT_URL)

    # Hover sobre la fila ANTES de buscar "Más" (Fluent UI no lo deja
    # clickeable en reposo) -- después, clic en "Más" y clic en "Eliminar",
    # en ese orden exacto.
    assert eventos == [
        ("driver.find_fila", f'//a[contains(@href, "/chat/conversation/{UUID_VALIDO}")]/..'),
        ("action_chain", (("move_to_element", fila),)),
        ("click:mas",),
        ("driver.find_opcion_eliminar", '//*[@role="menuitem"][normalize-space()="Eliminar"]'),
        ("click:eliminar",),
    ]


def test_eliminar_chat_escopa_el_boton_mas_a_la_fila_no_a_toda_la_pagina(monkeypatch):
    """El botón "Más" se busca DENTRO de la fila encontrada, nunca contra el
    driver completo -- con 16 chats reales en la lista (varios con el mismo
    título truncado), buscar "Más" a nivel de página encontraría cualquiera,
    no necesariamente el de esta fila."""
    boton_mas_de_esta_fila = _BotonFalso("mas-de-esta-fila")
    fila = _FilaFalsa(boton_mas_de_esta_fila)
    driver = _driver(monkeypatch, fila=fila, opcion_eliminar=_BotonFalso("eliminar"))

    driver.eliminar_chat(CHAT_URL)

    assert ("click:mas-de-esta-fila",) in eventos


def test_eliminar_chat_url_no_especifica_no_busca_nada(monkeypatch):
    """Nunca se intenta eliminar sobre una URL que no identifica una
    conversación real (ej. la URL base `/chat`, sin id)."""
    driver = _driver(monkeypatch, fila=None, opcion_eliminar=None)

    with pytest.raises(RuntimeError, match="no es una URL de conversación"):
        driver.eliminar_chat("https://m365.cloud.microsoft/chat")

    assert eventos == []  # nunca llegó a tocar el DOM


def test_eliminar_chat_fila_no_encontrada_propaga_el_error_del_selector(monkeypatch):
    """Sin la fila (ej. el chat ya no aparece en la lista), se propaga el
    error descriptivo del selector -- el llamador (bridge service) es quien
    decide tratarlo como mejor esfuerzo, nunca este método."""
    # timeout mínimo para no alargar la prueba con el WebDriverWait real de _localizar.
    driver = _driver(monkeypatch, timeout=0.5, fila=None, opcion_eliminar=None)

    with pytest.raises(RuntimeError, match="No se encontró en la lista de chats"):
        driver.eliminar_chat(CHAT_URL)
