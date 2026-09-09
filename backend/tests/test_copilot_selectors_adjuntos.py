"""Selectores de adjuntos y su lógica de espera (fase 2B.2, CUARTA PARTE).

Nunca abre Chrome ni Selenium real: `_DriverFalso` reproduce EXACTAMENTE la
secuencia observada contra el DOM real de M365 Copilot el 2026-09-03
(documentada en `copilot_selectors.py`):

  chip ausente -> chip con [role=progressbar] dentro -> chip sin progressbar

`SeleniumCopilotDriver.esperar_adjuntos_listos`/`_chip_listo`/`hay_error_carga`
se ejercen tal cual, sin reimplementarlos: solo se sustituye el WebDriver.
"""
from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.exceptions import (
    TogroupCopilotAdjuntoRechazadoError,
    TogroupCopilotComposerEstructuraInvalidaError,
)
from app.services import copilot_composer_verification as verification
from app.services import copilot_selectors as sel
from app.services import copilot_selenium_driver as mod
from app.services.copilot_selenium_driver import SeleniumCopilotDriver


class _ElementoFalso:
    """Nodo mínimo: responde `find_elements` sobre un solo selector CSS, el
    de `[role=progressbar]`, que es lo único que se busca DENTRO de un chip."""

    def __init__(self, *, con_progressbar: bool):
        self._con_progressbar = con_progressbar

    def find_elements(self, by, valor):
        if valor == '[role="progressbar"]' and self._con_progressbar:
            return [object()]
        return []


class _AlertaFalsa:
    """Nodo `[role="alert"]` real: puede existir MONTADO pero vacío (región
    `aria-live` permanente de Fluent UI/React para lectores de pantalla) --
    `hay_error_carga` exige texto no vacío, no solo presencia."""

    def __init__(self, texto):
        self.text = texto


class _DriverFalso:
    """`guion` es una lista de estados por poll: cada uno es un dict
    {nombre_archivo: con_progressbar} más la bandera `alerta`.
    `alerta`: `False`/ausente = sin elemento; `True` = alerta con texto real;
    `"vacia"` = elemento presente pero sin texto (región aria-live inerte)."""

    def __init__(self, guion, *, caja_mensaje=True):
        self._guion = list(guion)
        self._caja_mensaje = caja_mensaje
        self.polls = 0

    def _estado(self):
        if not self._guion:
            return {}
        if len(self._guion) > 1:
            return self._guion.pop(0)
        return self._guion[0]  # el último estado se repite indefinidamente

    def find_elements(self, by, valor):
        self.polls += 1
        estado = self._estado()
        if valor == '[role="alert"]':
            alerta = estado.get("alerta")
            if not alerta:
                return []
            if alerta == "vacia":
                return [_AlertaFalsa("")]
            if isinstance(alerta, str):
                return [_AlertaFalsa(alerta)]  # texto literal (p.ej. aviso benigno)
            return [_AlertaFalsa("No se pudo cargar el archivo.")]
        if valor == 'button[aria-label="Enviar"]':
            # Fiel al DOM real: el botón NO existe con la caja vacía, que es
            # justo el estado en el que corre `esperar_adjuntos_listos`.
            return []
        if valor in (c.valor for c in sel.CAJA_MENSAJE.candidatos):
            return [object()] if self._caja_mensaje else []
        for nombre, con_progressbar in estado.items():
            if nombre == "alerta":
                continue
            if valor == f'{sel.CONTENEDOR_ADJUNTOS_CSS} [aria-label="{nombre}"]':
                return [_ElementoFalso(con_progressbar=con_progressbar)]
        return []


def _driver(guion, **kwargs) -> SeleniumCopilotDriver:
    settings = Settings(
        EXCEL_PATH="x.xlsm", ZK_PATH="z.xlsx", SESSION_SECRET="pytest",
        COPILOT_POLL_INTERVAL_SECONDS=0.001,
        COPILOT_ATTACHMENT_UPLOAD_TIMEOUT_SECONDS=1.0,
    )
    d = SeleniumCopilotDriver(settings)
    d._webdriver = _DriverFalso(guion, **kwargs)
    d._ESTABILIDAD_ADJUNTO_S = 0.0  # la ventana de estabilidad tiene su propia prueba
    return d


# --------------------------------------------------------------------------
# Selectores: forma exacta, sin hashes de build y a prueba de inyección.
# --------------------------------------------------------------------------

def test_el_chip_se_identifica_por_aria_label_exacto():
    s = sel.chip_adjunto_por_nombre("PMST02B_A.jpg")
    assert s.candidatos[0].estrategia == "css"
    assert s.candidatos[0].valor == (
        '.fai-BebopLiteChatInput__attachments [aria-label="PMST02B_A.jpg"]'
    )


def test_el_boton_quitar_lleva_el_nombre_del_archivo():
    s = sel.boton_quitar_adjunto("PMST02B_A.jpg")
    assert s.candidatos[0].valor == 'button[aria-label="Eliminar archivo adjunto PMST02B_A.jpg"]'


def test_ningun_selector_de_adjuntos_usa_clases_de_build():
    """Las clases del chip real (`ff9aae1f3d2d8683`, `_6582ce29a6422613`...)
    son hashes que cambian con cada build de Microsoft -- nunca se usan."""
    valores = [
        sel.chip_adjunto_por_nombre("X.jpg").candidatos[0].valor,
        sel.boton_quitar_adjunto("X.jpg").candidatos[0].valor,
        sel.INDICADOR_PROGRESO_ADJUNTO.candidatos[0].valor,
        sel.INDICADOR_ERROR_ADJUNTO.candidatos[0].valor,
        sel.CONTENEDOR_ADJUNTOS_CSS,
    ]
    for valor in valores:
        assert "aria-label" in valor or "role=" in valor or valor.startswith(".fai-"), valor


def test_un_nombre_con_comillas_no_rompe_el_selector():
    s = sel.chip_adjunto_por_nombre('raro".jpg')
    assert s.candidatos[0].valor.endswith('[aria-label="raro\\".jpg"]')


# --------------------------------------------------------------------------
# Espera de carga: la secuencia real observada.
# --------------------------------------------------------------------------

def test_adjunto_correcto_espera_a_que_desaparezca_el_progressbar():
    d = _driver([
        {},                                # +0,00 s: el chip todavía no existe
        {"PMST02B_A.jpg": True},           # +0,79 s: chip + spinner
        {"PMST02B_A.jpg": False},          # +1,56 s: spinner fuera == listo
    ])
    d.esperar_adjuntos_listos(["PMST02B_A.jpg"])  # no lanza


def test_carga_pendiente_indefinida_termina_en_timeout_sin_enviar():
    d = _driver([{"PMST02B_A.jpg": True}])
    with pytest.raises(RuntimeError, match="no terminaron de cargar"):
        d.esperar_adjuntos_listos(["PMST02B_A.jpg"])


def test_chip_que_nunca_aparece_termina_en_timeout():
    d = _driver([{}])
    with pytest.raises(RuntimeError, match="no terminaron de cargar"):
        d.esperar_adjuntos_listos(["PMST02B_A.jpg"])


def test_nombre_incorrecto_no_cuenta_como_cargado():
    """El chip presente es de OTRO archivo: nunca se acepta por proximidad."""
    d = _driver([{"PMST02B_B.png": False}])
    with pytest.raises(RuntimeError, match="no terminaron de cargar"):
        d.esperar_adjuntos_listos(["PMST02B_A.jpg"])


def test_error_de_carga_corta_la_espera_de_inmediato():
    """Copilot rechazando el archivo es una condición PERMANENTE (el mismo
    archivo produce el mismo aviso siempre) -- nunca `RuntimeError` genérico,
    que el bridge trataría como seguro de reintentar automáticamente."""
    d = _driver([{"PMST02B_A.jpg": False, "alerta": True}])
    with pytest.raises(TogroupCopilotAdjuntoRechazadoError, match="aviso de error"):
        d.esperar_adjuntos_listos(["PMST02B_A.jpg"])


def test_error_de_carga_incluye_el_texto_real_del_aviso():
    """Diagnóstico (ver TG10911576, repetido 2026-09-05/07/09): sin el texto
    real del aviso no se puede confirmar si es un rechazo genuino o OTRO
    falso positivo -- el mensaje de la excepción tiene que llevarlo."""
    d = _driver([{"PMST02B_A.jpg": False, "alerta": True}])
    with pytest.raises(TogroupCopilotAdjuntoRechazadoError, match=r"No se pudo cargar el archivo\."):
        d.esperar_adjuntos_listos(["PMST02B_A.jpg"])


def test_textos_error_carga_vacio_sin_alerta():
    assert _driver([{"PMST02B_A.jpg": False}]).textos_error_carga() == []


def test_aviso_benigno_de_onedrive_no_cuenta_como_error():
    """REGRESIÓN (TG10911576, 2026-09-09): el disclaimer informativo de
    OneDrive al subir desde el dispositivo usa el mismo `role="alert"` que un
    rechazo real, pero no es un error -- confirmado contra Copilot real."""
    aviso = next(iter(mod._AVISOS_BENIGNOS_CARGA))
    d = _driver([{"PMST02B_A.jpg": False, "alerta": aviso}])
    assert d.hay_error_carga() is False
    assert d.textos_error_carga() == [aviso]  # diagnóstico: sigue sin filtrar


def test_cualquier_otro_texto_de_alerta_sigue_siendo_error():
    """No perder cobertura de la regla original: solo el aviso benigno
    conocido se excluye, cualquier otro texto real sigue siendo un rechazo."""
    d = _driver([{"PMST02B_A.jpg": False, "alerta": "Otro aviso nunca antes visto."}])
    assert d.hay_error_carga() is True


def test_hay_error_carga_es_falso_sin_alerta():
    """Control negativo verificado contra el DOM real: una carga exitosa no
    produce ningún `[role=alert]`."""
    assert _driver([{"PMST02B_A.jpg": False}]).hay_error_carga() is False
    assert _driver([{"alerta": True}]).hay_error_carga() is True


def test_hay_error_carga_ignora_una_region_alert_vacia():
    """REGRESIÓN (TG10911576, 2026-09-03): un `[role="alert"]` MONTADO pero
    sin texto (región aria-live inerte de Fluent UI/React) no es un error de
    carga real -- exigir solo presencia bloqueaba adjuntos buenos sin que
    Copilot mostrara ningún aviso visible."""
    assert _driver([{"alerta": "vacia"}]).hay_error_carga() is False


def test_error_de_carga_vacio_no_corta_la_espera():
    d = _driver([
        {"PMST02B_A.jpg": True, "alerta": "vacia"},
        {"PMST02B_A.jpg": False, "alerta": "vacia"},
    ])
    d.esperar_adjuntos_listos(["PMST02B_A.jpg"])  # no lanza


def test_dos_adjuntos_exigen_los_dos_nombres():
    d = _driver([
        {"PMST02B_A.jpg": False},                                   # solo uno listo
        {"PMST02B_A.jpg": False, "PMST02B_UNIDO.pdf": True},        # el otro cargando
        {"PMST02B_A.jpg": False, "PMST02B_UNIDO.pdf": False},       # ambos listos
    ])
    d.esperar_adjuntos_listos(["PMST02B_A.jpg", "PMST02B_UNIDO.pdf"])


def test_el_adjunto_esta_listo_aunque_el_boton_enviar_todavia_no_exista():
    """REGRESIÓN del primer envío real de PMST02B (2026-09-03): en un chat
    nuevo, `button[aria-label="Enviar"]` NO existe mientras la caja está
    vacía (Fluent UI lo monta con el texto). Exigirlo acá bloqueaba un
    adjunto perfectamente cargado. `_DriverFalso` devuelve SIEMPRE lista
    vacía para ese selector, igual que el DOM real en este punto."""
    d = _driver([{"PMST02B_A.jpg": False}])
    d.esperar_adjuntos_listos(["PMST02B_A.jpg"])  # no lanza


def test_sin_caja_de_mensaje_no_se_declara_listo():
    """La caja SÍ tiene que estar: es la precondición real para poder
    escribir y, recién entonces, enviar."""
    d = _driver([{"PMST02B_A.jpg": False}], caja_mensaje=False)
    with pytest.raises(RuntimeError, match="caja de mensaje"):
        d.esperar_adjuntos_listos(["PMST02B_A.jpg"])


def test_un_progressbar_que_reaparece_reinicia_la_ventana_de_estabilidad():
    d = _driver([
        {"PMST02B_A.jpg": False},
        {"PMST02B_A.jpg": True},   # volvió a cargar: la ventana se reinicia
    ])
    d._ESTABILIDAD_ADJUNTO_S = 10.0  # imposible de cumplir dentro del timeout
    with pytest.raises(RuntimeError, match="no terminaron de cargar"):
        d.esperar_adjuntos_listos(["PMST02B_A.jpg"])


def test_sin_adjuntos_no_espera_nada():
    d = _driver([{}])
    d.esperar_adjuntos_listos([])
    assert d._webdriver.polls == 0


# --------------------------------------------------------------------------
# enviar_prompt: el botón Enviar se comprueba ACÁ, con el texto ya escrito.
# --------------------------------------------------------------------------

class _Caja:
    def __init__(self, texto=""):
        self.text = texto
        self.segmentos: list[str] = []

    def send_keys(self, texto):
        self.text += texto
        self.segmentos.append(texto)


class _ActionChainsSinOp:
    """Reemplaza `ActionChains` real -- estos fakes no implementan `.execute()`
    del WebDriver, así que un `ActionChains(driver)` real fallaría. Las
    operaciones de teclado en sí (Ctrl+A/Backspace/Shift+Enter) las cubre
    `test_copilot_selenium_driver_enviar_prompt.py`; acá solo importa que
    `enviar_prompt` no truene al construirlas."""

    def __init__(self, driver):
        pass

    def key_down(self, tecla):
        return self

    def key_up(self, tecla):
        return self

    def send_keys(self, tecla):
        return self

    def perform(self):
        pass


class _Boton:
    def __init__(self, *, habilitado=True, aria_disabled=None):
        self._habilitado = habilitado
        self._aria = aria_disabled
        self.clics = 0

    def is_enabled(self):
        return self._habilitado

    def get_attribute(self, nombre):
        return self._aria if nombre == "aria-disabled" else None

    def click(self):
        self.clics += 1


class _DriverEnvio:
    """`execute_script` hace foco (sin texto embebido) y responde a las
    lecturas de `copilot_composer_verification` -- la escritura real pasa
    por `_Caja.send_keys`, igual que el teclado nativo contra el composer
    Lexical real. Por defecto, la lectura de párrafos refleja fielmente lo
    escrito (comparación estructural en verde); pasar `parrafos_respuesta`
    la corrompe a propósito para los casos que deben bloquear el clic."""

    def __init__(self, *, boton, escribe=True, parrafos_respuesta=None):
        self.caja = _Caja()
        self.boton = boton
        self._parrafos_respuesta = parrafos_respuesta
        if not escribe:
            # simula que el teclado no llegó a escribir nada en la caja.
            self.caja.send_keys = lambda texto: None

    def execute_script(self, script, *args):
        if script == verification.JS_TEXT_CONTENT or script == verification.JS_INNER_TEXT:
            return self.caja.text
        if script == verification.JS_LEER_PARRAFOS:
            if self._parrafos_respuesta is not None:
                return self._parrafos_respuesta
            return [
                {"etiqueta": "P", "texto_crudo": s, "outer_html": "", "nodos_lexical_text": 1}
                for s in self.caja.segmentos
            ]
        return None

    def find_element(self, by, valor):
        if valor in (c.valor for c in sel.CAJA_MENSAJE.candidatos):
            return self.caja
        if valor == 'button[aria-label="Enviar"]':
            return self.boton
        raise AssertionError(f"selector inesperado: {valor}")

    def find_elements(self, by, valor):
        try:
            return [self.find_element(by, valor)]
        except AssertionError:
            return []


def _driver_envio(**kwargs) -> SeleniumCopilotDriver:
    settings = Settings(
        EXCEL_PATH="x.xlsm", ZK_PATH="z.xlsx", SESSION_SECRET="pytest",
        COPILOT_POLL_INTERVAL_SECONDS=0.001, COPILOT_LOAD_TIMEOUT_SECONDS=0.5,
    )
    d = SeleniumCopilotDriver(settings)
    d._webdriver = _DriverEnvio(**kwargs)
    return d


def test_enviar_prompt_escribe_y_hace_un_solo_clic(monkeypatch):
    monkeypatch.setattr(mod, "ActionChains", _ActionChainsSinOp)
    boton = _Boton()
    d = _driver_envio(boton=boton)
    d.enviar_prompt("PROMPT v2")
    assert d._webdriver.caja.text == "PROMPT v2"
    assert boton.clics == 1


def test_enviar_prompt_no_hace_clic_si_el_texto_no_quedo_escrito(monkeypatch):
    """Ya no es un `RuntimeError` de "no vacío" aplanado: la barrera
    estructural (`copilot_composer_verification`) clasifica un composer
    vacío tras escribir como `PARRAFO_FALTANTE` -- estrictamente más fuerte
    que el chequeo viejo, que solo miraba `caja.text`."""
    monkeypatch.setattr(mod, "ActionChains", _ActionChainsSinOp)
    boton = _Boton()
    d = _driver_envio(boton=boton, escribe=False)
    with pytest.raises(TogroupCopilotComposerEstructuraInvalidaError) as excinfo:
        d.enviar_prompt("PROMPT v2")
    assert excinfo.value.motivo == verification.MOTIVO_PARRAFOS_FALTANTE
    assert boton.clics == 0


@pytest.mark.parametrize("boton", [
    _Boton(habilitado=False),
    _Boton(aria_disabled="true"),
])
def test_enviar_prompt_no_hace_clic_con_el_boton_deshabilitado(boton, monkeypatch):
    monkeypatch.setattr(mod, "ActionChains", _ActionChainsSinOp)
    d = _driver_envio(boton=boton)
    with pytest.raises(RuntimeError, match="deshabilitado"):
        d.enviar_prompt("PROMPT v2")
    assert boton.clics == 0
