"""Pruebas del script temporal de inspección/limpieza condicional del
composer residual (Fase 4B). Nunca abre un navegador real: reutiliza el
mismo `_FakeDriver`/`_FakeElemento` en memoria de
`test_diagnostico_composer_copilot.py` (mismo patrón, sin duplicar la clase)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from selenium.common.exceptions import SessionNotCreatedException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import diagnostico_composer_copilot as diag  # noqa: E402
import inspeccionar_composer_residual as insp  # noqa: E402
from test_diagnostico_composer_copilot import _FakeDriver, _crear_settings  # noqa: E402

_SCRIPT_SOURCE = Path(insp.__file__).read_text(encoding="utf-8")
_CODIGO_SIN_DOCS_NI_COMENTARIOS = re.sub(
    r"#.*", "", re.sub(r'"""[\s\S]*?"""', "", _SCRIPT_SOURCE)
)


# ---------------------------------------------------------------------------
# Ausencia de rutas de envío -- mismo criterio que el diagnóstico principal.
# ---------------------------------------------------------------------------

def test_nunca_referencia_boton_enviar_ni_click_ni_submit():
    assert "BOTON_ENVIAR" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert ".click(" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert ".submit(" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "Keys" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "ActionChains" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS


def test_nunca_importa_ni_llama_funciones_de_envio_o_cola():
    prohibidas = (
        "iniciar_envio", "_procesar_envio_inicial", "procesar_siguiente_de_cola",
        "enviar_respuesta_auditoria", "enviar_prompt", "history_db",
        "INPUT_ARCHIVO_ADJUNTO", "chip_adjunto_por_nombre",
    )
    for nombre in prohibidas:
        assert nombre not in _CODIGO_SIN_DOCS_NI_COMENTARIOS, f"{nombre} no debería aparecer en el código"


def test_nunca_usa_selectall_ni_delete():
    assert "selectAll" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "execCommand('delete'" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS


def test_confirmar_inspeccion_no_es_configurable_de_otra_forma():
    assert "--confirmar-solo-escritura" not in _SCRIPT_SOURCE  # no reutiliza el flag del diagnóstico por error


# ---------------------------------------------------------------------------
# Clasificación pura -- sin navegador.
# ---------------------------------------------------------------------------

def test_clasifica_vacio():
    lecturas = {"selenium_text": "", "text_content": "", "inner_text": ""}
    assert insp.clasificar_composer(lecturas, 0, False) == insp.CLASIF_VACIO


def test_clasifica_residual_exacto():
    lecturas = {
        "selenium_text": diag.TEXTO_DIAGNOSTICO,
        "text_content": diag.TEXTO_DIAGNOSTICO,
        "inner_text": diag.TEXTO_DIAGNOSTICO,
    }
    assert insp.clasificar_composer(lecturas, 0, False) == insp.CLASIF_RESIDUAL


def test_clasifica_residual_con_diferencia_estructural_de_espacios():
    """`textContent` con saltos de línea reemplazados por espacios (mismo
    contenido, sin pérdida) sigue siendo RESIDUAL -- igual criterio que
    `clasificar_lectura` del diagnóstico."""
    lecturas = {
        "selenium_text": diag.TEXTO_DIAGNOSTICO,
        "text_content": diag.TEXTO_DIAGNOSTICO.replace("\n", " "),
        "inner_text": diag.TEXTO_DIAGNOSTICO,
    }
    assert insp.clasificar_composer(lecturas, 0, False) == insp.CLASIF_RESIDUAL


def test_clasifica_no_autorizado_texto_distinto():
    lecturas = {"selenium_text": "otra cosa", "text_content": "otra cosa", "inner_text": "otra cosa"}
    assert insp.clasificar_composer(lecturas, 0, False) == insp.CLASIF_NO_AUTORIZADO


def test_clasifica_no_autorizado_coincidencia_parcial():
    lecturas = {
        "selenium_text": diag.TEXTO_DIAGNOSTICO + " y algo más",
        "text_content": diag.TEXTO_DIAGNOSTICO + " y algo más",
        "inner_text": diag.TEXTO_DIAGNOSTICO + " y algo más",
    }
    assert insp.clasificar_composer(lecturas, 0, False) == insp.CLASIF_NO_AUTORIZADO


def test_clasifica_no_autorizado_si_hay_adjuntos_aunque_este_vacio():
    lecturas = {"selenium_text": "", "text_content": "", "inner_text": ""}
    assert insp.clasificar_composer(lecturas, 1, False) == insp.CLASIF_NO_AUTORIZADO


def test_clasifica_no_autorizado_si_hay_carga_en_progreso_aunque_texto_coincida():
    lecturas = {
        "selenium_text": diag.TEXTO_DIAGNOSTICO,
        "text_content": diag.TEXTO_DIAGNOSTICO,
        "inner_text": diag.TEXTO_DIAGNOSTICO,
    }
    assert insp.clasificar_composer(lecturas, 0, True) == insp.CLASIF_NO_AUTORIZADO


# ---------------------------------------------------------------------------
# End-to-end con _FakeDriver -- nunca Selenium ni Chrome real.
# ---------------------------------------------------------------------------

def _correr(monkeypatch, tmp_path, fake) -> dict:
    settings = _crear_settings(tmp_path)
    monkeypatch.setattr(insp.webdriver, "Chrome", lambda options=None: fake)
    monkeypatch.setattr(insp, "get_settings", lambda: settings)
    carpeta = tmp_path / "artefactos"
    carpeta.mkdir()
    logger = diag.preparar_log(carpeta / "inspeccion.log")
    return insp.ejecutar_inspeccion(settings, carpeta, logger)


def test_composer_vacio_no_intenta_limpiar(monkeypatch, tmp_path):
    fake = _FakeDriver()  # elemento.texto == "" por defecto
    resultado = _correr(monkeypatch, tmp_path, fake)

    assert resultado["resultado_final"] == insp.RESULTADO_VACIO
    assert diag.JS_SELECCIONAR_CONTENIDO not in fake.script_calls  # nunca se intentó limpiar
    assert diag.JS_FOCUS not in fake.script_calls  # nunca se enfocó (nada que limpiar)


def test_composer_con_residuo_exacto_se_limpia(monkeypatch, tmp_path):
    fake = _FakeDriver()
    fake.elemento.texto = diag.TEXTO_DIAGNOSTICO
    resultado = _correr(monkeypatch, tmp_path, fake)

    assert resultado["clasificacion"] == insp.CLASIF_RESIDUAL
    assert resultado["resultado_final"] == insp.RESULTADO_LIMPIEZA_OK
    assert fake.elemento.texto == ""  # el fake sí lo vació de verdad
    assert diag.JS_SELECCIONAR_CONTENIDO in fake.script_calls


def test_composer_con_contenido_no_autorizado_nunca_se_toca(monkeypatch, tmp_path):
    fake = _FakeDriver()
    fake.elemento.texto = "esto no es el residuo autorizado"
    resultado = _correr(monkeypatch, tmp_path, fake)

    assert resultado["resultado_final"] == insp.RESULTADO_NO_AUTORIZADO
    assert "esto no es el residuo" not in str(resultado)  # nunca el texto en claro, solo hash/longitud
    assert diag.JS_FOCUS not in fake.script_calls  # nunca se enfocó
    assert diag.JS_SELECCIONAR_CONTENIDO not in fake.script_calls  # nunca se intentó limpiar
    assert fake.elemento.texto == "esto no es el residuo autorizado"  # intacto


def test_limpieza_fallida_produce_cleanup_critical_fail(monkeypatch, tmp_path):
    fake = _FakeDriver(limpieza_incompleta=True)
    fake.elemento.texto = diag.TEXTO_DIAGNOSTICO
    resultado = _correr(monkeypatch, tmp_path, fake)

    assert resultado["resultado_final"] == insp.RESULTADO_CLEANUP_FAIL


def test_conversacion_cambiada_gana_sobre_un_composer_bien_limpiado(monkeypatch, tmp_path):
    """Nunca se confía solo en el estado del composer -- si la conversación
    cambió durante la inspección, el resultado final lo refleja igual."""
    fake = _FakeDriver(conteo_usuario_cambia=True)  # composer vacío, pero la conversación "cambia"
    resultado = _correr(monkeypatch, tmp_path, fake)

    assert resultado["resultado_final"] == insp.RESULTADO_CONVERSACION_CAMBIO


def test_perfil_en_uso_aborta_limpio(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    carpeta = tmp_path / "artefactos"
    carpeta.mkdir()
    logger = diag.preparar_log(carpeta / "inspeccion.log")

    def _perfil_ocupado(options=None):
        raise SessionNotCreatedException("session not created: Chrome failed to start: crashed.")

    monkeypatch.setattr(insp.webdriver, "Chrome", _perfil_ocupado)

    resultado = insp.ejecutar_inspeccion(settings, carpeta, logger)
    assert resultado["resultado_final"] == insp.RESULTADO_PERFIL_EN_USO


def test_candado_ocupado_no_abre_chrome(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    monkeypatch.setattr(insp, "get_settings", lambda: settings)
    monkeypatch.setattr(
        insp.webdriver, "Chrome",
        lambda options=None: (_ for _ in ()).throw(AssertionError("no debía abrir Chrome con el candado ocupado")),
    )

    lock_path = diag.copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with diag.copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        codigo = insp.main(["--confirmar-inspeccion", "--carpeta-salida", str(tmp_path / "salida")])

    assert codigo == 1


def test_sin_confirmacion_no_abre_navegador(monkeypatch, tmp_path):
    def _explota(*a, **k):
        raise AssertionError("no debía abrir Chrome sin --confirmar-inspeccion")

    monkeypatch.setattr(insp.webdriver, "Chrome", _explota)
    monkeypatch.setattr(insp, "get_settings", lambda: (_ for _ in ()).throw(AssertionError("no debía leer settings")))

    codigo = insp.main([])
    assert codigo == 0


def test_candado_se_libera_tras_correr(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver()
    monkeypatch.setattr(insp.webdriver, "Chrome", lambda options=None: fake)
    monkeypatch.setattr(insp, "get_settings", lambda: settings)

    codigo = insp.main(["--confirmar-inspeccion", "--carpeta-salida", str(tmp_path / "salida")])

    assert codigo == 0
    assert fake.veces_quit_llamado == 1
    lock_path = diag.copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with diag.copilot_process_lock.adquirir(lock_path, proposito="verificacion_test", timeout_seconds=1.0):
        pass  # si esto no lanza, el candado quedó libre


def test_resultado_no_autorizado_bloquea_continuar(monkeypatch, tmp_path):
    fake = _FakeDriver()
    fake.elemento.texto = "contenido ajeno"
    monkeypatch.setattr(insp.webdriver, "Chrome", lambda options=None: fake)
    monkeypatch.setattr(insp, "get_settings", lambda: _crear_settings(tmp_path))

    codigo = insp.main(["--confirmar-inspeccion", "--carpeta-salida", str(tmp_path / "salida")])
    assert codigo == 1  # nunca autoriza continuar con la tercera ejecución
