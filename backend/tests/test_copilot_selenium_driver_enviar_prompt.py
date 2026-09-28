"""Regresión de `SeleniumCopilotDriver.enviar_prompt`:

1. mecanismo de escritura -- teclado nativo (send_keys por línea + Shift+Enter
   entre líneas), nunca `execCommand('insertText')`, validado en
   backend/scripts/diagnostico_composer_copilot.py (Fase 5C);
2. barrera de seguridad -- composer vacío ANTES de limpiar, y comparación
   estructural por párrafos (`copilot_composer_verification`) ANTES de
   buscar el botón Enviar.

Nunca abre Chrome ni Selenium real: se sustituyen `ActionChains` y el
WebDriver por fakes que solo registran la secuencia de operaciones, igual
que `test_copilot_selectors_adjuntos.py`.
"""
from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.exceptions import (
    TogroupCopilotComposerEstructuraInvalidaError,
    TogroupCopilotComposerNoVacioError,
)
from app.services import copilot_composer_verification as verification
from app.services import copilot_selectors as sel
from app.services import copilot_selenium_driver as mod
from app.services.copilot_selenium_driver import SeleniumCopilotDriver

eventos: list[tuple] = []


class _CajaFalsa:
    def __init__(self, texto_inicial: str = ""):
        self.text = texto_inicial
        self.segmentos: list[str] = []

    def send_keys(self, texto):
        self.text += texto
        self.segmentos.append(texto)
        eventos.append(("caja.send_keys", texto))


class _BotonFalso:
    def is_enabled(self):
        return True

    def get_attribute(self, nombre):
        return None

    def click(self):
        eventos.append(("boton.click",))


class _DriverFalso:
    """`parrafos_respuesta`, si se pasa, es lo que devuelve `execute_script`
    para `JS_LEER_PARRAFOS` -- para simular una lectura estructural corrupta
    a propósito (párrafo faltante/de más/con contenido o marcador distinto).
    Si es `None`, se deriva de lo que realmente se escribió (un párrafo por
    cada `send_keys`), simulando el composer real escribiendo bien."""

    def __init__(self, *, texto_inicial_composer: str = "", parrafos_respuesta=None, pegado_funciona: bool = False):
        self._caja = _CajaFalsa(texto_inicial_composer)
        self._parrafos_respuesta = parrafos_respuesta
        self._pegado_funciona = pegado_funciona

    def execute_script(self, script, *args):
        eventos.append(("execute_script", script))
        if script == verification.JS_TEXT_CONTENT or script == verification.JS_INNER_TEXT:
            return self._caja.text
        if script == verification.JS_LEER_PARRAFOS:
            if self._parrafos_respuesta is not None:
                return self._parrafos_respuesta
            return [
                {"etiqueta": "P", "texto_crudo": s, "outer_html": "", "nodos_lexical_text": 1}
                for s in self._caja.segmentos
            ]
        if script == mod._JS_PEGAR and self._pegado_funciona:
            self._caja.text = args[1]
            self._caja.segmentos = args[1].split(chr(10))
        return None  # focus() / paste sin efecto -- sin valor de retorno relevante

    def find_element(self, by, valor):
        if valor in (c.valor for c in sel.CAJA_MENSAJE.candidatos):
            return self._caja
        if valor in (c.valor for c in sel.BOTON_ENVIAR.candidatos):
            return _BotonFalso()
        raise Exception("no encontrado")

    def find_elements(self, by, valor):
        return []


class _FakeActionChains:
    def __init__(self, driver):
        self._ops: list[tuple] = []

    def key_down(self, tecla):
        self._ops.append(("down", tecla))
        return self

    def key_up(self, tecla):
        self._ops.append(("up", tecla))
        return self

    def send_keys(self, tecla):
        self._ops.append(("keys", tecla))
        return self

    def perform(self):
        eventos.append(("action_chain", tuple(self._ops)))


def _enviar(monkeypatch, texto: str, **kwargs) -> SeleniumCopilotDriver:
    eventos.clear()
    monkeypatch.setattr(mod, "ActionChains", _FakeActionChains)
    settings = Settings(EXCEL_PATH="x.xlsm", ZK_PATH="z.xlsx", SESSION_SECRET="pytest")
    driver = SeleniumCopilotDriver(settings)
    driver._webdriver = _DriverFalso(**kwargs)
    driver.enviar_prompt(texto)
    return driver


# --------------------------------------------------------------------------
# Mecanismo de escritura (ya existía, se conserva)
# --------------------------------------------------------------------------

def test_enviar_prompt_limpia_con_ctrl_a_y_un_solo_backspace(monkeypatch):
    _enviar(monkeypatch, "A\nB")
    # eventos[0]/[1] son los execute_script de tres_lecturas_vacias (precheck),
    # [2] el focus(), [3] el paste (sin efecto en el fake) y [4] su lectura
    # estructural; el respaldo por teclado empieza en [5].
    ctrl_a = eventos[5]
    backspace = eventos[6]
    assert ctrl_a == ("action_chain", (("down", mod.Keys.CONTROL), ("keys", "a"), ("up", mod.Keys.CONTROL)))
    assert backspace == ("action_chain", (("keys", mod.Keys.BACKSPACE),))


def test_enviar_prompt_nunca_emite_enter_sin_shift(monkeypatch):
    _enviar(monkeypatch, "A\nB\nC")
    saltos = [e for e in eventos if e[0] == "action_chain" and mod.Keys.ENTER in [op[1] for op in e[1]]]
    assert len(saltos) == 2  # dos saltos para tres líneas
    for salto in saltos:
        ops = dict(salto[1])
        assert ops == {"down": mod.Keys.SHIFT, "keys": mod.Keys.ENTER, "up": mod.Keys.SHIFT}
        claves = [op for _, op in salto[1]]
        assert mod.Keys.RETURN not in claves


def test_enviar_prompt_escribe_lineas_por_segmento_en_orden(monkeypatch):
    _enviar(monkeypatch, "Linea1\n\nLinea3")
    escrituras = [e for e in eventos if e[0] == "caja.send_keys"]
    assert [e[1] for e in escrituras] == ["Linea1", "", "Linea3"]
    tipos = [e[0] for e in eventos]
    assert tipos == [
        "execute_script",  # JS_TEXT_CONTENT (precheck vacío)
        "execute_script",  # JS_INNER_TEXT (precheck vacío)
        "execute_script",  # focus
        "execute_script",  # paste (el fake no lo aplica)
        "execute_script",  # JS_LEER_PARRAFOS -> no coincide, cae al teclado
        "action_chain",  # ctrl+a
        "action_chain",  # backspace
        "caja.send_keys",  # Linea1
        "action_chain",  # shift+enter
        "caja.send_keys",  # "" (línea vacía intermedia)
        "action_chain",  # shift+enter
        "caja.send_keys",  # Linea3
        "execute_script",  # JS_LEER_PARRAFOS (barrera estructural)
        "boton.click",
    ]


# --------------------------------------------------------------------------
# Barrera: composer no vacío al comenzar
# --------------------------------------------------------------------------

def test_composer_no_vacio_no_ejecuta_limpieza_ni_escritura(monkeypatch):
    with pytest.raises(TogroupCopilotComposerNoVacioError):
        _enviar(monkeypatch, "A\nB", texto_inicial_composer="borrador ajeno")
    # Solo las dos lecturas del precheck -- nunca foco, nunca Ctrl+A/Backspace,
    # nunca un solo send_keys de escritura, nunca clic.
    assert eventos == [
        ("execute_script", verification.JS_TEXT_CONTENT),
        ("execute_script", verification.JS_INNER_TEXT),
    ]


# --------------------------------------------------------------------------
# Barrera: comparación estructural tras escribir
# --------------------------------------------------------------------------

def test_parrafo_faltante_bloquea_el_clic(monkeypatch):
    respuesta = [{"etiqueta": "P", "texto_crudo": "A", "outer_html": "", "nodos_lexical_text": 1}]
    with pytest.raises(TogroupCopilotComposerEstructuraInvalidaError) as excinfo:
        _enviar(monkeypatch, "A\nB", parrafos_respuesta=respuesta)
    assert excinfo.value.motivo == verification.MOTIVO_PARRAFOS_FALTANTE
    assert ("boton.click",) not in eventos


def test_parrafo_adicional_bloquea_el_clic(monkeypatch):
    respuesta = [
        {"etiqueta": "P", "texto_crudo": "A", "outer_html": "", "nodos_lexical_text": 1},
        {"etiqueta": "P", "texto_crudo": "B", "outer_html": "", "nodos_lexical_text": 1},
        {"etiqueta": "P", "texto_crudo": "sobra", "outer_html": "", "nodos_lexical_text": 1},
    ]
    with pytest.raises(TogroupCopilotComposerEstructuraInvalidaError) as excinfo:
        _enviar(monkeypatch, "A\nB", parrafos_respuesta=respuesta)
    assert excinfo.value.motivo == verification.MOTIVO_PARRAFOS_ADICIONAL
    assert ("boton.click",) not in eventos


def test_contenido_distinto_bloquea_el_clic(monkeypatch):
    respuesta = [
        {"etiqueta": "P", "texto_crudo": "A", "outer_html": "", "nodos_lexical_text": 1},
        {"etiqueta": "P", "texto_crudo": "otra cosa", "outer_html": "", "nodos_lexical_text": 1},
    ]
    with pytest.raises(TogroupCopilotComposerEstructuraInvalidaError) as excinfo:
        _enviar(monkeypatch, "A\nB", parrafos_respuesta=respuesta)
    assert excinfo.value.motivo == verification.MOTIVO_PARRAFOS_CONTENT_MISMATCH
    assert ("boton.click",) not in eventos


def test_marcador_lexical_no_reconocido_bloquea_el_clic(monkeypatch):
    # U+200D (ZERO WIDTH JOINER) es categoría Cf pero NO está en
    # MARCADORES_LEXICAL_CONOCIDOS (solo U+200B/U+200C) -- no se recorta.
    respuesta = [
        {"etiqueta": "P", "texto_crudo": "A", "outer_html": "", "nodos_lexical_text": 1},
        {"etiqueta": "P", "texto_crudo": "B‍", "outer_html": "", "nodos_lexical_text": 1},
    ]
    with pytest.raises(TogroupCopilotComposerEstructuraInvalidaError) as excinfo:
        _enviar(monkeypatch, "A\nB", parrafos_respuesta=respuesta)
    assert excinfo.value.motivo == verification.MOTIVO_PARRAFOS_MARCADOR_NO_RECONOCIDO
    assert ("boton.click",) not in eventos


def test_parrafos_exact_match_si_hace_clic(monkeypatch):
    """Control positivo: sin corromper la respuesta, la barrera deja pasar y
    el clic sigue ocurriendo exactamente una vez (comportamiento ya cubierto
    arriba, reafirmado acá junto a los casos negativos)."""
    _enviar(monkeypatch, "A\nB")
    assert eventos.count(("boton.click",)) == 1


# --------------------------------------------------------------------------
# Camino rápido: paste sintético, con la barrera como árbitro
# --------------------------------------------------------------------------

def test_paste_que_funciona_no_toca_el_teclado_y_hace_clic(monkeypatch):
    _enviar(monkeypatch, "A" + chr(10) * 2 + "C", pegado_funciona=True)
    assert [e for e in eventos if e[0] in ("caja.send_keys", "action_chain")] == []
    assert eventos.count(("boton.click",)) == 1


def test_paste_que_no_deja_los_parrafos_bien_cae_al_teclado(monkeypatch):
    _enviar(monkeypatch, "A" + chr(10) + "B")  # pegado_funciona=False: el paste no hace nada
    assert [e[1] for e in eventos if e[0] == "caja.send_keys"] == ["A", "B"]
    assert eventos.count(("boton.click",)) == 1


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
