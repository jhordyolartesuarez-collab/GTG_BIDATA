"""`CopilotDriverPort` sobre Google AI Studio por navegador (2026-11-24).

Mismo contrato que `copilot_selenium_driver`: el bridge no sabe qué cerebro
tiene delante. Perfil de Chrome DEDICADO (`AISTUDIO_CHROME_PROFILE_DIR`) con
la sesión de Google iniciada a mano una vez; nunca credenciales acá. Importado
PEREZOSAMENTE desde `copilot_bridge_service._crear_driver`.

Selectores confirmados contra AI Studio real (cuenta de calidad, 2026-11-24):
caja `textarea[formcontrolname=promptText]`, turnos `ms-chat-turn` con
`[data-turn-role=User|Model]`, texto de la respuesta en `ms-text-chunk` (fuera
de `ms-thought-chunk`), botón `ms-run-button button` con el ícono
`progress_activity` mientras genera, adjuntos `[data-test-id=prompt-media-
container]` (listos cuando muestran `[data-test-id=token-count]`). Se prefieren
atributos `data-test*` y nombres de íconos a textos visibles: el idioma de la
interfaz puede cambiar.

Una conversación guardada vive en `https://aistudio.google.com/prompts/<id>`
(se guarda sola en el Drive de la cuenta al terminar la primera respuesta;
por eso el "Chat temporal" se apaga en cada chat nuevo). Borrarla la manda a
la papelera de Drive (30 días).
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from app.core.config import Settings
from app.core.exceptions import (
    TogroupCopilotAdjuntoRechazadoError,
    TogroupCopilotComposerEstructuraInvalidaError,
    TogroupCopilotComposerNoVacioError,
    TogroupCopilotLimiteDiarioError,
)
from app.core.logging import get_logger
from app.services.copilot_selenium_driver import abrir_chrome

CAJA = 'textarea[formcontrolname="promptText"]'
INPUT_ARCHIVO = "input[data-test-upload-file-input]"
_HOST = "aistudio.google.com"
_RE_PROMPT = re.compile(r"^/prompts/(?!new_chat$)[A-Za-z0-9_-]{10,}$")
_ESTABILIDAD_ADJUNTO_S = 1.0
# Sin respuesta ni generación en curso tras este margen == AI Studio rechazó
# la ejecución (cuota, error interno): no se espera el timeout completo.
_MARGEN_SIN_RESPUESTA_S = 20.0

# Una sola lectura del DOM por consulta: menos idas y vueltas a chromedriver.
_JS_ESTADO = """
const turnos = [...document.querySelectorAll('ms-chat-turn')];
const rol = (t, r) => !!t.querySelector('[data-turn-role="' + r + '"]');
const modelo = turnos.filter(t => rol(t, 'Model'));
const ult = modelo[modelo.length - 1];
const texto = ult ? [...ult.querySelectorAll('ms-text-chunk')]
  .filter(e => !e.closest('ms-thought-chunk')).map(e => e.innerText).join('\\n').trim() : '';
// Ejecución rechazada: AI Studio pone su mensaje en `.model-error` dentro del
// turno del modelo (2026-11-24: "Permiso denegado. Verifica los permisos...").
const err = ult ? ult.querySelector('.model-error') : null;
const run = document.querySelector('ms-run-button button');
const avisos = [...document.querySelectorAll(
  'mat-snack-bar-container, .mat-mdc-snack-bar-container, [role="alert"]'
)].map(e => (e.innerText || '').trim()).filter(Boolean);
return {
  modelo: modelo.length,
  usuario: turnos.filter(t => rol(t, 'User')).length,
  texto: texto,
  corriendo: !!run && /progress_activity/.test(run.innerText),
  avisos: avisos,
  error: err ? [...err.children].filter(c => !c.classList.contains('material-symbols-outlined'))
    .map(c => c.innerText).join(' ').trim() : '',
};
"""

_JS_PEGAR = """
const caja = arguments[0];
const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
set.call(caja, arguments[1]);
caja.dispatchEvent(new Event('input', {bubbles: true}));
return caja.value;
"""

_JS_ADJUNTOS = """
return [...document.querySelectorAll('ms-prompt-box [data-test-id="prompt-media-container"]')].map(c => ({
  nombre: (c.querySelector('.name')?.textContent || '').trim(),
  tokens: (c.querySelector('[data-test-id="token-count"]')?.textContent || '').trim(),
  error: [...c.querySelectorAll('.material-symbols-outlined')].some(i => /^(error|warning)$/.test(i.textContent.trim())),
  texto: (c.innerText || '').trim(),
}));
"""

# Menú "Ver más acciones" de la barra superior (no el de cada turno).
_JS_ABRIR_MENU = """
const b = [...document.querySelectorAll('button.mat-mdc-menu-trigger')]
  .find(x => x.innerText.trim() === 'more_vert' && !x.closest('ms-chat-turn'));
if (b) b.click();
return !!b;
"""

_JS_CONFIRMAR_DIALOGO = """
const d = document.querySelector('mat-dialog-container');
if (!d) return false;
const b = [...d.querySelectorAll('button')].filter(x => !/cancel/i.test(x.innerText));
if (b.length !== 1) return false;
b[0].click();
return true;
"""

# ponytail: patrones del aviso de cuota de AI Studio deducidos, no vistos (la
# cuenta nunca agotó la cuota); si el aviso real dice otra cosa, sumarlo acá.
_RE_LIMITE = re.compile(r"quota|rate limit|resource.?exhausted|cuota|l[ií]mite de (frecuencia|solicitudes|uso)", re.I)
_RE_ERROR_CARGA = re.compile(r"error|fail|unable|unsupported|too large|no se pudo|no compatible|demasiado", re.I)


def es_url_prompt(url: str) -> bool:
    partes = urlsplit(url or "")
    return partes.scheme == "https" and partes.netloc == _HOST and bool(_RE_PROMPT.match(partes.path.rstrip("/")))


def _sin_query(url: str) -> str:
    partes = urlsplit(url or "")
    return f"{partes.scheme}://{partes.netloc}{partes.path}" if partes.netloc else (url or "")


class AiStudioSeleniumDriver:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._webdriver: Any = None
        self._baseline = 0

    # --- utilidades ---------------------------------------------------------
    def _estado(self) -> dict[str, Any]:
        return self._webdriver.execute_script(_JS_ESTADO)

    def _esperar(self, condicion, timeout: Optional[float] = None, mensaje: str = "") -> Any:
        limite = self._settings.COPILOT_LOAD_TIMEOUT_SECONDS if timeout is None else timeout
        try:
            return WebDriverWait(self._webdriver, limite, poll_frequency=0.3).until(condicion)
        except TimeoutException as exc:
            raise RuntimeError(mensaje or f"AI Studio no respondió en {limite:.0f}s.") from exc

    def _caja(self):
        return self._esperar(
            lambda d: (d.find_elements(By.CSS_SELECTOR, CAJA) or [None])[0],
            mensaje="No apareció la caja de mensaje de AI Studio (¿sesión de Google cerrada?).",
        )

    # --- sesión -------------------------------------------------------------
    def abrir_sesion(self) -> None:
        if self._settings.AISTUDIO_CHROME_PROFILE_DIR is None:
            raise RuntimeError("AISTUDIO_CHROME_PROFILE_DIR no está configurado en el .env.")
        self._webdriver = abrir_chrome(
            self._settings, self._settings.AISTUDIO_CHROME_PROFILE_DIR, self._settings.AISTUDIO_URL,
        )

    def cerrar(self) -> None:
        if self._webdriver is not None:
            try:
                self._webdriver.quit()
            finally:
                self._webdriver = None

    def sesion_iniciada(self) -> bool:
        """Nunca intenta loguearse: solo confirma que es AI Studio con la caja
        de mensaje (no la página de inicio de sesión de Google)."""
        try:
            WebDriverWait(self._webdriver, self._settings.COPILOT_LOAD_TIMEOUT_SECONDS).until(
                lambda d: urlsplit(d.current_url).netloc == _HOST and d.find_elements(By.CSS_SELECTOR, CAJA)
            )
            return True
        except (TimeoutException, WebDriverException):
            return False

    # --- navegación ---------------------------------------------------------
    def nuevo_chat(self) -> None:
        self._webdriver.get(f"{self._settings.AISTUDIO_URL}?model={self._settings.AISTUDIO_MODEL}")
        self._caja()
        # Un chat temporal nunca se guarda: sin URL propia no hay auditorías
        # ni correcciones. Se apaga desde su menú (atributo data-test, no texto).
        if self._webdriver.find_elements(By.CSS_SELECTOR, "ms-incognito-mode-indicator"):
            if not self._webdriver.execute_script(_JS_ABRIR_MENU):
                raise RuntimeError("No se encontró el menú de AI Studio para apagar el chat temporal.")
            self._esperar(
                lambda d: d.find_elements(By.CSS_SELECTOR, "button[data-test-incognito-toggle]"),
                mensaje="No apareció la opción 'Chat temporal' en el menú de AI Studio.",
            )[0].click()
            self._esperar(
                lambda d: not d.find_elements(By.CSS_SELECTOR, "ms-incognito-mode-indicator"),
                mensaje="AI Studio siguió en chat temporal: la conversación no se guardaría.",
            )
        self._baseline = self._estado()["modelo"]

    def abrir_chat(self, chat_url: str) -> None:
        self._webdriver.get(chat_url)
        self._baseline = self._estado()["modelo"]

    def url_actual(self) -> str:
        return _sin_query(self._webdriver.current_url)

    def seleccionar_modelo(self) -> None:
        """El modelo ya viene en la URL de `nuevo_chat`; acá solo se confirma.
        Un nombre inválido no da error en AI Studio: deja otro modelo."""
        modelo = self._settings.AISTUDIO_MODEL
        try:
            self._esperar(
                lambda d: modelo in (d.execute_script(
                    "return document.querySelector('ms-model-selector')?.innerText || ''"
                ) or ""),
                timeout=10,
            )
        except RuntimeError:
            if self._webdriver.find_elements(By.CSS_SELECTOR, "ms-model-selector"):
                raise RuntimeError(f"AI Studio no seleccionó el modelo '{modelo}' (¿no existe en esta cuenta?).")
            # Panel de configuración plegado: no se puede leer, la URL manda.
            get_logger().warning("AI Studio: panel de modelo no visible, no se pudo confirmar '%s'.", modelo)

    # --- mensajes -----------------------------------------------------------
    def tiene_mensaje_usuario(self) -> bool:
        return self._estado()["usuario"] > 0

    def esperar_mensaje_usuario(self, timeout: Optional[float] = None) -> bool:
        try:
            self._esperar(lambda d: self._estado()["usuario"] > 0, timeout=timeout)
            return True
        except RuntimeError:
            return False

    def enviar_prompt(self, texto: str) -> None:
        caja = self._caja()
        if caja.get_attribute("value"):
            raise TogroupCopilotComposerNoVacioError(
                "La caja de AI Studio ya tenía texto antes de escribir -- no se toca."
            )
        # Valor completo de una vez (un textarea, no Lexical): Enter suelto
        # podría enviar si el perfil tiene "Enter" como tecla de envío.
        escrito = self._webdriver.execute_script(_JS_PEGAR, caja, texto)
        if escrito != texto:
            raise TogroupCopilotComposerEstructuraInvalidaError(
                "El texto en la caja de AI Studio no coincide con el prompt -- no se ejecuta.",
                motivo="PARRAFO_CONTENT_MISMATCH",
            )
        boton = self._esperar(
            lambda d: next((b for b in d.find_elements(By.CSS_SELECTOR, "ms-run-button button")
                            if b.get_attribute("aria-disabled") != "true"), None),
            mensaje="El botón Run de AI Studio sigue deshabilitado -- no se hace clic.",
        )
        self._baseline = self._estado()["modelo"]  # punto de no retorno
        boton.click()

    def esperar_url_conversacion_especifica(self, timeout: Optional[float] = None) -> str:
        """AI Studio guarda el chat (y cambia la URL) recién al terminar la
        primera respuesta: el margen por defecto es el de la respuesta."""
        limite = self._settings.COPILOT_RESPONSE_TIMEOUT_SECONDS if timeout is None else timeout
        fin = time.monotonic() + limite
        ultima = ""
        while time.monotonic() < fin:
            ultima = self._webdriver.current_url
            if es_url_prompt(_sin_query(ultima)):
                return _sin_query(ultima)
            self._cortar_si_limite()
            time.sleep(self._settings.COPILOT_POLL_INTERVAL_SECONDS)
        raise RuntimeError(f"AI Studio no guardó la conversación en {limite:.0f}s (última URL: {ultima!r}).")

    def esperar_respuesta(self) -> str:
        s = self._settings
        inicio = time.monotonic()
        fin = inicio + s.COPILOT_RESPONSE_TIMEOUT_SECONDS
        ultimo: Optional[str] = None
        estable_desde = 0.0
        while time.monotonic() < fin:
            est = self._estado()
            ahora = time.monotonic()
            self._cortar_si_limite(est)
            if est["modelo"] <= self._baseline:
                if not est["corriendo"] and ahora - inicio > _MARGEN_SIN_RESPUESTA_S:
                    raise RuntimeError(f"AI Studio no generó respuesta. Avisos: {est['avisos']!r}")
            elif not est["corriendo"]:
                if est["texto"] != ultimo:
                    ultimo, estable_desde = est["texto"], ahora
                elif ahora - estable_desde >= s.COPILOT_STABLE_SECONDS:
                    if not ultimo:
                        raise RuntimeError(f"AI Studio terminó sin texto. Avisos: {est['avisos']!r}")
                    return ultimo
            time.sleep(s.COPILOT_POLL_INTERVAL_SECONDS)
        raise RuntimeError(f"AI Studio no terminó de responder dentro de {s.COPILOT_RESPONSE_TIMEOUT_SECONDS:.0f}s.")

    # --- límite de uso ------------------------------------------------------
    def aviso_limite_diario(self) -> Optional[str]:
        return next((a for a in self._estado()["avisos"] if _RE_LIMITE.search(a)), None)

    def _cortar_si_limite(self, est: Optional[dict[str, Any]] = None) -> None:
        est = est or self._estado()
        aviso = next((a for a in est["avisos"] if _RE_LIMITE.search(a)), None)
        if aviso:
            raise TogroupCopilotLimiteDiarioError(f"AI Studio mostró un aviso de cuota: «{aviso}»")
        # Un error en el turno NUEVO del modelo (permiso, cuota, interno) se trata
        # como el límite: el item queda para "Reintentar manualmente" y la cola se
        # pausa, en vez de esperar 480 s por modelo (2026-11-24, TAGLI215132).
        if est["modelo"] > self._baseline and est.get("error"):
            raise TogroupCopilotLimiteDiarioError(f"Google AI Studio respondió con un error: «{est['error']}»")

    # --- adjuntos -----------------------------------------------------------
    def adjuntar_archivo(self, ruta: Path) -> None:
        campo = self._esperar(lambda d: d.find_elements(By.CSS_SELECTOR, INPUT_ARCHIVO))[0]
        # El input es `multiple`: WebDriver AGREGA a los archivos que ya tenía,
        # y AI Studio volvía a subir los anteriores (2026-11-24: A.jpg dos
        # veces). Vaciarlo antes deja solo el archivo nuevo.
        self._webdriver.execute_script("arguments[0].value = '';", campo)
        campo.send_keys(str(ruta))

    def _adjuntos(self) -> list[dict[str, Any]]:
        return self._webdriver.execute_script(_JS_ADJUNTOS)

    def nombres_adjuntos_presentes(self) -> list[str]:
        return [a["nombre"] for a in self._adjuntos()]

    def textos_error_carga(self) -> list[str]:
        textos = [a["texto"] for a in self._adjuntos() if a["error"]]
        return textos + [a for a in self._estado()["avisos"] if _RE_ERROR_CARGA.search(a)]

    def hay_error_carga(self) -> bool:
        return bool(self.textos_error_carga())

    def esperar_adjuntos_listos(self, nombres_esperados: list[str]) -> None:
        if not nombres_esperados:
            return
        limite = self._settings.COPILOT_ATTACHMENT_UPLOAD_TIMEOUT_SECONDS
        fin = time.monotonic() + limite
        listos_desde: Optional[float] = None
        while time.monotonic() < fin:
            errores = self.textos_error_carga()
            if errores:
                raise TogroupCopilotAdjuntoRechazadoError(
                    f"AI Studio mostró un error cargando {nombres_esperados} -- no se ejecuta. Aviso: {errores!r}."
                )
            listos = {a["nombre"] for a in self._adjuntos() if re.search(r"\d", a["tokens"])}
            if set(nombres_esperados) <= listos:
                listos_desde = listos_desde or time.monotonic()
                if time.monotonic() - listos_desde >= _ESTABILIDAD_ADJUNTO_S:
                    return
            else:
                listos_desde = None
            time.sleep(self._settings.COPILOT_POLL_INTERVAL_SECONDS)
        raise RuntimeError(f"Los adjuntos {nombres_esperados} no terminaron de cargar en {limite:.0f}s -- no se ejecuta.")

    # --- borrado ------------------------------------------------------------
    def eliminar_chat(self, chat_url: str) -> None:
        """A la papelera de Drive (AI Studio confirma con un diálogo propio,
        no uno nativo del navegador). Mejor esfuerzo: lo decide el bridge."""
        if not es_url_prompt(chat_url):
            raise RuntimeError(f"'{chat_url}' no es una conversación guardada de AI Studio.")
        if self.url_actual() != chat_url:
            self._webdriver.get(chat_url)
            self._caja()
        if not self._webdriver.execute_script(_JS_ABRIR_MENU):
            raise RuntimeError("No se encontró el menú de AI Studio para borrar el chat.")
        self._esperar(lambda d: d.find_elements(By.CSS_SELECTOR, "button[data-test-delete]"))[0].click()
        self._esperar(lambda d: d.execute_script(_JS_CONFIRMAR_DIALOGO),
                      mensaje="No apareció la confirmación de borrado de AI Studio.")
        self._esperar(lambda d: _sin_query(d.current_url) != chat_url,
                      mensaje="AI Studio no confirmó el borrado del chat.")
