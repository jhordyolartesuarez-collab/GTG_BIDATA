"""Pruebas del diagnóstico manual y aislado del composer de Copilot
(FASE 2 y revisión de seguridad FASE 2B).

Nunca abre un navegador real: usan un `_FakeDriver`/`_FakeElemento` en
memoria (mismo patrón que `test_copilot_selectors_adjuntos.py`) o comprueban
el código fuente del script por texto, nunca Selenium real.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.keys import Keys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import diagnostico_composer_copilot as diag  # noqa: E402

from app.core.config import Settings  # noqa: E402

_SCRIPT_SOURCE = Path(diag.__file__).read_text(encoding="utf-8")
#: Código real, sin docstrings ni comentarios -- el docstring del módulo
#: EXPLICA las prohibiciones citando sus propios nombres ("nunca busca
#: BOTON_ENVIAR", "nunca driver.page_source"), así que una búsqueda de texto
#: sobre el archivo completo daría falsos positivos ahí. Esta variable es la
#: que usan las pruebas que exigen AUSENCIA real en el código ejecutable.
_CODIGO_SIN_DOCS_NI_COMENTARIOS = re.sub(
    r"#.*", "", re.sub(r'"""[\s\S]*?"""', "", _SCRIPT_SOURCE)
)
_ARBOL_SCRIPT = ast.parse(_SCRIPT_SOURCE, filename=diag.__file__)


def _funciones_que_referencian_atributo(modulo: str, atributo: str) -> list[str]:
    """Fase 5, sección 9 del encargo (análisis estático): recorre el AST
    real del script y devuelve, en orden, el nombre de la función que
    contiene cada aparición de `modulo.atributo` (ej. `Keys.ENTER`) --
    nunca una búsqueda de texto/regex, que no puede distinguir "dentro de
    qué función" quedó cada aparición ni diferenciar código de un string
    que por casualidad contenga las mismas palabras."""
    hallazgos: list[str] = []

    class _Visitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self._pila_funciones: list[str] = []

        def visit_FunctionDef(self, nodo: ast.FunctionDef) -> None:
            self._pila_funciones.append(nodo.name)
            self.generic_visit(nodo)
            self._pila_funciones.pop()

        def visit_Attribute(self, nodo: ast.Attribute) -> None:
            if (
                nodo.attr == atributo
                and isinstance(nodo.value, ast.Name)
                and nodo.value.id == modulo
            ):
                hallazgos.append(self._pila_funciones[-1] if self._pila_funciones else "<módulo>")
            self.generic_visit(nodo)

    _Visitor().visit(_ARBOL_SCRIPT)
    return hallazgos


# ---------------------------------------------------------------------------
# Fakes -- sin Selenium ni Chrome real. El fake despacha por IGUALDAD EXACTA
# contra las constantes JS_* del módulo (no por subcadena): así cualquier
# script que no sea uno de los doce permitidos ni siquiera llega acá, porque
# `_DriverInstrumentado` ya lo bloqueó antes.
# ---------------------------------------------------------------------------

class _FakeElemento:
    def __init__(self) -> None:
        #: Fase 5C -- Lexical real modela cada línea como su PROPIO párrafo
        #: (`<p>`), nunca un string plano con `\n` embebido -- el fake ahora
        #: hace lo mismo. Siempre al menos un párrafo (un composer vacío es
        #: un único `<p>` vacío, nunca cero párrafos). `.texto`/`.text`
        #: siguen existiendo como propiedad DERIVADA (unidos por `\n`, igual
        #: que antes) para no romper los asserts existentes que comparan la
        #: vista aplanada -- la fuente de verdad ahora es `_parrafos`.
        self._parrafos: list[str] = [""]
        #: Fase 5 -- referencia de vuelta a su `_FakeDriver` dueño (asignada
        #: por `_FakeDriver.__init__`), para que `send_keys` pueda aplicar
        #: la misma inyección de fallos/deriva de URL que antes vivía en
        #: `execute_script(JS_ESCRIBIR, ...)` -- el mecanismo nativo ya no
        #: pasa por ahí para escribir.
        self.driver: Optional["_FakeDriver"] = None
        #: Fase 5 -- estado de selección simulado, mutado por
        #: `_FakeActionChains` (Ctrl+A la prende, un Backspace la consume).
        self._seleccion_completa = False

    @property
    def texto(self) -> str:
        return "\n".join(self._parrafos)

    @texto.setter
    def texto(self, valor: str) -> None:
        self._parrafos = valor.split("\n")  # "".split("\n") == [""] -- siempre al menos un párrafo

    @property
    def text(self) -> str:
        return self.texto

    def is_displayed(self) -> bool:
        return True

    def is_enabled(self) -> bool:
        return True

    def get_attribute(self, nombre: str):
        return None

    def click(self):  # pragma: no cover -- nunca debe llamarse
        raise AssertionError("click() nunca debe llamarse en el diagnóstico")

    def submit(self):  # pragma: no cover -- nunca debe llamarse
        raise AssertionError("submit() nunca debe llamarse en el diagnóstico")

    def send_keys(self, texto: str) -> None:
        """Fase 5 -- `OperacionTeclado.TEXTO` real (`WebElement.send_keys`).
        Reproduce, para un segmento SIN `\\r`/`\\n` (`emitir_teclado` ya lo
        garantiza), la misma inyección de fallos/deriva de URL que el fake
        ofrecía para el mecanismo `execCommand` -- para que los tests
        existentes de manejo de excepciones sigan probando lo mismo con el
        mecanismo nuevo."""
        driver = self.driver
        if driver is not None:
            driver._intento_escritura = True  # se marca ANTES de poder fallar, a propósito
            if texto != "":
                driver._llamadas_escribir_no_vacio += 1
                if driver.fallar_en_insertText and driver._llamadas_escribir_no_vacio == 1:
                    raise RuntimeError("fallo simulado en send_keys (línea 1)")
                if driver.fallar_en_insertText_en_llamada == driver._llamadas_escribir_no_vacio:
                    raise RuntimeError(
                        f"fallo simulado en send_keys (línea {driver._llamadas_escribir_no_vacio})"
                    )
        self.texto += texto
        if driver is not None and texto != "" and driver.url_cambia:
            driver._url = "https://m365.cloud.microsoft/chat/conversation/otra"


class _FakeActionChains:
    """Fase 5 -- test double de `selenium.webdriver.common.action_chains
    .ActionChains`, para probar SIN Selenium/Chrome real el orden exacto de
    key_down/send_keys/key_up del envoltorio de teclado nativo y su efecto
    sobre `_FakeElemento`. `SECUENCIA_GLOBAL` registra cada operación en el
    orden real en que `perform()` la aplicó -- compartida entre instancias,
    para poder afirmar sobre secuencias que cruzan varias llamadas
    (ej. "el orden global nunca tiene ENTER sin SHIFT antes")."""

    SECUENCIA_GLOBAL: list[tuple[str, Any]] = []
    #: Contador mutable a nivel de clase: si es > 0, el PRÓXIMO `perform()`
    #: falla (una sola vez, se autodecrementa) -- para probar liberación de
    #: modificadores en el `finally` del llamador sin Selenium real.
    FALLOS_PENDIENTES_EN_PERFORM = [0]

    def __init__(self, driver) -> None:
        self._driver = driver
        self._ops: list[tuple[str, Any]] = []

    def key_down(self, tecla):
        self._ops.append(("key_down", tecla))
        return self

    def send_keys(self, *teclas):
        self._ops.append(("send_keys", teclas))
        return self

    def key_up(self, tecla):
        self._ops.append(("key_up", tecla))
        return self

    def perform(self) -> None:
        if _FakeActionChains.FALLOS_PENDIENTES_EN_PERFORM[0] > 0:
            _FakeActionChains.FALLOS_PENDIENTES_EN_PERFORM[0] -= 1
            raise RuntimeError("fallo simulado en ActionChains.perform()")
        elemento = self._driver.elemento
        limpieza_incompleta = bool(getattr(self._driver, "limpieza_incompleta", False))
        control_activo = False
        for op, valor in self._ops:
            _FakeActionChains.SECUENCIA_GLOBAL.append((op, valor))
            if op == "key_down" and valor == Keys.CONTROL:
                control_activo = True
            elif op == "key_up" and valor == Keys.CONTROL:
                control_activo = False
            elif op == "send_keys":
                for tecla in valor:
                    if tecla == Keys.ENTER:
                        elemento.texto += "\n"
                    elif tecla == Keys.BACKSPACE:
                        if not limpieza_incompleta:
                            if elemento._seleccion_completa:
                                elemento.texto = ""
                            else:
                                elemento.texto = elemento.texto[:-1]
                        elemento._seleccion_completa = False
                    elif tecla == "a" and control_activo:
                        elemento._seleccion_completa = True
        self._ops = []


@pytest.fixture(autouse=True)
def _teclado_nativo_fake(monkeypatch):
    """Fase 5 -- TODOS los tests de este archivo corren contra
    `_FakeActionChains` en vez del `ActionChains` real de Selenium (mismo
    patrón que ya usan `_FakeDriver`/`_FakeElemento`: nunca Chrome real
    acá). Resetea el registro global antes de cada test."""
    _FakeActionChains.SECUENCIA_GLOBAL = []
    _FakeActionChains.FALLOS_PENDIENTES_EN_PERFORM = [0]
    monkeypatch.setattr(diag, "ActionChains", _FakeActionChains)
    yield


class _FakeDriver:
    def __init__(
        self, texto_tras_escribir: str = "", url_cambia: bool = False,
        limpieza_incompleta: bool = False, fallar_en_insertText: bool = False,
        deriva_url_tras_excepcion: bool = False, conteo_usuario_cambia: bool = False,
        texto_ultimo_usuario: str = "mensaje-previo-no-sensible", fallar_en_quit: bool = False,
        cantidad_adjuntos: int = 0, carga_adjunto_en_progreso: bool = False,
        hay_alerta_con_texto: bool = False, hay_modal_abierto: bool = False,
        generando_respuesta: bool = False, url_forzada: Optional[str] = None,
        document_ready_incompleto: bool = False, cambia_window_handle_tras_n_lecturas: Optional[int] = None,
        fallar_en_insertText_en_llamada: Optional[int] = None,
        simular_marcador_lexical: bool = False, boton_enviar_atascado: bool = False,
    ) -> None:
        self.elemento = _FakeElemento()
        self.elemento.driver = self
        self.url_forzada = url_forzada
        self._url = url_forzada if url_forzada is not None else "https://m365.cloud.microsoft/chat"
        self.texto_tras_escribir = texto_tras_escribir
        # Fase 3B.1: por defecto ya "estable" (host permitido, listo, misma
        # ventana) para que los fakes existentes -- que no simulan ninguna
        # redirección SSO -- sigan pasando `esperar_host_estable` casi de
        # inmediato, sin tener que tocar cada test uno por uno.
        self.document_ready_incompleto = document_ready_incompleto
        self.cambia_window_handle_tras_n_lecturas = cambia_window_handle_tras_n_lecturas
        self._window_handle = "window-1"
        self._lecturas_window_handle = 0
        self.url_cambia = url_cambia
        self.limpieza_incompleta = limpieza_incompleta
        self.fallar_en_insertText = fallar_en_insertText
        self.deriva_url_tras_excepcion = deriva_url_tras_excepcion
        self.conteo_usuario_cambia = conteo_usuario_cambia
        self.fallar_en_quit = fallar_en_quit
        self.veces_quit_llamado = 0
        self.cantidad_adjuntos = cantidad_adjuntos
        self.carga_adjunto_en_progreso = carga_adjunto_en_progreso
        self.hay_alerta_con_texto = hay_alerta_con_texto
        self.hay_modal_abierto = hay_modal_abierto
        self.generando_respuesta = generando_respuesta
        self.texto_ultimo_usuario = texto_ultimo_usuario
        self.fallar_en_insertText_en_llamada = fallar_en_insertText_en_llamada
        #: Fase 5C -- si está prendido, `JS_LEER_PARRAFOS` agrega el
        #: marcador interno de Lexical (U+200C, el mismo observado en la
        #: corrida real `20260908_115742`) al final de cada párrafo NO
        #: vacío -- para reproducir, sin Selenium/Copilot real, el patrón
        #: exacto que producía el falso negativo de la verificación
        #: aplanada. Nunca afecta `_parrafos`/`.texto` (la fuente de verdad
        #: sigue limpia): el marcador solo aparece en la LECTURA
        #: estructural, igual que en el DOM real (Lexical lo agrega a la
        #: lectura, no es algo que el usuario haya tecleado).
        self.simular_marcador_lexical = simular_marcador_lexical
        #: Fase 5C -- si está prendido, `JS_ESTADO_CONTROL_ENVIO` reporta el
        #: botón como presente y HABILITADO sin importar el contenido real
        #: -- para probar que `limpiar_composer_nativo` lo trata como
        #: `CLEANUP_CRITICAL_FAIL` aunque las tres lecturas aplanadas y la
        #: estructura de párrafos ya hayan quedado vacías.
        self.boton_enviar_atascado = boton_enviar_atascado
        self._ya_escribio = False
        self._intento_escritura = False
        self._lecturas_url = 0
        self._llamadas_conteo_usuario = 0
        self._llamadas_escribir_no_vacio = 0
        self.script_calls: list[str] = []

    def get(self, url: str) -> None:
        # `url_forzada` (Fase 3A): simula que la SPA redirige sola a una
        # conversación específica al cargar -- `driver.get()` real no podría
        # evitar eso, así que el fake tampoco debe dejar que `get()` lo pise.
        self._url = self.url_forzada if self.url_forzada is not None else url

    @property
    def current_url(self) -> str:
        self._lecturas_url += 1
        # Fase 3B.1: clave por `_ya_escribio`, no por número de lectura -- la
        # espera de host estable (`esperar_host_estable`) lee `current_url`
        # tantas veces como haga falta ANTES de escribir nada, así que contar
        # lecturas dejó de ser un proxy fiable de "recién después del
        # precheck". El drift debe verse recién cuando la escritura YA
        # ocurrió, para seguir probando específicamente "excepción durante la
        # escritura con URL distinta", no la espera de host ni el precheck.
        if self.deriva_url_tras_excepcion and self._intento_escritura:
            return "https://m365.cloud.microsoft/chat/conversation/otra-inesperada"
        return self._url

    @property
    def current_window_handle(self) -> str:
        self._lecturas_window_handle += 1
        if (
            self.cambia_window_handle_tras_n_lecturas is not None
            and self._lecturas_window_handle > self.cambia_window_handle_tras_n_lecturas
        ):
            return "window-2"
        return self._window_handle

    def find_element(self, by, value):
        return self.elemento

    def execute_script(self, script: str, *args):
        self.script_calls.append(script)
        if script == diag.JS_READY_STATE:
            return "loading" if self.document_ready_incompleto else "complete"
        if script == diag.JS_FOCUS:
            return None
        if script == diag.JS_ACTIVE_ELEMENT:
            return True
        if script == diag.JS_SELECCIONAR_CONTENIDO:
            return True
        if script == diag.JS_INSERTAR_PARRAFO:
            return True
        if script == diag.JS_ESCRIBIR:
            texto_arg = args[1] if len(args) > 1 else ""
            if texto_arg == "":
                # Fase 4: limpieza vía insertText('') tras selección explícita
                # -- reemplaza al viejo JS_LIMPIAR (selectAll+delete).
                # `limpieza_incompleta` simula el fallo real (execCommand
                # "dice" que funcionó pero no vació) sin importar si ESTE
                # fake escribió el texto o si ya estaba ahí de antes (Fase 4B:
                # inspección de un residuo preexistente, nunca escrito por el
                # propio fake) -- de ahí que ya no dependa de `_ya_escribio`.
                if self.limpieza_incompleta:
                    return True  # execCommand "dice" que funcionó, pero el campo no quedó vacío
                self.elemento.texto = ""
                return True
            self._llamadas_escribir_no_vacio += 1
            self._intento_escritura = True  # se marca ANTES de poder fallar, a propósito
            if self.fallar_en_insertText and self._llamadas_escribir_no_vacio == 1:
                raise RuntimeError("fallo simulado en insertText")
            if self.fallar_en_insertText_en_llamada == self._llamadas_escribir_no_vacio:
                raise RuntimeError(f"fallo simulado en insertText (línea {self._llamadas_escribir_no_vacio})")
            self.elemento.texto = self.texto_tras_escribir
            self._ya_escribio = True
            if self.url_cambia:
                self._url = "https://m365.cloud.microsoft/chat/conversation/otra"
            return True
        if script == diag.JS_OUTER_HTML:
            return "<div>fake</div>"
        if script == diag.JS_INNER_HTML:
            return "<div>fake-inner</div>"
        if script == diag.JS_TEXT_CONTENT:
            return self.elemento.texto
        if script == diag.JS_INNER_TEXT:
            return self.elemento.texto
        if script == diag.JS_CHILD_NODES:
            return []
        if script == diag.JS_CONTAR_PARRAFOS:
            return 1  # el fake nunca modela múltiples <p> -- mismo criterio que JS_CHILD_NODES
        if script == diag.JS_CONTAR_NODOS_LEXICAL_TEXT:
            return 1 if self.elemento.texto else 0
        if script == diag.JS_LEER_PARRAFOS:
            marcador = chr(0x200C) if self.simular_marcador_lexical else ""
            return [
                {
                    "etiqueta": "P",
                    "texto_crudo": p + (marcador if p != "" else ""),
                    "outer_html": f"<p>{p}</p>",
                    "nodos_lexical_text": 1 if p else 0,
                }
                for p in self.elemento._parrafos
            ]
        if script == diag.JS_ESTADO_CONTROL_ENVIO:
            if self.boton_enviar_atascado:
                return {"presente": True, "deshabilitado": False}
            tiene_texto = any(p != "" for p in self.elemento._parrafos)
            return {"presente": tiene_texto, "deshabilitado": False}
        if script == diag.JS_CONTAR_USUARIO:
            self._llamadas_conteo_usuario += 1
            if self.conteo_usuario_cambia and self._llamadas_conteo_usuario > 1:
                return 2
            return 1
        if script == diag.JS_CONTAR_COPILOT:
            return 1
        if script == diag.JS_TEXTO_ULTIMO_USUARIO:
            return self.texto_ultimo_usuario
        if script == diag.JS_CONTAR_ADJUNTOS:
            return self.cantidad_adjuntos
        if script == diag.JS_HAY_CARGA_ADJUNTO_EN_PROGRESO:
            return self.carga_adjunto_en_progreso
        if script == diag.JS_HAY_ALERTA_CON_TEXTO:
            return self.hay_alerta_con_texto
        if script == diag.JS_HAY_MODAL_ABIERTO:
            return self.hay_modal_abierto
        if script == diag.JS_GENERANDO_RESPUESTA:
            return self.generando_respuesta
        raise AssertionError(f"script inesperado en el fake (no debería pasar el filtro real): {script!r}")

    def save_screenshot(self, path: str) -> None:
        Path(path).write_bytes(b"")

    def quit(self) -> None:
        self.veces_quit_llamado += 1
        if self.fallar_en_quit:
            raise RuntimeError("fallo simulado en quit()")


def _crear_settings(tmp_path: Path) -> Settings:
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    return Settings(
        EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest-pepper", COPILOT_CHROME_PROFILE_DIR=tmp_path / "perfil_copilot",
        LOCK_DIR=tmp_path / "locks",
        # Corto a propósito: ningún test real depende del valor productivo
        # (30s) -- los que SÍ ejercitan el reintento de `localizar_instrumentado`
        # (ej. "no se encontró el composer") no deben tardar 30s de verdad.
        COPILOT_LOAD_TIMEOUT_SECONDS=0.2,
        # Fase 3B.1: idem -- el valor productivo (1.0s) haría que cada test
        # end-to-end tardara al menos un segundo extra en `esperar_host_estable`.
        COPILOT_URL_ESTABILIDAD_SEGUNDOS=0.03,
    )


def _crear_db_minima(path: Path, filas: tuple[dict, ...] = ()) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE togroup_batch_items (batch_id TEXT, codigo_ingresado TEXT, "
        "estado TEXT NOT NULL, copilot_intentos INTEGER NOT NULL DEFAULT 0, "
        "copilot_execution_token TEXT, copilot_queue_enabled INTEGER NOT NULL DEFAULT 0, "
        "copilot_queued_at TEXT, copilot_chat_url TEXT, copilot_error TEXT, "
        "pregunta_auditoria TEXT, respuesta_auditoria TEXT, "
        "actualizado_at TEXT NOT NULL, "
        "PRIMARY KEY (batch_id, codigo_ingresado))"
    )
    for i, fila in enumerate(filas):
        conn.execute(
            "INSERT INTO togroup_batch_items (batch_id, codigo_ingresado, estado, "
            "copilot_intentos, copilot_execution_token, copilot_queue_enabled, copilot_queued_at, "
            "copilot_chat_url, copilot_error, pregunta_auditoria, respuesta_auditoria, actualizado_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                fila.get("batch_id", "b1"), fila.get("codigo_ingresado", f"c{i}"), fila["estado"],
                fila.get("copilot_intentos", 0), fila.get("copilot_execution_token"),
                fila.get("copilot_queue_enabled", 0), fila.get("copilot_queued_at"),
                fila.get("copilot_chat_url"), fila.get("copilot_error"),
                fila.get("pregunta_auditoria"), fila.get("respuesta_auditoria"),
                fila.get("actualizado_at", "2026-09-05T00:00:00"),
            ),
        )
    conn.commit()
    conn.close()


def _preparar_huella_y_carpeta(tmp_path, settings):
    if not settings.META_DB_PATH.exists():
        _crear_db_minima(settings.META_DB_PATH)
    carpeta = tmp_path / "artefactos"
    carpeta.mkdir(exist_ok=True)
    logger = diag.preparar_log(carpeta / "diagnostico.log")
    conn = diag.conexion_solo_lectura(settings.META_DB_PATH)
    huella_antes = diag.calcular_huella_bd(conn)
    conn.close()
    return huella_antes, carpeta, logger


# ---------------------------------------------------------------------------
# 1. Sin --confirmar-solo-escritura no se interactúa con el navegador.
# ---------------------------------------------------------------------------

def test_sin_confirmacion_no_toca_el_navegador(monkeypatch, tmp_path, capsys):
    def _explota_chrome(*a, **k):
        raise AssertionError("no debía intentar abrir Chrome sin --confirmar-solo-escritura")

    def _explota_settings():
        raise AssertionError("no debía leer configuración sin --confirmar-solo-escritura")

    monkeypatch.setattr(diag.webdriver, "Chrome", _explota_chrome)
    monkeypatch.setattr(diag, "get_settings", _explota_settings)

    codigo = diag.main([])

    assert codigo == 0
    salida = capsys.readouterr().out
    assert "Etapas" in salida
    assert list(tmp_path.iterdir()) == []  # no se creó ninguna carpeta de artefactos


# ---------------------------------------------------------------------------
# 2-3. Nunca hay ruta ejecutable hacia envío/clic/submit/Enter/adjuntos.
# ---------------------------------------------------------------------------

def test_nunca_referencia_boton_enviar_ni_adjuntos():
    assert "BOTON_ENVIAR" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "INPUT_ARCHIVO_ADJUNTO" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "chip_adjunto_por_nombre" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS


def test_nunca_hace_clic_ni_usa_enter():
    """Fase 5: `Keys`/`ActionChains` SÍ se usan ahora (mecanismo de teclado
    nativo, encargo explícito) -- lo que sigue prohibido sin excepción es
    `.click(`/`.submit(` (ver `_ElementoInstrumentado`, que además los
    bloquea en tiempo de ejecución) y `Keys.RETURN`. `Keys.ENTER` solo
    puede aparecer dentro de `_emitir_salto_linea` -- ver
    `test_analisis_estatico_enter_solo_dentro_de_salto_de_linea`."""
    assert ".click(" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert ".submit(" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "Keys.RETURN" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "BOTON_ENVIAR" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS


def test_nunca_importa_ni_llama_funciones_de_envio():
    prohibidas = (
        "iniciar_envio", "_procesar_envio_inicial", "procesar_siguiente_de_cola",
        "enviar_respuesta_auditoria", "enviar_prompt", "history_db",
    )
    for nombre in prohibidas:
        assert nombre not in _CODIGO_SIN_DOCS_NI_COMENTARIOS, f"{nombre} no debería aparecer en el código"


def test_permitir_envio_no_es_configurable_por_cli():
    assert diag.PERMITIR_ENVIO is False
    lineas_con_constante = [l for l in _SCRIPT_SOURCE.splitlines() if "PERMITIR_ENVIO" in l]
    assert lineas_con_constante  # existe la constante
    assert all("add_argument" not in l for l in lineas_con_constante)
    assert "--permitir-envio" not in _SCRIPT_SOURCE


def test_ningun_script_permitido_contiene_patrones_de_envio():
    """Lista blanca (sección 3, Fase 2B): ninguno de los doce scripts que
    este archivo puede ejecutar de verdad contiene 'click', 'submit',
    'requestSubmit' ni 'dispatchEvent'."""
    prohibidos = ("click", "submit", "requestSubmit", "dispatchEvent")
    for script in diag.SCRIPTS_PERMITIDOS:
        for patron in prohibidos:
            assert patron.lower() not in script.lower(), f"{patron!r} apareció en un script permitido: {script!r}"


def test_elemento_instrumentado_bloquea_click_y_submit():
    """'Cero clics' no es una constante autodeclarada: un `_ElementoInstrumentado`
    lanza y CUENTA cualquier intento real de click()/submit()."""
    contador = {"clics_bloqueados": 0, "submits_bloqueados": 0, "scripts_bloqueados": []}
    envoltorio = diag._ElementoInstrumentado(_FakeElemento(), contador)
    with pytest.raises(RuntimeError):
        envoltorio.click()
    with pytest.raises(RuntimeError):
        envoltorio.submit()
    assert contador["clics_bloqueados"] == 1
    assert contador["submits_bloqueados"] == 1


def test_driver_instrumentado_bloquea_scripts_fuera_de_lista_blanca():
    contador = {"clics_bloqueados": 0, "submits_bloqueados": 0, "scripts_bloqueados": []}
    envoltorio = diag._DriverInstrumentado(None, contador)
    with pytest.raises(RuntimeError):
        envoltorio.execute_script("document.querySelector('button[aria-label=Enviar]').click();")
    assert contador["scripts_bloqueados"] == [
        "document.querySelector('button[aria-label=Enviar]').click();"
    ]


# ---------------------------------------------------------------------------
# 4-6. Diferencias de texto/multilinea/Unicode producen FAIL; clasificación.
# ---------------------------------------------------------------------------

def test_diferencia_de_un_caracter_produce_fail():
    resultado = diag.comparar_textos("hola", "hols")
    assert not resultado.coincide
    assert resultado.indice_primera_diferencia == 3
    assert resultado.caracter_esperado == "a"
    assert resultado.caracter_observado == "s"
    assert resultado.codigo_unicode_esperado == ord("a")
    assert resultado.codigo_unicode_observado == ord("s")


def test_diferencia_de_salto_de_linea_produce_fail():
    etapa = diag.evaluar_multilinea("linea1\nlinea2\nlinea3", "linea1 linea2\nlinea3")
    assert etapa.estado == "FAIL"
    assert etapa.detalle["saltos_esperados"] == 2
    assert etapa.detalle["saltos_observados"] == 1


def test_diferencia_unicode_produce_fail():
    resultado = diag.comparar_textos("información", "informacion")
    assert not resultado.coincide
    assert resultado.caracter_esperado == "ó"
    assert resultado.codigo_unicode_esperado == ord("ó")


def test_clasificar_lectura_categorias():
    assert diag.clasificar_lectura("abc", "abc", "abc", "abc") == "EXACT_MATCH"
    assert diag.clasificar_lectura("a\nb", "a\nb", "a b", "a b") == "DOM_STRUCTURAL_DIFFERENCE"
    assert diag.clasificar_lectura("abc", "abd", "abd", "abd") == "CONTENT_MISMATCH"
    assert diag.clasificar_lectura("abc", "", "", "") == "EMPTY"
    assert diag.clasificar_lectura("abc", None, "abc", "abc") == "UNREADABLE"


# ---------------------------------------------------------------------------
# 7. Un cambio de URL produce FAIL y detiene la interacción.
# ---------------------------------------------------------------------------

def test_cambio_de_url_produce_fail_y_no_intenta_limpiar(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO, url_cambia=True)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["etapas"]["URL_SIN_CAMBIOS"]["estado"] == "FAIL"
    assert resultado["etapas"]["LIMPIEZA_FINAL"]["estado"] == "CRITICAL_FAIL"
    assert resultado["resultado_global"] == "CRITICAL_FAIL"
    # Fase 5: LIMPIEZA_INICIAL ya no emite ningún teclado (solo verifica que
    # PRECHECK ya dejó el composer vacío), y la limpieza FINAL nunca se
    # intenta si la URL cambió durante la escritura -- cero operaciones de
    # Ctrl+A/Backspace en toda la corrida.
    assert all(
        valor not in (Keys.CONTROL, Keys.BACKSPACE)
        for _, valor in _FakeActionChains.SECUENCIA_GLOBAL
    )


# ---------------------------------------------------------------------------
# 8. Fase 3A: la huella de BD se clasifica en CRITICAL_FAIL (columna crítica
# de Copilot cambió), RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY (algo ajeno
# cambió) o PASS (nada cambió) -- nunca un FAIL genérico que mezcle los dos.
# ---------------------------------------------------------------------------

def test_huella_bd_mutacion_critica_produce_critical_fail(tmp_path):
    """Ítem 8 de la Fase 3A: `copilot_intentos` es una columna que SOLO el
    bridge de Copilot escribe -- su cambio es siempre CRITICAL_FAIL."""
    db_path = tmp_path / "meta.sqlite3"
    _crear_db_minima(db_path, filas=({"estado": "ESPERANDO_COPILOT", "codigo_ingresado": "c1"},))
    conn = diag.conexion_solo_lectura(db_path)
    huella_antes = diag.calcular_huella_bd(conn)
    conn.close()

    conn_escritura = sqlite3.connect(db_path)
    conn_escritura.execute(
        "UPDATE togroup_batch_items SET copilot_intentos = 1 WHERE codigo_ingresado = 'c1'"
    )
    conn_escritura.commit()
    conn_escritura.close()

    fake = _FakeDriver()
    logger = diag.preparar_log(tmp_path / "log.txt")
    _etapa_url, etapa_bd, _url_final, _huella_despues = diag._finalizar_url_y_bd(
        fake, fake.current_url, huella_antes, db_path, logger,
    )
    assert etapa_bd.estado == "CRITICAL_FAIL"


def test_huella_bd_mutacion_ajena_produce_run_invalidated(tmp_path):
    """Ítem 9: una fila NUEVA (scraping/`crear_lote`) o un cambio de estado
    no-Copilot (ej. SCRAPEANDO) es ajeno al envío -- nunca CRITICAL_FAIL,
    siempre RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY."""
    db_path = tmp_path / "meta.sqlite3"
    _crear_db_minima(db_path, filas=({"estado": "ESPERANDO_COPILOT", "codigo_ingresado": "c1"},))
    conn = diag.conexion_solo_lectura(db_path)
    huella_antes = diag.calcular_huella_bd(conn)
    conn.close()

    conn_escritura = sqlite3.connect(db_path)
    conn_escritura.execute(
        "INSERT INTO togroup_batch_items (batch_id, codigo_ingresado, estado, actualizado_at) "
        "VALUES ('b1', 'c2', 'SCRAPEANDO', '2026-09-05T00:00:01')"
    )
    conn_escritura.commit()
    conn_escritura.close()

    fake = _FakeDriver()
    logger = diag.preparar_log(tmp_path / "log.txt")
    _etapa_url, etapa_bd, _url_final, _huella_despues = diag._finalizar_url_y_bd(
        fake, fake.current_url, huella_antes, db_path, logger,
    )
    assert etapa_bd.estado == "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY"


def test_huella_bd_sin_cambios_produce_pass(tmp_path):
    """Ítem 10: sin cambios de ningún tipo, PASS."""
    db_path = tmp_path / "meta.sqlite3"
    _crear_db_minima(db_path, filas=({"estado": "ESPERANDO_COPILOT", "codigo_ingresado": "c1"},))
    conn = diag.conexion_solo_lectura(db_path)
    huella_antes = diag.calcular_huella_bd(conn)
    conn.close()

    fake = _FakeDriver()
    logger = diag.preparar_log(tmp_path / "log.txt")
    _etapa_url, etapa_bd, _url_final, _huella_despues = diag._finalizar_url_y_bd(
        fake, fake.current_url, huella_antes, db_path, logger,
    )
    assert etapa_bd.estado == "PASS"


# ---------------------------------------------------------------------------
# 9. Una limpieza final incompleta produce CRITICAL_FAIL (aunque execCommand
#    diga que funcionó -- se exigen las TRES lecturas vacías, nunca solo el
#    valor de retorno de execCommand).
# ---------------------------------------------------------------------------

def test_limpieza_final_incompleta_produce_critical_fail(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO, limpieza_incompleta=True)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["etapas"]["LIMPIEZA_FINAL"]["estado"] == "CRITICAL_FAIL"
    assert resultado["resultado_global"] == "CRITICAL_FAIL"
    assert (carpeta / "03_despues_limpieza.png").exists()
    assert (carpeta / "composer_limpio.html").exists()


def test_tres_lecturas_vacias_detecta_texto_residual():
    fake = _FakeDriver()
    fake.elemento.texto = "todavía queda algo"
    vacio, lecturas = diag.tres_lecturas_vacias(fake, fake.elemento)
    assert not vacio
    assert lecturas["text_content"] == "todavía queda algo"


# ---------------------------------------------------------------------------
# 10. Los artefactos se generan correctamente.
# ---------------------------------------------------------------------------

def test_artefactos_se_generan_correctamente(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)
    diag.guardar_artefactos(carpeta, resultado)

    esperados = (
        "01_antes.png", "02_despues_escritura.png", "03_despues_limpieza.png",
        "composer_antes.html", "composer_despues.html", "composer_limpio.html",
        "resultado.json", "db_antes.json", "db_despues.json", "diff_texto.txt",
        "diagnostico.log",
    )
    for nombre in esperados:
        assert (carpeta / nombre).exists(), f"falta {nombre}"

    contenido = json.loads((carpeta / "resultado.json").read_text(encoding="utf-8"))
    assert contenido["resultado_global"] == "COMPLETADO"
    assert contenido["clasificacion_lectura"] == "EXACT_MATCH"
    assert contenido["confirmacion_cero_clics"] is True
    assert contenido["confirmacion_cero_submits"] is True
    assert contenido["confirmacion_cero_scripts_no_permitidos"] is True
    assert contenido["confirmacion_cero_adjuntos"] is True
    assert contenido["confirmacion_cero_escrituras_sqlite"] is True
    assert contenido["selector_utilizado"] is not None
    assert contenido["expected_raw"] == diag.TEXTO_DIAGNOSTICO
    assert contenido["analisis_lectura"]["selenium_text"]["code_points"] is not None


# ---------------------------------------------------------------------------
# 11. No se guarda información sensible (tokens, URLs completas, mensajes
#     ajenos de la conversación).
# ---------------------------------------------------------------------------

def test_no_guarda_informacion_sensible(monkeypatch, tmp_path):
    token_secreto = "TOKEN-SECRETO-NO-DEBE-APARECER-EN-ARTEFACTOS"
    _crear_db_minima(
        tmp_path / "meta.sqlite3",
        filas=({"estado": "LISTO", "copilot_execution_token": token_secreto, "codigo_ingresado": "c1"},),
    )
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)
    diag.guardar_artefactos(carpeta, resultado)

    for archivo in carpeta.iterdir():
        contenido = archivo.read_bytes()
        assert token_secreto.encode() not in contenido, f"{archivo.name} filtró el token"

    assert "get_cookies" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "page_source" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS


def test_ultimo_mensaje_usuario_nunca_se_guarda_en_claro(monkeypatch, tmp_path):
    secreto = "CONTENIDO-PRIVADO-DE-OTRA-CONVERSACION-NO-DEBE-GUARDARSE"
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO, texto_ultimo_usuario=secreto)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)
    diag.guardar_artefactos(carpeta, resultado)

    for archivo in carpeta.iterdir():
        assert secreto.encode() not in archivo.read_bytes(), f"{archivo.name} filtró el mensaje de usuario"
    assert resultado["huella_conversacion_antes"]["huella_ultimo_mensaje_usuario"] is not None
    assert secreto not in json.dumps(resultado)


def test_redactar_url_nunca_expone_url_completa():
    url = "https://m365.cloud.microsoft/chat/conversation/12ea9d91-abcd-ef00-0000-000000000000"
    redactada = diag.redactar_url(url)
    assert "12ea9d91" not in redactada
    assert "m365.cloud.microsoft" in redactada
    assert "conversacion" in redactada


def test_finalizar_url_y_bd_redacta_las_urls_en_el_detalle(tmp_path):
    db_path = tmp_path / "meta.sqlite3"
    _crear_db_minima(db_path)
    conn = diag.conexion_solo_lectura(db_path)
    huella_antes = diag.calcular_huella_bd(conn)
    conn.close()

    fake = _FakeDriver()
    fake._url = "https://m365.cloud.microsoft/chat/conversation/uuid-secreto-no-debe-aparecer"
    logger = diag.preparar_log(tmp_path / "log.txt")
    etapa_url, _etapa_bd, _url_final, _huella = diag._finalizar_url_y_bd(
        fake, "https://m365.cloud.microsoft/chat", huella_antes, db_path, logger,
    )
    assert "uuid-secreto-no-debe-aparecer" not in json.dumps(etapa_url.detalle)


# ---------------------------------------------------------------------------
# Sección 4 (Fase 2B): un mensaje/respuesta nuevo en la conversación produce
# CRITICAL_FAIL aunque la URL no haya cambiado.
# ---------------------------------------------------------------------------

def test_conversacion_sin_cambios_detecta_mensaje_nuevo_pure():
    antes = {"mensajes_usuario": 2, "mensajes_copilot": 2, "huella_ultimo_mensaje_usuario": "abc"}
    despues = {"mensajes_usuario": 3, "mensajes_copilot": 2, "huella_ultimo_mensaje_usuario": "xyz"}
    etapa = diag.evaluar_conversacion_sin_cambios(antes, despues)
    assert etapa.estado == "CRITICAL_FAIL"


def test_mensaje_nuevo_en_conversacion_produce_critical_fail_end_to_end(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO, conteo_usuario_cambia=True)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["etapas"]["CONVERSACION_SIN_CAMBIOS"]["estado"] == "CRITICAL_FAIL"
    assert resultado["resultado_global"] == "CRITICAL_FAIL"


# ---------------------------------------------------------------------------
# 12. Una excepción intermedia intenta la limpieza segura, salvo que hacerlo
#     aumente el riesgo.
# ---------------------------------------------------------------------------

def test_excepcion_intermedia_intenta_limpieza_segura(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(fallar_en_insertText=True)  # URL nunca cambia
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["etapas"]["LIMPIEZA_FINAL"]["estado"] == "PASS"
    assert resultado["etapas"]["LIMPIEZA_FINAL"]["detalle"].get("nota") == "limpieza de emergencia tras excepción"
    assert resultado["resultado_global"] == "FALLO"


def test_excepcion_con_url_distinta_no_intenta_limpiar(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(fallar_en_insertText=True, deriva_url_tras_excepcion=True)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["etapas"]["LIMPIEZA_FINAL"]["estado"] == "CRITICAL_FAIL"
    assert "URL distinta" in resultado["etapas"]["LIMPIEZA_FINAL"]["detalle"]["motivo"]
    assert resultado["resultado_global"] == "CRITICAL_FAIL"


# ---------------------------------------------------------------------------
# Extra: no abre una segunda sesión si el backend parece estar activo.
# ---------------------------------------------------------------------------

def test_aborta_si_hay_item_activo_en_bd(monkeypatch, tmp_path):
    _crear_db_minima(tmp_path / "meta.sqlite3", filas=({"estado": "ENVIANDO_COPILOT", "codigo_ingresado": "c1"},))
    settings = _crear_settings(tmp_path)
    monkeypatch.setattr(diag, "get_settings", lambda: settings)
    monkeypatch.setattr(
        diag.webdriver, "Chrome",
        lambda options=None: (_ for _ in ()).throw(AssertionError("no debía abrir Chrome con un item activo")),
    )

    codigo = diag.main(["--confirmar-solo-escritura", "--carpeta-salida", str(tmp_path / "salida")])
    assert codigo == 1


def test_perfil_bloqueado_por_chrome_aborta_limpio_sin_traceback(monkeypatch, tmp_path):
    """Confirmado empíricamente (revisión Fase 2B): abrir una segunda sesión
    de Chrome sobre un `--user-data-dir` ya en uso falla con
    `SessionNotCreatedException` (subclase de `WebDriverException`). Este
    script debe convertir eso en un aborto limpio, no un traceback."""
    from selenium.common.exceptions import SessionNotCreatedException

    settings = _crear_settings(tmp_path)

    def _perfil_ocupado(options=None):
        raise SessionNotCreatedException("session not created: Chrome failed to start: crashed.")

    monkeypatch.setattr(diag.webdriver, "Chrome", _perfil_ocupado)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["resultado_global"] == "ABORTADO_PERFIL_EN_USO"
    assert resultado["selector_utilizado"] is None


def test_aborta_si_perfil_sigue_en_uso_tras_confirmar(monkeypatch, tmp_path):
    """Fase 3A: si el operador confirma pero el perfil SIGUE en uso (no lo
    cerró de verdad), se aborta -- nunca se abre una segunda sesión."""
    _crear_db_minima(tmp_path / "meta.sqlite3")
    settings = _crear_settings(tmp_path)
    monkeypatch.setattr(diag, "get_settings", lambda: settings)
    monkeypatch.setattr(diag, "hay_chrome_usando_perfil", lambda perfil: True)
    monkeypatch.setattr("builtins.input", lambda *_a, **_k: "")
    monkeypatch.setattr(
        diag.webdriver, "Chrome",
        lambda options=None: (_ for _ in ()).throw(AssertionError("no debía abrir una segunda sesión")),
    )

    codigo = diag.main(["--confirmar-solo-escritura", "--carpeta-salida", str(tmp_path / "salida")])
    assert codigo == 1


def test_perfil_en_uso_pide_confirmacion_y_sigue_si_ya_se_cerro(monkeypatch, tmp_path):
    """Fase 3A, sección 3: detecta el perfil en uso, pide confirmación
    (`input()` bloqueante, con el candado YA adquirido), y si tras confirmar
    ya no se detecta en uso, sigue adelante -- sin ninguna espera ciega."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
    monkeypatch.setattr(diag, "get_settings", lambda: settings)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    _crear_db_minima(settings.META_DB_PATH)

    llamadas = {"n": 0}

    def _uso_variable(perfil):
        llamadas["n"] += 1
        return llamadas["n"] == 1  # ocupado la primera vez, libre después de "cerrar"

    monkeypatch.setattr(diag, "hay_chrome_usando_perfil", _uso_variable)
    confirmaciones = []
    monkeypatch.setattr("builtins.input", lambda *a, **k: confirmaciones.append(1))

    codigo = diag.main(["--confirmar-solo-escritura", "--carpeta-salida", str(tmp_path / "salida")])

    assert len(confirmaciones) == 1  # pidió confirmación exactamente una vez
    assert codigo == 0
    assert fake.veces_quit_llamado == 1


# ---------------------------------------------------------------------------
# Fase 2C: candado interproceso + ciclo de vida del WebDriver del diagnóstico.
# ---------------------------------------------------------------------------

def test_diagnostico_cierra_solo_su_propio_chrome(monkeypatch, tmp_path):
    """Ítem 15: `driver_real.quit()` se llama exactamente una vez, sobre el
    ÚNICO objeto que devolvió `webdriver.Chrome()` -- nunca sobre otra cosa."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["resultado_global"] == "COMPLETADO"
    assert fake.veces_quit_llamado == 1


def test_fallo_al_construir_webdriver_no_intenta_cerrar_nada(monkeypatch, tmp_path):
    """Ítem: un fallo en `webdriver.Chrome()` (perfil ocupado) nunca intenta
    `.quit()` sobre un objeto inexistente -- la excepción interrumpe ANTES de
    que exista algo que cerrar, y el resultado se arma sin tocar el navegador."""
    from selenium.common.exceptions import SessionNotCreatedException

    settings = _crear_settings(tmp_path)
    monkeypatch.setattr(
        diag.webdriver, "Chrome",
        lambda options=None: (_ for _ in ()).throw(SessionNotCreatedException("perfil ocupado")),
    )
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)  # no debe lanzar AttributeError

    assert resultado["resultado_global"] == "ABORTADO_PERFIL_EN_USO"


def test_quit_se_ejecuta_despues_de_guardar_artefactos_criticos(monkeypatch, tmp_path):
    """Ítem: para cuando `quit()` corre, las capturas/HTML críticos YA están
    en disco -- se verifica que ambas cosas ocurrieron (el orden lo garantiza
    el `finally` que envuelve todo el cuerpo, ver el código fuente)."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert (carpeta / "01_antes.png").exists()
    assert (carpeta / "03_despues_limpieza.png").exists()
    assert fake.veces_quit_llamado == 1


def test_liberacion_ocurre_aunque_quit_falle(monkeypatch, tmp_path):
    """Ítems 13/14: si `driver.quit()` lanza, no debe propagarse (el
    resultado se arma igual) Y el candado interproceso de `main()` se libera
    de todas formas -- se verifica adquiriéndolo de nuevo justo después."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO, fallar_en_quit=True)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    monkeypatch.setattr(diag, "get_settings", lambda: settings)
    _crear_db_minima(settings.META_DB_PATH)

    codigo = diag.main(["--confirmar-solo-escritura", "--carpeta-salida", str(tmp_path / "salida")])

    assert codigo == 0  # COMPLETADO pese al fallo de quit()
    assert fake.veces_quit_llamado == 1
    # El candado debe estar libre otra vez -- una segunda adquisición real no debe bloquear.
    lock_path = diag.copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with diag.copilot_process_lock.adquirir(lock_path, proposito="verificacion_test", timeout_seconds=1.0):
        pass


def test_main_no_abre_chrome_si_el_candado_esta_ocupado(monkeypatch, tmp_path):
    """Ítem 11: si el candado interproceso YA está tomado por otro dueño,
    `main()` nunca intenta `webdriver.Chrome()`."""
    settings = _crear_settings(tmp_path)
    _crear_db_minima(settings.META_DB_PATH)
    monkeypatch.setattr(diag, "get_settings", lambda: settings)
    monkeypatch.setattr(
        diag.webdriver, "Chrome",
        lambda options=None: (_ for _ in ()).throw(AssertionError("no debía abrir Chrome con el candado ocupado")),
    )

    lock_path = diag.copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with diag.copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        codigo = diag.main(["--confirmar-solo-escritura", "--carpeta-salida", str(tmp_path / "salida")])

    assert codigo == 1


# ---------------------------------------------------------------------------
# Fase 3A, sección 5: precheck del composer -- ítems 1-7 de la sección 8.
# ---------------------------------------------------------------------------

def _correr_hasta_precheck(monkeypatch, tmp_path, fake) -> dict:
    settings = _crear_settings(tmp_path)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)
    return diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)


def test_composer_preexistente_no_se_borra_ni_se_escribe(monkeypatch, tmp_path):
    """Ítem 1: si el composer YA tiene texto, se documenta (hash/longitud) y
    se aborta -- NUNCA se limpia ni se sobrescribe."""
    fake = _FakeDriver()
    fake.elemento.texto = "esto no lo escribió el diagnóstico"
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)

    assert resultado["etapas"]["PRECHECK"]["estado"] == "FAIL"
    assert resultado["etapas"]["PRECHECK"]["detalle"]["codigo"] == diag.PRECHECK_COMPOSER_NO_VACIO
    assert "hash_texto_preexistente" in resultado["etapas"]["PRECHECK"]["detalle"]
    assert "esto no lo escribió" not in json.dumps(resultado)  # nunca el texto en claro
    limpiezas = [s for s in fake.script_calls if s == diag.JS_SELECCIONAR_CONTENIDO]
    assert limpiezas == []  # nunca se intentó limpiar
    assert fake.elemento.texto == "esto no lo escribió el diagnóstico"  # intacto
    assert resultado["resultado_global"] == f"ABORTADO_PRECHECK_{diag.PRECHECK_COMPOSER_NO_VACIO}"


def test_adjunto_presente_aborta(monkeypatch, tmp_path):
    """Ítem 2."""
    fake = _FakeDriver(cantidad_adjuntos=1)
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["etapas"]["PRECHECK"]["detalle"]["codigo"] == diag.PRECHECK_ADJUNTOS_PRESENTES
    assert fake.elemento.texto == ""  # nunca se escribió


def test_carga_adjunto_en_progreso_aborta(monkeypatch, tmp_path):
    """Ítem 3."""
    fake = _FakeDriver(carga_adjunto_en_progreso=True)
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["etapas"]["PRECHECK"]["detalle"]["codigo"] == diag.PRECHECK_CARGA_ADJUNTO_EN_PROGRESO


def test_alerta_de_error_presente_aborta(monkeypatch, tmp_path):
    fake = _FakeDriver(hay_alerta_con_texto=True)
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["etapas"]["PRECHECK"]["detalle"]["codigo"] == diag.PRECHECK_ALERTA_DE_ERROR


def test_modal_abierto_aborta(monkeypatch, tmp_path):
    """Ítem 4."""
    fake = _FakeDriver(hay_modal_abierto=True)
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["etapas"]["PRECHECK"]["detalle"]["codigo"] == diag.PRECHECK_MODAL_ABIERTO


def test_generacion_en_curso_aborta(monkeypatch, tmp_path):
    """Ítem 5."""
    fake = _FakeDriver(generando_respuesta=True)
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["etapas"]["PRECHECK"]["detalle"]["codigo"] == diag.PRECHECK_GENERANDO_RESPUESTA


def test_conversacion_especifica_de_item_aborta(monkeypatch, tmp_path):
    """Ítem 7: si la URL inicial YA es una conversación específica (nunca
    debería, porque el diagnóstico navega a COPILOT_URL, pero se comprueba
    de todas formas), se aborta antes de tocar nada.

    Fase 3B.1: ahora se detecta más temprano, en `esperar_host_estable` (una
    conversación específica nunca cuenta como host "permitido", sin importar
    que el hostname coincida) -- nunca llega a intentar `find_element`, así
    que ni siquiera hay una etapa PRECHECK que revisar."""
    fake = _FakeDriver(url_forzada="https://m365.cloud.microsoft/chat/conversation/12ea9d91-abcd-ef00-0000-000000000000")
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["resultado_global"] == diag.HOST_FINAL_NO_PERMITIDO
    assert resultado["etapas"]["LOCALIZACION"]["estado"] == "SKIPPED"  # nunca se intentó localizar


def test_url_de_otro_host_aborta():
    """Precheck de URL permitida -- comparación directa, sin navegador."""
    codigo, _detalle = diag.precheck_composer(
        driver=None, elemento=None,
        url_inicial="https://otro-dominio-cualquiera.com/chat",
        copilot_url_esperada="https://m365.cloud.microsoft/chat",
    )
    assert codigo == diag.PRECHECK_URL_NO_PERMITIDA


def test_precheck_pasa_limpio_no_aborta(monkeypatch, tmp_path):
    """Camino feliz: sin nada de lo anterior, el precheck no aborta y el
    resto del diagnóstico sigue como antes."""
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["etapas"]["PRECHECK"]["estado"] == "PASS"
    assert resultado["resultado_global"] == "COMPLETADO"


def test_login_requerido_infiere_desde_localizacion_fallida(monkeypatch, tmp_path):
    """Ítem 6: no existe un selector propio de "página de login" (ver
    docstring de `precheck_composer`) -- se documenta como una posible causa
    de que LOCALIZACION falle, nunca como un código de aborto inventado sin
    evidencia. Se confirma que ese camino (ya existente) sigue funcionando y
    sin tocar nada."""
    settings = _crear_settings(tmp_path)

    class _SinComposer(_FakeDriver):
        def find_element(self, by, value):
            from selenium.common.exceptions import NoSuchElementException
            raise NoSuchElementException("no encontrado (simula página de login)")

    fake = _SinComposer()
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["etapas"]["LOCALIZACION"]["estado"] == "FAIL"
    assert resultado["etapas"]["PRECHECK"]["estado"] == "SKIPPED"


# ---------------------------------------------------------------------------
# Fase 3B.1: corrección de la condición de carrera de URL. `esperar_host_estable`
# se prueba aislado (sin pasar por `ejecutar_diagnostico`) con un fake mínimo
# que devuelve una SECUENCIA de lecturas -- nunca Selenium ni Chrome real.
# ---------------------------------------------------------------------------

class _FakeDriverHost:
    """Mínimo necesario para `esperar_host_estable`: una secuencia de
    `current_url`/`current_window_handle`/`document.readyState`, un valor por
    tick (se repite el último una vez agotada -- así una corrida que tarda
    más ticks de los previstos sigue viendo el estado final, no un IndexError).
    `avanza_en` controla en qué llamada (window_handle/url/ready_state) avanza
    el tick, para que las tres lecturas de UN mismo tick sean consistentes
    entre sí."""

    def __init__(self, urls, *, ready_states=None, window_handles=None, excepcion_en_tick=None):
        self._urls = list(urls)
        self._ready_states = list(ready_states) if ready_states is not None else None
        self._window_handles = list(window_handles) if window_handles is not None else None
        self._excepcion_en_tick = excepcion_en_tick
        self._i = 0
        self.llamadas_execute_script: list[str] = []

    def _valor(self, secuencia, default):
        if secuencia is None:
            return default
        idx = min(self._i, len(secuencia) - 1)
        return secuencia[idx]

    @property
    def current_window_handle(self) -> str:
        if self._excepcion_en_tick == self._i:
            raise WebDriverException("desconectado (simulado)")
        return self._valor(self._window_handles, "w1")

    @property
    def current_url(self) -> str:
        return self._valor(self._urls, self._urls[-1])

    def execute_script(self, script: str, *args):
        assert script == diag.JS_READY_STATE, f"esperar_host_estable no debería ejecutar otro script: {script!r}"
        self.llamadas_execute_script.append(script)
        estado = self._valor(self._ready_states, "complete")
        self._i += 1  # avanza al final del tick -- url/handle ya se leyeron con el índice viejo
        return estado


_HOST_PERMITIDO = "m365.cloud.microsoft"
_URL_PERMITIDA = f"https://{_HOST_PERMITIDO}/chat"
_URL_LOGIN = "https://login.microsoftonline.com/common/oauth2/authorize?x=1"
_URL_OTRO_DOMINIO = "https://otro-dominio-cualquiera.com/chat"


def _esperar_host_estable_rapido(driver, **kwargs):
    kwargs.setdefault("timeout_seconds", 0.3)
    kwargs.setdefault("estabilidad_seconds", 0.02)
    kwargs.setdefault("intervalo_seconds", 0.005)
    return diag.esperar_host_estable(driver, host_permitido=_HOST_PERMITIDO, **kwargs)


# 1. URL inmediata de login seguida por host permitido estable.
def test_host_estable_tras_redireccion_sso_continua():
    fake = _FakeDriverHost([_URL_LOGIN, _URL_LOGIN, _URL_PERMITIDA])
    codigo, detalle = _esperar_host_estable_rapido(fake)
    assert codigo is None
    assert detalle["tiempo_hasta_host_permitido_segundos"] is not None
    assert detalle["tiempo_estabilidad_segundos"] >= 0.02


# 2. URL inmediata y final no permitidas: aborto seguro.
def test_host_nunca_permitido_aborta_como_no_permitido():
    fake = _FakeDriverHost([_URL_OTRO_DOMINIO])
    codigo, detalle = _esperar_host_estable_rapido(fake)
    assert codigo == diag.HOST_FINAL_NO_PERMITIDO
    assert detalle["host_estable_redactado"] is not None


# 3. Host permitido que cambia durante la estabilidad: sigue esperando (y
#    termina PASS cuando por fin se asienta, no aborta apenas ve el cambio).
def test_host_permitido_que_cambia_durante_estabilidad_sigue_esperando():
    fake = _FakeDriverHost([
        _URL_PERMITIDA, _URL_PERMITIDA,  # empieza a acumular estabilidad...
        _URL_LOGIN,  # ...y se cae -- nunca debe abortar acá, solo reiniciar la ventana
        _URL_PERMITIDA, _URL_PERMITIDA, _URL_PERMITIDA, _URL_PERMITIDA,
    ])
    codigo, _detalle = _esperar_host_estable_rapido(fake, timeout_seconds=0.5)
    assert codigo is None  # terminó estabilizándose en el permitido


# 4. Host permitido estable dentro del timeout: PASS.
def test_host_permitido_estable_desde_el_principio_pasa():
    fake = _FakeDriverHost([_URL_PERMITIDA])
    codigo, detalle = _esperar_host_estable_rapido(fake)
    assert codigo is None
    assert detalle["hosts_observados"][0]["estado"] == "candidato_permitido"


# 5. Host permitido que nunca se estabiliza: timeout seguro.
def test_host_nunca_se_estabiliza_da_timeout():
    class _SiempreCambia(_FakeDriverHost):
        @property
        def current_url(self):
            self._i += 1  # cada lectura ve un host DISTINTO -- nunca se repite
            return f"https://{_HOST_PERMITIDO}/chat?t={self._i}" if self._i % 2 else _URL_LOGIN

    fake = _SiempreCambia([_URL_LOGIN])
    codigo, detalle = _esperar_host_estable_rapido(fake, timeout_seconds=0.05, estabilidad_seconds=1.0)
    assert codigo == diag.TIMEOUT_ESPERANDO_HOST_PERMITIDO
    assert detalle["timeout_segundos"] == 0.05


# 6. Composer aparece antes de concluir SSO: no se enfoca ni se escribe --
#    verificado a nivel de orquestación completa (`ejecutar_diagnostico`):
#    mientras el host está en login, el fake JAMÁS ofrece el composer via
#    `find_element`, así que si `esperar_host_estable` lo llamara antes de
#    tiempo, `find_element` fallaría por "página de login" -- en cambio,
#    debe pasar limpio porque el orden nuevo espera primero.
def test_composer_no_se_toca_mientras_dura_la_redireccion_sso(monkeypatch, tmp_path):
    settings = _crear_settings(tmp_path)

    class _FakeConSSO(_FakeDriver):
        def __init__(self):
            super().__init__(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
            self._lecturas_url_host = 0

        @property
        def current_url(self):
            self._lecturas_url_host += 1
            if self._lecturas_url_host <= 2:
                return _URL_LOGIN
            return self._url

        def find_element(self, by, value):
            # Si esto se llamara mientras la URL todavía es la de login, el
            # diagnóstico estaría enfocando/escribiendo con el host equivocado.
            if self._lecturas_url_host <= 2:
                raise AssertionError("localizar_instrumentado no debió llamarse durante la redirección SSO")
            return self.elemento

    fake = _FakeConSSO()
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["resultado_global"] == "COMPLETADO"
    assert resultado["clasificacion_lectura"] == "EXACT_MATCH"


# 7. Composer localizado y URL estable: PRECHECK continúa normalmente
#    (integración completa, ya cubierta por `test_precheck_pasa_limpio_no_aborta`
#    -- se deja una referencia explícita acá para que el número 7 del encargo
#    quede trazado a un test con nombre propio).
def test_host_estable_y_composer_localizado_continua_a_precheck(monkeypatch, tmp_path):
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO)
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)
    assert resultado["etapas"]["PRECHECK"]["estado"] == "PASS"
    assert resultado["url_estable_precheck"] is not None


# 8. Host con sufijo engañoso: rechazado (comparación por hostname EXACTO,
#    nunca sufijo).
def test_host_con_sufijo_enganoso_se_rechaza():
    fake = _FakeDriverHost([f"https://{_HOST_PERMITIDO}.example.com/chat"])
    codigo, _detalle = _esperar_host_estable_rapido(fake)
    assert codigo == diag.HOST_FINAL_NO_PERMITIDO


# 9. Host permitido dentro de query string de otro dominio: rechazado.
def test_host_permitido_en_query_string_de_otro_dominio_se_rechaza():
    fake = _FakeDriverHost([f"https://evil.example.com/?redirect={_HOST_PERMITIDO}"])
    codigo, _detalle = _esperar_host_estable_rapido(fake)
    assert codigo == diag.HOST_FINAL_NO_PERMITIDO


# 10. document.readyState incompleto: no autoriza escritura (nunca se
#     considera estable mientras la página sigue cargando).
def test_ready_state_incompleto_no_autoriza():
    fake = _FakeDriverHost([_URL_PERMITIDA], ready_states=["loading"])
    codigo, _detalle = _esperar_host_estable_rapido(fake, timeout_seconds=0.05)
    assert codigo == diag.TIMEOUT_ESPERANDO_HOST_PERMITIDO


# 11. Cambio de window handle: aborto seguro.
def test_cambio_de_window_handle_aborta():
    fake = _FakeDriverHost([_URL_PERMITIDA], window_handles=["w1", "w1", "w2"])
    codigo, detalle = _esperar_host_estable_rapido(fake)
    assert codigo == diag.NAVEGADOR_DESCONECTADO
    assert detalle["motivo"] == "cambio_de_window_handle"


def test_excepcion_de_webdriver_durante_la_espera_aborta():
    fake = _FakeDriverHost([_URL_LOGIN], excepcion_en_tick=1)
    codigo, detalle = _esperar_host_estable_rapido(fake)
    assert codigo == diag.NAVEGADOR_DESCONECTADO
    assert "desconectado" in detalle["motivo"]


# 12. Historial de hosts se guarda redactado (nunca la URL completa).
def test_historial_de_hosts_se_guarda_redactado():
    fake = _FakeDriverHost([_URL_LOGIN, _URL_LOGIN, _URL_PERMITIDA])
    _codigo, detalle = _esperar_host_estable_rapido(fake)
    for entrada in detalle["hosts_observados"]:
        assert _URL_LOGIN not in json.dumps(entrada)
        assert _URL_PERMITIDA not in json.dumps(entrada) or entrada["host_redactado"] == diag.redactar_url(_URL_PERMITIDA)
        assert "oauth2" not in json.dumps(entrada)  # ningún parámetro de la URL de login


# 13. composer_antes.html se guarda cuando el elemento fue localizado antes
#     de un aborto posterior (ítem 6: fix real de serialización, no solo de
#     orden -- ver `_DriverInstrumentado.execute_script`).
def test_composer_antes_html_no_queda_vacio_cuando_se_localizo(monkeypatch, tmp_path):
    fake = _FakeDriver()
    fake.elemento.texto = "esto no lo escribió el diagnóstico"  # fuerza PRECHECK a abortar DESPUÉS de localizar
    resultado = _correr_hasta_precheck(monkeypatch, tmp_path, fake)

    assert resultado["etapas"]["PRECHECK"]["detalle"]["codigo"] == diag.PRECHECK_COMPOSER_NO_VACIO
    # `_preparar_huella_y_carpeta` crea `tmp_path/"artefactos"` -- el mismo
    # `tmp_path` de este test.
    html = (tmp_path / "artefactos" / "composer_antes.html").read_text(encoding="utf-8")
    assert html == "<div>fake</div>"  # lo que devuelve JS_OUTER_HTML en el fake -- ya NO vacío


def test_execute_script_desenvuelve_elemento_instrumentado_antes_de_delegar():
    """Prueba directa y aislada del fix de `_DriverInstrumentado.execute_script`
    -- sin esto, CUALQUIER script con `elemento` como argumento (FOCO,
    ESCRITURA, lecturas de HTML/texto) fallaba al serializar un
    `_ElementoInstrumentado` (no es una subclase real de `WebElement`)."""
    contador = {"clics_bloqueados": 0, "submits_bloqueados": 0, "scripts_bloqueados": []}

    class _DriverRealFalso:
        def __init__(self):
            self.args_recibidos = None

        def execute_script(self, script, *args):
            self.args_recibidos = args
            return "ok"

    real = _DriverRealFalso()
    envuelto = diag._DriverInstrumentado(real, contador)
    elemento_real = _FakeElemento()
    elemento_envuelto = diag._ElementoInstrumentado(elemento_real, contador)

    resultado = envuelto.execute_script(diag.JS_FOCUS, elemento_envuelto)

    assert resultado == "ok"
    assert real.args_recibidos == (elemento_real,)  # el WebElement real, nunca el envoltorio


# 14. Ninguna ruta nueva llama click, submit, Enter, enviar_prompt ni
#     BOTON_ENVIAR -- mismo criterio que las pruebas ya existentes (sección
#     2-3), releído sobre el código YA modificado por esta fase.
def test_fase_3b1_no_agrega_rutas_de_envio():
    """Actualizado en Fase 5: `Keys`/`ActionChains` ya no están prohibidos
    (mecanismo de teclado nativo, ver `test_nunca_hace_clic_ni_usa_enter`)
    -- lo demás de esta garantía sigue intacto."""
    assert ".click(" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert ".submit(" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "Keys.RETURN" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "enviar_prompt" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "BOTON_ENVIAR" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS
    assert "esperar_host_estable" in _CODIGO_SIN_DOCS_NI_COMENTARIOS  # confirma que se está leyendo el código nuevo


# 15. La primera ejecución real (2026-09-07) sigue identificable como aborto
#     seguro y sus artefactos no se tocan -- este test NO los modifica, solo
#     confirma que siguen donde quedaron si la carpeta existe en esta
#     máquina (se salta, sin fallar, si no -- por ejemplo, en CI).
def test_artefactos_de_la_primera_corrida_real_siguen_intactos():
    carpeta = Path(tempfile.gettempdir()) / "gtg_bidata_diagnostico_composer" / "20260907_132850"
    if not carpeta.exists():
        pytest.skip("esta máquina no tiene los artefactos de la corrida real del 2026-09-07")
    resultado = json.loads((carpeta / "resultado.json").read_text(encoding="utf-8"))
    assert resultado["resultado_global"] == "ABORTADO_PRECHECK_URL_NO_PERMITIDA"
    esperado = "a6e74a28ed06b272fcd97b4ae11cab1bdd30cc2c1c4ee7010957bd118b6e63b5"
    obtenido = hashlib.sha256((carpeta / "01_antes.png").read_bytes()).hexdigest()
    assert obtenido == esperado


# ---------------------------------------------------------------------------
# Fase 4 (HISTÓRICA -- mecanismo DESCARTADO en Fase 5, ver docstring del
# módulo): corrección de escritura multilínea y limpieza basada en
# `execCommand`. Root cause confirmado en la segunda corrida real
# (2026-09-07, ver docs/HISTORIAL_TECNICO_2026.md): `execCommand('insertText',
# ...)` con un `\n` embebido descarta el salto sin dejar rastro, y
# `selectAll`+`delete` "dice" que funcionó pero no vació el editor real. La
# corrección de Fase 4 usó `insertParagraph` para los saltos e `insertText
# ('')` para limpiar -- pero la validación exploratoria del 2026-09-07
# (Chrome+extensión, contra el Lexical REAL de Copilot, nunca antes probado)
# refutó AMBAS partes: `insertParagraph` no crea párrafos y `insertText('')`
# no limpia. Los tests de abajo siguen probando el CONTROL DE FLUJO de las
# funciones `_legacy_*_execcommand` -- ya NO están en la ruta ejecutable de
# `ejecutar_diagnostico` (ver Fase 5, más abajo), se conservan solo como
# documentación histórica probada. Los tests END-TO-END de esta sección
# (`ejecutar_diagnostico` + `_FakeDriver`) SÍ ejercitan el mecanismo activo
# actual (teclado nativo, Fase 5) porque `ejecutar_diagnostico` ya no llama
# a las funciones `_legacy_*`.
# ---------------------------------------------------------------------------

def test_artefactos_de_la_segunda_corrida_real_siguen_intactos():
    """Ítem 18: la corrida real del 2026-09-07 14:07 (CRITICAL_FAIL
    controlado, ver informe de la Fase 3B.1/4) tampoco se toca."""
    carpeta = Path(tempfile.gettempdir()) / "gtg_bidata_diagnostico_composer" / "20260907_140742"
    if not carpeta.exists():
        pytest.skip("esta máquina no tiene los artefactos de la corrida real del 2026-09-07 14:07")
    resultado = json.loads((carpeta / "resultado.json").read_text(encoding="utf-8"))
    assert resultado["resultado_global"] == "CRITICAL_FAIL"
    esperado = "c610a5c078720967d2ff978c477bd1b0fa26e640ee2ecc42b6afc604448e4f63"
    obtenido = hashlib.sha256((carpeta / "01_antes.png").read_bytes()).hexdigest()
    assert obtenido == esperado


def test_lista_blanca_ya_no_contiene_selectall_ni_delete():
    """`selectAll`/`delete` quedaron confirmados ineficaces contra la
    superficie real -- no deben reaparecer en ningún script de la lista
    blanca (regresión directa a la causa raíz, no una preferencia de estilo)."""
    for script in diag.SCRIPTS_PERMITIDOS:
        assert "selectAll" not in script
        assert "execCommand('delete'" not in script


def test_legacy_escribir_multilinea_alterna_insertText_e_insertparagraph():
    """HISTÓRICO (Fase 4, DESCARTADO -- ver encabezado de sección): tres
    líneas producían dos `insertParagraph` intercalados con tres
    `insertText`. Prueba el CONTROL DE FLUJO de
    `_legacy_escribir_texto_multilinea_execcommand`, que ya no está en la
    ruta ejecutable de `ejecutar_diagnostico`."""
    llamadas: list[tuple[str, tuple]] = []

    class _DriverMinimo:
        def execute_script(self, script, *args):
            llamadas.append((script, args))
            return True

    ok = diag._legacy_escribir_texto_multilinea_execcommand(
        _DriverMinimo(), "elemento-fake", "linea1\nlinea2\nlinea3",
    )

    assert ok is True
    scripts = [s for s, _ in llamadas]
    assert scripts == [
        diag.JS_ESCRIBIR, diag.JS_INSERTAR_PARRAFO, diag.JS_ESCRIBIR,
        diag.JS_INSERTAR_PARRAFO, diag.JS_ESCRIBIR,
    ]
    lineas_escritas = [args[-1] for s, args in llamadas if s == diag.JS_ESCRIBIR]
    assert lineas_escritas == ["linea1", "linea2", "linea3"]
    assert all("\n" not in linea for linea in lineas_escritas)  # el LF nunca viaja dentro del dato de una línea


def test_legacy_escribir_multilinea_preserva_lineas_vacias_y_unicode():
    """HISTÓRICO (Fase 4, DESCARTADO): una línea vacía en medio del texto
    seguía produciendo su propio `insertParagraph`, y el texto con
    tildes/ñ/símbolos llegaba intacto a `insertText`. Mismo alcance que el
    test anterior: control de flujo, no ruta activa."""
    llamadas: list[tuple[str, tuple]] = []

    class _DriverMinimo:
        def execute_script(self, script, *args):
            llamadas.append((script, args))
            return True

    texto = "línea con tildes: información, conexión, ñoño\n\nsímbolos: () [] {} / \\ : ; , . _ -"
    diag._legacy_escribir_texto_multilinea_execcommand(_DriverMinimo(), "el", texto)

    lineas_escritas = [args[-1] for s, args in llamadas if s == diag.JS_ESCRIBIR]
    assert lineas_escritas == texto.split("\n")
    assert lineas_escritas[1] == ""  # la línea vacía se escribe igual, nunca se salta
    assert "ñoño" in lineas_escritas[0]
    assert "\\" in lineas_escritas[2]


def test_escritura_parcial_no_continua_tras_fallo_en_linea_intermedia(monkeypatch, tmp_path):
    """Fase 5 (mecanismo ACTIVO -- teclado nativo): si escribir la línea
    falla en la SEGUNDA de tres líneas, la tercera NUNCA se intenta -- se
    detiene de inmediato, sin escritura parcial silenciosa."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(fallar_en_insertText_en_llamada=2)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert fake._llamadas_escribir_no_vacio == 2  # la línea 3 (tercera llamada) nunca se intentó
    assert resultado["resultado_global"] == "FALLO"
    assert resultado["etapas"]["LIMPIEZA_FINAL"]["estado"] == "PASS"
    assert resultado["etapas"]["LIMPIEZA_FINAL"]["detalle"].get("nota") == "limpieza de emergencia tras excepción"


def test_legacy_limpiar_composer_selecciona_rango_explicito_y_borra_con_inserttext():
    """HISTÓRICO (Fase 4, DESCARTADO): la limpieza seleccionaba el
    CONTENIDO DEL ELEMENTO por `Range` explícito y lo reemplazaba con
    `insertText('')`. Prueba `_legacy_limpiar_composer_execcommand`, ya
    fuera de la ruta ejecutable."""
    llamadas: list[tuple[str, tuple]] = []

    class _DriverMinimo:
        def execute_script(self, script, *args):
            llamadas.append((script, args))
            return True

    elemento = object()
    ok_sel, ok_borrado = diag._legacy_limpiar_composer_execcommand(_DriverMinimo(), elemento)

    assert (ok_sel, ok_borrado) == (True, True)
    assert llamadas == [
        (diag.JS_SELECCIONAR_CONTENIDO, (elemento,)),
        (diag.JS_ESCRIBIR, (elemento, "")),
    ]


def test_legacy_limpiar_composer_repetido_es_idempotente_y_acotado():
    """HISTÓRICO (Fase 4, DESCARTADO): limpiar dos veces seguidas con
    `_legacy_limpiar_composer_execcommand` nunca lanzaba, nunca reintentaba
    en bucle."""
    fake = _FakeDriver()
    primera = diag._legacy_limpiar_composer_execcommand(fake, fake.elemento)
    segunda = diag._legacy_limpiar_composer_execcommand(fake, fake.elemento)
    assert primera == (True, True)
    assert segunda == (True, True)
    assert fake.elemento.texto == ""


def test_limpieza_final_incompleta_produce_critical_fail_con_mecanismo_nativo(monkeypatch, tmp_path):
    """Fase 5 (mecanismo ACTIVO): si Ctrl+A + Backspace "dicen" que
    corrieron pero el composer sigue con texto (simulado por
    `limpieza_incompleta`), sigue siendo CRITICAL_FAIL -- nunca se confía
    en que la secuencia de teclado se ejecutó sin verificar las tres
    lecturas después."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(texto_tras_escribir=diag.TEXTO_DIAGNOSTICO, limpieza_incompleta=True)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["etapas"]["LIMPIEZA_FINAL"]["estado"] == "CRITICAL_FAIL"
    assert resultado["resultado_global"] == "CRITICAL_FAIL"


# ---------------------------------------------------------------------------
# Fase 5 -- envoltorio de teclado nativo: OperacionTeclado, emitir_teclado,
# liberación garantizada de modificadores, CONTENT_MISMATCH y
# CLEANUP_CRITICAL_FAIL. Sin Copilot real -- `_FakeActionChains`/`_FakeDriver`
# en memoria (control de flujo) más análisis estático del AST real del
# script (nunca texto/regex, que no distingue en qué función quedó cada
# aparición). La mecánica de navegador real (Shift activo durante Enter,
# Enter nunca sin Shift, Control se libera, Backspace una sola vez, contra
# Chrome de verdad) está en test_lexical_fixture_prototype.py -- no se
# duplica acá.
# ---------------------------------------------------------------------------

def test_operacion_texto_rechaza_lf():
    """Ítem 3 de la sección 8: un segmento con `\\n` se rechaza ANTES de
    tocar el navegador -- ningún `send_keys` llega a emitirse."""
    fake = _FakeDriver()
    with pytest.raises(ValueError):
        diag.emitir_teclado(fake, fake.elemento, diag.OperacionTeclado.TEXTO, texto="linea1\nlinea2")
    assert fake.elemento.texto == ""  # nada se escribió


def test_operacion_texto_rechaza_cr():
    """Ítem 4: mismo rechazo para `\\r`."""
    fake = _FakeDriver()
    with pytest.raises(ValueError):
        diag.emitir_teclado(fake, fake.elemento, diag.OperacionTeclado.TEXTO, texto="linea1\rlinea2")
    assert fake.elemento.texto == ""


def test_operacion_texto_exige_valor():
    fake = _FakeDriver()
    with pytest.raises(ValueError):
        diag.emitir_teclado(fake, fake.elemento, diag.OperacionTeclado.TEXTO)


def test_operacion_no_reconocida_lanza_sin_tocar_nada():
    """No existe ninguna ruta de código para "una tecla arbitraria fuera de
    la lista explícita" -- ni siquiera con un valor fabricado a mano."""
    fake = _FakeDriver()
    with pytest.raises(ValueError):
        diag.emitir_teclado(fake, fake.elemento, "ENTER_SUELTO")  # type: ignore[arg-type]
    assert _FakeActionChains.SECUENCIA_GLOBAL == []


def test_tres_lineas_generan_dos_secuencias_shift_enter():
    """Ítem 1 (eco a nivel de unidad de la prueba mecánica real en
    test_lexical_fixture_prototype.py): tres líneas -> exactamente dos
    `key_down(SHIFT)` en la secuencia global."""
    fake = _FakeDriver()
    diag.escribir_texto_multilinea_nativo(fake, fake.elemento, "a\nb\nc", timeout_segundos=1.0, intervalo_segundos=0.01)
    shifts_abajo = [v for op, v in _FakeActionChains.SECUENCIA_GLOBAL if op == "key_down" and v == Keys.SHIFT]
    assert len(shifts_abajo) == 2
    assert fake.elemento.texto == "a\nb\nc"


def test_enter_nunca_aparece_sin_shift_activo_antes():
    """Ítem 2: recorre la secuencia global y confirma que todo `send_keys`
    que incluya `Keys.ENTER` viene precedido (sin ningún `key_up(SHIFT)` de
    por medio) por un `key_down(SHIFT)`."""
    fake = _FakeDriver()
    diag.escribir_texto_multilinea_nativo(fake, fake.elemento, "a\nb\nc", timeout_segundos=1.0, intervalo_segundos=0.01)
    shift_activo = False
    for op, valor in _FakeActionChains.SECUENCIA_GLOBAL:
        if op == "key_down" and valor == Keys.SHIFT:
            shift_activo = True
        elif op == "key_up" and valor == Keys.SHIFT:
            shift_activo = False
        elif op == "send_keys" and Keys.ENTER in valor:
            assert shift_activo, _FakeActionChains.SECUENCIA_GLOBAL


def test_analisis_estatico_enter_solo_dentro_de_salto_de_linea():
    """Ítem 2/sección 9 (análisis estático real, AST -- no regex): en TODO
    el archivo, `Keys.ENTER` aparece exclusivamente dentro de
    `_emitir_salto_linea`."""
    hallazgos = _funciones_que_referencian_atributo("Keys", "ENTER")
    assert hallazgos == ["_emitir_salto_linea"], hallazgos


def test_analisis_estatico_keys_return_nunca_se_usa():
    assert "Keys.RETURN" not in _CODIGO_SIN_DOCS_NI_COMENTARIOS


def test_analisis_estatico_backspace_solo_dentro_de_borrar_seleccion():
    """Ítem 13: `Keys.BACKSPACE` aparece exclusivamente dentro de
    `_emitir_borrar_seleccion`, y esa función no contiene ningún `for`/
    `while` -- nunca un bucle de Backspace, ni por longitud ni por diseño."""
    hallazgos = _funciones_que_referencian_atributo("Keys", "BACKSPACE")
    assert hallazgos == ["_emitir_borrar_seleccion"], hallazgos

    for nodo in ast.walk(_ARBOL_SCRIPT):
        if isinstance(nodo, ast.FunctionDef) and nodo.name == "_emitir_borrar_seleccion":
            for sub in ast.walk(nodo):
                assert not isinstance(sub, (ast.For, ast.While)), "bucle encontrado en _emitir_borrar_seleccion"
            break
    else:  # pragma: no cover -- solo si la función se renombra sin actualizar este test
        pytest.fail("_emitir_borrar_seleccion no encontrada en el AST")


def test_control_se_libera_orden_correcto():
    """Ítem 11: Ctrl+A se emite como key_down(CONTROL), send_keys(('a',)),
    key_up(CONTROL), en ese orden exacto."""
    fake = _FakeDriver()
    diag.emitir_teclado(fake, fake.elemento, diag.OperacionTeclado.SELECCIONAR_TODO)
    assert _FakeActionChains.SECUENCIA_GLOBAL == [
        ("key_down", Keys.CONTROL), ("send_keys", ("a",)), ("key_up", Keys.CONTROL),
    ]


def test_backspace_se_emite_exactamente_una_vez():
    """Ítem 12 (eco de unidad; la versión real contra Chrome está en
    test_lexical_fixture_prototype.py)."""
    fake = _FakeDriver()
    diag.emitir_teclado(fake, fake.elemento, diag.OperacionTeclado.BORRAR_SELECCION)
    backspaces = [v for op, v in _FakeActionChains.SECUENCIA_GLOBAL if op == "send_keys" and Keys.BACKSPACE in v]
    assert len(backspaces) == 1


def test_fallo_al_emitir_salto_linea_libera_shift_en_finally():
    """Ítems 8-9: si `ActionChains.perform()` falla (simulando un fallo a
    mitad de camino de key_down(SHIFT)+send_keys(ENTER)+key_up(SHIFT), todo
    en una sola llamada), el `finally` de `_emitir_salto_linea` emite un
    `key_up(SHIFT)` de emergencia en una cadena aparte -- nunca queda SHIFT
    retenido."""
    fake = _FakeDriver()
    _FakeActionChains.FALLOS_PENDIENTES_EN_PERFORM[0] = 1
    with pytest.raises(RuntimeError):
        diag.emitir_teclado(fake, fake.elemento, diag.OperacionTeclado.SALTO_LINEA)
    # El perform() que falló no llegó a registrar nada en la secuencia global
    # (falló ANTES de aplicar efectos) -- el único registro es el key_up de
    # emergencia del finally.
    assert _FakeActionChains.SECUENCIA_GLOBAL == [("key_up", Keys.SHIFT)]


def test_fallo_al_emitir_seleccionar_todo_libera_control_en_finally():
    """Ítem 10: mismo mecanismo que arriba, para Ctrl+A."""
    fake = _FakeDriver()
    _FakeActionChains.FALLOS_PENDIENTES_EN_PERFORM[0] = 1
    with pytest.raises(RuntimeError):
        diag.emitir_teclado(fake, fake.elemento, diag.OperacionTeclado.SELECCIONAR_TODO)
    assert _FakeActionChains.SECUENCIA_GLOBAL == [("key_up", Keys.CONTROL)]


def test_fallo_de_prefijo_detiene_la_escritura_y_nunca_continua():
    """Ítems 18-19: si la lectura observada nunca coincide con el prefijo
    esperado (simulado por un `_FakeElemento` que ignora un segmento),
    `escribir_texto_multilinea_nativo` se detiene con CONTENT_MISMATCH
    ANTES de intentar la línea siguiente -- nunca una escritura parcial
    silenciosa. Timeout corto (0.2s) para no alargar la prueba: el
    comportamiento bajo prueba es "se detiene", no "cuánto tarda"."""
    fake = _FakeDriver()

    segmentos_escritos: list[str] = []
    enviar_original = _FakeElemento.send_keys

    def _send_keys_que_ignora_la_segunda_linea(self, texto):
        segmentos_escritos.append(texto)
        if texto == "b":
            return  # simula una línea que el navegador/framework descartó
        enviar_original(self, texto)

    fake.elemento.send_keys = _send_keys_que_ignora_la_segunda_linea.__get__(fake.elemento)

    with pytest.raises(RuntimeError, match="CONTENT_MISMATCH"):
        diag.escribir_texto_multilinea_nativo(
            fake, fake.elemento, "a\nb\nc", timeout_segundos=0.2, intervalo_segundos=0.02,
        )
    assert segmentos_escritos == ["a", "b"]  # "c" NUNCA se intentó


def test_limpieza_directa_incompleta_produce_cleanup_critical_fail():
    """Ítem 20 (eco de unidad de
    test_limpieza_final_incompleta_produce_critical_fail_con_mecanismo_nativo,
    llamando a `limpiar_composer_nativo` directamente, sin pasar por
    `ejecutar_diagnostico`)."""
    fake = _FakeDriver(limpieza_incompleta=True)
    fake.elemento.texto = "texto que no se puede borrar"
    resultado = diag.limpiar_composer_nativo(
        fake, fake.elemento, texto_diagnostico_escrito="texto que no se puede borrar",
        timeout_segundos=0.2, intervalo_segundos=0.02,
    )
    assert resultado["resultado"] == diag.CLEANUP_CRITICAL_FAIL


def test_limpieza_directa_rechaza_contenido_no_exclusivo():
    """`limpiar_composer_nativo` con `texto_diagnostico_escrito` NUNCA toca
    un composer cuyo contenido no coincide exactamente con lo esperado --
    ni Ctrl+A ni Backspace se emiten."""
    fake = _FakeDriver()
    fake.elemento.texto = "algo completamente distinto"
    resultado = diag.limpiar_composer_nativo(
        fake, fake.elemento, texto_diagnostico_escrito="texto esperado",
    )
    assert resultado["resultado"] == diag.CLEANUP_CRITICAL_FAIL
    assert _FakeActionChains.SECUENCIA_GLOBAL == []  # no se tocó el teclado


def test_fixture_local_documentado_como_mecanico_no_lexical_real():
    """Ítem 23: el fixture y sus pruebas se documentan explícitamente como
    mecánica de contenteditable, nunca como compatibilidad con Lexical
    real -- verificado por lectura de los propios archivos."""
    fixture_html = (
        Path(__file__).resolve().parent / "fixtures" / "fake_lexical_composer.html"
    ).read_text(encoding="utf-8")
    assert "NO confirma" in fixture_html
    prototipo_source = (Path(__file__).resolve().parent / "test_lexical_fixture_prototype.py").read_text(
        encoding="utf-8",
    )
    assert "NO confirman" in prototipo_source or "NO confirma" in prototipo_source
    assert "Lexical real" in prototipo_source


def test_clasificar_marcadores_lexical_separa_semantica_de_marcadores():
    """Sección 5 del encargo: los marcadores conocidos (ZWSP/ZWNJ) se
    recortan del sufijo y quedan registrados -- nunca se descartan en
    silencio, y un espacio/salto real del usuario nunca se toca."""
    cruda = "hola mundo" + "\u200b" + "\u200c"
    clasificada = diag.clasificar_marcadores_lexical(cruda)
    assert clasificada.semantica == "hola mundo"
    assert clasificada.cruda == cruda
    assert clasificada.marcadores_encontrados == [
        {"code_point": 0x200B, "posicion": 10}, {"code_point": 0x200C, "posicion": 11},
    ]


def test_clasificar_marcadores_lexical_nunca_toca_espacios_del_usuario():
    cruda = "linea1\nlinea2  "  # dos espacios finales escritos por el usuario, no un marcador
    clasificada = diag.clasificar_marcadores_lexical(cruda)
    assert clasificada.semantica == cruda  # nada se recorta: no son los code points conocidos
    assert clasificada.marcadores_encontrados == []


# ----------------------------------------------------------------------------
# `comparar_parrafos_composer` -- corrección documental 2026-09-08 (validación
# exploratoria por extensión): un `innerText` con "línea1\n\nlínea2" tiene
# CUATRO caracteres LF (dos separaciones entre tres párrafos), no "dos LF" --
# contarlos sobre un string aplanado mezcla la representación de `innerText`
# con el contenido lógico del usuario. Estas pruebas comparan por PÁRRAFO,
# nunca aplanan ambos lados a un string ni normalizan "\n\n" a "\n". Puras --
# nunca abren un navegador, nunca dependen de Selenium.
# ----------------------------------------------------------------------------

def test_comparar_parrafos_composer_tres_lineas_coincide():
    lineas = ["línea 1", "línea 2", "línea 3"]
    resultado = diag.comparar_parrafos_composer(lineas, ["línea 1", "línea 2", "línea 3"])
    assert resultado.coincide is True
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_EXACT_MATCH
    assert resultado.indice_primera_diferencia is None


def test_comparar_parrafos_composer_linea_vacia_intermedia_se_preserva():
    """Un párrafo vacío intencional (línea en blanco del prompt) debe
    encontrar un párrafo vacío real -- nunca se descarta ni se salta."""
    lineas = ["antes", "", "despues"]
    resultado = diag.comparar_parrafos_composer(lineas, ["antes", "", "despues"])
    assert resultado.coincide is True
    assert resultado.parrafos_observados_semanticos == ["antes", "", "despues"]


def test_comparar_parrafos_composer_dos_lineas_vacias_consecutivas():
    lineas = ["antes", "", "", "despues"]
    resultado = diag.comparar_parrafos_composer(lineas, ["antes", "", "", "despues"])
    assert resultado.coincide is True
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_EXACT_MATCH


def test_comparar_parrafos_composer_espacios_al_inicio_y_final_se_preservan():
    lineas = ["  con espacios  "]
    resultado = diag.comparar_parrafos_composer(lineas, ["  con espacios  "])
    assert resultado.coincide is True
    # un párrafo que perdió los espacios (ej. un `trim` accidental) NUNCA coincide
    resultado_recortado = diag.comparar_parrafos_composer(lineas, ["con espacios"])
    assert resultado_recortado.coincide is False
    assert resultado_recortado.motivo == diag.MOTIVO_PARRAFOS_CONTENT_MISMATCH
    assert resultado_recortado.indice_primera_diferencia == 0


def test_comparar_parrafos_composer_unicode_intacto():
    lineas = ["Línea con tildes: información, conexión, validación."]
    resultado = diag.comparar_parrafos_composer(lineas, ["Línea con tildes: información, conexión, validación."])
    assert resultado.coincide is True


def test_comparar_parrafos_composer_barra_invertida_intacta():
    lineas = ["Símbolos: () [] {} / \\ : ; , . _ -"]
    resultado = diag.comparar_parrafos_composer(lineas, ["Símbolos: () [] {} / \\ : ; , . _ -"])
    assert resultado.coincide is True


def test_comparar_parrafos_composer_retira_marcadores_lexical_por_parrafo():
    """Cada párrafo se limpia de U+200B/U+200C POR SEPARADO -- confirmado
    con marcadores en más de un párrafo, no solo en el último."""
    lineas = ["uno", "dos"]
    marcador = chr(0x200B) + chr(0x200C)  # nunca el carácter invisible literal en el código fuente
    crudos = ["uno" + marcador, "dos" + marcador]
    resultado = diag.comparar_parrafos_composer(lineas, crudos)
    assert resultado.coincide is True
    assert resultado.parrafos_observados_crudos == crudos  # crudo se conserva sin tocar
    assert resultado.parrafos_observados_semanticos == ["uno", "dos"]


def test_comparar_parrafos_composer_texto_partido_en_varios_nodos_lexical_text():
    """Cuando Lexical parte un párrafo en varios `data-lexical-text` (ej. la
    línea de símbolos, observado en la corrida real del 2026-09-08), quien
    extrae el DOM debe concatenarlos ANTES de llamar a esta función -- acá se
    simula ya concatenado: el resultado debe ser idéntico a si hubiera sido
    un solo nodo."""
    linea = "Símbolos: () [] {} / \\ : ; , . _ -"
    nodo_1, nodo_2 = "Símbolos: () [] {} /", " \\ : ; , . _ -"
    crudo_concatenado = nodo_1 + nodo_2 + chr(0x200B) + chr(0x200C)
    resultado = diag.comparar_parrafos_composer([linea], [crudo_concatenado])
    assert resultado.coincide is True
    assert resultado.parrafos_observados_semanticos == [linea]


def test_comparar_parrafos_composer_diferencia_real_de_contenido():
    lineas = ["línea 1", "línea 2"]
    resultado = diag.comparar_parrafos_composer(lineas, ["línea 1", "línea DISTINTA"])
    assert resultado.coincide is False
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_CONTENT_MISMATCH
    assert resultado.indice_primera_diferencia == 1


def test_comparar_parrafos_composer_parrafo_adicional():
    lineas = ["línea 1", "línea 2"]
    resultado = diag.comparar_parrafos_composer(lineas, ["línea 1", "línea 2", "sobrante"])
    assert resultado.coincide is False
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_ADICIONAL
    assert resultado.indice_primera_diferencia == 2


def test_comparar_parrafos_composer_parrafo_faltante():
    lineas = ["línea 1", "línea 2", "línea 3"]
    resultado = diag.comparar_parrafos_composer(lineas, ["línea 1", "línea 2"])
    assert resultado.coincide is False
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_FALTANTE
    assert resultado.indice_primera_diferencia == 2


# ----------------------------------------------------------------------------
# Fase 5C -- conectar `comparar_parrafos_composer` a la ruta activa. Ítems 1-18
# del encargo. Puras o con `_FakeDriver`/`ejecutar_diagnostico` -- nunca
# Selenium/Copilot real (ver PROHIBICIONES del encargo).
# ----------------------------------------------------------------------------

def test_comparar_parrafos_composer_marcador_al_final_del_primer_parrafo_no_es_falso_fallo():
    """Ítem 1: en una lista de VARIOS párrafos, un marcador solo en el
    PRIMERO no impide que el conjunto coincida -- reproduce, a nivel de
    unidad, la causa exacta del CONTENT_MISMATCH real de `20260908_115742`
    (el marcador del primer párrafo quedaba enterrado en medio de la cadena
    aplanada; acá cada párrafo se limpia por separado)."""
    marcador = chr(0x200C)
    resultado = diag.comparar_parrafos_composer(
        ["primero", "segundo", "tercero"], ["primero" + marcador, "segundo", "tercero"],
    )
    assert resultado.coincide is True
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_EXACT_MATCH


def test_comparar_parrafos_composer_marcadores_en_tres_parrafos_no_es_falso_fallo():
    """Ítem 2: marcador en LOS TRES párrafos (patrón real observado por
    extensión el 2026-09-07/08: cada párrafo termina con su propio par
    U+200B/U+200C)."""
    marcador = chr(0x200B) + chr(0x200C)
    resultado = diag.comparar_parrafos_composer(
        ["uno", "dos", "tres"], ["uno" + marcador, "dos" + marcador, "tres" + marcador],
    )
    assert resultado.coincide is True
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_EXACT_MATCH


def test_comparar_parrafos_composer_marcador_desconocido_produce_fallo():
    """Ítem 3: un carácter invisible que NO está en
    `MARCADORES_LEXICAL_CONOCIDOS` (U+200D ZERO WIDTH JOINER, elegido solo
    como ejemplo de carácter de formato no documentado) nunca se recorta ni
    se confunde con una coincidencia -- se clasifica
    `MARCADOR_NO_RECONOCIDO`, distinto de un mismatch de contenido real,
    pero sigue siendo un fallo (`coincide is False`): la lista de
    marcadores conocidos nunca se amplía por sospecha."""
    zwj = chr(0x200D)
    resultado = diag.comparar_parrafos_composer(["uno"], ["uno" + zwj])
    assert resultado.coincide is False
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_MARCADOR_NO_RECONOCIDO
    assert resultado.codigo_punto_no_reconocido == 0x200D


def test_comparar_parrafos_composer_linea_final_vacia_se_preserva():
    """Ítem 8: un párrafo vacío al FINAL (línea final vacía del prompt)
    nunca desaparece de la comparación -- un `<p><br></p>` final
    intencional sigue contando como su propio párrafo."""
    lineas = ["a", "b", ""]
    resultado = diag.comparar_parrafos_composer(lineas, ["a", "b", ""])
    assert resultado.coincide is True
    assert len(resultado.parrafos_observados_semanticos) == 3


def test_comparar_parrafos_composer_estructura_no_legible_cuando_no_hay_lectura():
    """`parrafos_observados_crudos=None` (lectura fallida) nunca se
    confunde con "cero párrafos reales" (una lista vacía real, que sería
    `PARRAFO_FALTANTE`) -- se clasifica `ESTRUCTURA_NO_LEGIBLE`."""
    resultado = diag.comparar_parrafos_composer(["algo"], None)
    assert resultado.coincide is False
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_ESTRUCTURA_NO_LEGIBLE
    assert resultado.parrafos_observados_crudos is None
    assert resultado.parrafos_observados_semanticos is None


def test_falso_negativo_de_20260908_115742_queda_reproducido_como_pass():
    """Ítem 12: los DOS crudos EXACTOS capturados en el artefacto real
    (`20260908_115742/resultado.json`, motivo original del
    `CONTENT_MISMATCH`) -- ahora como DOS PÁRRAFOS separados, nunca una
    cadena aplanada con `\\n` de por medio -- `comparar_parrafos_composer`
    los acepta sin falso fallo."""
    linea_0 = "GTG.BIDATA_DIAGNOSTICO_TEXTO_20260905"
    linea_1 = "Línea con tildes: información, conexión, validación."
    marcador_real = chr(0x200C)  # único marcador observado en esa corrida (sin par U+200B)
    resultado = diag.comparar_parrafos_composer(
        [linea_0, linea_1], [linea_0 + marcador_real, linea_1 + marcador_real],
    )
    assert resultado.coincide is True
    assert resultado.motivo == diag.MOTIVO_PARRAFOS_EXACT_MATCH


def test_leer_parrafos_composer_devuelve_none_si_execute_script_falla():
    """Nunca lanza -- `comparar_parrafos_composer` es quien clasifica un
    `None` como `ESTRUCTURA_NO_LEGIBLE`, esta función solo lo señala."""
    class _DriverQueFalla:
        def execute_script(self, script, *args):
            raise RuntimeError("fallo simulado de execute_script")

    assert diag.leer_parrafos_composer(_DriverQueFalla(), object()) is None


def test_leer_parrafos_composer_construye_parrafo_leido_completo():
    """Sección 1 del encargo: índice, etiqueta, texto crudo/semántico,
    repr, longitud, code points, posiciones U+200B/U+200C, cantidad de
    nodos `data-lexical-text` y HTML acotado al párrafo -- las once
    columnas pedidas, en un solo párrafo de prueba."""
    class _DriverConParrafos:
        def execute_script(self, script, *args):
            assert script == diag.JS_LEER_PARRAFOS
            return [{
                "etiqueta": "P", "texto_crudo": "hola" + chr(0x200B) + chr(0x200C),
                "outer_html": "<p>hola</p>", "nodos_lexical_text": 2,
            }]

    parrafos = diag.leer_parrafos_composer(_DriverConParrafos(), object())
    assert len(parrafos) == 1
    p = parrafos[0]
    assert p.indice == 0
    assert p.etiqueta == "P"
    assert p.texto_semantico == "hola"
    assert p.longitud == 6  # "hola" (4) + dos marcadores
    assert p.code_points[-2:] == [0x200B, 0x200C]
    assert p.posiciones_200b == [4]
    assert p.posiciones_200c == [5]
    assert p.nodos_lexical_text == 2
    assert p.html_parrafo == "<p>hola</p>"
    assert p.marcadores_encontrados == [
        {"code_point": 0x200B, "posicion": 4}, {"code_point": 0x200C, "posicion": 5},
    ]


def test_verificacion_estructural_permite_continuar_pese_a_marcador_interno(monkeypatch):
    """Ítems 11 y 13: con el marcador de Lexical simulado en cada párrafo
    (mismo patrón que la corrida real `20260908_115742`), la verificación
    ESTRUCTURAL nueva SÍ permite continuar después de escribir la segunda
    línea -- la aplanada anterior (`_esperar_prefijo`, ya retirada) nunca lo
    lograba. Las tres líneas se escriben completas y se alcanzan las DOS
    operaciones Shift+Enter esperadas (la segunda es, precisamente, la que
    la corrida real nunca alcanzó)."""
    fake = _FakeDriver(simular_marcador_lexical=True)
    resultado = diag.escribir_texto_multilinea_nativo(
        fake, fake.elemento, diag.TEXTO_DIAGNOSTICO, timeout_segundos=1.0, intervalo_segundos=0.01,
    )
    assert resultado["comparacion_final"].coincide is True
    assert resultado["comparacion_final"].motivo == diag.MOTIVO_PARRAFOS_EXACT_MATCH
    assert len(resultado["parrafos_finales"]) == 3
    historial_lineas = [h for h in resultado["historial"] if h["etapa"] == "linea_1"]
    assert historial_lineas and historial_lineas[0]["ok"] is True  # continuó tras la segunda línea
    shifts_abajo = [v for op, v in _FakeActionChains.SECUENCIA_GLOBAL if op == "key_down" and v == Keys.SHIFT]
    assert len(shifts_abajo) == 2  # la segunda operación Shift+Enter SÍ se alcanzó


def test_limpieza_de_emergencia_genera_captura_y_html(monkeypatch, tmp_path):
    """Ítem 14: la corrida real `20260908_115742` terminó sin
    `03_despues_limpieza.png`/`composer_limpio.html` porque la rama de
    emergencia nunca los generaba -- brecha de observabilidad cerrada."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(fallar_en_insertText_en_llamada=2)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    resultado = diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    assert resultado["resultado_global"] == "FALLO"
    assert (carpeta / "03_despues_limpieza.png").exists()
    assert (carpeta / "composer_limpio.html").exists()


def test_limpieza_de_emergencia_no_cambia_el_numero_de_backspace(monkeypatch, tmp_path):
    """Ítem 15: agregar captura/HTML (ítem 14) no tocó el mecanismo de
    teclado -- sigue siendo Ctrl+A + Backspace UNA sola vez."""
    settings = _crear_settings(tmp_path)
    fake = _FakeDriver(fallar_en_insertText_en_llamada=2)
    monkeypatch.setattr(diag.webdriver, "Chrome", lambda options=None: fake)
    huella_antes, carpeta, logger = _preparar_huella_y_carpeta(tmp_path, settings)

    diag.ejecutar_diagnostico(settings, carpeta, logger, huella_antes)

    backspaces = [v for op, v in _FakeActionChains.SECUENCIA_GLOBAL if op == "send_keys" and Keys.BACKSPACE in v]
    assert len(backspaces) == 1


def test_limpieza_falla_si_boton_enviar_sigue_presente_y_habilitado():
    """Fase 5C, sección 7: aunque las tres lecturas aplanadas y la
    estructura de párrafos ya quedaron vacías, si el botón "Enviar" sigue
    montado y habilitado la limpieza se marca `CLEANUP_CRITICAL_FAIL` --
    nunca se confía a medias en que "el texto desapareció" sin esta señal
    adicional (nunca se localiza el botón como elemento clickeable, solo se
    consulta su estado)."""
    fake = _FakeDriver(boton_enviar_atascado=True)
    fake.elemento.texto = "hola"
    resultado = diag.limpiar_composer_nativo(
        fake, fake.elemento, texto_diagnostico_escrito="hola", timeout_segundos=0.2, intervalo_segundos=0.02,
    )
    assert resultado["resultado"] == diag.CLEANUP_CRITICAL_FAIL


def test_artefactos_de_20260908_115742_permanecen_intactos():
    """Ítem 18: verificación puntual (no portable a propósito -- depende de
    una carpeta local de una corrida real ya ocurrida en ESTA máquina) de
    que este trabajo de diseño no tocó los artefactos de la corrida real
    `20260908_115742`. Se salta sola si la carpeta no existe (otra máquina,
    u otro momento)."""
    carpeta = Path(tempfile.gettempdir()) / "gtg_bidata_diagnostico_composer" / "20260908_115742"
    if not carpeta.exists():
        pytest.skip("carpeta de la corrida real 20260908_115742 no presente en esta máquina")
    esperado = {
        "resultado.json": "ce20c2500a5a050a32f6e7b7e7629dc3b19dbdb4476fe5c84b4a1d24f5d66079",
        "diagnostico.log": "af3e4138a93e278ceb02af625ee0d80143733b40c0de2df187725c99ddd1ff10",
        "composer_antes.html": "fa6f4377a45ee9d9c19c7329d3e3b113e2fa16dde308b1a6da98a6683ef059bb",
        "01_antes.png": "7211401b96cffbba8f9e64c13bb921a6dc7f90e69f4a265ce245e38d268a7b46",
        "db_antes.json": "8a38e453f7fb8ac5a3f9c9eb85f3bc1dd68c30affb3a314045079e0e06295782",
        "db_despues.json": "8a38e453f7fb8ac5a3f9c9eb85f3bc1dd68c30affb3a314045079e0e06295782",
        "diff_texto.txt": "fc28cce9389e0d362fc2ab7e32505ef482e84f664db10a9759937299b67bc683",
    }
    for nombre, hash_esperado in esperado.items():
        contenido = (carpeta / nombre).read_bytes()
        assert hashlib.sha256(contenido).hexdigest() == hash_esperado, f"{nombre} cambió de contenido"
