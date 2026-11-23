"""Implementación real (Selenium) de `CopilotDriverPort` (fase 2B).

Importado PEREZOSAMENTE por `copilot_bridge_service._crear_driver` --
adrede: así el resto del backend, y TODA la suite de pruebas (que usa un
doble puro, `FakeCopilotDriver`, sin Selenium ni Chrome real -- ver ALCANCE
ESTRICTO "No usar Copilot real durante pytest"), no dependen de que
`selenium`/Chrome estén instalados para poder arrancar o importarse.

Cada selector viene de `copilot_selectors.py` -- este archivo nunca declara
uno propio disperso. Nunca clics por coordenadas, nunca posiciones fijas.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from typing import Optional, Protocol

from selenium import webdriver
from selenium.common.exceptions import (
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.remote.remote_connection import RemoteConnection
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import WebDriverWait

from pathlib import Path

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.exceptions import (
    TogroupCopilotAdjuntoRechazadoError,
    TogroupCopilotComposerEstructuraInvalidaError,
    TogroupCopilotComposerNoVacioError,
    TogroupCopilotLimiteDiarioError,
)
from app.services import copilot_composer_verification as verification
from app.services.copilot_selectors import (
    BOTON_ENVIAR,
    BOTON_MAS_CHAT,
    BOTONES_CON_MENU_CSS,
    BOTONES_QUITAR_ADJUNTO,
    CAJA_MENSAJE,
    PREFIJO_QUITAR_ADJUNTO,
    INDICADOR_ERROR_ADJUNTO,
    INDICADOR_PROGRESO_ADJUNTO,
    INPUT_ARCHIVO_ADJUNTO,
    MENSAJE_COPILOT_ACCION_COPIAR,
    MENSAJE_COPILOT_CONTENIDO,
    MENSAJE_COPILOT_RESPUESTA_FINAL,
    MENSAJE_COPILOT_ULTIMO,
    MENSAJE_USUARIO_ULTIMO,
    OPCION_ELIMINAR_CHAT,
    SELECTOR_MODELOS_BOTON,
    SELECTOR_MODELOS_SUBMENU_GPT,
    TEXTOS_AVISO_LIMITE_DIARIO,
    Selector,
    boton_quitar_adjunto,
    chip_adjunto_por_nombre,
    coincide_modelo_seleccionado,
    coincide_opcion_modelo,
    fila_chat_por_id,
    opcion_modelo_objetivo,
)
from app.services.copilot_url_utils import es_url_conversacion_especifica, id_conversacion

_BY = {"css": By.CSS_SELECTOR, "xpath": By.XPATH}

#: Textos de `[role="alert"]` CONFIRMADOS benignos -- no un rechazo de
#: Copilot, así que `hay_error_carga` los excluye. Confirmado el 2026-09-09
#: contra Copilot real, item TG10911576: disclaimer informativo de OneDrive
#: al subir un adjunto desde el dispositivo con una cuenta de trabajo/
#: escuela, sin mención de archivo ni motivo de rechazo.
#: Pega `texto` (arguments[1]) en el composer (arguments[0]) con un `paste`
#: sintético de text/plain -- ver `enviar_prompt`.
_JS_PEGAR = (
    "const dt = new DataTransfer(); dt.setData('text/plain', arguments[1]);"
    "arguments[0].dispatchEvent(new ClipboardEvent('paste',"
    " {clipboardData: dt, bubbles: true, cancelable: true}));"
)

_AVISOS_BENIGNOS_CARGA = frozenset({
    "La carga desde el dispositivo enviará una copia a OneDrive "
    "(trabajo o escuela). Administrar cargas",
})

_JS_TEXTO_PAGINA = "return document.body ? document.body.innerText : '';"


def linea_aviso_limite_diario(texto_pagina: str) -> Optional[str]:
    """La línea del aviso de límite diario dentro del texto visible de la
    página, o None. Por texto y no por selector: el markup del aviso no está
    confirmado (ver `copilot_selectors.TEXTOS_AVISO_LIMITE_DIARIO`)."""
    for linea in texto_pagina.splitlines():
        if any(marca in linea.lower() for marca in TEXTOS_AVISO_LIMITE_DIARIO):
            return linea.strip()
    return None


class _ElementoConTexto(Protocol):
    @property
    def text(self) -> str: ...

    def get_attribute(self, nombre: str, /) -> Optional[str]: ...


def _localizar(driver, selector: Selector, timeout: float) -> WebElement:
    """Prueba cada candidato del selector, en orden, hasta encontrar uno --
    `selector.error` si ninguno aparece dentro del timeout."""
    fin = time.monotonic() + timeout
    ultimo_exc: Optional[Exception] = None
    for candidato in selector.candidatos:
        restante = max(0.5, fin - time.monotonic())
        try:
            return WebDriverWait(driver, restante).until(
                lambda d, c=candidato: d.find_element(_BY[c.estrategia], c.valor)
            )
        except Exception as exc:  # noqa: BLE001 -- se prueba el siguiente candidato
            ultimo_exc = exc
            continue
    raise RuntimeError(selector.error) from ultimo_exc


def _localizar_todos(driver, selector: Selector) -> list[WebElement]:
    for candidato in selector.candidatos:
        elementos = driver.find_elements(_BY[candidato.estrategia], candidato.valor)
        if elementos:
            return elementos
    return []


def _texto_visible(elemento: _ElementoConTexto) -> str:
    texto = elemento.get_attribute("innerText")
    if texto is None:
        texto = elemento.text
    return texto.strip()


def _categoria_gpt(driver) -> Optional[WebElement]:
    for candidato in SELECTOR_MODELOS_SUBMENU_GPT.candidatos:
        for elemento in driver.find_elements(_BY[candidato.estrategia], candidato.valor):
            try:
                lineas = [linea.strip().casefold() for linea in _texto_visible(elemento).splitlines() if linea.strip()]
            except StaleElementReferenceException:
                continue  # el menú se re-renderizó: WebDriverWait vuelve a buscar
            if lineas and lineas[0] == "gpt" and all(linea == "openai" for linea in lineas[1:]):
                return elemento
    return None


def _opcion_modelo(driver, nombre_modelo: str) -> Optional[WebElement]:
    selector = opcion_modelo_objetivo(nombre_modelo)
    for candidato in selector.candidatos:
        for elemento in driver.find_elements(_BY[candidato.estrategia], candidato.valor):
            try:
                if coincide_opcion_modelo(_texto_visible(elemento), nombre_modelo):
                    return elemento
            except StaleElementReferenceException:
                continue
    return None


def _textos_opciones(driver, nombre_modelo: str) -> list[str]:
    """Primera línea de cada ítem de menú visible, solo para el mensaje de error."""
    textos: list[str] = []
    for candidato in opcion_modelo_objetivo(nombre_modelo).candidatos:
        for elemento in driver.find_elements(_BY[candidato.estrategia], candidato.valor):
            try:
                linea = _texto_visible(elemento).splitlines()[:1]
            except StaleElementReferenceException:
                continue
            if linea and linea[0].strip() and linea[0].strip() not in textos:
                textos.append(linea[0].strip()[:60])
    return textos[:12]


def _botones_con_menu_vistos(driver) -> list[str]:
    """Describe (id, aria-label, primera línea de texto) los botones con menú
    presentes, solo para el mensaje de error de `_boton_selector_modelos`."""
    vistos: list[str] = []
    for elemento in driver.find_elements(By.CSS_SELECTOR, BOTONES_CON_MENU_CSS)[:40]:
        try:
            ident = elemento.get_attribute("id") or ""
            etiqueta = elemento.get_attribute("aria-label") or ""
            lineas = _texto_visible(elemento).splitlines()
        except StaleElementReferenceException:
            continue
        texto = lineas[0].strip() if lineas else ""
        partes = (f"id={ident}" if ident else "", f"aria-label={etiqueta}" if etiqueta else "",
                  f"texto={texto}" if texto else "")
        descripcion = " ".join(p for p in partes if p)[:90]
        if descripcion and descripcion not in vistos:
            vistos.append(descripcion)
    return vistos[:12]


def _boton_selector_modelos(driver, timeout: float) -> WebElement:
    """Revisa TODOS los candidatos en cada vuelta: con `_localizar` el
    primero se llevaba el timeout entero y el resto solo 0,5 s. Si ninguno
    aparece, el error lista los botones con menú que sí hay en pantalla."""
    try:
        return WebDriverWait(driver, timeout).until(
            lambda d: next(iter(_localizar_todos(d, SELECTOR_MODELOS_BOTON)), None)
        )
    except TimeoutException as exc:
        vistos = _botones_con_menu_vistos(driver)
        raise RuntimeError(f"{SELECTOR_MODELOS_BOTON.error} Botones con menú vistos: {vistos!r}.") from exc


def _modelo_seleccionado(driver, nombre_modelo: str) -> bool:
    for candidato in SELECTOR_MODELOS_BOTON.candidatos:
        for elemento in driver.find_elements(_BY[candidato.estrategia], candidato.valor):
            try:
                if coincide_modelo_seleccionado(_texto_visible(elemento), nombre_modelo):
                    return True
            except StaleElementReferenceException:
                continue
    return False



_USER_DATA_DIR = re.compile(r'--user-data-dir=(?:"([^"]+)"|(\S+))')


def _perfil_tomado(perfil: Path) -> bool:
    """Chrome en Windows mantiene `<perfil>/lockfile` abierto en exclusiva
    mientras vive; si se puede borrar, nadie lo tiene."""
    try:
        (perfil / "lockfile").unlink()
    except FileNotFoundError:
        return False
    except PermissionError:
        return True
    return False


def cerrar_chrome_huerfano(perfil_dir: str) -> list[int]:
    """Pedido 2026-10-28: un Chrome que el backend perdió de vista (un `quit()`
    que falló a medias, una apertura que falló después de lanzar Chrome, un
    reinicio del backend) sigue vivo con el perfil DEDICADO tomado, y cada
    apertura nueva se le entrega a esa ventana vieja: chromedriver espera 60 s
    y falla con `DevToolsActivePort file doesn't exist`. Solo se llama cuando
    el backend no tiene navegador propio para este perfil, así que cualquier
    Chrome principal con este `--user-data-dir` exacto es huérfano. Devuelve
    los PID cerrados."""
    perfil = Path(perfil_dir)
    if os.name != "nt" or not _perfil_tomado(perfil):
        return []
    salida = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
         "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"],
        capture_output=True, text=True, timeout=30,
    ).stdout.strip()
    procesos = json.loads(salida) if salida else []
    if isinstance(procesos, dict):
        procesos = [procesos]
    objetivo = os.path.normcase(os.path.abspath(perfil))
    cerrados = []
    for proc in procesos:
        linea = proc.get("CommandLine") or ""
        m = _USER_DATA_DIR.search(linea)
        # `--type=` == proceso hijo (renderer, gpu...): cae con el principal.
        if "--type=" in linea or not m:
            continue
        if os.path.normcase(os.path.abspath(m.group(1) or m.group(2))) != objetivo:
            continue
        subprocess.run(["taskkill", "/PID", str(proc["ProcessId"]), "/T", "/F"], capture_output=True, timeout=30)
        cerrados.append(proc["ProcessId"])
    for _ in range(20):  # el lockfile se libera cuando el proceso termina de morir
        if not _perfil_tomado(perfil):
            break
        time.sleep(0.25)
    if cerrados:
        get_logger().warning("Copilot: se cerró un Chrome huérfano con el perfil %s (PID %s).", perfil.name, cerrados)
    return cerrados


class SeleniumCopilotDriver:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._webdriver: Optional[webdriver.Chrome] = None
        #: Cantidad de turnos de Copilot ya presentes ANTES del envío actual
        #: -- `esperar_respuesta` nunca lee un turno viejo como si fuera nuevo.
        self._baseline_respuestas = 0

    # --- ciclo de vida -----------------------------------------------------

    def abrir_sesion(self) -> None:
        opciones = Options()
        # Perfil DEDICADO, separado del navegador normal del usuario y del
        # perfil de TOGroup -- nunca se comparte (ver COPILOT_CHROME_PROFILE_DIR).
        opciones.add_argument(f"--user-data-dir={self._settings.COPILOT_CHROME_PROFILE_DIR}")
        if self._settings.COPILOT_HEADLESS:
            opciones.add_argument("--headless=new")
        opciones.add_argument("--start-maximized")
        # Pedido 2026-09-26: un arranque fallido (`DevToolsActivePort`, ventana
        # en blanco) no dejaba ningún rastro del motivo. Un log por perfil, solo
        # WARNING+ para que no crezca con cada consulta al DOM.
        log_dir = Path(self._settings.LOG_DIR)
        log_dir.mkdir(parents=True, exist_ok=True)
        servicio = Service(
            log_output=str(log_dir / f"chromedriver_{Path(self._settings.COPILOT_CHROME_PROFILE_DIR).name}.log"),
            service_args=["--log-level=WARNING"],
        )
        cerrar_chrome_huerfano(self._settings.COPILOT_CHROME_PROFILE_DIR)
        self._webdriver = webdriver.Chrome(options=opciones, service=servicio)
        # `set_timeout` es deprecado pero global y de una sola línea -- recién
        # DESPUÉS de crear el driver, porque `RemoteConnection._client_config`
        # no existe hasta que se construye la primera conexión (si se llama
        # antes: `AttributeError: 'NoneType' object has no attribute
        # 'timeout'`). Sin esto, un chromedriver.exe cuya ventana se cerró por
        # fuera de Selenium (ver COPILOT_COMMAND_TIMEOUT_SECONDS) deja
        # cualquier comando HTTP posterior colgado sin límite, nunca una
        # excepción.
        RemoteConnection.set_timeout(self._settings.COPILOT_COMMAND_TIMEOUT_SECONDS)
        self._webdriver.get(self._settings.COPILOT_URL)

    def cerrar(self) -> None:
        if self._webdriver is not None:
            try:
                self._webdriver.quit()
            finally:
                self._webdriver = None

    def sesion_iniciada(self) -> bool:
        """Nunca intenta loguearse -- solo confirma que la caja de mensaje
        está disponible (la página real de Copilot, no una de login)."""
        assert self._webdriver is not None
        try:
            WebDriverWait(self._webdriver, self._settings.COPILOT_LOAD_TIMEOUT_SECONDS).until(
                lambda d: _localizar_todos(d, CAJA_MENSAJE)
            )
            return True
        except (TimeoutException, WebDriverException):
            return False

    # --- navegación ----------------------------------------------------

    def nuevo_chat(self) -> None:
        assert self._webdriver is not None
        self._webdriver.get(self._settings.COPILOT_URL)
        self._baseline_respuestas = len(_localizar_todos(self._webdriver, MENSAJE_COPILOT_ULTIMO))

    def abrir_chat(self, chat_url: str) -> None:
        assert self._webdriver is not None
        self._webdriver.get(chat_url)
        self._baseline_respuestas = len(_localizar_todos(self._webdriver, MENSAJE_COPILOT_ULTIMO))

    def url_actual(self) -> str:
        assert self._webdriver is not None
        return self._webdriver.current_url

    def tiene_mensaje_usuario(self) -> bool:
        """Corrección 2: antes de responder una auditoría sobre un chat
        reabierto, confirmar que no es una conversación en blanco -- nunca
        se contesta sobre un chat vacío. Límite deliberado (`ponytail:` no
        hay forma de verificar que el ÚLTIMO mensaje corresponde al modelo
        sin guardar más contexto; upgrade si hace falta una garantía más
        fuerte): solo confirma que existe AL MENOS un mensaje de usuario."""
        assert self._webdriver is not None
        return bool(_localizar_todos(self._webdriver, MENSAJE_USUARIO_ULTIMO))

    def esperar_mensaje_usuario(self, timeout: Optional[float] = None) -> bool:
        """TG10911576 (2026-09-09): `abrir_chat` navega y consulta el DOM de
        inmediato -- confirma que el CHROME de la SPA cargó (`sesion_iniciada`
        espera la caja de mensaje) pero no que Copilot ya terminó de traer el
        HISTORIAL de la conversación reabierta. `tiene_mensaje_usuario` sola,
        sin espera, es una condición de carrera real: la conversación sí tenía
        el mensaje, pero el DOM todavía no lo había pintado. Mismo patrón de
        polling que `esperar_adjuntos_listos`, nunca un solo intento.

        Incidente 2026-09-14 (SKU 28036/TIDLI209689): `_baseline_respuestas`
        de `abrir_chat` se calculaba ANTES de esta espera -- si el historial
        todavía no había pintado nada, quedaba en 0. Cuando el historial SÍ
        terminaba de pintarse (acá abajo), ya incluía el turno de Copilot con
        la pregunta de auditoría original sin responder. `esperar_respuesta`
        veía `len(turnos) > 0` de inmediato y devolvía ESE turno viejo como
        si fuera la respuesta nueva -- la pregunta "se repetía" en 1-4
        segundos, nunca los minutos reales de razonamiento. Re-tomar acá el
        conteo, una vez confirmado que el historial ya pintó, es la solución:
        mismo momento que ya usa `esperar_mensaje_usuario` como señal de
        "el DOM está listo", ahora también para el lado de Copilot."""
        assert self._webdriver is not None
        limite = self._settings.COPILOT_LOAD_TIMEOUT_SECONDS if timeout is None else timeout
        fin = time.monotonic() + limite
        while True:
            if self.tiene_mensaje_usuario():
                self._baseline_respuestas = len(_localizar_todos(self._webdriver, MENSAJE_COPILOT_ULTIMO))
                return True
            if time.monotonic() >= fin:
                return False
            time.sleep(self._settings.COPILOT_POLL_INTERVAL_SECONDS)

    def esperar_url_conversacion_especifica(self, timeout: Optional[float] = None) -> str:
        """Corrección 2: espera a que la SPA cambie la URL del navegador a
        `/chat/conversation/{uuid}` real tras un envío -- nunca acepta la URL
        base como identificador de conversación. `RuntimeError` descriptivo
        si no aparece dentro del timeout (el llamador decide qué hacer:
        `copilot_bridge_service` intenta igual capturar la respuesta si ya
        está lista, y marca el item como incierto)."""
        assert self._webdriver is not None
        limite = self._settings.COPILOT_CONVERSATION_URL_TIMEOUT_SECONDS if timeout is None else timeout
        fin = time.monotonic() + limite
        ultima_vista: str = ""
        while time.monotonic() < fin:
            ultima_vista = self._webdriver.current_url
            if es_url_conversacion_especifica(ultima_vista):
                return ultima_vista
            self._cortar_si_limite_diario()
            time.sleep(self._settings.COPILOT_POLL_INTERVAL_SECONDS)
        raise RuntimeError(
            f"La URL no cambió a una conversación específica dentro de {limite:.0f}s "
            f"(última URL vista: {ultima_vista!r})."
        )

    def aviso_limite_diario(self) -> Optional[str]:
        """El aviso de límite diario de Copilot si está en pantalla, o None."""
        assert self._webdriver is not None
        return linea_aviso_limite_diario(self._webdriver.execute_script(_JS_TEXTO_PAGINA) or "")

    def _cortar_si_limite_diario(self) -> None:
        """Con el límite agotado Copilot nunca responde: esperar los 480 s solo
        dejaba el modelo como incierto. Se corta apenas aparece el aviso."""
        aviso = self.aviso_limite_diario()
        if aviso:
            raise TogroupCopilotLimiteDiarioError(f"Copilot mostró su aviso de límite diario: «{aviso}»")

    # --- modelo ----------------------------------------------------------

    def seleccionar_modelo(self) -> None:
        # El menú de Fluent UI se re-renderiza al abrirse/hacer hover y deja
        # obsoleto el elemento recién encontrado: se reintenta el flujo entero.
        for intento in range(3):
            try:
                return self._seleccionar_modelo_una_vez()
            except StaleElementReferenceException:
                if intento == 2:
                    raise
                ActionChains(self._webdriver).send_keys(Keys.ESCAPE).perform()
                time.sleep(0.5)

    def _seleccionar_modelo_una_vez(self) -> None:
        assert self._webdriver is not None
        timeout = self._settings.COPILOT_LOAD_TIMEOUT_SECONDS
        _boton_selector_modelos(self._webdriver, timeout).click()
        try:
            submenu = WebDriverWait(self._webdriver, timeout).until(_categoria_gpt)
        except TimeoutException as exc:
            raise RuntimeError(SELECTOR_MODELOS_SUBMENU_GPT.error) from exc
        if submenu is None:
            raise RuntimeError(SELECTOR_MODELOS_SUBMENU_GPT.error)
        # Fluent UI abre el submenú "GPT" con hover, confirmado sobre la
        # superficie real -- un clic solo, sin el hover previo, no siempre
        # lo despliega.
        # Pero el hover ya puede haberlo abierto y entonces el clic lo CIERRA
        # (visto 2026-10-14: segundo envío en adelante, menú abierto con "GPT"
        # resaltado y sin opciones). Se clickea solo si tras el hover no hay
        # opciones, y como último recurso se usa la flecha derecha.
        ActionChains(self._webdriver).move_to_element(submenu).perform()
        nombre = self._settings.COPILOT_MODEL_NOMBRE
        for abrir in (None, submenu.click, lambda: submenu.send_keys(Keys.ARROW_RIGHT)):
            if abrir is not None:
                abrir()
            try:
                WebDriverWait(self._webdriver, 2.0).until(lambda d: _opcion_modelo(d, nombre))
                break
            except TimeoutException:
                continue
        selector_modelo = opcion_modelo_objetivo(self._settings.COPILOT_MODEL_NOMBRE)
        try:
            opcion = WebDriverWait(self._webdriver, timeout).until(
                lambda driver: _opcion_modelo(driver, self._settings.COPILOT_MODEL_NOMBRE)
            )
        except TimeoutException as exc:
            vistas = _textos_opciones(self._webdriver, self._settings.COPILOT_MODEL_NOMBRE)
            raise RuntimeError(f"{selector_modelo.error} Opciones vistas: {vistas!r}.") from exc
        if opcion is None:
            raise RuntimeError(selector_modelo.error)
        opcion.click()
        try:
            WebDriverWait(self._webdriver, timeout).until(
                lambda driver: _modelo_seleccionado(driver, self._settings.COPILOT_MODEL_NOMBRE)
            )
        except TimeoutException as exc:
            raise RuntimeError(
                f"Copilot no confirmó que quedó seleccionado el modelo "
                f'"{self._settings.COPILOT_MODEL_NOMBRE}". No se envía el prompt.'
            ) from exc

    # --- adjuntos (fase 2B.2: DOM real confirmado el 2026-09-03) ------------
    # Ver el bloque de documentación de `copilot_selectors.py` para la
    # secuencia observada. Resumen de la estrategia, que es la que la CUARTA
    # PARTE del encargo pide explícitamente cuando "carga completa" solo se
    # puede detectar por desaparición del indicador de progreso:
    #   1. el chip existe con `aria-label` == nombre EXACTO esperado;
    #   2. no queda ningún `[role="progressbar"]` dentro de ese chip;
    #   3. no hay ningún `[role="alert"]` en la página;
    #   4. las tres condiciones se mantienen durante `_ESTABILIDAD_ADJUNTO_S`;
    #   5. la caja de mensaje sigue presente (se puede escribir y, por tanto,
    #      enviar);
    #   6. todo dentro de COPILOT_ATTACHMENT_UPLOAD_TIMEOUT_SECONDS.
    #
    # (5) comprueba la CAJA y no el botón Enviar a propósito. Hallazgo real
    # del primer envío de PMST02B (2026-09-03): en un chat NUEVO,
    # `button[aria-label="Enviar"]` NO EXISTE mientras la caja está vacía --
    # Fluent UI lo monta recién cuando hay texto. Exigirlo acá pedía un
    # elemento que, por diseño, todavía no puede existir: el adjunto estaba
    # perfectamente cargado y el envío se bloqueaba igual. El botón sí se
    # comprueba donde corresponde: en `enviar_prompt`, después de escribir el
    # texto y ANTES del clic.

    #: Ventana en la que el chip debe mantenerse estable (existe, sin
    #: progressbar, sin alerta) antes de considerarlo cargado. Medido: el
    #: spinner vivió ~0,8 s; 1,0 s da margen sin volver lento el envío.
    _ESTABILIDAD_ADJUNTO_S = 1.0

    def adjuntar_archivo(self, ruta: Path) -> None:
        assert self._webdriver is not None
        timeout = self._settings.COPILOT_LOAD_TIMEOUT_SECONDS
        campo = _localizar(self._webdriver, INPUT_ARCHIVO_ADJUNTO, timeout)
        # send_keys sobre el input[type=file] real -- nunca diálogo nativo,
        # pyautogui, clics físicos ni portapapeles (encargo explícito).
        campo.send_keys(str(ruta))

    def _chip_listo(self, nombre: str) -> bool:
        """Chip presente con el nombre EXACTO y sin indicador de progreso
        dentro. Nunca compara por 'contiene': `aria-label` es el nombre
        completo del archivo, así que la coincidencia es exacta por
        construcción del selector."""
        assert self._webdriver is not None
        chips = _localizar_todos(self._webdriver, chip_adjunto_por_nombre(nombre))
        if not chips:
            return False
        candidato = INDICADOR_PROGRESO_ADJUNTO.candidatos[0]
        return not chips[0].find_elements(_BY[candidato.estrategia], candidato.valor)

    def esperar_adjuntos_listos(self, nombres_esperados: list[str]) -> None:
        assert self._webdriver is not None
        if not nombres_esperados:
            return
        timeout = self._settings.COPILOT_ATTACHMENT_UPLOAD_TIMEOUT_SECONDS
        fin = time.monotonic() + timeout
        listos_desde: Optional[float] = None
        while time.monotonic() < fin:
            if self.hay_error_carga():
                # Copilot mismo rechazó el archivo -- no una condición local
                # ni transitoria (ver TogroupCopilotAdjuntoRechazadoError):
                # el mismo archivo produce el mismo aviso en cada intento, así
                # que esto NUNCA debe tratarse como seguro de reintentar solo.
                textos = self.textos_error_carga()
                raise TogroupCopilotAdjuntoRechazadoError(
                    f"Copilot mostró un aviso de error mientras cargaba {nombres_esperados} "
                    f"-- no se hace clic en Enviar. Texto del aviso: {textos!r}."
                )
            if all(self._chip_listo(nombre) for nombre in nombres_esperados):
                ahora = time.monotonic()
                if listos_desde is None:
                    listos_desde = ahora
                elif (ahora - listos_desde) >= self._ESTABILIDAD_ADJUNTO_S:
                    if not _localizar_todos(self._webdriver, CAJA_MENSAJE):
                        raise RuntimeError(
                            "Los adjuntos están cargados pero la caja de mensaje desapareció "
                            "-- no se hace clic en Enviar."
                        )
                    return
            else:
                listos_desde = None  # volvió a aparecer un progressbar: se reinicia la ventana
            time.sleep(self._settings.COPILOT_POLL_INTERVAL_SECONDS)
        raise RuntimeError(
            f"Los adjuntos {nombres_esperados} no terminaron de cargar dentro de {timeout:.0f}s "
            "-- no se hace clic en Enviar."
        )

    def nombres_adjuntos_presentes(self) -> list[str]:
        """Nombres de TODOS los adjuntos en el composer (pedido 2026-09-26),
        leídos del `aria-label` de su botón de quitar -- no solo los que se
        esperan, para detectar uno ajeno de un intento anterior."""
        assert self._webdriver is not None
        return [
            etiqueta[len(PREFIJO_QUITAR_ADJUNTO):]
            for boton in _localizar_todos(self._webdriver, BOTONES_QUITAR_ADJUNTO)
            if (etiqueta := boton.get_attribute("aria-label") or "").startswith(PREFIJO_QUITAR_ADJUNTO)
        ]

    def quitar_adjunto(self, nombre_archivo: str) -> None:
        """Retira un adjunto ya cargado. No lo usa el envío real (que nunca
        necesita deshacer una carga); existe porque es la contraparte del
        selector confirmado y la usa la verificación operativa del DOM."""
        assert self._webdriver is not None
        _localizar(
            self._webdriver, boton_quitar_adjunto(nombre_archivo),
            self._settings.COPILOT_LOAD_TIMEOUT_SECONDS,
        ).click()

    def hay_error_carga(self) -> bool:
        """`[role="alert"]` en la página CON TEXTO VISIBLE que NO sea uno de
        los avisos benignos conocidos (`_AVISOS_BENIGNOS_CARGA`). Exige texto
        (no solo presencia) porque Fluent UI/React suelen montar de forma
        PERMANENTE una región `role="alert"`/`aria-live` vacía para lectores
        de pantalla -- sin este chequeo, esa región vacía se confunde con un
        error real y aborta un adjunto perfectamente bueno antes de escribir
        el prompt (hallazgo real, TG10911576, 2026-09-03). El mismo
        `role="alert"` también lo usa Copilot para el disclaimer informativo
        de OneDrive (hallazgo real, TG10911576, 2026-09-09) -- ese texto
        puntual tampoco cuenta como error. Cualquier OTRO texto sigue
        tratándose como rechazo real: un fallo REAL de carga no se pudo
        provocar de forma segura para confirmar su markup exacto, así que
        esto sigue siendo la mejor aproximación -- ver
        `copilot_selectors.INDICADOR_ERROR_ADJUNTO`."""
        return any(
            texto not in _AVISOS_BENIGNOS_CARGA
            for texto in self.textos_error_carga()
        )

    def textos_error_carga(self) -> list[str]:
        """Textos no vacíos de cada `[role="alert"]` presente -- misma
        localización que `hay_error_carga`, para diagnóstico: registrar qué
        decía el aviso real sin cambiar la condición que decide si hay
        error."""
        assert self._webdriver is not None
        return [
            texto
            for elemento in _localizar_todos(self._webdriver, INDICADOR_ERROR_ADJUNTO)
            if (texto := (elemento.text or "").strip())
        ]

    # --- mensaje -----------------------------------------------------------

    def _comparar_parrafos_composer(self, caja: WebElement, lineas: list[str]):
        parrafos = verification.leer_parrafos_composer(self._webdriver, caja)
        crudos = [p.texto_crudo for p in parrafos] if parrafos is not None else None
        return verification.comparar_parrafos_composer(lineas, crudos)

    def enviar_prompt(self, texto: str) -> None:
        assert self._webdriver is not None
        timeout = self._settings.COPILOT_LOAD_TIMEOUT_SECONDS
        caja = _localizar(self._webdriver, CAJA_MENSAJE, timeout)
        # Precondición, ANTES de tocar el teclado: el composer tiene que
        # estar vacío. Ctrl+A+Backspace solo es seguro sobre contenido que
        # ESTA operación escribió -- nunca sobre un borrador ajeno o el
        # residuo de un intento anterior. Se aborta sin foco, sin limpiar,
        # sin escribir una sola letra.
        vacio, _lecturas = verification.tres_lecturas_vacias(self._webdriver, caja)
        if not vacio:
            raise TogroupCopilotComposerNoVacioError(
                "El composer de Copilot ya tenía contenido antes de escribir -- no se toca."
            )
        self._webdriver.execute_script("arguments[0].focus();", caja)
        lineas = texto.split("\n")
        # Camino rápido: un solo evento `paste` con el texto completo (Lexical
        # convierte cada \n en un párrafo). NO validado todavía contra Copilot
        # real -- por eso la barrera estructural de abajo decide: si los
        # párrafos no coinciden (o el script falla) se limpia y se escribe con
        # el teclado nativo como siempre. Nada sale sin pasar esa barrera.
        try:
            self._webdriver.execute_script(_JS_PEGAR, caja, texto)
            comparacion = self._comparar_parrafos_composer(caja, lineas)
        except WebDriverException:
            comparacion = None
        if comparacion is None or not comparacion.coincide:
            # Respaldo: send_keys por línea + Shift+Enter entre líneas, nunca
            # execCommand('insertText') ni Keys.ENTER/RETURN sueltos: el
            # execCommand aplanaba los saltos de línea del composer Lexical
            # real (confirmado, backend/scripts/diagnostico_composer_copilot.py,
            # Fase 5C). Limpieza con Ctrl+A + Backspace: solo borra lo que ESTA
            # operación escribió (el composer estaba vacío al empezar).
            ActionChains(self._webdriver).key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).perform()
            ActionChains(self._webdriver).send_keys(Keys.BACKSPACE).perform()
            for indice, linea in enumerate(lineas):
                caja.send_keys(linea)
                if indice < len(lineas) - 1:
                    ActionChains(self._webdriver).key_down(Keys.SHIFT).send_keys(Keys.ENTER).key_up(Keys.SHIFT).perform()
            comparacion = self._comparar_parrafos_composer(caja, lineas)
        # Barrera estructural, ANTES de buscar el botón: los párrafos REALES
        # del composer tienen que coincidir exacto con las líneas del prompt
        # -- nunca solo "caja.text no vacío" aplanado (eso deja pasar
        # contenido parcial, de más, o con un marcador Lexical no
        # documentado). Mismo criterio ya validado en
        # backend/scripts/diagnostico_composer_copilot.py, Fase 5C.
        if not comparacion.coincide:
            raise TogroupCopilotComposerEstructuraInvalidaError(
                f"Los párrafos escritos no coinciden con el prompt ({comparacion.motivo}) "
                "-- no se hace clic en Enviar.",
                motivo=comparacion.motivo,
            )
        boton = _localizar(self._webdriver, BOTON_ENVIAR, timeout)
        # El botón queda deshabilitado un instante justo después de escribir
        # -- Lexical/React tarda en procesar el input antes de habilitarlo.
        # Se espera a que se habilite; nunca se hace clic sobre ese estado
        # transitorio, y si nunca se habilita se aborta igual que antes.
        try:
            WebDriverWait(self._webdriver, timeout).until(
                lambda d: boton.is_enabled() and boton.get_attribute("aria-disabled") != "true"
            )
        except TimeoutException:
            raise RuntimeError("El botón Enviar está deshabilitado -- no se hace clic.")
        # Baseline justo antes del clic -- el punto de no retorno real.
        self._baseline_respuestas = len(_localizar_todos(self._webdriver, MENSAJE_COPILOT_ULTIMO))
        boton.click()

    def _extraer_texto_respuesta_final(self, turno: WebElement) -> str:
        """Corrección 1: lee SOLO el/los hijo(s) de fai-CopilotMessage__content
        que no son el bloque de razonamiento colapsable
        (`MENSAJE_COPILOT_RESPUESTA_FINAL`) -- así `crudo` nunca incluye
        "Razonamiento completado en N pasos" en un envío nuevo. Si el DOM
        cambiara y ese selector dejara de encontrar nada, cae al contenedor
        completo (comportamiento previo); la red de seguridad de
        `togroup_response_normalizer` cubre ese caso en
        `copilot_bridge_service`."""
        finales = turno.find_elements(
            _BY[MENSAJE_COPILOT_RESPUESTA_FINAL.candidatos[0].estrategia],
            MENSAJE_COPILOT_RESPUESTA_FINAL.candidatos[0].valor,
        )
        if finales:
            return "\n".join(el.text for el in finales if el.text)
        contenido = turno.find_elements(
            _BY[MENSAJE_COPILOT_CONTENIDO.candidatos[0].estrategia],
            MENSAJE_COPILOT_CONTENIDO.candidatos[0].valor,
        )
        return contenido[0].text if contenido else turno.text

    def esperar_respuesta(self) -> str:
        """Nunca un `sleep` fijo como único mecanismo: espera a que aparezca
        un turno NUEVO de Copilot (más que `_baseline_respuestas`) cuya barra
        de acciones ya muestre "Copiar respuesta" (señal PRIMARIA de que la
        generación terminó -- Fluent UI solo la agrega sobre una respuesta ya
        completa) Y cuyo texto no haya cambiado durante `COPILOT_STABLE_SECONDS`
        (señal de confirmación)."""
        assert self._webdriver is not None
        settings = self._settings
        fin = time.monotonic() + settings.COPILOT_RESPONSE_TIMEOUT_SECONDS
        ultimo_texto: Optional[str] = None
        texto_estable_desde: Optional[float] = None

        while time.monotonic() < fin:
            if not _localizar_todos(self._webdriver, CAJA_MENSAJE):
                self._cortar_si_limite_diario()  # el aviso puede ocupar el lugar de la caja
                raise RuntimeError(
                    "La caja de mensaje desapareció mientras se esperaba la respuesta -- "
                    "¿se perdió la sesión o se cerró el navegador?"
                )
            turnos = _localizar_todos(self._webdriver, MENSAJE_COPILOT_ULTIMO)
            if len(turnos) <= self._baseline_respuestas:
                # Solo mientras no empezó ninguna respuesta: una vez que Copilot
                # contesta, el límite no se alcanzó en este turno.
                self._cortar_si_limite_diario()
            else:
                ultimo = turnos[-1]
                completo = ultimo.find_elements(
                    _BY[MENSAJE_COPILOT_ACCION_COPIAR.candidatos[0].estrategia],
                    MENSAJE_COPILOT_ACCION_COPIAR.candidatos[0].valor,
                )
                if completo:
                    texto_actual = self._extraer_texto_respuesta_final(ultimo)
                    ahora = time.monotonic()
                    if texto_actual == ultimo_texto and texto_estable_desde is not None:
                        if (ahora - texto_estable_desde) >= settings.COPILOT_STABLE_SECONDS:
                            return texto_actual
                    else:
                        ultimo_texto = texto_actual
                        texto_estable_desde = ahora
            time.sleep(settings.COPILOT_POLL_INTERVAL_SECONDS)

        raise RuntimeError(
            f"Copilot no terminó de responder dentro de {settings.COPILOT_RESPONSE_TIMEOUT_SECONDS:.0f}s."
        )

    # --- borrado de chats (fase 2026-09-15) ---------------------------------

    def eliminar_chat(self, chat_url: str) -> None:
        """Borra de la lista lateral el chat de esta conversación,
        identificada por su id real (nunca por título -- se repiten, ver
        `copilot_selectors.fila_chat_por_id`). El llamador (`copilot_bridge_
        service`) lo trata siempre como mejor esfuerzo: una excepción acá
        nunca debe tumbar el guardado de un resultado ya obtenido.

        ponytail: no se confirmó contra Copilot real si "Eliminar" pide un
        segundo clic de confirmación (deliberadamente no probado sin
        autorización explícita) -- si Microsoft lo agrega, este método se
        queda esperando el clic siguiente y falla por timeout del `_localizar`
        de `OPCION_ELIMINAR_CHAT`; upgrade cuando se confirme contra Copilot
        real (ver docs/HISTORIAL_TECNICO_2026.md)."""
        assert self._webdriver is not None
        id_conv = id_conversacion(chat_url)
        if id_conv is None:
            raise RuntimeError(f"'{chat_url}' no es una URL de conversación específica -- no se busca en la lista de chats.")
        timeout = self._settings.COPILOT_LOAD_TIMEOUT_SECONDS
        fila = _localizar(self._webdriver, fila_chat_por_id(id_conv), timeout)
        # El botón "Más" solo aparece sobre la fila con foco/hover (Fluent UI
        # no lo deja clickeable en reposo) -- mismo mecanismo de hover que ya
        # usa `seleccionar_modelo` para el submenú GPT.
        ActionChains(self._webdriver).move_to_element(fila).perform()
        boton_mas = _localizar(fila, BOTON_MAS_CHAT, timeout)
        boton_mas.click()
        opcion_eliminar = _localizar(self._webdriver, OPCION_ELIMINAR_CHAT, timeout)
        opcion_eliminar.click()
