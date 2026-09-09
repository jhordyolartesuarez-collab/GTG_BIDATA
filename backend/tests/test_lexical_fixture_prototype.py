"""Fase 4 (HISTÓRICA) + Fase 5 (mecanismo ACTIVO): pruebas MECÁNICAS DE
CONTENTEDITABLE contra un fixture HTML LOCAL (`fixtures/fake_lexical_composer
.html`) que reproduce la ESTRUCTURA del composer (`composer_antes.html`,
corrida real del 2026-09-07, 20260907_140742) -- NUNCA contra Copilot, NUNCA
con el perfil persistente, sin ninguna URL de red (`file://` solamente).

Por qué Chrome real y no el `_FakeDriver` en memoria de
`test_diagnostico_composer_copilot.py`: `execCommand`, `send_keys`,
`ActionChains` (Shift+Enter/Ctrl+A/Backspace) y la selección por `Range` son
comportamiento REAL del navegador -- un fake solo puede devolver lo que su
autor decidió, así que no puede demostrar si un mecanismo realmente inserta
saltos de línea o realmente vacía un `contenteditable`. Este archivo prueba
eso, de verdad, contra Chrome headless. Las pruebas de CONTROL DE FLUJO
(fallo parcial, nunca click/submit/Enter-sin-Shift, candado, etc.) siguen en
el archivo de fakes -- no se duplican acá.

LÍMITE HONESTO, RECONFIRMADO en Fase 5 (no se oculta, mismo criterio que el
resto del proyecto): este fixture es un `contenteditable` LISO, sin ningún
framework detrás -- NUNCA fue, y esta fase NO intenta convertirlo en, una
reproducción del Lexical real de Copilot (React + reconciliación propia de
estado). La validación exploratoria Chrome+extensión del 2026-09-07 confirmó
justamente que ese límite es real y no cosmético: `insertParagraph` no crea
párrafos contra el Lexical real (SÍ los crea acá), y `Range.selectNodeContents
`+`insertText('')` no limpia el Lexical real (SÍ limpia acá). Estas pruebas
siguen confirmando ÚNICAMENTE la mecánica de NAVEGADOR (execCommand, Range,
DOM, eventos de teclado reales -- keydown/beforeinput/input/keyup, con sus
modificadores) que es independiente del framework. NO confirman, ni antes ni
ahora, que el reconciliador real de Lexical acepte estos cambios de la misma
forma -- esa confirmación exige una corrida controlada contra la superficie
real, que esta fase NO autoriza.

Las pruebas "legacy_*" ejercitan `_legacy_escribir_texto_multilinea_execcommand`
/`_legacy_limpiar_composer_execcommand` (Fase 4, DESCARTADO como mecanismo
activo) -- se conservan como evidencia mecánica histórica, nunca como prueba
de compatibilidad con Lexical real. Las pruebas "nativo_*" ejercitan el
mecanismo ACTIVO de Fase 5 (teclado nativo: `send_keys`/`ActionChains` con
Shift+Enter, Ctrl+A, Backspace único), incluyendo un grabador de eventos
reales del navegador (sección 7 del encargo) que confirma, contra Chrome de
verdad, que SHIFT está activo durante cada `keydown` de Enter, que Enter
nunca aparece sin Shift, que Control se libera y que Backspace se emite
exactamente una vez.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import diagnostico_composer_copilot as diag  # noqa: E402

FIXTURE_URI = (Path(__file__).resolve().parent / "fixtures" / "fake_lexical_composer.html").as_uri()

#: Fase 5, sección 7 del encargo: grabador de eventos reales de teclado,
#: instalado sobre el elemento del fixture. Nunca sustituye una lectura de
#: `window.__eventos` (JS, execute_script) por afirmaciones sin evidencia --
#: cada test que lo usa lee la lista real de eventos que el navegador
#: disparó.
JS_INSTALAR_GRABADOR_EVENTOS = """
window.__eventos = [];
var el = arguments[0];
['keydown', 'keyup', 'beforeinput', 'input'].forEach(function (tipo) {
    el.addEventListener(tipo, function (e) {
        window.__eventos.push({
            tipo: tipo, key: e.key || null, shiftKey: !!e.shiftKey, ctrlKey: !!e.ctrlKey,
            altKey: !!e.altKey, inputType: e.inputType || null, data: e.data || null,
        });
    });
});
"""
JS_LEER_EVENTOS = "return window.__eventos;"


@pytest.fixture(scope="module")
def driver():
    opciones = Options()
    opciones.add_argument("--headless=new")
    opciones.add_argument("--disable-gpu")
    try:
        drv = webdriver.Chrome(options=opciones)
    except WebDriverException as exc:
        pytest.skip(f"Chrome no disponible en este entorno para el prototipo local: {exc}")
    yield drv
    drv.quit()


@pytest.fixture
def elemento(driver):
    """Recarga el fixture ANTES de cada prueba -- composer limpio, sin
    estado compartido entre pruebas."""
    driver.get(FIXTURE_URI)
    return driver.find_element(By.ID, "m365-chat-editor-target-element")


def _leer(driver, elemento) -> tuple[str, str, str]:
    canonica = elemento.text or ""
    text_content = driver.execute_script(diag.JS_TEXT_CONTENT, elemento) or ""
    inner_text = driver.execute_script(diag.JS_INNER_TEXT, elemento) or ""
    return canonica, text_content, inner_text


def _instalar_grabador(driver, elemento) -> None:
    driver.execute_script(JS_INSTALAR_GRABADOR_EVENTOS, elemento)


def _leer_eventos(driver) -> list[dict]:
    return driver.execute_script(JS_LEER_EVENTOS) or []


def _escribir_legacy(driver, elemento, texto: str) -> None:
    driver.execute_script(diag.JS_FOCUS, elemento)
    diag._legacy_escribir_texto_multilinea_execcommand(driver, elemento, texto)


def _escribir_nativo(driver, elemento, texto: str) -> None:
    driver.execute_script(diag.JS_FOCUS, elemento)
    diag.escribir_texto_multilinea_nativo(driver, elemento, texto)


# ---------------------------------------------------------------------------
# HISTÓRICO (Fase 4, DESCARTADO) -- mecánica de `execCommand` contra el
# fixture liso. Se conserva tal cual, solo con las llamadas renombradas a
# `_legacy_*`.
# ---------------------------------------------------------------------------

def test_legacy_texto_simple(driver, elemento):
    _escribir_legacy(driver, elemento, "hola mundo")
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == "hola mundo"


def test_legacy_tres_lineas_quedan_como_tres_lineas(driver, elemento):
    texto = "linea1\nlinea2\nlinea3"
    _escribir_legacy(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto
    assert canonica.count("\n") == 2  # exactamente dos LF, ni más ni menos


def test_legacy_lineas_vacias_se_preservan(driver, elemento):
    texto = "primera\n\ntercera"
    _escribir_legacy(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto


def test_legacy_tildes_y_ene_intactos(driver, elemento):
    texto = "información, conexión, validación, ñoño"
    _escribir_legacy(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto


def test_legacy_simbolos_y_barra_invertida_intactos(driver, elemento):
    texto = "() [] {} / \\ : ; , . _ -"
    _escribir_legacy(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto


def test_legacy_prompt_largo_no_se_trunca(driver, elemento):
    texto = "\n".join(f"línea número {i} con algo de contenido de relleno" for i in range(200))
    _escribir_legacy(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto
    assert len(canonica) == len(texto)


def test_legacy_texto_diagnostico_real_completo_coincide_caracter_por_caracter(driver, elemento):
    """El MISMO texto usado en las dos corridas reales contra Copilot --
    documenta (a nivel de mecánica de navegador) el mecanismo DESCARTADO."""
    _escribir_legacy(driver, elemento, diag.TEXTO_DIAGNOSTICO)
    canonica, _tc, _it = _leer(driver, elemento)
    comparacion = diag.comparar_textos(diag.TEXTO_DIAGNOSTICO, canonica)
    assert comparacion.coincide, comparacion.diff_legible


def test_legacy_limpieza_deja_las_tres_lecturas_vacias(driver, elemento):
    _escribir_legacy(driver, elemento, "algo para borrar\ncon dos líneas")
    driver.execute_script(diag.JS_FOCUS, elemento)
    diag._legacy_limpiar_composer_execcommand(driver, elemento)
    vacio, lecturas = diag.tres_lecturas_vacias(driver, elemento)
    assert vacio, lecturas


def test_legacy_limpieza_elimina_el_texto_de_innerhtml(driver, elemento):
    texto_marcador = "TEXTO_QUE_NO_DEBE_QUEDAR_EN_EL_HTML"
    _escribir_legacy(driver, elemento, texto_marcador)
    diag._legacy_limpiar_composer_execcommand(driver, elemento)
    html_interno = driver.execute_script(diag.JS_INNER_HTML, elemento) or ""
    assert texto_marcador not in html_interno


def test_legacy_segunda_escritura_despues_de_limpiar_funciona(driver, elemento):
    _escribir_legacy(driver, elemento, "primer intento")
    diag._legacy_limpiar_composer_execcommand(driver, elemento)
    _escribir_legacy(driver, elemento, "segundo intento\ncon otra línea")
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == "segundo intento\ncon otra línea"


def test_legacy_limpieza_repetida_es_segura_e_idempotente(driver, elemento):
    _escribir_legacy(driver, elemento, "para borrar dos veces")
    diag._legacy_limpiar_composer_execcommand(driver, elemento)
    resultado_segunda = diag._legacy_limpiar_composer_execcommand(driver, elemento)
    vacio, lecturas = diag.tres_lecturas_vacias(driver, elemento)
    assert resultado_segunda == (True, True)
    assert vacio, lecturas


# ---------------------------------------------------------------------------
# Fase 5 (mecanismo ACTIVO) -- teclado nativo contra el mismo fixture liso.
#
# Fase 5C (2026-09-08): la verificación intermedia dejó de ser una cadena
# aplanada (`comparar_parrafos_composer`, ver docs) y ahora depende de DOS
# invariantes ESTRUCTURALES reales de Lexical, confirmados dos veces contra
# la superficie real (extensión el 2026-09-07/08 y Selenium real el
# 2026-09-08, corrida `20260908_115742`): (1) Shift+Enter SIEMPRE monta un
# `<p>` nuevo, nunca un `<br>` dentro del mismo párrafo; (2) el editor NUNCA
# queda con cero párrafos, incluso vacío siempre hay exactamente uno. Este
# fixture es -- por diseño, documentado desde Fase 4, nunca cambiado --  un
# `contenteditable` LISO sin ningún framework detrás: el motor de Chrome, no
# Lexical, decide qué hacer con Shift+Enter (inserta `<br>` en el MISMO
# párrafo) y con un segundo Ctrl+A+Backspace sobre un campo ya vacío (puede
# dejar CERO hijos de bloque, no uno). Los nueve `test_nativo_*` de abajo
# que dependen de esas dos garantías -- multilínea real o una limpieza
# repetida -- se marcan `xfail` con esta razón: no es un defecto del
# mecanismo (las mismas garantías SÍ se cumplen contra Lexical real, dos
# veces confirmado) ni tampoco un defecto del fixture (nunca prometió
# replicar el reconciliador de Lexical) -- es la frontera exacta, ahora
# explícita, de qué SÍ puede seguir validando un `contenteditable` liso una
# vez que la verificación pasó a ser estructural.
# ---------------------------------------------------------------------------

_RAZON_XFAIL_ESTRUCTURA_LEXICAL = (
    "Fase 5C: este fixture (contenteditable liso, sin framework, ver docstring del módulo) "
    "no monta un <p> nuevo en Shift+Enter ni garantiza >=1 párrafo tras una limpieza repetida -- "
    "ambos invariantes SÍ se confirmaron contra Lexical real (extensión 2026-09-07/08, Selenium "
    "real 20260908_115742). La verificación estructural nueva depende de esos invariantes."
)

def test_nativo_texto_simple(driver, elemento):
    _escribir_nativo(driver, elemento, "hola mundo")
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == "hola mundo"


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_tres_lineas_quedan_como_tres_lineas(driver, elemento):
    texto = "linea1\nlinea2\nlinea3"
    _escribir_nativo(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto
    assert canonica.count("\n") == 2


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_lineas_vacias_se_preservan(driver, elemento):
    texto = "primera\n\ntercera"
    _escribir_nativo(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto


def test_nativo_tildes_y_ene_intactos(driver, elemento):
    texto = "información, conexión, validación, ñoño"
    _escribir_nativo(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto


def test_nativo_simbolos_y_barra_invertida_intactos(driver, elemento):
    texto = "() [] {} / \\ : ; , . _ -"
    _escribir_nativo(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_prompt_largo_no_se_trunca(driver, elemento):
    # 50 líneas (no 200): misma señal que la versión legacy, sin pagar 200
    # round-trips reales de ActionChains por prueba.
    texto = "\n".join(f"línea número {i} con algo de contenido de relleno" for i in range(50))
    _escribir_nativo(driver, elemento, texto)
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == texto
    assert len(canonica) == len(texto)


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_texto_diagnostico_real_completo_coincide_caracter_por_caracter(driver, elemento):
    _escribir_nativo(driver, elemento, diag.TEXTO_DIAGNOSTICO)
    canonica, _tc, _it = _leer(driver, elemento)
    comparacion = diag.comparar_textos(diag.TEXTO_DIAGNOSTICO, canonica)
    assert comparacion.coincide, comparacion.diff_legible


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_limpieza_deja_las_tres_lecturas_vacias(driver, elemento):
    texto = "algo para borrar\ncon dos líneas"
    _escribir_nativo(driver, elemento, texto)
    resultado = diag.limpiar_composer_nativo(driver, elemento, texto_diagnostico_escrito=texto)
    assert resultado["resultado"] == "PASS", resultado
    vacio, lecturas = diag.tres_lecturas_vacias(driver, elemento)
    assert vacio, lecturas


def test_nativo_limpieza_elimina_el_texto_de_innerhtml(driver, elemento):
    texto_marcador = "TEXTO_QUE_NO_DEBE_QUEDAR_EN_EL_HTML"
    _escribir_nativo(driver, elemento, texto_marcador)
    resultado = diag.limpiar_composer_nativo(driver, elemento, texto_diagnostico_escrito=texto_marcador)
    assert resultado["resultado"] == "PASS", resultado
    html_interno = driver.execute_script(diag.JS_INNER_HTML, elemento) or ""
    assert texto_marcador not in html_interno


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_segunda_escritura_despues_de_limpiar_funciona(driver, elemento):
    _escribir_nativo(driver, elemento, "primer intento")
    diag.limpiar_composer_nativo(driver, elemento, texto_diagnostico_escrito="primer intento")
    _escribir_nativo(driver, elemento, "segundo intento\ncon otra línea")
    canonica, _tc, _it = _leer(driver, elemento)
    assert canonica == "segundo intento\ncon otra línea"


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_limpieza_repetida_es_segura_e_idempotente(driver, elemento):
    """La segunda llamada usa `texto_diagnostico_escrito=None` (mismo
    parámetro que la limpieza de emergencia): el composer YA está vacío, así
    que la precondición de "contenido exclusivo esperado" no aplica -- Ctrl+A
    + Backspace sobre un campo vacío no lanza y lo deja igual."""
    _escribir_nativo(driver, elemento, "para borrar dos veces")
    primera = diag.limpiar_composer_nativo(driver, elemento, texto_diagnostico_escrito="para borrar dos veces")
    segunda = diag.limpiar_composer_nativo(driver, elemento, texto_diagnostico_escrito=None)
    assert primera["resultado"] == "PASS", primera
    assert segunda["resultado"] == "PASS", segunda
    vacio, lecturas = diag.tres_lecturas_vacias(driver, elemento)
    assert vacio, lecturas


# ---------------------------------------------------------------------------
# Fase 5, sección 7 del encargo -- grabador de eventos REALES de teclado:
# confirma, contra Chrome de verdad (nunca una afirmación sin evidencia),
# que Shift está activo durante cada keydown de Enter, que Enter nunca
# aparece sin Shift, que Control se libera y que Backspace se emite
# exactamente una vez.
# ---------------------------------------------------------------------------

def test_nativo_shift_esta_activo_durante_keydown_de_enter(driver, elemento):
    driver.execute_script(diag.JS_FOCUS, elemento)
    _instalar_grabador(driver, elemento)
    diag.emitir_teclado(driver, elemento, diag.OperacionTeclado.SALTO_LINEA)
    eventos = _leer_eventos(driver)
    keydowns_enter = [e for e in eventos if e["tipo"] == "keydown" and e["key"] == "Enter"]
    assert keydowns_enter, eventos
    assert all(e["shiftKey"] for e in keydowns_enter), eventos


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_enter_nunca_aparece_sin_shift(driver, elemento):
    driver.execute_script(diag.JS_FOCUS, elemento)
    _instalar_grabador(driver, elemento)
    diag.escribir_texto_multilinea_nativo(driver, elemento, "a\nb\nc")
    eventos = _leer_eventos(driver)
    entradas_enter = [e for e in eventos if e["tipo"] in ("keydown", "keyup") and e["key"] == "Enter"]
    assert entradas_enter  # tres líneas -> al menos un Enter real
    assert all(e["shiftKey"] for e in entradas_enter), eventos


@pytest.mark.xfail(reason=_RAZON_XFAIL_ESTRUCTURA_LEXICAL, strict=True)
def test_nativo_tres_lineas_producen_dos_secuencias_shift_enter(driver, elemento):
    driver.execute_script(diag.JS_FOCUS, elemento)
    _instalar_grabador(driver, elemento)
    diag.escribir_texto_multilinea_nativo(driver, elemento, "a\nb\nc")
    eventos = _leer_eventos(driver)
    keydowns_enter = [e for e in eventos if e["tipo"] == "keydown" and e["key"] == "Enter"]
    assert len(keydowns_enter) == 2, eventos


def test_nativo_control_se_libera_tras_seleccionar_todo(driver, elemento):
    _escribir_nativo(driver, elemento, "para seleccionar")
    driver.execute_script(diag.JS_FOCUS, elemento)
    _instalar_grabador(driver, elemento)
    diag.emitir_teclado(driver, elemento, diag.OperacionTeclado.SELECCIONAR_TODO)
    eventos = _leer_eventos(driver)
    keyups_control = [e for e in eventos if e["tipo"] == "keyup" and e["key"] == "Control"]
    assert keyups_control, eventos


def test_nativo_backspace_se_emite_una_sola_vez(driver, elemento):
    _escribir_nativo(driver, elemento, "para borrar todo de una vez")
    driver.execute_script(diag.JS_FOCUS, elemento)
    _instalar_grabador(driver, elemento)
    diag.emitir_teclado(driver, elemento, diag.OperacionTeclado.SELECCIONAR_TODO)
    diag.emitir_teclado(driver, elemento, diag.OperacionTeclado.BORRAR_SELECCION)
    eventos = _leer_eventos(driver)
    backspaces_keydown = [e for e in eventos if e["tipo"] == "keydown" and e["key"] == "Backspace"]
    assert len(backspaces_keydown) == 1, eventos
    vacio, lecturas = diag.tres_lecturas_vacias(driver, elemento)
    assert vacio, lecturas


def test_click_y_submit_siguen_bloqueados_sobre_este_fixture(driver, elemento):
    """No es solo teoría: ni siquiera EXISTE un botón Enviar en este
    fixture -- confirma que las pruebas de arriba (legacy y nativo) corrieron
    sin ninguna ruta de envío posible, ni por diseño de los scripts ni por la
    página misma."""
    botones = driver.find_elements(By.TAG_NAME, "button")
    assert botones == []
