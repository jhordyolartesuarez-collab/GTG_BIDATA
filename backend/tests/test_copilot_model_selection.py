"""Regresiones del selector de modelo de M365 Copilot, sin navegador real."""
from __future__ import annotations

from app.services import copilot_selectors as selectors
from app.services import copilot_selenium_driver as driver_module


MODELO = "GPT 5.6 Sol Razonamiento profundo"


def test_acepta_guiones_unicode_espacios_y_saltos_de_linea():
    variantes = (
        "GPT-5.6 Sol Razonamiento profundo",
        "GPT 5.6 Sol Razonamiento profundo",
        "GPT\u20115.6   Sol\nRazonamiento\tprofundo",
        "GPT\u20135.6 Sol Razonamiento profundo",
        "GPT\u22125.6 Sol Razonamiento profundo",
    )

    assert all(selectors.coincide_opcion_modelo(texto, MODELO) for texto in variantes)


def test_acepta_nombre_abreviado_del_boton_superior():
    assert selectors.coincide_modelo_seleccionado("GPT-5.6 Sol Think", MODELO)
    assert selectors.coincide_modelo_seleccionado("GPT-5.6 Sol Pensar", MODELO)
    assert selectors.coincide_modelo_seleccionado("GPT 5.6 Sol Razonamiento profundo", MODELO)


def test_no_elige_respuesta_rapida_ni_otra_version():
    assert not selectors.coincide_opcion_modelo(
        "GPT-5.6 Sol Respuesta rápida", MODELO,
    )
    assert not selectors.coincide_opcion_modelo(
        "GPT-5.7 Sol Razonamiento profundo", MODELO,
    )
    assert not selectors.coincide_modelo_seleccionado("GPT-5.7 Sol Think", MODELO)
    assert not selectors.coincide_modelo_seleccionado("GPT-5.7 Sol Pensar", MODELO)


class _Elemento:
    def __init__(self, texto):
        self.text = texto

    def get_attribute(self, nombre):
        if nombre == "innerText":
            return self.text
        return None


class _Driver:
    def __init__(self, elementos):
        self.elementos = elementos
        self.selectores = []

    def find_elements(self, by, valor):
        self.selectores.append((by, valor))
        return self.elementos


def test_busca_roles_interactivos_globalmente_incluyendo_submenu_externo():
    submenu_externo = _Elemento("GPT-5.6 Sol Razonamiento\nprofundo")
    driver = _Driver([submenu_externo])

    encontrado = driver_module._opcion_modelo(driver, MODELO)

    assert encontrado is submenu_externo
    assert driver.selectores
    assert "menuitemradio" in driver.selectores[0][1]
    assert "menuitem" in driver.selectores[0][1]
    assert "option" in driver.selectores[0][1]
    assert "radio" in driver.selectores[0][1]
    assert "self::button" in driver.selectores[0][1]


def test_categoria_gpt_no_duplica_texto_repetido_por_chromium():
    categoria = _Elemento("GPT\nOpenAI")
    driver = _Driver([categoria])

    assert driver_module._texto_visible(categoria) == "GPT\nOpenAI"
    assert driver_module._categoria_gpt(driver) is categoria


def test_acepta_descripcion_debajo_del_nombre_pero_no_otro_modo():
    assert selectors.coincide_opcion_modelo(
        "GPT-5.6 Sol Razonamiento profundo\nPiensa más tiempo", MODELO,
    )
    assert selectors.coincide_opcion_modelo(
        "GPT-5.6 Sol Razonamiento\nprofundo\nPiensa más tiempo", MODELO,
    )
    assert not selectors.coincide_opcion_modelo(
        "GPT-5.6 Sol Razonamiento profundo Plus", MODELO,
    )


def test_elemento_obsoleto_se_salta_sin_romper_la_busqueda():
    from selenium.common.exceptions import StaleElementReferenceException

    class _Obsoleto(_Elemento):
        def get_attribute(self, nombre):
            raise StaleElementReferenceException()

    bueno = _Elemento("GPT-5.6 Sol Razonamiento profundo")
    driver = _Driver([_Obsoleto(""), bueno])

    assert driver_module._opcion_modelo(driver, MODELO) is bueno
    assert driver_module._categoria_gpt(_Driver([_Obsoleto("")])) is None
    assert driver_module._modelo_seleccionado(_Driver([_Obsoleto("")]), MODELO) is False


def test_seleccion_flexible_ante_cambios_de_etiqueta_del_modo():
    """Pedido 2026-10-28: Copilot renombra el modo de razonamiento; el modelo
    tiene que coincidir exacto, el modo basta con que sea de razonamiento."""
    for boton in ("GPT-5.6 Sol Pensar", "GPT-5.6 Sol Thinking", "GPT 5.6 Sol Razonamiento", "GPT-5.6 Sol Deep think"):
        assert selectors.coincide_modelo_seleccionado(boton, MODELO), boton
    assert selectors.coincide_opcion_modelo("GPT-5.6 Sol Pensar\nPiensa más antes de responder", MODELO)
    for ajeno in ("GPT-5.6 Sol Respuesta rápida", "GPT-5.6 Sol", "GPT-5.6 Luna Pensar", "GPT-5.7 Sol Pensar"):
        assert not selectors.coincide_modelo_seleccionado(ajeno, MODELO), ajeno
        assert not selectors.coincide_opcion_modelo(ajeno, MODELO), ajeno
    # Una palabra de razonamiento en la DESCRIPCIÓN no hace pasar al modo rápido.
    assert not selectors.coincide_opcion_modelo("GPT-5.6 Sol Respuesta rápida\nSin pensar de más", MODELO)


class _Boton:
    def __init__(self, ident="", etiqueta="", texto=""):
        self.atributos = {"id": ident, "aria-label": etiqueta, "innerText": texto}
        self.text = texto

    def get_attribute(self, nombre):
        return self.atributos.get(nombre) or None


class _DriverPorSelector:
    """Devuelve elementos según el valor exacto del selector consultado."""

    def __init__(self, por_valor):
        self.por_valor = por_valor

    def find_elements(self, by, valor):
        return self.por_valor.get(valor, [])


def test_selector_de_modelos_acepta_aria_label_nuevo_con_modelo():
    """2026-11-11: ni #gptModeSwitcher ni "Selector de modelos" aparecían.
    El botón se encuentra también por un aria-label que nombra el modelo."""
    candidato = selectors.SELECTOR_MODELOS_BOTON.candidatos[3].valor
    boton = _Boton(etiqueta="Seleccionar modelo", texto="GPT-5.6 Sol Pensar")
    driver = _DriverPorSelector({candidato: [boton]})

    assert driver_module._boton_selector_modelos(driver, timeout=0.5) is boton
    assert driver_module._modelo_seleccionado(driver, MODELO)


def test_selector_de_modelos_ausente_lista_los_botones_con_menu_vistos():
    import pytest

    botones = [
        _Boton(ident="m365-plus", etiqueta="Agregar y administrar orígenes"),
        _Boton(etiqueta="Herramientas", texto="Herramientas\nmás"),
        _Boton(etiqueta="Herramientas", texto="Herramientas\nmás"),
    ]
    driver = _DriverPorSelector({selectors.BOTONES_CON_MENU_CSS: botones})

    with pytest.raises(RuntimeError) as exc:
        driver_module._boton_selector_modelos(driver, timeout=0.5)

    mensaje = str(exc.value)
    assert mensaje.startswith(selectors.SELECTOR_MODELOS_BOTON.error)
    assert "id=m365-plus aria-label=Agregar y administrar orígenes" in mensaje
    # Un botón repetido se lista una sola vez.
    assert mensaje.count("aria-label=Herramientas texto=Herramientas") == 1
