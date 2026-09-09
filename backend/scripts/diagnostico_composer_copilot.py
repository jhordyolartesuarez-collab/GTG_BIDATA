"""FASE 2/2B/2C: diagnóstico manual y aislado del composer real de Copilot.

Mide, contra el navegador real, si `enviar_prompt` (copilot_selenium_driver.py)
localiza, enfoca, limpia y escribe el composer de forma fiel -- SIN enviar
nada. Nace de la Fase 1 (auditoría): el código real solo comprueba "no vacío"
antes de hacer clic, nunca compara el texto escrito contra el esperado; este
script hace esa comparación una vez, a mano, fuera de producción.

Revisión de seguridad Fase 2B -- "cero envíos" ya NO es una constante
autodeclarada, es una propiedad de DISEÑO instrumentada en tiempo de
ejecución:

  - `_DriverInstrumentado.execute_script` solo ejecuta los strings EXACTOS
    de `SCRIPTS_PERMITIDOS` (lista BLANCA, no una lista negra de
    patrones prohibidos) -- cualquier otro texto, incluido un futuro error de
    programación, se bloquea ANTES de llegar al navegador real y queda
    contado en `resultado["scripts_bloqueados_detectados"]`.
  - `_DriverInstrumentado.find_element` siempre devuelve un
    `_ElementoInstrumentado`, nunca el `WebElement` real desnudo: su
    `.click()`/`.submit()` lanzan una excepción antes de tocar el navegador y
    quedan contados. Ningún elemento obtenido a través de este script puede
    hacer clic ni enviar un formulario, ni por diseño ni por accidente.
  - `resultado["confirmacion_cero_clics"]` es `contador["clics_bloqueados"]
    == 0`, un valor CALCULADO desde esos contadores reales, no `True` a
    secas.

Otros bloqueos de seguridad, todos verificables por lectura de este archivo
(ver `test_diagnostico_composer_copilot.py`, que los prueba uno por uno):

  - Nunca importa ni llama `iniciar_envio`, `_procesar_envio_inicial`,
    `procesar_siguiente_de_cola`, `enviar_respuesta_auditoria`, ninguna
    función de escritura de `history_db`, ni ningún endpoint del backend.
  - Nunca localiza ni referencia `BOTON_ENVIAR`. Nunca importa `Keys`
    (ENTER/RETURN) ni `ActionChains`.
  - Nunca adjunta archivos (no importa `INPUT_ARCHIVO_ADJUNTO` ni
    `attachments`).
  - Nunca navega a un `copilot_chat_url` real: siempre abre `COPILOT_URL`
    (la superficie base), nunca una conversación de un item.
  - `PERMITIR_ENVIO = False` es una constante de módulo, no expuesta por
    ningún argumento de línea de comandos.
  - Sin `--confirmar-solo-escritura` solo imprime el plan (`mostrar_plan`) y
    termina: no importa `webdriver`, no toca disco de perfil, no abre
    conexión a la base.
  - Antes de abrir Chrome: comprueba, con una conexión SQLite DE SOLO LECTURA
    (`PRAGMA query_only=1` además del URI `mode=ro`), que ningún item esté en
    ENVIANDO_COPILOT/PROCESANDO_COPILOT, y hace un chequeo best-effort de si
    ya hay un `chrome.exe` usando el mismo perfil -- ver §1/§2 de
    `docs` (revisión de seguridad Fase 2B) para el análisis completo de qué
    detecta y qué NO detecta este mecanismo, y por qué el sistema operativo
    (el candado de proceso único de Chrome sobre `--user-data-dir`) es la
    defensa real, no este chequeo.
  - Además de la URL, se lee -- de solo lectura, sin ninguna interacción
    extra -- la cantidad de mensajes de usuario y de Copilot en la
    conversación, y una huella local (SHA-256, nunca el texto) del último
    mensaje de usuario, ANTES y DESPUÉS de todo el ciclo. Si cualquiera
    cambia, el resultado es CRITICAL_FAIL (`CONVERSACION_SIN_CAMBIOS`):
    "la URL no cambió" nunca fue, por sí solo, prueba de que no se envió
    nada dentro de una conversación cuya URL ya era específica.
  - Fase 2C: adquiere el candado INTERPROCESO real
    (`app.core.copilot_process_lock`, el MISMO archivo que usa el bridge
    productivo) ANTES de abrir Chrome, y lo conserva hasta después de cerrar
    su propio WebDriver -- si el bridge productivo (envío manual, coordinador,
    reanudación de auditoría) tiene la sesión, este script ni siquiera intenta
    abrir Chrome; y viceversa, mientras este script tiene el candado, ningún
    flujo productivo reserva un item, cambia su estado, genera un token ni
    incrementa intentos.
  - `driver.quit()` SÍ se llama ahora (reevaluado en Fase 2C): este script
    siempre crea su PROPIO Chrome (nunca se adjunta a uno existente, ver el
    informe de la Fase 2B), así que dejarlo abierto crearía un proceso
    huérfano y mantendría el perfil bloqueado. Se cierra en un `finally` que
    envuelve TODO el trabajo con el navegador -- después de haber guardado ya
    los artefactos críticos (capturas, HTML) -- y nunca antes de que
    `webdriver.Chrome()` haya devuelto un objeto real (si esa llamada falla,
    no hay nada que cerrar). Si `quit()` mismo falla, se registra pero no
    interrumpe el resultado ya calculado.
  - Limpieza final: se exige que las TRES lecturas semánticas (`.text` de
    Selenium, `textContent`, `innerText`) queden vacías -- nunca solo una.
    Si no, o si la URL cambió, o si el elemento quedó `stale`, o si el
    navegador se desconectó: CRITICAL_FAIL, sin ningún reintento ni
    interacción adicional.
  - Fase 3B.1 (corrección de la condición de carrera de URL, tras la primera
    corrida real del 2026-09-07 -- `ABORTADO_PRECHECK_URL_NO_PERMITIDA`, falso
    positivo confirmado por captura): `esperar_host_estable` corre ANTES de
    intentar localizar el composer, nunca después. Separa tres URLs --
    `url_navegacion_inmediata` (evidencia pura, nunca autoriza nada),
    `url_estable_precheck` (la ÚNICA que autoriza el precheck de contenido,
    leída recién cuando el host ya se mantuvo permitido + `readyState ==
    "complete"` + misma ventana durante una ventana de estabilidad corta y
    configurable, sin usar `time.sleep` fijo como mecanismo principal) y
    `url_final`. Comparación de host SIEMPRE por hostname exacto
    (`urlparse(...).hostname`), nunca substring/sufijo/query string.

Fase 5 (validación exploratoria Chrome+extensión, 2026-09-07 -- sin ningún
envío, ver evidencia entregada al orquestador): el mecanismo de escritura/
limpieza basado en `execCommand` (Fase 4) quedó DESCARTADO como mecanismo
activo. Contra el Lexical REAL de Copilot (nunca confirmado antes contra la
superficie real, solo contra el fixture local liso) se demostró que:
`insertParagraph` NO crea un párrafo nuevo (funde las líneas en un solo
`<span>`, sin separador); `Range.selectNodeContents` + `insertText('')` NO
limpia el editor real (el texto queda intacto). Las funciones que
implementaban ese mecanismo se conservan con el prefijo `_legacy_` --
documentan el intento y siguen probadas contra el fixture LOCAL
(`test_lexical_fixture_prototype.py`, reclasificado como "pruebas mecánicas
de contenteditable", nunca como prueba de compatibilidad con Lexical real)
-- pero NINGUNA está en la ruta ejecutable de `ejecutar_diagnostico`.

El mecanismo activo ahora es teclado NATIVO, con una superficie
deliberadamente angosta:

  - Solo CUATRO operaciones existen (`OperacionTeclado`): TEXTO
    (`WebElement.send_keys` de un segmento SIN `\\r`/`\\n`), SALTO_LINEA
    (`Keys.SHIFT` abajo + `Keys.ENTER` + `Keys.SHIFT` arriba, en una ÚNICA
    llamada a `ActionChains.perform()` -- nunca `Keys.ENTER`/`Keys.RETURN`
    sueltos), SELECCIONAR_TODO (`Keys.CONTROL` abajo + `"a"` + `Keys.CONTROL`
    arriba) y BORRAR_SELECCION (`Keys.BACKSPACE` UNA sola vez, nunca en
    bucle ni en función de una longitud). No existe una API que acepte una
    secuencia de teclas arbitraria: cualquier otra tecla, combinación o
    intento de armar la secuencia desde un argumento de CLI no tiene ruta de
    código posible.
  - `Keys.ENTER` aparece en exactamente un lugar de todo este archivo
    (`_emitir_salto_linea`), siempre dentro de la misma cadena `ActionChains`
    que ya tiene `Keys.SHIFT` presionado -- verificado por análisis estático
    en `test_diagnostico_composer_copilot.py`. `Keys.RETURN` no se usa nunca.
    Si `perform()` falla a mitad de camino, el `finally` emite un
    `key_up(Keys.SHIFT)`/`key_up(Keys.CONTROL)` de emergencia -- nunca se
    deja un modificador retenido, ni siquiera tras una excepción.
  - Este mecanismo SIGUE sin buscar ni referenciar `BOTON_ENVIAR`, sin click,
    sin submit -- `ActionChains` acá nunca targetea un elemento ni llama
    `.click()`; solo `key_down`/`send_keys`/`key_up`/`perform()` sobre lo que
    ya tiene el foco (fijado antes, con el mismo `JS_FOCUS` de siempre).
  - Los marcadores internos de Lexical (`\\u200b`/`\\u200c`, confirmados por
    inspección real 2026-09-07) NUNCA se descartan en silencio: se separan
    en una lectura "semántica" (fidelidad del contenido del usuario) y una
    lectura "cruda" (estructura interna de Lexical), ambas conservadas en el
    resultado -- ver `clasificar_marcadores_lexical`.
  - Todavía NO se ejecutó este mecanismo contra Copilot real -- Fase 5 es
    diseño + pruebas locales únicamente (fixture + fakes), sin abrir Chrome.

Uso (requiere el perfil de Chrome de Copilot ya con sesión iniciada, ver
`copilot_bridge_service.abrir_perfil`):

    python backend/scripts/diagnostico_composer_copilot.py --confirmar-solo-escritura

Sin el flag, solo muestra el plan.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import logging
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from selenium import webdriver  # noqa: E402
from selenium.common.exceptions import StaleElementReferenceException, WebDriverException  # noqa: E402
from selenium.webdriver.chrome.options import Options  # noqa: E402
from selenium.webdriver.common.action_chains import ActionChains  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.common.keys import Keys  # noqa: E402
from selenium.webdriver.support.ui import WebDriverWait  # noqa: E402

from app.core import copilot_process_lock  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.services.copilot_selectors import (  # noqa: E402
    CONTENEDOR_ADJUNTOS_CSS, INDICADOR_ERROR_ADJUNTO, INDICADOR_PROGRESO_ADJUNTO,
    MENSAJE_COPILOT_ACCION_COPIAR, CAJA_MENSAJE, MENSAJE_COPILOT_ULTIMO, MENSAJE_USUARIO_ULTIMO, Selector,
)
from app.services.copilot_url_utils import es_url_conversacion_especifica  # noqa: E402

#: Segundo bloqueo interno (encargo explícito): no debe poder cambiarse desde
#: la línea de comandos. Su único uso es la aserción de abajo -- este archivo
#: nunca busca ni referencia BOTON_ENVIAR, así que no hay ninguna ruta de
#: código que este valor deba "apagar": es una barrera redundante a propósito.
PERMITIR_ENVIO = False

TEXTO_DIAGNOSTICO = (
    "GTG.BIDATA_DIAGNOSTICO_TEXTO_20260905\n"
    "Línea con tildes: información, conexión, validación.\n"
    "Símbolos: () [] {} / \\ : ; , . _ -"
)

ETAPAS_EN_ORDEN = (
    "LOCALIZACION", "VISIBILIDAD", "HABILITACION", "PRECHECK", "FOCO", "LIMPIEZA_INICIAL",
    "ESCRITURA", "LECTURA", "MULTILINEA", "UNICODE", "LIMPIEZA_FINAL",
    "CONVERSACION_SIN_CAMBIOS", "URL_SIN_CAMBIOS", "BASE_DATOS_SIN_CAMBIOS",
)

ESTADOS_VALIDOS = (
    "PASS", "FAIL", "SKIPPED", "CRITICAL_FAIL", "NEEDS_REVIEW",
    "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY",
)

_BY = {"css": By.CSS_SELECTOR, "xpath": By.XPATH}


# ----------------------------------------------------------------------------
# Lista BLANCA de scripts (sección 3, Fase 2B): los únicos que este archivo
# ejecuta de verdad. Ninguno contiene 'click', 'submit', 'requestSubmit' ni
# 'dispatchEvent' -- verificable por lectura directa de estas constantes.
# ----------------------------------------------------------------------------

_SEL_USUARIO = MENSAJE_USUARIO_ULTIMO.candidatos[0].valor  # ".fai-UserMessage"
_SEL_COPILOT = MENSAJE_COPILOT_ULTIMO.candidatos[0].valor  # ".fai-CopilotMessage"

JS_FOCUS = "arguments[0].focus();"
JS_ACTIVE_ELEMENT = "return document.activeElement === arguments[0];"
#: Fase 3B.1 -- señal de "sin navegación pendiente" para `esperar_host_estable`.
JS_READY_STATE = "return document.readyState;"
JS_ESCRIBIR = "return document.execCommand('insertText', false, arguments[1]);"
#: Fase 4 -- reemplaza al viejo `JS_LIMPIAR` (`selectAll`+`delete` combinados).
#: Confirmado en la segunda corrida real (2026-09-07, ver
#: `docs/HISTORIAL_TECNICO_2026.md`): ese combo devolvía `true` en ambos
#: `execCommand` pero NO dejaba el editor real vacío -- `composer_limpio.html`
#: quedó byte a byte idéntico a `composer_despues.html`. `insertText` SÍ tiene
#: efecto real demostrado sobre este editor (es como llegó a escribirse el
#: texto en primer lugar); la limpieza ahora reutiliza ESE mismo comando ya
#: probado -- selecciona el contenido por `Range` explícito (nunca
#: `execCommand('selectAll')`, que selecciona relativo al foco del documento,
#: no al elemento) y lo reemplaza por una cadena vacía. Ver `limpiar_composer`.
JS_SELECCIONAR_CONTENIDO = (
    "var r = document.createRange();"
    "r.selectNodeContents(arguments[0]);"
    "var s = window.getSelection();"
    "s.removeAllRanges();"
    "s.addRange(r);"
    "return s.rangeCount > 0;"
)
#: Fase 4 -- separa el salto de línea del texto. Confirmado en la misma
#: corrida: `execCommand('insertText', ...)` con un `\n` embebido no crea un
#: párrafo nuevo, lo DESCARTA sin dejar ni un espacio (longitud observada 124
#: contra 125 esperados, exactamente un carácter perdido por cada `\n`).
#: `insertParagraph` es el comando dedicado a esa operación -- sigue siendo
#: un `execCommand`, nunca depende de `Keys.ENTER`/`Keys.RETURN` ni de
#: `ActionChains`, así que no abre ninguna ruta hacia un submit (un manejador
#: de "enviar con Enter" escucha `keydown`, no `beforeinput`). Ver
#: `escribir_texto_multilinea`.
JS_INSERTAR_PARRAFO = "return document.execCommand('insertParagraph', false, null);"
JS_OUTER_HTML = "return arguments[0].outerHTML;"
JS_INNER_HTML = "return arguments[0].innerHTML;"
JS_TEXT_CONTENT = "return arguments[0].textContent;"
JS_INNER_TEXT = "return arguments[0].innerText;"
JS_CHILD_NODES = "return Array.from(arguments[0].childNodes).map(function(n) { return n.nodeName; });"
#: Fase 5 -- lecturas de solo lectura adicionales para el mecanismo nativo:
#: cantidad de párrafos y de nodos de texto propios de Lexical
#: (`data-lexical-text`, confirmado por inspección real 2026-09-07). Nunca
#: se usan para decidir nada por sí solas -- son evidencia adjunta a cada
#: lectura, igual que `nodos_hijos` ya lo era antes de esta fase.
JS_CONTAR_PARRAFOS = "return arguments[0].querySelectorAll('p').length;"
JS_CONTAR_NODOS_LEXICAL_TEXT = "return arguments[0].querySelectorAll('[data-lexical-text]').length;"
#: Fase 5C -- lectura ESTRUCTURAL de solo lectura (sección 1 del encargo):
#: un objeto por cada hijo de BLOQUE directo del composer, EN ORDEN -- nunca
#: aplana a un string. `outerHTML` queda acotado a ESE hijo (nunca al
#: composer completo); `textContent` de cada uno es la única fuente cruda
#: que consume `leer_parrafos_composer` (nunca `innerText`/`.text`, que
#: aplanan varios párrafos en una sola cadena).
JS_LEER_PARRAFOS = (
    "return Array.from(arguments[0].children).map(function(p){"
    "return {"
    "etiqueta: p.tagName,"
    "texto_crudo: p.textContent,"
    "outer_html: p.outerHTML,"
    "nodos_lexical_text: p.querySelectorAll('[data-lexical-text]').length"
    "};"
    "});"
)
#: Fase 5C, sección 7 -- evidencia de solo lectura para la limpieza: el botón
#: "Enviar" nunca se localiza como elemento clickeable (nunca `find_element`,
#: nunca `BOTON_ENVIAR` de `copilot_selectors.py`) -- este script solo
#: consulta, vía `querySelector`, si existe y si está deshabilitado.
JS_ESTADO_CONTROL_ENVIO = (
    'var b = document.querySelector(\'button[aria-label="Enviar"]\');'
    "if (!b) { return {presente: false, deshabilitado: null}; }"
    "return {presente: true, deshabilitado: (b.disabled === true) || (b.getAttribute('aria-disabled') === 'true')};"
)
JS_CONTAR_USUARIO = f"return document.querySelectorAll('{_SEL_USUARIO}').length;"
JS_CONTAR_COPILOT = f"return document.querySelectorAll('{_SEL_COPILOT}').length;"
JS_TEXTO_ULTIMO_USUARIO = (
    f"var nodos = document.querySelectorAll('{_SEL_USUARIO}');"
    "if (nodos.length === 0) { return null; }"
    "return nodos[nodos.length - 1].textContent;"
)

#: Fase 3A, sección 5 (precheck): reutiliza selectores YA verificados contra
#: el DOM real (`copilot_selectors.py`) -- adjuntos, error de carga, "Copiar
#: respuesta" (señal de generación en curso, misma lógica que
#: `esperar_respuesta` en producción). `[role="dialog"]` para "modal abierto"
#: es la ÚNICA excepción: patrón ARIA genérico, NO verificado empíricamente
#: contra el DOM real de Copilot -- se documenta así, no se afirma como
#: confirmado (mismo criterio de honestidad que el resto del proyecto).
_SEL_PROGRESO_ADJUNTO = INDICADOR_PROGRESO_ADJUNTO.candidatos[0].valor
_SEL_ALERTA = INDICADOR_ERROR_ADJUNTO.candidatos[0].valor
_SEL_COPIAR_RESPUESTA = MENSAJE_COPILOT_ACCION_COPIAR.candidatos[0].valor

JS_CONTAR_ADJUNTOS = (
    f"var c = document.querySelector('{CONTENEDOR_ADJUNTOS_CSS}');"
    "return c ? c.children.length : 0;"
)
JS_HAY_CARGA_ADJUNTO_EN_PROGRESO = (
    f"var c = document.querySelector('{CONTENEDOR_ADJUNTOS_CSS}');"
    f"return c ? c.querySelectorAll('{_SEL_PROGRESO_ADJUNTO}').length > 0 : false;"
)
JS_HAY_ALERTA_CON_TEXTO = (
    f"return Array.from(document.querySelectorAll('{_SEL_ALERTA}'))"
    ".some(function(e) { return (e.textContent || '').trim().length > 0; });"
)
JS_HAY_MODAL_ABIERTO = "return document.querySelector('[role=\"dialog\"]') !== null;"
JS_GENERANDO_RESPUESTA = (
    f"var turnos = document.querySelectorAll('{_SEL_COPILOT}');"
    "if (turnos.length === 0) { return false; }"
    "var ultimo = turnos[turnos.length - 1];"
    f"return ultimo.querySelectorAll('{_SEL_COPIAR_RESPUESTA}').length === 0;"
)

SCRIPTS_PERMITIDOS = frozenset({
    JS_FOCUS, JS_ACTIVE_ELEMENT, JS_READY_STATE, JS_SELECCIONAR_CONTENIDO, JS_INSERTAR_PARRAFO,
    JS_ESCRIBIR, JS_OUTER_HTML, JS_INNER_HTML,
    JS_TEXT_CONTENT, JS_INNER_TEXT, JS_CHILD_NODES, JS_CONTAR_USUARIO, JS_CONTAR_COPILOT,
    JS_TEXTO_ULTIMO_USUARIO, JS_CONTAR_ADJUNTOS, JS_HAY_CARGA_ADJUNTO_EN_PROGRESO,
    JS_HAY_ALERTA_CON_TEXTO, JS_HAY_MODAL_ABIERTO, JS_GENERANDO_RESPUESTA,
    JS_CONTAR_PARRAFOS, JS_CONTAR_NODOS_LEXICAL_TEXT, JS_LEER_PARRAFOS, JS_ESTADO_CONTROL_ENVIO,
})


@dataclass
class EtapaResultado:
    nombre: str
    estado: str
    detalle: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.estado not in ESTADOS_VALIDOS:
            raise ValueError(f"Estado de etapa inválido: {self.estado!r}")


@dataclass
class ComparacionTexto:
    coincide: bool
    longitud_esperada: int
    longitud_observada: int
    indice_primera_diferencia: Optional[int]
    caracter_esperado: Optional[str]
    caracter_observado: Optional[str]
    codigo_unicode_esperado: Optional[int]
    codigo_unicode_observado: Optional[int]
    diff_legible: str


# ----------------------------------------------------------------------------
# Instrumentación -- "cero clics"/"cero submits" como propiedad demostrada,
# no una constante autodeclarada (sección 3, Fase 2B).
# ----------------------------------------------------------------------------

class _ElementoInstrumentado:
    """Envuelve un `WebElement` real. `.click()`/`.submit()` están
    BLOQUEADOS por diseño: si alguna vez se llamaran -- nunca ocurre en el
    flujo actual, pero esto no depende de que ese flujo se respete -- lanzan
    ANTES de tocar el navegador y quedan contados en `contador`."""

    def __init__(self, real: Any, contador: dict[str, Any]) -> None:
        self._real = real
        self._contador = contador

    def click(self):  # pragma: no cover -- bloqueado por diseño, nunca debe alcanzarse
        self._contador["clics_bloqueados"] += 1
        raise RuntimeError("click() está bloqueado por diseño en este diagnóstico -- nunca debe llamarse.")

    def submit(self):  # pragma: no cover -- bloqueado por diseño, nunca debe alcanzarse
        self._contador["submits_bloqueados"] += 1
        raise RuntimeError("submit() está bloqueado por diseño en este diagnóstico -- nunca debe llamarse.")

    def __getattr__(self, nombre: str):
        return getattr(self._real, nombre)


class _DriverInstrumentado:
    """Envuelve el `WebDriver` real. `execute_script` solo ejecuta strings
    EXACTOS de `SCRIPTS_PERMITIDOS` -- una lista blanca, no una lista negra de
    patrones -- así que ningún script fuera de los definidos arriba llega
    jamás al navegador real. `find_element` siempre devuelve un
    `_ElementoInstrumentado`, nunca el `WebElement` desnudo."""

    def __init__(self, real: Any, contador: dict[str, Any]) -> None:
        self._real = real
        self._contador = contador

    def execute_script(self, script: str, *args):
        if script not in SCRIPTS_PERMITIDOS:
            self._contador["scripts_bloqueados"].append(script)
            raise RuntimeError(
                "execute_script bloqueado: el script no está en la lista blanca de este diagnóstico."
            )
        # Fase 3B.1 (corrección real, no cosmética): Selenium solo reconoce un
        # WebElement REAL al serializar argumentos (`isinstance` estricto
        # contra su propia clase, ver `RemoteWebDriver._wrap_value`) -- un
        # `_ElementoInstrumentado` (envoltorio, no subclase) nunca calificaba,
        # así que CUALQUIER llamada con `elemento` como argumento fallaba al
        # serializar y quedaba tragada por el `try/except` de
        # `guardar_html_elemento` (dejando el HTML vacío) o de quien la
        # llamara. Desenvolver acá preserva intacto el bloqueo real (la lista
        # blanca de scripts, arriba) -- nunca se toca `.click()`/`.submit()`.
        args_reales = tuple(
            a._real if isinstance(a, _ElementoInstrumentado) else a for a in args
        )
        return self._real.execute_script(script, *args_reales)

    def find_element(self, by, value):
        return _ElementoInstrumentado(self._real.find_element(by, value), self._contador)

    def __getattr__(self, nombre: str):
        return getattr(self._real, nombre)


# ----------------------------------------------------------------------------
# Comparación y clasificación de texto -- puras, sin navegador.
# ----------------------------------------------------------------------------

def comparar_textos(esperado: str, observado: str) -> ComparacionTexto:
    """Comparación carácter por carácter. Si difieren, entrega el índice de la
    primera diferencia, ambos caracteres, sus puntos de código Unicode, ambas
    longitudes y un diff legible -- nunca solo un booleano."""
    coincide = esperado == observado
    indice = caracter_e = caracter_o = codigo_e = codigo_o = None
    if not coincide:
        limite = min(len(esperado), len(observado))
        for i in range(limite):
            if esperado[i] != observado[i]:
                indice = i
                break
        else:
            indice = limite
        caracter_e = esperado[indice] if indice < len(esperado) else None
        caracter_o = observado[indice] if indice < len(observado) else None
        codigo_e = ord(caracter_e) if caracter_e is not None else None
        codigo_o = ord(caracter_o) if caracter_o is not None else None
    diff = "\n".join(
        difflib.unified_diff(
            esperado.splitlines(keepends=True), observado.splitlines(keepends=True),
            fromfile="esperado", tofile="observado",
        )
    )
    return ComparacionTexto(
        coincide=coincide, longitud_esperada=len(esperado), longitud_observada=len(observado),
        indice_primera_diferencia=indice, caracter_esperado=caracter_e, caracter_observado=caracter_o,
        codigo_unicode_esperado=codigo_e, codigo_unicode_observado=codigo_o, diff_legible=diff,
    )


def evaluar_multilinea(esperado: str, observado: str) -> EtapaResultado:
    esperados = esperado.count("\n")
    observados = observado.count("\n")
    estado = "PASS" if esperados == observados else "FAIL"
    return EtapaResultado("MULTILINEA", estado, {
        "saltos_esperados": esperados, "saltos_observados": observados,
    })


def analizar_lectura(texto: Optional[str]) -> dict[str, Any]:
    """repr, longitud, secuencia de code points y posiciones de LF/CR de una
    lectura -- sección 5, Fase 2B: nunca solo el texto crudo."""
    if texto is None:
        return {
            "raw": None, "repr": None, "longitud": None, "code_points": None,
            "posiciones_lf": None, "posiciones_cr": None,
        }
    return {
        "raw": texto, "repr": repr(texto), "longitud": len(texto),
        "code_points": [ord(c) for c in texto],
        "posiciones_lf": [i for i, c in enumerate(texto) if c == "\n"],
        "posiciones_cr": [i for i, c in enumerate(texto) if c == "\r"],
    }


def clasificar_lectura(
    esperado: str, canonica: Optional[str], text_content: Optional[str], inner_text: Optional[str],
) -> str:
    """Referencia canónica: `elemento.text` de Selenium -- es EXACTAMENTE lo
    que `enviar_prompt` real usa para su chequeo de "no vacío"
    (`copilot_selenium_driver.py:312`), así que clasificar contra ella mide
    la misma señal que usa producción, no una alternativa nueva.

    EXACT_MATCH: las tres lecturas son idénticas al texto esperado.
    DOM_STRUCTURAL_DIFFERENCE: la canónica coincide EXACTO, pero las otras
      dos difieren solo en espacios/saltos de línea (mismo contenido, sin
      pérdida) -- ej. un editor que normaliza \\n a <br> internamente.
    CONTENT_MISMATCH: la canónica no coincide, o las alternativas pierden/
      agregan contenido real (no solo espacios).
    EMPTY: la canónica quedó vacía y se esperaba texto.
    UNREADABLE: no se pudo leer alguna de las tres."""
    if canonica is None or text_content is None or inner_text is None:
        return "UNREADABLE"
    if canonica == "" and esperado != "":
        return "EMPTY"
    if canonica != esperado:
        return "CONTENT_MISMATCH"

    def _sin_espacios(s: str) -> str:
        return "".join(s.split())

    if text_content == canonica and inner_text == canonica:
        return "EXACT_MATCH"
    if _sin_espacios(text_content) == _sin_espacios(canonica) and _sin_espacios(inner_text) == _sin_espacios(canonica):
        return "DOM_STRUCTURAL_DIFFERENCE"
    return "CONTENT_MISMATCH"


def redactar_url(url: str) -> str:
    """Nunca se guarda una URL completa en un artefacto (sección 7, Fase 2B):
    solo host, tipo de ruta ('base' o 'conversacion') y un hash local corto
    -- nunca el UUID de la conversación ni la URL completa."""
    try:
        partes = urlparse(url)
    except Exception:
        return "irreconocible"
    tipo = "conversacion" if "/conversation/" in partes.path else "base"
    huella = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    return f"{partes.netloc}|{tipo}|{huella}"


# ----------------------------------------------------------------------------
# Base de datos -- SOLO LECTURA. Nunca se importa `history_db` (que sí puede
# escribir): esta conexión es la única superficie de acceso a la base.
# ----------------------------------------------------------------------------

def conexion_solo_lectura(db_path: Path) -> sqlite3.Connection:
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA query_only = 1;")  # defensa redundante con mode=ro
    conn.row_factory = sqlite3.Row
    return conn


def hay_item_activo(conn: sqlite3.Connection) -> bool:
    fila = conn.execute(
        "SELECT 1 FROM togroup_batch_items WHERE estado IN ('ENVIANDO_COPILOT', 'PROCESANDO_COPILOT') LIMIT 1"
    ).fetchone()
    return fila is not None


#: Fase 3A, sección 4: estados que solo puede producir el bridge de Copilot
#: (nunca scraping/preparación/reutilización/reprocesamiento). Un cambio acá
#: es SIEMPRE mutación crítica -- nunca se relativiza con la huella "ajena".
ESTADOS_CRITICOS_COPILOT = ("ENVIANDO_COPILOT", "PROCESANDO_COPILOT", "LISTA_PARA_REANUDAR")


def calcular_huella_bd(conn: sqlite3.Connection) -> dict[str, Any]:
    """Huella partida en dos, a propósito (Fase 3A): la huella GLOBAL de
    `togroup_batch_items` puede cambiar por operaciones que no tienen nada
    que ver con un envío a Copilot -- scraping, preparación de fuentes,
    reutilización, reprocesamiento, recuperación de lotes huérfanos (ver
    informe de la Fase 3A, auditoría de mutaciones). Tratar cualquiera de
    esos cambios como si fuera un envío real sería una conclusión falsa.

    - `critica`: SOLO lo que el bridge de Copilot puede escribir de verdad
      (estados activos, `copilot_intentos`, presencia de token/chat_url/
      error, presencia de pregunta/respuesta de auditoría, banderas de cola).
      Un cambio acá SIEMPRE es `CRITICAL_FAIL`.
    - `ajena`: todo lo demás que puede moverse por un flujo no relacionado
      (conteo total de filas -- Copilot nunca inserta filas nuevas --,
      estados no-Copilot, última actualización global). Un cambio acá SIN
      cambio en `critica` es `RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY`, nunca
      un `PASS` silencioso ni un `CRITICAL_FAIL` que no le corresponde.

    Nunca selecciona el valor de un token, solo su presencia."""
    filas = conn.execute(
        "SELECT estado, copilot_queue_enabled, copilot_queued_at, copilot_intentos, "
        "(copilot_execution_token IS NOT NULL) AS tiene_token, "
        "(copilot_chat_url IS NOT NULL) AS tiene_chat_url, "
        "(copilot_error IS NOT NULL) AS tiene_error, "
        "(pregunta_auditoria IS NOT NULL) AS tiene_pregunta_auditoria, "
        "(respuesta_auditoria IS NOT NULL) AS tiene_respuesta_auditoria, "
        "actualizado_at FROM togroup_batch_items"
    ).fetchall()
    estados = Counter(f["estado"] for f in filas)
    fechas = [f["actualizado_at"] for f in filas if f["actualizado_at"]]
    critica = {
        "estados_activos_copilot": {k: estados.get(k, 0) for k in ESTADOS_CRITICOS_COPILOT},
        "suma_copilot_intentos": sum(f["copilot_intentos"] or 0 for f in filas),
        "filas_con_queue_enabled": sum(1 for f in filas if f["copilot_queue_enabled"]),
        "filas_con_queued_at": sum(1 for f in filas if f["copilot_queued_at"]),
        "filas_con_token": sum(1 for f in filas if f["tiene_token"]),
        "filas_con_chat_url": sum(1 for f in filas if f["tiene_chat_url"]),
        "filas_con_error": sum(1 for f in filas if f["tiene_error"]),
        "filas_con_pregunta_auditoria": sum(1 for f in filas if f["tiene_pregunta_auditoria"]),
        "filas_con_respuesta_auditoria": sum(1 for f in filas if f["tiene_respuesta_auditoria"]),
    }
    ajena = {
        "conteo_filas": len(filas),
        "estados_no_criticos": {k: v for k, v in sorted(estados.items()) if k not in ESTADOS_CRITICOS_COPILOT},
        "ultima_actualizacion": max(fechas) if fechas else None,
    }
    return {"critica": critica, "ajena": ajena}


def clasificar_cambio_huella_bd(antes: dict[str, Any], despues: dict[str, Any]) -> str:
    """PASS / CRITICAL_FAIL / RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY -- nunca
    se normaliza ni se ignora un cambio (encargo explícito). Una corrida
    `RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY` NO demuestra un fallo de
    inyección: hay que repetirla en una ventana sin actividad ajena."""
    if antes["critica"] != despues["critica"]:
        return "CRITICAL_FAIL"
    if antes["ajena"] != despues["ajena"]:
        return "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY"
    return "PASS"


def hay_chrome_usando_perfil(profile_dir: Path) -> Optional[bool]:
    """Mejor esfuerzo (Windows): True si un `chrome.exe` ya corre con este
    `--user-data-dir` en su línea de comandos, False si se pudo escanear y no
    apareció, None si no se pudo confirmar. Ver la revisión de seguridad Fase
    2B (§1/§2) para falsos positivos/negativos: esta función es una señal
    ADICIONAL, no la defensa real -- la defensa real es el candado de
    proceso único de Chrome sobre el propio directorio de perfil, que hace
    fallar la apertura de una segunda instancia con
    `SessionNotCreatedException` (confirmado empíricamente, ver informe)."""
    try:
        resultado = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
             "Select-Object -ExpandProperty CommandLine"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if resultado.returncode != 0:
            return None
        return str(profile_dir) in resultado.stdout
    except Exception:
        return None


# ----------------------------------------------------------------------------
# Selenium -- localización instrumentada (variante de solo lectura de
# `copilot_selenium_driver._localizar` que además informa QUÉ candidato tuvo
# éxito). No se modifica el original ni se reutiliza por import: es una copia
# mínima, deliberadamente separada de producción.
# ----------------------------------------------------------------------------

def localizar_instrumentado(driver, selector: Selector, timeout: float) -> tuple[Any, str]:
    fin = time.monotonic() + timeout
    ultimo_exc: Optional[Exception] = None
    for candidato in selector.candidatos:
        restante = max(0.5, fin - time.monotonic())
        try:
            elemento = WebDriverWait(driver, restante).until(
                lambda d, c=candidato: d.find_element(_BY[c.estrategia], c.valor)
            )
            return elemento, f"{candidato.estrategia}:{candidato.valor}"
        except Exception as exc:  # noqa: BLE001 -- se prueba el siguiente candidato
            ultimo_exc = exc
            continue
    raise RuntimeError(selector.error) from ultimo_exc


def _legacy_escribir_texto_multilinea_execcommand(driver, elemento, texto: str) -> bool:
    """MECANISMO DESCARTADO (Fase 5, ver docstring del módulo) -- NUNCA se
    llama desde `ejecutar_diagnostico`. Se conserva solo porque
    `test_lexical_fixture_prototype.py` sigue probándolo, de verdad, contra
    el fixture LOCAL (`fake_lexical_composer.html`) como evidencia mecánica
    de navegador -- nunca como prueba de compatibilidad con Lexical real
    (que fue, precisamente, lo que la validación exploratoria del
    2026-09-07 refutó: `insertParagraph` no crea párrafos contra el Lexical
    real).

    Fase 4 (comportamiento tal como quedó documentado, sin cambios):
    escribe línea por línea -- `insertText` por cada línea, con
    `insertParagraph` ENTRE líneas para el salto. Si cualquier paso falla
    (excepción o `execCommand` devuelve `false`), se detiene de inmediato."""
    lineas = texto.split("\n")
    for indice, linea in enumerate(lineas):
        if indice > 0:
            if not driver.execute_script(JS_INSERTAR_PARRAFO):
                raise RuntimeError(f"insertParagraph devolvió false antes de la línea {indice}")
        if not driver.execute_script(JS_ESCRIBIR, elemento, linea):
            raise RuntimeError(f"insertText devolvió false en la línea {indice}")
    return True


def _legacy_limpiar_composer_execcommand(driver, elemento) -> tuple[bool, bool]:
    """MECANISMO DESCARTADO (Fase 5, ver docstring del módulo) -- NUNCA se
    llama desde `ejecutar_diagnostico`. Se conserva solo por
    `test_lexical_fixture_prototype.py` (fixture LOCAL, evidencia mecánica
    de navegador, nunca prueba de compatibilidad con Lexical real -- que
    fue, precisamente, lo que la validación exploratoria del 2026-09-07
    refutó: esta misma secuencia, `Range.selectNodeContents` + `insertText
    ('')`, NO limpió el composer real).

    Fase 4 (comportamiento tal como quedó documentado, sin cambios):
    selecciona el contenido del elemento por `Range` explícito y lo
    reemplaza por una cadena vacía con `insertText`."""
    ok_seleccion = bool(driver.execute_script(JS_SELECCIONAR_CONTENIDO, elemento))
    ok_borrado = bool(driver.execute_script(JS_ESCRIBIR, elemento, ""))
    return ok_seleccion, ok_borrado


# ----------------------------------------------------------------------------
# Fase 5 -- mecanismo ACTIVO único: teclado nativo. Superficie deliberadamente
# angosta (ver docstring del módulo): cuatro operaciones, codificadas acá
# mismo, nunca configurables desde afuera.
# ----------------------------------------------------------------------------

class OperacionTeclado(str, Enum):
    """Las ÚNICAS cuatro operaciones de teclado que este archivo puede
    emitir. No es una lista de teclas aceptadas como entrada libre: cada
    miembro mapea a una secuencia FIJA (`emitir_teclado`), nunca ensamblada
    a partir de un argumento externo ni de la CLI."""
    TEXTO = "TEXTO"
    SALTO_LINEA = "SALTO_LINEA"
    SELECCIONAR_TODO = "SELECCIONAR_TODO"
    BORRAR_SELECCION = "BORRAR_SELECCION"


def _emitir_salto_linea(driver) -> None:
    """ÚNICO lugar de todo el archivo donde se emite `Keys.ENTER` --
    verificado por análisis estático en `test_diagnostico_composer_copilot
    .py`. `Keys.SHIFT` baja, se envía `Keys.ENTER`, `Keys.SHIFT` sube, TODO
    en una sola llamada a `ActionChains.perform()` (una sola secuencia W3C,
    nunca `Keys.ENTER` suelto). Si esa llamada falla a mitad de camino, el
    `finally` emite un `key_up(Keys.SHIFT)` de emergencia en una cadena
    aparte -- nunca se deja `SHIFT` retenido, ni siquiera tras una
    excepción. Nunca targetea un elemento ni hace `.click()`: opera sobre lo
    que ya tiene el foco (fijado antes por el llamador, con `JS_FOCUS`)."""
    liberado = False
    try:
        ActionChains(driver).key_down(Keys.SHIFT).send_keys(Keys.ENTER).key_up(Keys.SHIFT).perform()
        liberado = True
    finally:
        if not liberado:
            try:
                ActionChains(driver).key_up(Keys.SHIFT).perform()
            except Exception:
                pass  # mejor esfuerzo -- ya no hay nada más seguro que intentar


def _emitir_seleccionar_todo(driver) -> None:
    """`Keys.CONTROL` abajo + `"a"` + `Keys.CONTROL` arriba, en una sola
    `ActionChains.perform()` -- mismo patrón de liberación garantizada en
    `finally` que `_emitir_salto_linea`."""
    liberado = False
    try:
        ActionChains(driver).key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).perform()
        liberado = True
    finally:
        if not liberado:
            try:
                ActionChains(driver).key_up(Keys.CONTROL).perform()
            except Exception:
                pass


def _emitir_borrar_seleccion(driver) -> None:
    """`Keys.BACKSPACE` UNA sola vez -- nunca en un bucle, nunca en función
    de una longitud medida. Sin modificadores: no hay nada que liberar."""
    ActionChains(driver).send_keys(Keys.BACKSPACE).perform()


def emitir_teclado(driver, elemento, operacion: OperacionTeclado, *, texto: Optional[str] = None) -> None:
    """Único punto de entrada del envoltorio de teclado. Rechaza (antes de
    emitir NADA) `TEXTO` con `\\r`/`\\n` -- esas líneas deben pasar por
    `SALTO_LINEA` entre llamadas, nunca embebidas en un segmento. No existe
    ninguna otra operación posible: cualquier valor fuera de
    `OperacionTeclado` lanza antes de tocar el navegador."""
    if operacion is OperacionTeclado.TEXTO:
        if texto is None:
            raise ValueError("OperacionTeclado.TEXTO exige un segmento de texto.")
        if "\n" in texto or "\r" in texto:
            raise ValueError(
                "OperacionTeclado.TEXTO no acepta \\r ni \\n -- use SALTO_LINEA entre líneas."
            )
        elemento.send_keys(texto)
    elif operacion is OperacionTeclado.SALTO_LINEA:
        _emitir_salto_linea(driver)
    elif operacion is OperacionTeclado.SELECCIONAR_TODO:
        _emitir_seleccionar_todo(driver)
    elif operacion is OperacionTeclado.BORRAR_SELECCION:
        _emitir_borrar_seleccion(driver)
    else:  # pragma: no cover -- Enum agota los valores válidos, defensivo
        raise ValueError(f"Operación de teclado no reconocida: {operacion!r}")


#: Fase 5, sección 5 del encargo: los ÚNICOS code points confirmados como
#: marcador interno de Lexical (evidencia real, validación exploratoria
#: Chrome+extensión, 2026-09-07): U+200B (ZERO WIDTH SPACE) y U+200C (ZERO
#: WIDTH NON-JOINER), observados SIEMPRE como sufijo de un span final
#: `aria-hidden="true"` fuera del contenido visible. Nunca se amplía esta
#: lista por sospecha -- solo con su propia evidencia, igual que estos dos.
#: Escritos como escapes `\u` (nunca el carácter invisible literal en el
#: código fuente) -- a propósito, para que quede auditable por lectura.
MARCADORES_LEXICAL_CONOCIDOS = ("\u200b", "\u200c")


@dataclass
class LecturaClasificada:
    cruda: str
    semantica: str
    marcadores_encontrados: list[dict[str, Any]] = field(default_factory=list)


def clasificar_marcadores_lexical(cruda: str) -> LecturaClasificada:
    """Separa FIDELIDAD DEL CONTENIDO DEL USUARIO (`semantica`: el texto y
    los saltos que el usuario escribió) de ESTRUCTURA INTERNA DE LEXICAL
    (`marcadores_encontrados`: marcadores que Lexical agrega, no el
    usuario). Recorta EXCLUSIVAMENTE un sufijo compuesto por
    `MARCADORES_LEXICAL_CONOCIDOS` -- nunca en medio de la cadena, nunca un
    espacio o salto real escrito por el usuario. No es normalización
    general de Unicode: solo estos dos code points, documentados y
    probados. Cada marcador recortado queda registrado (code point +
    posición) -- nunca se descarta en silencio."""
    semantica = cruda
    marcadores: list[dict[str, Any]] = []
    while semantica and semantica[-1] in MARCADORES_LEXICAL_CONOCIDOS:
        marcadores.append({"code_point": ord(semantica[-1]), "posicion": len(semantica) - 1})
        semantica = semantica[:-1]
    marcadores.reverse()
    return LecturaClasificada(cruda=cruda, semantica=semantica, marcadores_encontrados=marcadores)


#: Corrección documental (2026-09-08, validación exploratoria por extensión):
#: un `innerText` como `"línea1\n\nlínea2\n\nlínea3"` tiene CUATRO caracteres
#: LF -- dos separaciones estructurales entre TRES párrafos, nunca "dos LF".
#: Contar LF sobre un string aplanado (como hace `evaluar_multilinea` arriba)
#: mezcla la REPRESENTACIÓN de `innerText` (cuántos `\n` renderiza el
#: navegador por cada salto de párrafo) con el CONTENIDO LÓGICO del usuario
#: (cuántas líneas escribió). `comparar_parrafos_composer`, abajo, evita esa
#: mezcla por diseño: compara la lista de párrafos REALES del DOM contra la
#: lista de líneas del prompt, nunca una cadena con `\n` de por medio -- por
#: eso nunca necesita normalizar `"\n\n"` a `"\n"` ni ninguna otra heurística
#: de conteo de saltos.
#: Fase 5C -- códigos de motivo separados de los de `clasificar_lectura`
#: (que también usa "CONTENT_MISMATCH" a secas) a propósito: comparten
#: espacio de nombres en el mismo `resultado.json` y deben poder
#: distinguirse por su valor, no solo por en qué etapa aparecen.
MOTIVO_PARRAFOS_EXACT_MATCH = "PARRAFOS_EXACT_MATCH"
MOTIVO_PARRAFOS_FALTANTE = "PARRAFO_FALTANTE"
MOTIVO_PARRAFOS_ADICIONAL = "PARRAFO_ADICIONAL"
MOTIVO_PARRAFOS_CONTENT_MISMATCH = "PARRAFO_CONTENT_MISMATCH"
#: Un mismatch cuyo párrafo crudo contiene un carácter de categoría Unicode
#: Cf/Cc que NO está en `MARCADORES_LEXICAL_CONOCIDOS` -- candidato a un
#: marcador interno de Lexical todavía no documentado. Nunca se recorta ni
#: se trata como coincidencia (la lista de marcadores conocidos nunca se
#: amplía por sospecha, ver su propio docstring): solo cambia el DIAGNÓSTICO
#: de "contenido distinto" a "posible marcador nuevo, requiere revisión".
MOTIVO_PARRAFOS_MARCADOR_NO_RECONOCIDO = "MARCADOR_NO_RECONOCIDO"
#: La lectura estructural no se pudo obtener en absoluto (`leer_parrafos_composer`
#: devolvió `None` -- `execute_script` falló o el propio DOM devolvió `null`/
#: `undefined`). Nunca se confunde con "cero párrafos": eso sería una lista
#: vacía real, esto es la ausencia de lectura.
MOTIVO_PARRAFOS_ESTRUCTURA_NO_LEGIBLE = "ESTRUCTURA_NO_LEGIBLE"


def _codigo_punto_invisible_no_reconocido(texto: str) -> Optional[int]:
    """Punto de código (o `None`) del primer carácter de categoría Unicode
    `Cf` (formato) o `Cc` (control) en `texto` que NO está en
    `MARCADORES_LEXICAL_CONOCIDOS`. Nunca se usa para recortar nada -- solo
    para que `comparar_parrafos_composer` distinga un posible marcador
    todavía no documentado de una diferencia de contenido real."""
    for caracter in texto:
        if caracter not in MARCADORES_LEXICAL_CONOCIDOS and unicodedata.category(caracter) in ("Cf", "Cc"):
            return ord(caracter)
    return None


@dataclass
class ComparacionParrafos:
    """`parrafos_observados_semanticos` ya tiene recortados los marcadores de
    `clasificar_marcadores_lexical` -- nunca otro carácter, nunca espacios.
    Un párrafo vacío intencional del prompt (línea vacía) debe encontrar un
    párrafo vacío real, nunca se descarta ni se salta. `parrafos_observados_*`
    quedan en `None` únicamente cuando el motivo es
    `MOTIVO_PARRAFOS_ESTRUCTURA_NO_LEGIBLE` (no hubo lectura que mostrar)."""
    coincide: bool
    motivo: str
    lineas_esperadas: list[str]
    parrafos_observados_crudos: Optional[list[str]]
    parrafos_observados_semanticos: Optional[list[str]]
    indice_primera_diferencia: Optional[int]
    codigo_punto_no_reconocido: Optional[int] = None


def comparar_parrafos_composer(
    lineas_esperadas: list[str], parrafos_observados_crudos: Optional[list[str]],
) -> ComparacionParrafos:
    """Compara el prompt (ya partido en líneas lógicas, `texto.split("\\n")`)
    contra los párrafos REALES del composer -- un elemento de
    `parrafos_observados_crudos` por CADA hijo de bloque de Lexical (el
    llamador los extrae del DOM, ver `leer_parrafos_composer`; esta función
    nunca toca el navegador). Comparación 1:1 por ÍNDICE, nunca por una
    cadena aplanada con `\\n`:

    - `parrafos_observados_crudos is None`: `ESTRUCTURA_NO_LEGIBLE` -- no
      hubo lectura, nunca se confunde con un mismatch de contenido.
    - Retira ÚNICAMENTE los marcadores conocidos de Lexical de cada párrafo
      -- nunca espacios, nunca otro carácter, nunca Unicode del usuario.
    - Menos párrafos que líneas esperadas: `PARRAFO_FALTANTE`.
    - Más párrafos que líneas esperadas: `PARRAFO_ADICIONAL`.
    - Algún par no coincide EXACTO (espacios y Unicode incluidos): si el
      párrafo crudo contiene un carácter invisible no documentado,
      `MARCADOR_NO_RECONOCIDO` (con su punto de código); si no,
      `PARRAFO_CONTENT_MISMATCH`. En ambos casos, con el índice del primer
      párrafo que difiere.

    Nunca normaliza `"\\n\\n"` a `"\\n"`: esta función no ve ningún `\\n` --
    solo compara elementos de dos listas ya separadas por párrafo/línea."""
    if parrafos_observados_crudos is None:
        return ComparacionParrafos(
            coincide=False, motivo=MOTIVO_PARRAFOS_ESTRUCTURA_NO_LEGIBLE, lineas_esperadas=lineas_esperadas,
            parrafos_observados_crudos=None, parrafos_observados_semanticos=None, indice_primera_diferencia=None,
        )
    semanticos = [clasificar_marcadores_lexical(p).semantica for p in parrafos_observados_crudos]
    if len(semanticos) < len(lineas_esperadas):
        return ComparacionParrafos(
            coincide=False, motivo=MOTIVO_PARRAFOS_FALTANTE, lineas_esperadas=lineas_esperadas,
            parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
            indice_primera_diferencia=len(semanticos),
        )
    if len(semanticos) > len(lineas_esperadas):
        return ComparacionParrafos(
            coincide=False, motivo=MOTIVO_PARRAFOS_ADICIONAL, lineas_esperadas=lineas_esperadas,
            parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
            indice_primera_diferencia=len(lineas_esperadas),
        )
    for indice, (esperada, observada) in enumerate(zip(lineas_esperadas, semanticos)):
        if esperada != observada:
            codigo_no_reconocido = _codigo_punto_invisible_no_reconocido(parrafos_observados_crudos[indice])
            motivo = (
                MOTIVO_PARRAFOS_MARCADOR_NO_RECONOCIDO if codigo_no_reconocido is not None
                else MOTIVO_PARRAFOS_CONTENT_MISMATCH
            )
            return ComparacionParrafos(
                coincide=False, motivo=motivo, lineas_esperadas=lineas_esperadas,
                parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
                indice_primera_diferencia=indice, codigo_punto_no_reconocido=codigo_no_reconocido,
            )
    return ComparacionParrafos(
        coincide=True, motivo=MOTIVO_PARRAFOS_EXACT_MATCH, lineas_esperadas=lineas_esperadas,
        parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
        indice_primera_diferencia=None,
    )


@dataclass
class ParrafoLeido:
    """Sección 1 del encargo Fase 5C: una lectura ESTRUCTURAL de un único
    hijo de bloque del composer -- nunca aplanada, nunca mezclada con la de
    otro párrafo. `repr_crudo`/`longitud`/`code_points`/`posiciones_200b`/
    `posiciones_200c` se calculan sobre `texto_crudo` (la evidencia "tal
    cual"), igual que `analizar_lectura` ya hacía para las lecturas
    aplanadas -- `texto_semantico` es la única columna con los marcadores ya
    recortados."""
    indice: int
    etiqueta: str
    texto_crudo: str
    texto_semantico: str
    repr_crudo: str
    longitud: int
    code_points: list[int]
    posiciones_200b: list[int]
    posiciones_200c: list[int]
    nodos_lexical_text: int
    html_parrafo: str
    marcadores_encontrados: list[dict[str, Any]]


def leer_parrafos_composer(driver, elemento) -> Optional[list["ParrafoLeido"]]:
    """Lectura ESTRUCTURAL de SOLO LECTURA (sección 1): un `ParrafoLeido` por
    cada hijo de bloque REAL del composer, EN EL MISMO ORDEN del DOM --
    nunca aplana a un string ni concatena párrafos entre sí. El HTML y el
    conteo de nodos de cada párrafo quedan acotados a ESE párrafo
    (`outerHTML` propio, vía `JS_LEER_PARRAFOS`), nunca al composer
    completo. Devuelve `None` (nunca lanza) si `execute_script` falla o si
    el DOM devuelve `null`/`undefined` -- `comparar_parrafos_composer` lo
    clasifica como `ESTRUCTURA_NO_LEGIBLE`, nunca como un mismatch de
    contenido."""
    try:
        crudos = driver.execute_script(JS_LEER_PARRAFOS, elemento)
    except Exception:
        return None
    if crudos is None:
        return None
    parrafos: list[ParrafoLeido] = []
    for indice, crudo in enumerate(crudos):
        texto_crudo = crudo.get("texto_crudo") or ""
        clasificado = clasificar_marcadores_lexical(texto_crudo)
        parrafos.append(ParrafoLeido(
            indice=indice,
            etiqueta=crudo.get("etiqueta") or "",
            texto_crudo=texto_crudo,
            texto_semantico=clasificado.semantica,
            repr_crudo=repr(texto_crudo),
            longitud=len(texto_crudo),
            code_points=[ord(c) for c in texto_crudo],
            # Comparación por punto de código hexadecimal (nunca el
            # carácter invisible literal en el código fuente -- mismo
            # criterio que MARCADORES_LEXICAL_CONOCIDOS más arriba).
            posiciones_200b=[i for i, c in enumerate(texto_crudo) if ord(c) == 0x200B],
            posiciones_200c=[i for i, c in enumerate(texto_crudo) if ord(c) == 0x200C],
            nodos_lexical_text=crudo.get("nodos_lexical_text") or 0,
            html_parrafo=crudo.get("outer_html") or "",
            marcadores_encontrados=clasificado.marcadores_encontrados,
        ))
    return parrafos


def leer_estado_control_envio(driver) -> dict[str, Any]:
    """Sección 7 -- solo lectura: nunca `find_element`, nunca `BOTON_ENVIAR`
    de `copilot_selectors.py`, nunca un elemento sobre el que se podría
    llamar `.click()`. Solo pregunta, vía `querySelector`, si el botón
    existe y si está deshabilitado."""
    resultado = driver.execute_script(JS_ESTADO_CONTROL_ENVIO)
    return resultado if resultado is not None else {"presente": None, "deshabilitado": None}


def _esperar_hasta(predicado, *, timeout_segundos: float, intervalo_segundos: float = 0.05):
    """Polling acotado genérico -- nunca un `time.sleep` fijo como mecanismo
    principal (mismo criterio que `esperar_host_estable`). `predicado()`
    devuelve `(cumplido: bool, detalle)`; se reintenta hasta que `cumplido`
    sea `True` o se agote `timeout_segundos`, y SIEMPRE devuelve el último
    resultado observado (nunca `None` silencioso)."""
    fin = time.monotonic() + timeout_segundos
    while True:
        resultado = predicado()
        if resultado[0]:
            return resultado
        if time.monotonic() >= fin:
            return resultado
        time.sleep(intervalo_segundos)


def _esperar_parrafos_coinciden(
    driver, elemento, lineas_hasta_ahora: list[str], timeout_segundos: float, intervalo_segundos: float,
):
    """Fase 5C -- reemplaza a `_esperar_prefijo` (DESCARTADA, ver docstring
    de `comparar_parrafos_composer`): en vez de exigir que una cadena
    aplanada coincida con un prefijo acumulado, lee la estructura REAL de
    párrafos (`leer_parrafos_composer`) y la compara contra las líneas
    esperadas HASTA AHORA con `comparar_parrafos_composer` -- inmune al
    marcador interno de un párrafo ANTERIOR quedando "enterrado" en medio de
    una cadena acumulada (la causa real del falso negativo de la corrida
    `20260908_115742`, ver docs)."""
    def _tick():
        parrafos = leer_parrafos_composer(driver, elemento)
        crudos = [p.texto_crudo for p in parrafos] if parrafos is not None else None
        comparacion = comparar_parrafos_composer(lineas_hasta_ahora, crudos)
        return comparacion.coincide, {"comparacion": comparacion, "parrafos": parrafos}
    return _esperar_hasta(_tick, timeout_segundos=timeout_segundos, intervalo_segundos=intervalo_segundos)


def _esperar_nuevo_parrafo(
    driver, elemento, cantidad_minima: int, timeout_segundos: float, intervalo_segundos: float,
):
    """Fase 5C -- reemplaza a `_esperar_cambio_semantico_de_linea`
    (DESCARTADA): en vez de inferir "hubo un salto de línea" por el
    CRECIMIENTO de `innerText` (una señal débil e indirecta), confirma
    ESTRUCTURALMENTE que un hijo de bloque nuevo existe en el DOM
    (`leer_parrafos_composer` devuelve al menos `cantidad_minima` párrafos)
    -- un hecho del DOM, no una inferencia sobre texto todavía inestable."""
    def _tick():
        parrafos = leer_parrafos_composer(driver, elemento)
        cantidad = len(parrafos) if parrafos is not None else 0
        return (parrafos is not None and cantidad >= cantidad_minima), {
            "parrafos": parrafos, "cantidad_observada": cantidad, "cantidad_minima": cantidad_minima,
        }
    return _esperar_hasta(_tick, timeout_segundos=timeout_segundos, intervalo_segundos=intervalo_segundos)


def escribir_texto_multilinea_nativo(
    driver, elemento, texto: str, *, timeout_segundos: float = 5.0, intervalo_segundos: float = 0.05,
) -> dict[str, Any]:
    """Fase 5 -- ÚNICO mecanismo de escritura activo. Escribe línea por
    línea con `OperacionTeclado.TEXTO` (`WebElement.send_keys`, nunca un
    string con `\\n` embebido) y separa líneas con `OperacionTeclado
    .SALTO_LINEA` (Shift+Enter, nunca Enter solo).

    Fase 5C -- verificación ESTRUCTURAL (reemplaza la aplanada de Fase 5,
    ver `comparar_parrafos_composer`): tras escribir cada línea, lee los
    párrafos REALES del composer y exige que coincidan EXACTO, párrafo por
    párrafo, con las líneas escritas hasta ese momento -- nunca una cadena
    aplanada con `\\n` de por medio. Tras cada `SALTO_LINEA` confirma que un
    párrafo nuevo existe en el DOM antes de escribir la línea siguiente. Si
    algo no coincide a tiempo, se detiene de inmediato (nunca continúa a la
    línea siguiente ni deja una escritura parcial silenciosa) y expone el
    motivo estructural exacto (`PARRAFO_FALTANTE`/`PARRAFO_ADICIONAL`/
    `PARRAFO_CONTENT_MISMATCH`/`MARCADOR_NO_RECONOCIDO`/
    `ESTRUCTURA_NO_LEGIBLE`)."""
    lineas = texto.split("\n")
    historial: list[dict[str, Any]] = []
    comparacion_final: Optional[ComparacionParrafos] = None
    parrafos_finales: Optional[list[ParrafoLeido]] = None
    for indice, linea in enumerate(lineas):
        if "\r" in linea or "\n" in linea:  # defensivo -- split("\n") no debería dejarlos
            raise RuntimeError(f"CONTENT_MISMATCH: línea {indice} contiene CR/LF residual -- no se emite.")
        emitir_teclado(driver, elemento, OperacionTeclado.TEXTO, texto=linea)
        ok, estado = _esperar_parrafos_coinciden(
            driver, elemento, lineas[: indice + 1], timeout_segundos, intervalo_segundos,
        )
        comparacion_final = estado["comparacion"]
        parrafos_finales = estado["parrafos"]
        historial.append({
            "etapa": f"linea_{indice}", "ok": ok, "motivo": comparacion_final.motivo,
            "parrafos_semanticos": comparacion_final.parrafos_observados_semanticos,
        })
        if not ok:
            raise RuntimeError(
                f"{comparacion_final.motivo}: los párrafos observados no coincidieron con las líneas "
                f"esperadas tras escribir la línea {indice} -- detenido, no se continúa. "
                f"Esperado: {lineas[: indice + 1]!r}. "
                f"Observado (semántico): {comparacion_final.parrafos_observados_semanticos!r}."
            )
        if indice < len(lineas) - 1:
            cantidad_antes = len(parrafos_finales) if parrafos_finales is not None else 0
            emitir_teclado(driver, elemento, OperacionTeclado.SALTO_LINEA)
            ok_salto, estado_salto = _esperar_nuevo_parrafo(
                driver, elemento, cantidad_antes + 1, timeout_segundos, intervalo_segundos,
            )
            historial.append({
                "etapa": f"salto_de_linea_antes_de_{indice + 1}", "ok": ok_salto,
                "cantidad_antes": cantidad_antes, "cantidad_observada": estado_salto["cantidad_observada"],
            })
            if not ok_salto:
                raise RuntimeError(
                    f"{MOTIVO_PARRAFOS_ESTRUCTURA_NO_LEGIBLE}: no apareció un párrafo nuevo tras Shift+Enter "
                    f"antes de la línea {indice + 1} -- detenido, no se continúa. Detalle: {estado_salto}"
                )
    return {"historial": historial, "comparacion_final": comparacion_final, "parrafos_finales": parrafos_finales}


CLEANUP_CRITICAL_FAIL = "CLEANUP_CRITICAL_FAIL"


def limpiar_composer_nativo(
    driver, elemento, *, texto_diagnostico_escrito: Optional[str] = None,
    timeout_segundos: float = 5.0, intervalo_segundos: float = 0.05,
) -> dict[str, Any]:
    """Fase 5 -- ÚNICO mecanismo de limpieza activo: `SELECCIONAR_TODO`
    (Ctrl+A) + `BORRAR_SELECCION` (Backspace UNA sola vez, nunca repetido ni
    en función de la longitud) -- SIN CAMBIOS en Fase 5C (encargo explícito:
    no tocar el mecanismo de teclado). Si se pasa `texto_diagnostico_escrito`,
    exige PRIMERO que los párrafos REALES del composer coincidan EXACTO,
    estructuralmente (`comparar_parrafos_composer`, nunca la cadena aplanada
    de antes -- esa precondición tenía el mismo defecto que el falso
    negativo de escritura, ver docs) con sus líneas -- nunca limpia un
    composer con contenido inesperado (se usa `None` únicamente en la
    limpieza de emergencia tras una excepción a mitad de escritura, donde el
    contenido real es parcial y desconocido por diseño).

    Fase 5C, sección 7: además de las tres lecturas aplanadas vacías, exige
    -- sin tocar el teclado de nuevo -- que la estructura de párrafos haya
    colapsado a un único párrafo vacío y que el botón "Enviar" esté ausente
    o deshabilitado. Si algo de esto falla: `CLEANUP_CRITICAL_FAIL`, sin
    ningún reintento."""
    if texto_diagnostico_escrito is not None:
        lineas_esperadas = texto_diagnostico_escrito.split("\n")
        parrafos_antes = leer_parrafos_composer(driver, elemento)
        crudos_antes = [p.texto_crudo for p in parrafos_antes] if parrafos_antes is not None else None
        comparacion_antes = comparar_parrafos_composer(lineas_esperadas, crudos_antes)
        if not comparacion_antes.coincide:
            return {
                "resultado": CLEANUP_CRITICAL_FAIL,
                "motivo": (
                    "el composer no contiene exclusivamente el texto de diagnóstico esperado -- no se toca "
                    f"({comparacion_antes.motivo})"
                ),
                "comparacion_antes": asdict(comparacion_antes),
            }
    emitir_teclado(driver, elemento, OperacionTeclado.SELECCIONAR_TODO)
    emitir_teclado(driver, elemento, OperacionTeclado.BORRAR_SELECCION)
    ok, lecturas = _esperar_hasta(
        lambda: tres_lecturas_vacias(driver, elemento),
        timeout_segundos=timeout_segundos, intervalo_segundos=intervalo_segundos,
    )
    if not ok:
        return {
            "resultado": CLEANUP_CRITICAL_FAIL,
            "motivo": "las tres lecturas no quedaron vacías tras Ctrl+A + Backspace (una sola vez)",
            "lecturas_restantes": lecturas,
        }
    # Fase 5C, sección 7: verificación ESTRUCTURAL adicional -- las tres
    # lecturas aplanadas pueden quedar vacías (`tres_lecturas_vacias` exige
    # `.strip()` vacío) sin que la estructura real de Lexical haya colapsado
    # a un único párrafo vacío, y sin haber confirmado que el botón "Enviar"
    # ya se desmontó. Ninguna de las dos requiere tocar el teclado de nuevo.
    parrafos_despues = leer_parrafos_composer(driver, elemento)
    if parrafos_despues is None:
        return {
            "resultado": CLEANUP_CRITICAL_FAIL,
            "motivo": "no se pudo leer la estructura de párrafos tras Ctrl+A + Backspace",
            "lecturas": lecturas,
        }
    cero_texto_semantico = all(p.texto_semantico == "" for p in parrafos_despues)
    estructura_un_solo_parrafo_vacio = len(parrafos_despues) == 1 and parrafos_despues[0].texto_semantico == ""
    estado_boton = leer_estado_control_envio(driver)
    boton_ausente_o_deshabilitado = (not estado_boton.get("presente")) or bool(estado_boton.get("deshabilitado"))
    if not (cero_texto_semantico and estructura_un_solo_parrafo_vacio and boton_ausente_o_deshabilitado):
        return {
            "resultado": CLEANUP_CRITICAL_FAIL,
            "motivo": (
                "las tres lecturas aplanadas quedaron vacías pero la estructura real de párrafos o el "
                "botón Enviar no coinciden con un composer realmente vacío"
            ),
            "lecturas": lecturas,
            "parrafos_despues": [asdict(p) for p in parrafos_despues],
            "estado_boton_enviar": estado_boton,
        }
    return {
        "resultado": "PASS", "lecturas": lecturas,
        "parrafos_despues": [asdict(p) for p in parrafos_despues],
        "estructura_un_solo_parrafo_vacio": estructura_un_solo_parrafo_vacio,
        "estado_boton_enviar": estado_boton,
    }


def tres_lecturas_vacias(driver, elemento) -> tuple[bool, dict[str, str]]:
    """Limpieza aprobada solo si las TRES lecturas semánticas quedan vacías
    -- nunca solo `.text` (sección 6, Fase 2B: un `<br>` o un párrafo vacío
    puede dejar `textContent`/`innerText` con contenido invisible)."""
    canonica = elemento.text or ""
    text_content = driver.execute_script(JS_TEXT_CONTENT, elemento) or ""
    inner_text = driver.execute_script(JS_INNER_TEXT, elemento) or ""
    vacio = not canonica.strip() and not text_content.strip() and not inner_text.strip()
    return vacio, {"selenium_text": canonica, "text_content": text_content, "inner_text": inner_text}


def leer_huella_conversacion(driver) -> dict[str, Any]:
    """Sección 4, Fase 2B: cantidad de mensajes de usuario/Copilot y una
    huella LOCAL (SHA-256, nunca el texto) del último mensaje de usuario.
    Solo lecturas (`querySelectorAll`/`textContent`), cero interacción
    adicional con la página."""
    usuario = driver.execute_script(JS_CONTAR_USUARIO)
    copilot = driver.execute_script(JS_CONTAR_COPILOT)
    ultimo_texto = driver.execute_script(JS_TEXTO_ULTIMO_USUARIO)
    huella_ultimo = hashlib.sha256(ultimo_texto.encode("utf-8")).hexdigest()[:16] if ultimo_texto else None
    return {"mensajes_usuario": usuario, "mensajes_copilot": copilot, "huella_ultimo_mensaje_usuario": huella_ultimo}


def evaluar_conversacion_sin_cambios(antes: dict, despues: dict) -> EtapaResultado:
    sin_cambios = antes == despues
    return EtapaResultado(
        "CONVERSACION_SIN_CAMBIOS", "PASS" if sin_cambios else "CRITICAL_FAIL",
        {"antes": antes, "despues": despues},
    )


#: Fase 3A, sección 5: motivos de aborto del precheck, en el orden en que se
#: comprueban. Un solo código por corrida -- el primero que aplique aborta,
#: nunca se sigue comprobando después de decidir abortar.
PRECHECK_URL_NO_PERMITIDA = "URL_NO_PERMITIDA"
PRECHECK_LOGIN_REQUERIDO = "SESSION_LOGIN_REQUIRED"
PRECHECK_CONVERSACION_ESPECIFICA = "CONVERSATION_ALREADY_SPECIFIC"
PRECHECK_COMPOSER_NO_VACIO = "COMPOSER_NO_VACIO_PREEXISTENTE"
PRECHECK_ADJUNTOS_PRESENTES = "ATTACHMENTS_PRESENT"
PRECHECK_CARGA_ADJUNTO_EN_PROGRESO = "ATTACHMENT_UPLOAD_IN_PROGRESS"
PRECHECK_ALERTA_DE_ERROR = "ERROR_ALERT_PRESENT"
PRECHECK_MODAL_ABIERTO = "MODAL_OPEN"
PRECHECK_GENERANDO_RESPUESTA = "COPILOT_GENERATING"
#: Renombrado en Fase 3B.1 (antes "CONVERSATION_CHANGED_DURING_PRECHECK") para
#: usar el mismo nombre que pide la sección 7 del encargo -- ningún test
#: referencia el string viejo por valor literal, solo por el nombre de esta
#: constante.
PRECHECK_CONVERSACION_CAMBIO = "URL_CAMBIO_DURANTE_PRECHECK"


# ----------------------------------------------------------------------------
# Fase 3B.1: espera de host ESTABLE, separada del precheck de CONTENIDO de
# arriba. Corrige la condición de carrera de la primera corrida real
# (2026-09-07, ABORTADO_PRECHECK_URL_NO_PERMITIDA): `url_inicial` se leía
# INMEDIATAMENTE después de `driver.get()`, en medio de un salto SSO
# transitorio (`login.microsoftonline.com`) documentado como normal incluso
# con sesión ya válida (ver comentario de `Settings.COPILOT_URL`) -- para
# cuando el composer terminaba de localizarse (hasta 30s de espera), la
# página ya había asentado en el host correcto, pero el precheck comparaba
# contra el valor viejo y abortaba en falso. La captura visual de esa corrida
# (01_antes.png) confirma que la página real SÍ era Copilot autenticado, sin
# ningún indicio de pantalla de login.
# ----------------------------------------------------------------------------

HOST_FINAL_ESTABLE = "HOST_FINAL_ESTABLE"
HOST_FINAL_NO_PERMITIDO = "HOST_FINAL_NO_PERMITIDO"
TIMEOUT_ESPERANDO_HOST_PERMITIDO = "TIMEOUT_ESPERANDO_HOST_PERMITIDO"
LOCALIZACION_FALLIDA_POSIBLE_LOGIN = "LOCALIZACION_FALLIDA_POSIBLE_LOGIN"
NAVEGADOR_DESCONECTADO = "NAVEGADOR_DESCONECTADO"
#: Informativo únicamente -- entra en el historial `hosts_observados` de
#: `esperar_host_estable`, NUNCA como resultado global: un host todavía no
#: permitido, visto mientras se espera a que la navegación SSO termine. No
#: es una lista blanca de "hosts de login conocidos" (el encargo pide
#: explícitamente no ampliar la lista de hosts) -- es solo una etiqueta de
#: bitácora para lo que todavía no es el host permitido.
REDIRECCION_SSO_EN_CURSO = "REDIRECCION_SSO_EN_CURSO"

#: Esquemas de navegador que NUNCA pueden ser el host final permitido --
#: páginas de error internas de Chrome, `about:`, `data:` (sección 4). Un
#: `netloc`/`hostname` vacío (típico de estos esquemas) tampoco podría
#: coincidir nunca con `host_permitido` por sí solo, pero se comprueba el
#: esquema explícitamente para cortar la espera antes, sin depender de eso.
_ESQUEMAS_TERMINALES_NO_PERMITIDOS = frozenset({"chrome-error", "about", "data"})


def esperar_host_estable(
    driver, *, host_permitido: str, timeout_seconds: float, estabilidad_seconds: float,
    intervalo_seconds: float = 0.05,
) -> tuple[Optional[str], dict[str, Any]]:
    """Fase 3B.1: ANTES de localizar el composer, espera a que la navegación
    se asiente en el host EXACTO permitido -- `urlparse(...).hostname`
    normalizado, comparación exacta, nunca substring/sufijo/query string
    (sección 4: `m365.cloud.microsoft.example.com` o un `?redirect=m365.cloud
    .microsoft` en otro dominio deben rechazarse igual que cualquier otro
    host no permitido).

    No es un `time.sleep` fijo: sondea cada `intervalo_seconds` y exige host
    permitido + `document.readyState == "complete"` + el MISMO
    `current_window_handle` de inicio, todo SIN CAMBIOS durante
    `estabilidad_seconds` -- un solo tick nunca autoriza nada. Mientras dura
    la espera nunca se enfoca, limpia ni escribe (eso ocurre, si acaso, recién
    después de que esta función devuelva éxito).

    Devuelve `(None, detalle)` si se estabilizó a tiempo en el host permitido
    -- `detalle["hosts_observados"]` es la única evidencia del recorrido SSO,
    siempre REDACTADA (`redactar_url`: host/tipo/hash local, nunca la URL
    completa ni query strings/tokens). Si hay que abortar, devuelve
    `(codigo, detalle)`:

      - `HOST_FINAL_NO_PERMITIDO`: se estabilizó, pero en un host distinto
        del permitido (incluye páginas de error/`about:`/`data:`).
      - `TIMEOUT_ESPERANDO_HOST_PERMITIDO`: se acabó el tiempo sin que nada
        se mantuviera estable -- no es evidencia de login, solo de que no
        se pudo confirmar nada a tiempo.
      - `NAVEGADOR_DESCONECTADO`: excepción de WebDriver, o la ventana
        cambió de identidad (nueva pestaña/popup) durante la espera.
    """
    inicio = time.monotonic()
    fin = inicio + timeout_seconds
    host_permitido_norm = host_permitido.lower()
    hosts_observados: list[dict[str, Any]] = []
    host_anterior: Optional[str] = None
    ventana_inicio: Optional[float] = None
    ready_completo = False
    tiempo_primer_host_permitido: Optional[float] = None

    try:
        handle_inicial = driver.current_window_handle
    except WebDriverException as exc:
        return NAVEGADOR_DESCONECTADO, {"motivo": str(exc), "hosts_observados": hosts_observados}

    while True:
        ahora = time.monotonic()
        try:
            if driver.current_window_handle != handle_inicial:
                return NAVEGADOR_DESCONECTADO, {
                    "motivo": "cambio_de_window_handle", "hosts_observados": hosts_observados,
                }
            url_actual = driver.current_url
            ready_state = driver.execute_script(JS_READY_STATE)
        except WebDriverException as exc:
            return NAVEGADOR_DESCONECTADO, {"motivo": str(exc), "hosts_observados": hosts_observados}

        partes = urlparse(url_actual)
        host_actual = (partes.hostname or "").lower()
        terminal_no_permitido = partes.scheme in _ESQUEMAS_TERMINALES_NO_PERMITIDOS
        permitido = (
            not terminal_no_permitido and host_actual == host_permitido_norm
            and not es_url_conversacion_especifica(url_actual)
        )

        if host_actual != host_anterior:
            hosts_observados.append({
                "host_redactado": redactar_url(url_actual),
                "estado": "candidato_permitido" if permitido else REDIRECCION_SSO_EN_CURSO,
                "t_segundos": round(ahora - inicio, 3),
            })
            host_anterior = host_actual
            ventana_inicio = ahora
            ready_completo = (ready_state == "complete")
        elif ready_state == "complete" and not ready_completo:
            # Mismo host que el tick anterior, pero recién ahora terminó de
            # cargar -- la ventana de estabilidad arranca acá, no antes.
            ventana_inicio = ahora
            ready_completo = True
        elif ready_state != "complete":
            ready_completo = False
            ventana_inicio = ahora
        # (si el host no cambió Y ready_state sigue "complete" Y ya lo estaba:
        # no se toca `ventana_inicio` -- el tiempo transcurrido sigue sumando
        # hacia `estabilidad_seconds`, que es exactamente lo que se quiere.)

        if permitido and tiempo_primer_host_permitido is None:
            tiempo_primer_host_permitido = round(ahora - inicio, 3)

        if ready_completo and ventana_inicio is not None and (ahora - ventana_inicio) >= estabilidad_seconds:
            if permitido:
                return None, {
                    "hosts_observados": hosts_observados,
                    "tiempo_hasta_host_permitido_segundos": tiempo_primer_host_permitido,
                    "tiempo_estabilidad_segundos": round(ahora - ventana_inicio, 3),
                }
            return HOST_FINAL_NO_PERMITIDO, {
                "hosts_observados": hosts_observados,
                "host_estable_redactado": redactar_url(url_actual),
            }

        if ahora >= fin:
            return TIMEOUT_ESPERANDO_HOST_PERMITIDO, {
                "hosts_observados": hosts_observados, "timeout_segundos": timeout_seconds,
            }
        time.sleep(intervalo_seconds)


def precheck_composer(
    driver, elemento, url_inicial: str, copilot_url_esperada: str,
) -> tuple[Optional[str], dict[str, Any]]:
    """Sección 5, Fase 3A: ANTES de tocar el composer (foco/limpieza/
    escritura), comprueba que sea seguro hacerlo. Devuelve `(None, detalle)`
    si está todo en orden, o `(codigo_de_aborto, detalle)` -- el llamador
    NUNCA limpia ni escribe si el código no es `None`. Un composer con texto
    preexistente se documenta (hash/longitud/nunca el texto) pero JAMÁS se
    toca -- ver `PRECHECK_COMPOSER_NO_VACIO`.

    "La sesión requiere login" NO tiene una comprobación propia acá: si la
    página fuera de login, `CAJA_MENSAJE` nunca se habría localizado y este
    precheck ni se llamaría (falla antes, como `LOCALIZACION`) -- distinguir
    "es una página de login" de "el composer tardó/cambió por otra razón"
    exigiría un selector de la página de login que nunca se verificó contra
    el DOM real; no se inventa acá (ver informe de la Fase 3A)."""
    detalle: dict[str, Any] = {}

    if urlparse(url_inicial).netloc != urlparse(copilot_url_esperada).netloc:
        return PRECHECK_URL_NO_PERMITIDA, {"url_inicial": redactar_url(url_inicial)}

    if es_url_conversacion_especifica(url_inicial):
        return PRECHECK_CONVERSACION_ESPECIFICA, {"nota": "la URL ya apunta a una conversación específica"}

    vacio, lecturas = tres_lecturas_vacias(driver, elemento)
    if not vacio:
        primaria = lecturas["selenium_text"]
        detalle["hash_texto_preexistente"] = hashlib.sha256(primaria.encode("utf-8")).hexdigest()[:16]
        detalle["longitud_texto_preexistente"] = len(primaria)
        return PRECHECK_COMPOSER_NO_VACIO, detalle

    cantidad_adjuntos = driver.execute_script(JS_CONTAR_ADJUNTOS)
    if cantidad_adjuntos:
        detalle["cantidad_adjuntos"] = cantidad_adjuntos
        return PRECHECK_ADJUNTOS_PRESENTES, detalle

    if driver.execute_script(JS_HAY_CARGA_ADJUNTO_EN_PROGRESO):
        return PRECHECK_CARGA_ADJUNTO_EN_PROGRESO, detalle

    if driver.execute_script(JS_HAY_ALERTA_CON_TEXTO):
        return PRECHECK_ALERTA_DE_ERROR, detalle

    if driver.execute_script(JS_HAY_MODAL_ABIERTO):
        return PRECHECK_MODAL_ABIERTO, detalle

    if driver.execute_script(JS_GENERANDO_RESPUESTA):
        return PRECHECK_GENERANDO_RESPUESTA, detalle

    if driver.current_url != url_inicial:
        detalle["url_cambio_durante_precheck"] = True
        return PRECHECK_CONVERSACION_CAMBIO, detalle

    return None, detalle


def capturar(driver, carpeta: Path, nombre: str) -> None:
    try:
        driver.save_screenshot(str(carpeta / nombre))
    except Exception:
        pass  # una captura fallida no debe interrumpir el diagnóstico


def guardar_html_elemento(driver, elemento, ruta: Path) -> None:
    """Guarda SOLO el `outerHTML` del composer -- nunca `driver.page_source`
    (encargo explícito: no volcar la página completa ni nada que pudiera
    incluir nombres de conversaciones ajenas)."""
    try:
        html = driver.execute_script(JS_OUTER_HTML, elemento) or ""
    except Exception:
        html = ""
    ruta.write_text(html, encoding="utf-8")


def _rellenar_etapas_faltantes(etapas: dict[str, EtapaResultado], motivo: str) -> None:
    for nombre in ("PRECHECK", "FOCO", "LIMPIEZA_INICIAL", "ESCRITURA", "LECTURA", "MULTILINEA", "UNICODE"):
        etapas.setdefault(nombre, EtapaResultado(nombre, "SKIPPED", {"motivo": motivo}))


# ----------------------------------------------------------------------------
# Orquestación de las 13 etapas.
# ----------------------------------------------------------------------------

def ejecutar_diagnostico(settings: Settings, carpeta: Path, logger: logging.Logger, huella_antes_bd: dict) -> dict:
    assert PERMITIR_ENVIO is False  # bloqueo interno, ver docstring del módulo
    contador = {"clics_bloqueados": 0, "submits_bloqueados": 0, "scripts_bloqueados": []}
    etapas: dict[str, EtapaResultado] = {}
    canonica = text_content = inner_text = None
    ok_insert: Optional[bool] = None
    comparaciones: dict[str, ComparacionTexto] = {}
    clasificacion: Optional[str] = None
    analisis: dict[str, Any] = {}
    huella_conv_antes: Optional[dict] = None
    huella_conv_despues: Optional[dict] = None

    opciones = Options()
    opciones.add_argument(f"--user-data-dir={settings.COPILOT_CHROME_PROFILE_DIR}")
    opciones.add_argument("--start-maximized")
    try:
        driver_real = webdriver.Chrome(options=opciones)
    except WebDriverException as exc:
        # Confirmado empíricamente (revisión de seguridad Fase 2B, §1/§2): el
        # candado de proceso único de Chrome sobre `--user-data-dir` hace
        # fallar aquí, con esta excepción, si el perfil YA está en uso (por
        # ejemplo, producción con una sesión abierta) -- nunca corrompe ni
        # duplica el perfil. Sin este `try`, esa falla segura se veía como un
        # traceback crudo en vez de un aborto limpio.
        logger.error(
            "No se pudo abrir Chrome sobre este perfil -- probablemente ya está en uso "
            "(por ejemplo, por el backend de producción): %s", exc,
        )
        vacio_contador = {"clics_bloqueados": 0, "submits_bloqueados": 0, "scripts_bloqueados": []}
        return _empaquetar(
            {}, "ABORTADO_PERFIL_EN_USO", settings.COPILOT_URL, None, settings.COPILOT_URL, None, {}, None, {},
            None, huella_antes_bd, huella_antes_bd, None, None, vacio_contador,
        )
    driver = _DriverInstrumentado(driver_real, contador)
    # Revisión de seguridad Fase 2C: este script SIEMPRE crea su propio Chrome
    # (nunca se adjunta a uno existente, ver §1 del informe) -- por eso, a
    # diferencia de una versión anterior de este archivo, SÍ debe cerrarlo.
    # `driver_real.quit()` corre en el `finally` de abajo, después de haber
    # guardado ya todos los artefactos críticos (capturas, HTML, huellas) --
    # nunca antes. Si `quit()` mismo falla, se registra pero no se relanza:
    # ya no queda nada más que hacer con el navegador. Esto NUNCA cierra un
    # Chrome preexistente: `driver_real` es exactamente el objeto que devolvió
    # la llamada a `webdriver.Chrome()` de más arriba, nada más.
    try:
        driver.get(settings.COPILOT_URL)
        # Fase 3B.1: SOLO diagnóstico -- nunca autoriza ni bloquea nada por sí
        # sola. Se lee inmediatamente después de `get()`, casi siempre en
        # medio de una redirección SSO todavía sin terminar (confirmado en la
        # corrida real del 2026-09-07: aquí se leyó login.microsoftonline.com
        # y la página YA era Copilot autenticado segundos después).
        url_navegacion_inmediata = driver.current_url
        url_estable_precheck: Optional[str] = None
        timeout = settings.COPILOT_LOAD_TIMEOUT_SECONDS
        host_permitido = urlparse(settings.COPILOT_URL).hostname or ""

        try:
            huella_conv_antes = leer_huella_conversacion(driver)
        except Exception as exc:
            logger.warning("No se pudo leer la huella de conversación al inicio: %s", exc)

        # Paso 4 (sección 5, Fase 3B.1): esperar host ESTABLE ANTES de
        # localizar nada. Si el composer llegara a existir en el DOM mientras
        # el host todavía es el de login, esta espera ni siquiera lo busca
        # todavía -- `localizar_instrumentado` corre recién después de que
        # esta función devuelva éxito.
        codigo_host, detalle_host = esperar_host_estable(
            driver, host_permitido=host_permitido, timeout_seconds=timeout,
            estabilidad_seconds=settings.COPILOT_URL_ESTABILIDAD_SEGUNDOS,
        )
        if codigo_host is not None:
            logger.error("Espera de host estable abortó: %s -- nunca se localizó el composer.", codigo_host)
            etapas["LOCALIZACION"] = EtapaResultado("LOCALIZACION", "SKIPPED", {"motivo": codigo_host})
            _rellenar_etapas_faltantes(etapas, f"host no estable: {codigo_host}")
            etapas["CONVERSACION_SIN_CAMBIOS"] = EtapaResultado(
                "CONVERSACION_SIN_CAMBIOS", "SKIPPED", {"motivo": "host no estable"},
            )
            etapa_url, etapa_bd, url_final, huella_bd_despues = _finalizar_url_y_bd(
                driver, url_navegacion_inmediata, huella_antes_bd, settings.META_DB_PATH, logger,
            )
            etapas["URL_SIN_CAMBIOS"] = etapa_url
            etapas["BASE_DATOS_SIN_CAMBIOS"] = etapa_bd
            resultado_host = (
                "CRITICAL_FAIL" if etapa_bd.estado == "CRITICAL_FAIL"
                else "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY" if etapa_bd.estado == "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY"
                else codigo_host
            )
            return _empaquetar(
                etapas, resultado_host, url_navegacion_inmediata, url_estable_precheck, url_final,
                None, {}, None, {}, None,
                huella_antes_bd, huella_bd_despues, huella_conv_antes, huella_conv_despues, contador,
                detalle_espera_host=detalle_host,
            )

        try:
            elemento, selector_usado = localizar_instrumentado(driver, CAJA_MENSAJE, timeout)
            etapas["LOCALIZACION"] = EtapaResultado("LOCALIZACION", "PASS", {"selector": selector_usado})
        except Exception as exc:
            logger.error("LOCALIZACION falló: %s", exc)
            etapas["LOCALIZACION"] = EtapaResultado("LOCALIZACION", "FAIL", {"error": str(exc)})
            _rellenar_etapas_faltantes(etapas, "LOCALIZACION falló")
            etapas["CONVERSACION_SIN_CAMBIOS"] = EtapaResultado(
                "CONVERSACION_SIN_CAMBIOS", "SKIPPED", {"motivo": "LOCALIZACION falló"},
            )
            etapa_url, etapa_bd, url_final, huella_bd_despues = _finalizar_url_y_bd(
                driver, url_navegacion_inmediata, huella_antes_bd, settings.META_DB_PATH, logger,
            )
            etapas["URL_SIN_CAMBIOS"] = etapa_url
            etapas["BASE_DATOS_SIN_CAMBIOS"] = etapa_bd
            resultado_localizacion = (
                "CRITICAL_FAIL" if etapa_bd.estado == "CRITICAL_FAIL"
                else "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY" if etapa_bd.estado == "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY"
                # Ítem 6/sección 7: ausencia del composer, sin evidencia
                # propia de una pantalla de login -- se nombra como posible
                # causa, nunca se afirma login confirmado sin evidencia.
                else LOCALIZACION_FALLIDA_POSIBLE_LOGIN
            )
            return _empaquetar(
                etapas, resultado_localizacion, url_navegacion_inmediata, url_estable_precheck, url_final,
                None, {}, None, {}, None,
                huella_antes_bd, huella_bd_despues, huella_conv_antes, huella_conv_despues, contador,
                detalle_espera_host=detalle_host,
            )

        etapas["VISIBILIDAD"] = EtapaResultado("VISIBILIDAD", "PASS" if elemento.is_displayed() else "FAIL", {})
        habilitado = elemento.is_enabled() and elemento.get_attribute("aria-disabled") != "true"
        etapas["HABILITACION"] = EtapaResultado("HABILITACION", "PASS" if habilitado else "FAIL", {})

        # Paso 6 (sección 5): recién ACÁ se vuelve a leer `current_url` -- ya
        # con el composer localizado y el host ya confirmado estable. Esta es
        # la ÚNICA lectura que autoriza el precheck de contenido de abajo.
        url_estable_precheck = driver.current_url

        # Sección 6: el HTML se guarda apenas se localiza el elemento, de
        # solo lectura -- incluso si el precheck de abajo aborta después.
        capturar(driver, carpeta, "01_antes.png")
        guardar_html_elemento(driver, elemento, carpeta / "composer_antes.html")

        # Sección 5, Fase 3A: precheck ANTES de tocar el composer. Si aborta,
        # NUNCA se enfoca, limpia ni escribe -- ni siquiera el composer con
        # texto preexistente se toca (se documenta hash/longitud, nunca se
        # sobrescribe ni se limpia).
        codigo_precheck, detalle_precheck = precheck_composer(
            driver, elemento, url_estable_precheck, settings.COPILOT_URL,
        )
        if codigo_precheck is not None:
            # Aborto SEGURO y CONTROLADO -- nunca se enfocó, limpió ni
            # escribió nada: no es un "CRITICAL_FAIL" (eso implica algo que
            # requiere limpieza manual). `resultado_global` lo distingue con
            # su propio código (mismo patrón que "ABORTADO_PERFIL_EN_USO"),
            # y la etapa en sí queda "FAIL" (no pasó), no "CRITICAL_FAIL".
            logger.error("PRECHECK abortó: %s -- no se toca el composer.", codigo_precheck)
            etapas["PRECHECK"] = EtapaResultado("PRECHECK", "FAIL", {"codigo": codigo_precheck, **detalle_precheck})
            _rellenar_etapas_faltantes(etapas, f"PRECHECK abortó: {codigo_precheck}")
            etapas["CONVERSACION_SIN_CAMBIOS"] = EtapaResultado(
                "CONVERSACION_SIN_CAMBIOS", "SKIPPED", {"motivo": "PRECHECK abortó"},
            )
            etapa_url, etapa_bd, url_final, huella_bd_despues = _finalizar_url_y_bd(
                driver, url_estable_precheck, huella_antes_bd, settings.META_DB_PATH, logger,
            )
            etapas["URL_SIN_CAMBIOS"] = etapa_url
            etapas["BASE_DATOS_SIN_CAMBIOS"] = etapa_bd
            resultado_precheck = (
                "CRITICAL_FAIL" if etapa_bd.estado == "CRITICAL_FAIL"
                else "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY" if etapa_bd.estado == "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY"
                else f"ABORTADO_PRECHECK_{codigo_precheck}"
            )
            return _empaquetar(
                etapas, resultado_precheck, url_navegacion_inmediata, url_estable_precheck, url_final,
                None, {}, None, {}, None,
                huella_antes_bd, huella_bd_despues, huella_conv_antes, huella_conv_despues, contador,
                detalle_espera_host=detalle_host,
            )
        etapas["PRECHECK"] = EtapaResultado("PRECHECK", "PASS", {})

        resultado_global = "COMPLETADO"
        try:
            driver.execute_script(JS_FOCUS, elemento)
            enfocado = bool(driver.execute_script(JS_ACTIVE_ELEMENT, elemento))
            etapas["FOCO"] = EtapaResultado("FOCO", "PASS" if enfocado else "FAIL", {})

            # Fase 5: ya no se emite ningún teclado acá -- PRECHECK (arriba)
            # ya exigió las tres lecturas vacías antes de llegar a este
            # punto, así que no hay nada que limpiar todavía. Esta etapa
            # queda como una verificación de solo lectura, nunca un
            # Ctrl+A/Backspace sobre un composer que ya se confirmó vacío.
            vacio_inicial, lecturas_ini = tres_lecturas_vacias(driver, elemento)
            etapas["LIMPIEZA_INICIAL"] = EtapaResultado(
                "LIMPIEZA_INICIAL", "PASS" if vacio_inicial else "FAIL",
                {"lecturas": lecturas_ini, "nota": "solo verificación -- PRECHECK ya exigió composer vacío"},
            )

            resultado_escritura_nativa = escribir_texto_multilinea_nativo(driver, elemento, TEXTO_DIAGNOSTICO)
            ok_insert = True
            capturar(driver, carpeta, "02_despues_escritura.png")
            guardar_html_elemento(driver, elemento, carpeta / "composer_despues.html")

            # Fase 5, sección 5: lectura CRUDA (tal cual) y lectura SEMÁNTICA
            # (marcadores internos de Lexical ya separados, nunca
            # descartados en silencio -- quedan en `marcadores_lexical` de
            # la etapa LECTURA) para las tres fuentes. Toda la clasificación
            # de fidelidad de abajo (EXACT_MATCH/MULTILINEA/UNICODE) compara
            # sobre la SEMÁNTICA -- es la que representa el contenido que
            # el usuario escribió, ver docstring del módulo.
            cruda_selenium = elemento.text or ""
            cruda_text_content = driver.execute_script(JS_TEXT_CONTENT, elemento) or ""
            cruda_inner_text = driver.execute_script(JS_INNER_TEXT, elemento) or ""
            clasif_selenium = clasificar_marcadores_lexical(cruda_selenium)
            clasif_text_content = clasificar_marcadores_lexical(cruda_text_content)
            clasif_inner_text = clasificar_marcadores_lexical(cruda_inner_text)
            canonica = clasif_selenium.semantica
            text_content = clasif_text_content.semantica
            inner_text = clasif_inner_text.semantica
            html_interno = (driver.execute_script(JS_INNER_HTML, elemento) or "")[:4000]
            hijos = driver.execute_script(JS_CHILD_NODES, elemento)
            cantidad_parrafos = driver.execute_script(JS_CONTAR_PARRAFOS, elemento)
            cantidad_nodos_lexical_text = driver.execute_script(JS_CONTAR_NODOS_LEXICAL_TEXT, elemento)

            comparaciones = {
                "selenium_text": comparar_textos(TEXTO_DIAGNOSTICO, canonica),
                "text_content": comparar_textos(TEXTO_DIAGNOSTICO, text_content),
                "inner_text": comparar_textos(TEXTO_DIAGNOSTICO, inner_text),
            }
            clasificacion = clasificar_lectura(TEXTO_DIAGNOSTICO, canonica, text_content, inner_text)
            analisis = {
                "selenium_text": analizar_lectura(canonica),
                "text_content": analizar_lectura(text_content),
                "inner_text": analizar_lectura(inner_text),
            }

            # Fase 5C, sección 6 -- VERIFICACIÓN FINAL: la fidelidad depende
            # de `comparar_parrafos_composer` (estructural), nunca de la
            # clasificación aplanada de arriba. Llegar a este punto sin que
            # `escribir_texto_multilinea_nativo` haya lanzado YA implica
            # `PARRAFOS_EXACT_MATCH` para el texto completo (esa función se
            # detiene de inmediato ante cualquier mismatch en cualquier
            # línea) -- se deriva explícitamente de `comparacion_estructural
            # .coincide` en vez de asumirlo, para no depender en silencio de
            # ese invariante si el código de arriba cambia en el futuro. Las
            # lecturas/clasificación aplanadas (`clasificacion`,
            # `comparaciones`) se CONSERVAN como evidencia auxiliar en el
            # artefacto -- nunca deciden PASS/FAIL: una diferencia aplanada
            # esperada (dos LF por salto de párrafo, un marcador interno de
            # Lexical en medio de la cadena acumulada) no es una diferencia
            # real de contenido del usuario.
            comparacion_estructural = resultado_escritura_nativa["comparacion_final"]
            parrafos_finales = resultado_escritura_nativa["parrafos_finales"] or []
            estado_texto = "PASS" if comparacion_estructural.coincide else "FAIL"

            etapas["LECTURA"] = EtapaResultado("LECTURA", estado_texto, {
                "clasificacion": clasificacion, "primaria": canonica, "text_content": text_content,
                "inner_text": inner_text, "html_interno": html_interno, "nodos_hijos": hijos,
                "cantidad_parrafos": cantidad_parrafos,
                "cantidad_nodos_lexical_text": cantidad_nodos_lexical_text,
                "mecanismo_escritura_ok": ok_insert,
                "mecanismo_escritura": "teclado_nativo",
                "historial_escritura": resultado_escritura_nativa["historial"],
                "marcadores_lexical": {
                    "selenium_text": clasif_selenium.marcadores_encontrados,
                    "text_content": clasif_text_content.marcadores_encontrados,
                    "inner_text": clasif_inner_text.marcadores_encontrados,
                },
                "comparacion_estructural": asdict(comparacion_estructural),
                "parrafos_finales": [asdict(p) for p in parrafos_finales],
                "diferencia_aplanada_no_gating": clasificacion != "EXACT_MATCH",
            })
            etapas["ESCRITURA"] = EtapaResultado("ESCRITURA", estado_texto, {})
            etapas["MULTILINEA"] = EtapaResultado("MULTILINEA", estado_texto, {
                "auxiliar_aplanado": evaluar_multilinea(TEXTO_DIAGNOSTICO, canonica).detalle,
            })
            etapas["UNICODE"] = EtapaResultado(
                "UNICODE", estado_texto,
                {"nota": "PASS deriva de comparar_parrafos_composer (estructural); la comparación aplanada "
                         "queda como evidencia auxiliar, nunca gating (Fase 5C, sección 6).",
                 "auxiliar_aplanado_coincide": comparaciones["selenium_text"].coincide},
            )

            if driver.current_url != url_estable_precheck:
                logger.error("La URL cambió durante la escritura -- no se toca más el composer.")
                etapas["LIMPIEZA_FINAL"] = EtapaResultado(
                    "LIMPIEZA_FINAL", "CRITICAL_FAIL", {"motivo": "la URL cambió antes de poder limpiar"},
                )
                resultado_global = "CRITICAL_FAIL"
                capturar(driver, carpeta, "03_despues_limpieza.png")
                guardar_html_elemento(driver, elemento, carpeta / "composer_limpio.html")
                logger.error("ADVERTENCIA: limpie el composer manualmente -- este script no reintenta.")
            else:
                resultado_limpieza = limpiar_composer_nativo(
                    driver, elemento, texto_diagnostico_escrito=TEXTO_DIAGNOSTICO,
                )
                capturar(driver, carpeta, "03_despues_limpieza.png")
                guardar_html_elemento(driver, elemento, carpeta / "composer_limpio.html")
                if resultado_limpieza["resultado"] == "PASS":
                    etapas["LIMPIEZA_FINAL"] = EtapaResultado(
                        "LIMPIEZA_FINAL", "PASS",
                        {"mecanismo": "teclado_nativo", "lecturas": resultado_limpieza["lecturas"]},
                    )
                else:
                    etapas["LIMPIEZA_FINAL"] = EtapaResultado(
                        "LIMPIEZA_FINAL", "CRITICAL_FAIL",
                        {"mecanismo": "teclado_nativo", "codigo": resultado_limpieza["resultado"],
                         **{k: v for k, v in resultado_limpieza.items() if k != "resultado"}},
                    )
                    resultado_global = "CRITICAL_FAIL"
                    logger.error("ADVERTENCIA: la limpieza final NO dejó las tres lecturas vacías -- límpielo a mano.")
        except StaleElementReferenceException as exc:
            # El elemento cambió de identidad en el DOM -- volver a localizarlo
            # podría actuar sobre un nodo distinto al que se escribió. Mayor
            # riesgo que dejarlo para revisión manual: no se reintenta nada.
            logger.exception("Elemento 'stale' -- no se reintenta, no se interactúa más: %s", exc)
            etapas["LIMPIEZA_FINAL"] = EtapaResultado("LIMPIEZA_FINAL", "CRITICAL_FAIL", {"motivo": f"elemento stale: {exc}"})
            resultado_global = "CRITICAL_FAIL"
            _rellenar_etapas_faltantes(etapas, "elemento stale")
        except WebDriverException as exc:
            # Sesión/navegador no responde (desconexión, ventana cerrada, etc.):
            # no hay forma segura de confirmar ni de limpiar. No se interactúa más.
            logger.exception("Navegador/sesión no responde -- no se interactúa más: %s", exc)
            etapas["LIMPIEZA_FINAL"] = EtapaResultado(
                "LIMPIEZA_FINAL", "CRITICAL_FAIL", {"motivo": f"navegador/sesión no responde: {exc}"},
            )
            resultado_global = "CRITICAL_FAIL"
            _rellenar_etapas_faltantes(etapas, "navegador/sesión no responde")
        except Exception as exc:
            logger.exception("Excepción durante escritura/limpieza: %s", exc)
            # Limpieza de emergencia SOLO si la URL sigue siendo la esperada --
            # si cambió, tocar el DOM podría actuar sobre una página distinta
            # (mayor riesgo que dejarlo como está para revisión manual).
            try:
                if driver.current_url == url_estable_precheck:
                    # `texto_diagnostico_escrito=None`: a mitad de una
                    # excepción el contenido real es parcial y desconocido
                    # por diseño -- se omite a propósito la precondición de
                    # "contenido exclusivamente esperado" que sí exige la
                    # limpieza normal, pero la verificación de las tres
                    # lecturas vacías DESPUÉS sigue siendo obligatoria.
                    resultado_limpieza_emergencia = limpiar_composer_nativo(
                        driver, elemento, texto_diagnostico_escrito=None,
                    )
                    # Fase 5C, sección 7 (brecha de observabilidad cerrada --
                    # la corrida real 20260908_115742 terminó sin estos dos
                    # artefactos): captura y HTML SIEMPRE, sin importar si la
                    # limpieza de emergencia dio PASS o CLEANUP_CRITICAL_FAIL
                    # -- mismo patrón que la limpieza normal, más abajo.
                    capturar(driver, carpeta, "03_despues_limpieza.png")
                    guardar_html_elemento(driver, elemento, carpeta / "composer_limpio.html")
                    if resultado_limpieza_emergencia["resultado"] == "PASS":
                        etapas["LIMPIEZA_FINAL"] = EtapaResultado(
                            "LIMPIEZA_FINAL", "PASS",
                            {"nota": "limpieza de emergencia tras excepción", "mecanismo": "teclado_nativo"},
                        )
                        resultado_global = "FALLO"
                    else:
                        etapas["LIMPIEZA_FINAL"] = EtapaResultado(
                            "LIMPIEZA_FINAL", "CRITICAL_FAIL",
                            {"nota": "limpieza de emergencia tras excepción no dejó las tres lecturas vacías",
                             "mecanismo": "teclado_nativo",
                             **{k: v for k, v in resultado_limpieza_emergencia.items() if k != "resultado"}},
                        )
                        resultado_global = "CRITICAL_FAIL"
                        logger.error("ADVERTENCIA: la limpieza de emergencia NO dejó las tres lecturas vacías -- límpielo a mano.")
                else:
                    etapas["LIMPIEZA_FINAL"] = EtapaResultado(
                        "LIMPIEZA_FINAL", "CRITICAL_FAIL",
                        {"motivo": "URL distinta tras la excepción, no se intentó limpiar"},
                    )
                    resultado_global = "CRITICAL_FAIL"
            except Exception as exc2:
                etapas["LIMPIEZA_FINAL"] = EtapaResultado("LIMPIEZA_FINAL", "CRITICAL_FAIL", {"motivo": str(exc2)})
                resultado_global = "CRITICAL_FAIL"
            _rellenar_etapas_faltantes(etapas, str(exc))

        try:
            huella_conv_despues = leer_huella_conversacion(driver)
        except Exception as exc:
            logger.warning("No se pudo leer la huella de conversación al final: %s", exc)

        if huella_conv_antes is not None and huella_conv_despues is not None:
            etapas["CONVERSACION_SIN_CAMBIOS"] = evaluar_conversacion_sin_cambios(huella_conv_antes, huella_conv_despues)
        else:
            etapas["CONVERSACION_SIN_CAMBIOS"] = EtapaResultado(
                "CONVERSACION_SIN_CAMBIOS", "SKIPPED",
                {"motivo": "no se pudo leer la huella de conversación en algún extremo"},
            )

        etapa_url, etapa_bd, url_final, huella_bd_despues = _finalizar_url_y_bd(
            driver, url_estable_precheck, huella_antes_bd, settings.META_DB_PATH, logger,
        )
        etapas["URL_SIN_CAMBIOS"] = etapa_url
        etapas["BASE_DATOS_SIN_CAMBIOS"] = etapa_bd

        if resultado_global == "COMPLETADO":
            if any(e.estado == "CRITICAL_FAIL" for e in etapas.values()):
                resultado_global = "CRITICAL_FAIL"
            elif any(e.estado == "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY" for e in etapas.values()):
                # Fase 3A: una corrida invalidada por actividad ajena NO
                # demuestra nada sobre la inyección -- ni un FALLO real de
                # texto ni un COMPLETADO limpio son conclusiones válidas
                # sobre ESTA corrida. Gana sobre FALLO/NEEDS_REVIEW/COMPLETADO,
                # pero nunca sobre CRITICAL_FAIL (la seguridad manda igual).
                resultado_global = "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY"
            elif any(e.estado == "FAIL" for e in etapas.values()):
                resultado_global = "FALLO"
            elif any(e.estado == "NEEDS_REVIEW" for e in etapas.values()):
                resultado_global = "NEEDS_REVIEW"

        return _empaquetar(
            etapas, resultado_global, url_navegacion_inmediata, url_estable_precheck, url_final,
            canonica, comparaciones, clasificacion, analisis, ok_insert,
            huella_antes_bd, huella_bd_despues, huella_conv_antes, huella_conv_despues, contador,
            text_content=text_content, inner_text=inner_text, detalle_espera_host=detalle_host,
        )
    finally:
        try:
            driver_real.quit()
        except Exception as exc:
            logger.warning("driver.quit() falló al cerrar el Chrome creado por este diagnóstico: %s", exc)


def _finalizar_url_y_bd(
    driver, url_inicial: str, huella_antes: dict, meta_db_path: Path, logger: logging.Logger,
) -> tuple[EtapaResultado, EtapaResultado, str, dict]:
    try:
        url_final = driver.current_url
    except Exception:
        url_final = ""
    url_sin_cambios = url_final == url_inicial
    etapa_url = EtapaResultado(
        "URL_SIN_CAMBIOS", "PASS" if url_sin_cambios else "FAIL",
        {"url_inicial": redactar_url(url_inicial), "url_final": redactar_url(url_final)},
    )
    if not url_sin_cambios:
        logger.error("URL_SIN_CAMBIOS falló (host/tipo/hash local únicamente en el log).")

    conn = conexion_solo_lectura(meta_db_path)
    try:
        huella_despues = calcular_huella_bd(conn)
    finally:
        conn.close()
    clasificacion_bd = clasificar_cambio_huella_bd(huella_antes, huella_despues)
    etapa_bd = EtapaResultado(
        "BASE_DATOS_SIN_CAMBIOS", clasificacion_bd,
        {"antes": huella_antes, "despues": huella_despues},
    )
    if clasificacion_bd == "CRITICAL_FAIL":
        logger.error("BASE_DATOS_SIN_CAMBIOS: CRITICAL_FAIL -- cambió una columna crítica de Copilot.")
    elif clasificacion_bd == "RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY":
        logger.warning(
            "BASE_DATOS_SIN_CAMBIOS: RUN_INVALIDATED_BY_CONCURRENT_ACTIVITY -- cambió algo AJENO a "
            "Copilot (scraping/preparación/reutilización/reprocesamiento/recuperación) durante la "
            "corrida. Esto NO demuestra un fallo de inyección -- repetir en una ventana sin actividad."
        )
    return etapa_url, etapa_bd, url_final, huella_despues


def _empaquetar(
    etapas: dict[str, EtapaResultado], resultado_global: str,
    url_navegacion_inmediata: str, url_estable_precheck: Optional[str], url_final: str,
    canonica: Optional[str], comparaciones: dict[str, ComparacionTexto], clasificacion: Optional[str],
    analisis: dict[str, Any], ok_insert: Optional[bool],
    huella_bd_antes: dict, huella_bd_despues: Optional[dict],
    huella_conv_antes: Optional[dict], huella_conv_despues: Optional[dict],
    contador: dict[str, Any], text_content: Optional[str] = None, inner_text: Optional[str] = None,
    detalle_espera_host: Optional[dict[str, Any]] = None,
) -> dict:
    return {
        "timestamp": datetime.now().isoformat(),
        "pid": os.getpid(),
        # Sección 2/6/7, Fase 3B.1: tres URLs separadas -- nunca una URL
        # completa, solo host/tipo/hash local. Solo `url_estable_precheck`
        # autorizó algo (puede ser `None` si se abortó antes de llegar ahí);
        # `url_navegacion_inmediata` es evidencia del recorrido SSO, JAMÁS
        # una autorización por sí sola.
        "url_navegacion_inmediata": redactar_url(url_navegacion_inmediata),
        "url_estable_precheck": redactar_url(url_estable_precheck) if url_estable_precheck else None,
        "url_final": redactar_url(url_final),
        # Historial de hosts observados durante la espera de estabilidad
        # (sección 6/6.12) -- cada entrada ya sale redactada de
        # `esperar_host_estable` (`redactar_url`, nunca la URL completa).
        # Incluye tiempos hasta el host permitido/de estabilidad y el motivo
        # de timeout, si lo hubo -- todo dentro del mismo dict, sin inventar
        # claves que no existan para el código de resultado de esta corrida.
        "detalle_espera_host": detalle_espera_host,
        "selector_utilizado": etapas["LOCALIZACION"].detalle.get("selector") if "LOCALIZACION" in etapas else None,
        # Sección 5: las cuatro lecturas crudas + repr/longitud/code points/LF/CR.
        "expected_raw": TEXTO_DIAGNOSTICO,
        "selenium_text_raw": canonica,
        "text_content_raw": text_content,
        "inner_text_raw": inner_text,
        "analisis_lectura": analisis or None,
        "comparaciones": {nombre: cmp.__dict__ for nombre, cmp in comparaciones.items()} or None,
        "clasificacion_lectura": clasificacion,
        "mecanismo_escritura_ok": ok_insert,
        "mecanismo_escritura": "teclado_nativo",
        "etapas": {nombre: {"estado": e.estado, "detalle": e.detalle} for nombre, e in etapas.items()},
        "base_de_datos_antes": huella_bd_antes,
        "base_de_datos_despues": huella_bd_despues,
        "huella_conversacion_antes": huella_conv_antes,
        "huella_conversacion_despues": huella_conv_despues,
        # Sección 3: propiedades CALCULADAS desde contadores reales de
        # instrumentación, nunca una constante autodeclarada.
        "confirmacion_cero_clics": contador["clics_bloqueados"] == 0,
        "confirmacion_cero_submits": contador["submits_bloqueados"] == 0,
        "confirmacion_cero_scripts_no_permitidos": len(contador["scripts_bloqueados"]) == 0,
        "scripts_bloqueados_detectados": list(contador["scripts_bloqueados"]),
        # Estas dos SÍ son verificables solo por ausencia de capacidad en el
        # código (grep): el archivo no importa ningún selector de adjuntos ni
        # abre ninguna conexión de escritura a SQLite en ningún punto.
        "confirmacion_cero_adjuntos": True,
        "confirmacion_cero_escrituras_sqlite": True,
        "resultado_global": resultado_global,
    }


# ----------------------------------------------------------------------------
# CLI.
# ----------------------------------------------------------------------------

def mostrar_plan() -> None:
    print("Plan del diagnóstico (nada de esto se ejecutó todavía):\n")
    print("  URL de destino: (COPILOT_URL de la configuración, nunca un chat_url real)")
    print(f"  Texto de diagnóstico:\n    {TEXTO_DIAGNOSTICO!r}\n")
    print("  Etapas medidas, en orden:")
    for nombre in ETAPAS_EN_ORDEN:
        print(f"    - {nombre}")
    print(
        "\n  Garantías: 'cero clics'/'cero submits' están instrumentados (no son una "
        "constante autodeclarada) -- solo se ejecutan scripts JS exactos, en lista "
        "blanca; cualquier otro se bloquea antes de llegar al navegador. Se lee, sin "
        "interactuar, la cantidad de mensajes de usuario/Copilot y una huella local del "
        "último mensaje ANTES y DESPUÉS -- si cambia algo, CRITICAL_FAIL. Nunca busca el "
        "botón Enviar, nunca adjunta archivos, nunca escribe en la base de datos, nunca "
        "cierra la sesión existente. Las URLs se redactan en los artefactos (host/tipo/hash).\n"
        "  Falta --confirmar-solo-escritura: no se abrió ni se modificó ningún navegador."
    )


def crear_carpeta_diagnostico(base: Optional[Path]) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    raiz = base or (Path(tempfile.gettempdir()) / "gtg_bidata_diagnostico_composer")
    carpeta = raiz / timestamp
    carpeta.mkdir(parents=True, exist_ok=False)
    return carpeta


def preparar_log(ruta: Path) -> logging.Logger:
    logger = logging.getLogger("diagnostico_composer_copilot")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formato = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    archivo = logging.FileHandler(ruta, encoding="utf-8")
    archivo.setFormatter(formato)
    logger.addHandler(archivo)
    consola = logging.StreamHandler()
    consola.setFormatter(formato)
    logger.addHandler(consola)
    return logger


def guardar_artefactos(carpeta: Path, resultado: dict) -> None:
    (carpeta / "resultado.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2, default=str), encoding="utf-8",
    )
    (carpeta / "db_antes.json").write_text(
        json.dumps(resultado["base_de_datos_antes"], ensure_ascii=False, indent=2), encoding="utf-8",
    )
    (carpeta / "db_despues.json").write_text(
        json.dumps(resultado["base_de_datos_despues"], ensure_ascii=False, indent=2), encoding="utf-8",
    )
    comparaciones = resultado.get("comparaciones")
    if comparaciones:
        bloques = []
        for nombre, comparacion in comparaciones.items():
            bloques.append(
                f"--- {nombre} ---\n"
                f"Coincide: {comparacion['coincide']}\n"
                f"Longitud esperada: {comparacion['longitud_esperada']} / observada: {comparacion['longitud_observada']}\n"
                f"Índice primera diferencia: {comparacion['indice_primera_diferencia']}\n"
                f"Carácter esperado: {comparacion['caracter_esperado']!r} (U+{comparacion['codigo_unicode_esperado']})\n"
                f"Carácter observado: {comparacion['caracter_observado']!r} (U+{comparacion['codigo_unicode_observado']})\n\n"
                f"{comparacion['diff_legible']}\n"
            )
        contenido = "\n".join(bloques)
    else:
        contenido = "(no se llegó a escribir texto: ver etapa LOCALIZACION/VISIBILIDAD/HABILITACION)\n"
    (carpeta / "diff_texto.txt").write_text(contenido, encoding="utf-8")


def _asegurar_perfil_persistente_cerrado(settings: Settings, logger: logging.Logger) -> bool:
    """Sección 2/3, Fase 3A: si un `chrome.exe` YA usa el perfil (la sesión
    persistente de GTG.BIDATA, abierta con el botón "Abrir perfil para
    iniciar sesión"), este script NUNCA la cierra por sí mismo -- eso exigiría
    una llamada HTTP AUTENTICADA (`POST /api/admin/copilot/profile/close`,
    protegida por `require_admin`) desde un script sin sesión ni cookies:
    exactamente la "llamada HTTP insegura" que el encargo pide evitar. En vez
    de eso, mantiene el candado YA adquirido (por el llamador) y le pide al
    operador que la cierre desde la acción OFICIAL de la interfaz (botón
    "Cerrar navegador", que llama a ese mismo endpoint) -- y espera su
    confirmación explícita con un `input()` BLOQUEANTE (nunca un `sleep` ni
    un reintento ciego): el candado sigue tomado durante toda la espera, así
    que la ventana entre "cerrar el perfil" y "tener el candado" quedó
    cerrada por construcción, no por temporización.

    Devuelve True si se confirmó que el perfil no está en uso (o si el
    chequeo best-effort no pudo determinarlo, mismo criterio que ya usaba
    este chequeo antes de la Fase 3A)."""
    uso = hay_chrome_usando_perfil(settings.COPILOT_CHROME_PROFILE_DIR)
    if uso is not True:
        if uso is None:
            logger.warning(
                "No se pudo confirmar por proceso si el perfil está en uso (chequeo best-effort "
                "no disponible en este entorno); se continúa porque no hay evidencia de que lo esté. "
                "Si SÍ está en uso, Chrome mismo rechazará abrir una segunda sesión con "
                "SessionNotCreatedException (confirmado empíricamente, ver informe)."
            )
        return True
    logger.warning(
        "Hay un chrome.exe usando el perfil de Copilot -- probablemente la sesión persistente de "
        "GTG.BIDATA. Cerrala AHORA desde la interfaz ('Cerrar navegador', POST /profile/close) y "
        "confirmá acá cuando haya terminado."
    )
    input("Presioná ENTER después de cerrar el perfil desde la interfaz (Ctrl+C para abortar)... ")
    if hay_chrome_usando_perfil(settings.COPILOT_CHROME_PROFILE_DIR) is True:
        logger.error("Sigue detectándose un chrome.exe usando el perfil -- no se abre un segundo Chrome.")
        return False
    return True


def main(argv: Optional[list[str]] = None) -> int:
    assert PERMITIR_ENVIO is False, "PERMITIR_ENVIO debe permanecer False -- bloqueo interno no negociable."

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--confirmar-solo-escritura", action="store_true",
        help="Autorización manual explícita. Sin esto, solo se muestra el plan.",
    )
    parser.add_argument(
        "--carpeta-salida", type=Path, default=None,
        help="Carpeta donde guardar los artefactos (por defecto, una carpeta con timestamp fuera del repo).",
    )
    args = parser.parse_args(argv)

    if not args.confirmar_solo_escritura:
        mostrar_plan()
        return 0

    settings = get_settings()
    if settings.COPILOT_CHROME_PROFILE_DIR is None:
        print("COPILOT_CHROME_PROFILE_DIR no está configurado -- abortando sin abrir nada.")
        return 1

    carpeta = crear_carpeta_diagnostico(args.carpeta_salida)
    logger = preparar_log(carpeta / "diagnostico.log")

    conn = conexion_solo_lectura(settings.META_DB_PATH)
    try:
        if hay_item_activo(conn):
            logger.error(
                "Hay un item en ENVIANDO_COPILOT/PROCESANDO_COPILOT -- el backend parece estar "
                "usando la sesión ahora mismo. Abortando sin abrir un segundo navegador."
            )
            return 1
        huella_antes = calcular_huella_bd(conn)
    finally:
        conn.close()

    # Fase 3A, sección 1: informativo, nunca decide nada por sí solo (los
    # metadatos del candado NUNCA son el mecanismo real, ver
    # `copilot_process_lock`) -- solo avisa si el archivo tiene rastro de un
    # diagnóstico anterior.
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    metadatos_previos = copilot_process_lock.leer_metadatos(lock_path)
    if metadatos_previos is not None and metadatos_previos.proposito == "diagnostico_composer":
        logger.warning(
            "El archivo de candado tiene metadatos de un diagnóstico anterior (pid=%s, adquirido %s) "
            "-- informativo únicamente, no bloquea nada por sí solo.",
            metadatos_previos.pid, metadatos_previos.adquirido_en,
        )

    # Candado INTERPROCESO (Fase 2C/3A): el MISMO que usa el bridge
    # productivo (`app.core.copilot_process_lock`). Se adquiere ANTES de
    # comprobar/pedir el cierre del perfil persistente -- a propósito
    # (sección 3): así se cierra la ventana entre "cerrar el perfil" y
    # "adquirir el candado". Desde este punto y hasta liberarlo (después de
    # que `ejecutar_diagnostico` cierre su propio WebDriver, `driver_real
    # .quit()` en su `finally`, dentro de este `with`), ningún
    # `abrir_perfil`/`iniciar_envio`/coordinador puede abrir un Chrome nuevo
    # ni reservar un item.
    try:
        with copilot_process_lock.adquirir(
            lock_path, proposito="diagnostico_composer",
            timeout_seconds=settings.COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS,
        ):
            if not _asegurar_perfil_persistente_cerrado(settings, logger):
                return 1
            resultado = ejecutar_diagnostico(settings, carpeta, logger, huella_antes)
    except copilot_process_lock.CopilotProcessLockOcupadoError as exc:
        logger.error(
            "El candado interproceso de Copilot ya está en uso (probablemente producción) -- "
            "abortando sin abrir Chrome: %s", exc,
        )
        return 1

    guardar_artefactos(carpeta, resultado)
    logger.info("Diagnóstico terminado: %s. Artefactos en: %s", resultado["resultado_global"], carpeta)
    return 0 if resultado["resultado_global"] in ("COMPLETADO", "NEEDS_REVIEW") else 1


if __name__ == "__main__":
    raise SystemExit(main())
