"""Bridge Selenium de Copilot (fase 2B): envía el prompt ya preparado (fase
2A) al chat web de Copilot, espera la respuesta y la interpreta con el
parser puro ya existente (`togroup_prompt_parser`). Nunca reimplementa el
parser ni la preparación de fuentes/prompt -- los reusa tal cual.

Separación de responsabilidades (encargo explícito):
  1. Ciclo de vida del navegador  -> `SeleniumCopilotDriver.abrir_sesion/cerrar`.
  2. Localización de elementos    -> `copilot_selectors.py` (registro único).
  3. Envío de mensajes            -> `SeleniumCopilotDriver.enviar_prompt`.
  4. Espera de respuesta          -> `SeleniumCopilotDriver.esperar_respuesta`.
  5. Captura del chat_url         -> `SeleniumCopilotDriver.url_actual`.
  6. Recuperar la misma conversación -> `SeleniumCopilotDriver.abrir_chat`.
  7. Manejo de errores            -> excepciones de dominio (`app.core.exceptions`),
                                      nunca un traceback crudo hacia el cliente.
  8. Cancelación                  -> ver `cancelar_envio_activo`.
  9. Persistencia                 -> exclusivamente vía `history_db` (nunca SQL
                                      disperso en este archivo).
  10. Interpretación               -> exclusivamente vía `togroup_prompt_parser`
                                      (nunca reimplementado acá).

Concurrencia: un solo `threading.Lock()` de proceso (`_driver_lock`) protege
TODO acceso al WebDriver -- Selenium no es seguro para llamadas concurrentes
sobre la misma sesión. Se adquiere sin bloquear (`acquire(blocking=False)`)
al iniciar un envío o una respuesta de auditoría; si no se puede adquirir,
ya hay una ejecución activa (`TogroupCopilotOcupadoError`, 409). El trabajo
real corre en un hilo de fondo daemon -- los endpoints devuelven de
inmediato, nunca mantienen la petición HTTP abierta mientras Selenium
trabaja. El lock se libera SIEMPRE al terminar el hilo (bloque `finally`),
sin importar el resultado -- así "liberar el navegador" (encargo explícito
para ESPERANDO_AUDITORIA) es, en la práctica, soltar este lock: el
WebDriver en sí queda abierto y logueado hasta un `POST .../profile/close`
explícito, nunca se cierra solo entre turnos.

Punto de no retorno: una vez que se hace clic en Enviar, cualquier fallo
posterior (timeout, navegador cerrado, DOM inesperado) dejaría un envío
DUPLICADO si simplemente se reintentara -- por eso el item pasa a
ERROR_REQUIERE_REVISION (nunca INTERRUMPIDO ni de vuelta a ESPERANDO_COPILOT)
y nunca se reenvía solo. Un fallo ANTES de hacer clic (sesión no iniciada,
selector de modelo no encontrado) es seguro de reintentar -- el item vuelve
a ESPERANDO_COPILOT con el motivo en `copilot_error`.

Candado INTERPROCESO (Fase 2C, `app.core.copilot_process_lock`): `_driver_lock`
de arriba es un `threading.Lock()` -- protege hilos de ESTE proceso, nunca a
otro proceso Python (ej. `backend/scripts/diagnostico_composer_copilot.py`).
`_candado_interproceso` es un candado real del sistema operativo, adquirido
en el MISMO punto donde ya se adquiere `_driver_lock` (`iniciar_envio`,
`procesar_siguiente_de_cola`, `abrir_perfil`) y liberado en el `finally` de
quien finalmente termina el trabajo real (`_procesar_envio_inicial`,
`_conducir_reanudacion_auditoria`, o el propio `abrir_perfil`/
`procesar_siguiente_de_cola` en sus salidas tempranas). Si está ocupado --
por ejemplo, por el diagnóstico manual -- NINGUNA de esas rutas reserva un
item, cambia su estado, genera un `copilot_execution_token`, incrementa
`copilot_intentos` ni abre un WebDriver: fallan ANTES de tocar SQLite.

Paralelización (workers): todo lo de arriba describe UN worker -- con N
workers (perfiles de Chrome distintos, misma cuenta de Copilot), cada uno
tiene su PROPIO `driver_lock` y su PROPIO candado interproceso
(`_WorkerState`, ver `_estado(worker_id)`); `worker_id=0` es exactamente el
comportamiento de antes (mismo perfil, mismo archivo de lock). Lo único
compartido entre workers es `_claim_lock`, una sección crítica corta que
protege SOLO la lectura+transición que decide qué item se lleva cada worker
(nunca el trabajo real de Selenium) -- sin eso, dos workers podrían leer el
mismo item elegible antes de que cualquiera lo marque tomado.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Protocol

from app.core import copilot_process_lock
from app.core.config import Settings
from app.core.logging import get_logger
from app.core.exceptions import (
    TogroupBatchNotFoundError,
    TogroupCopilotAdjuntoCargaFallidaError,
    TogroupCopilotAdjuntoRechazadoError,
    TogroupCopilotAuditoriaModeloInvalidoError,
    TogroupCopilotComposerEstructuraInvalidaError,
    TogroupCopilotComposerNoVacioError,
    TogroupCopilotEnvioDuplicadoError,
    TogroupCopilotFuenteConflictivaError,
    TogroupCopilotItemEstadoInvalidoError,
    TogroupCopilotLimiteDiarioError,
    TogroupCopilotNavegadorNoAbiertoError,
    TogroupCopilotNoConfiguradoError,
    TogroupCopilotOcupadoError,
    TogroupCopilotSesionNoIniciadaError,
    TogroupCopilotUrlConversacionNoDisponibleError,
    TogroupFuentesNoDisponiblesError,
)
from app.services import history_db, notification_service
from app.services.gemini_api_driver import MODELOS_GEMINI  # catálogo compartido con la mascota
from app.services import togroup_attachment_service as attachments
from app.services import togroup_pipeline_service as pipeline
from app.services import togroup_prompt_parser
from app.services import togroup_prompt_templates
from app.services.togroup_prompt_parser import ResultadoAuditoria, ResultadoFicha
from app.services.togroup_response_normalizer import (
    normalizar_encabezado_razonamiento,
    normalizar_etiquetas_sin_salto_de_linea,
)

logger = get_logger()


# --------------------------------------------------------------------------
# Puerto: lo único que el resto de este archivo necesita del navegador. Las
# pruebas usan un doble puro (`FakeCopilotDriver` en tests) que implementa
# este mismo contrato sin Selenium ni Chrome real -- ver ALCANCE ESTRICTO
# ("No usar Copilot real durante pytest").
# --------------------------------------------------------------------------

class CopilotDriverPort(Protocol):
    def abrir_sesion(self) -> None: ...
    def sesion_iniciada(self) -> bool: ...
    def nuevo_chat(self) -> None: ...
    def abrir_chat(self, chat_url: str) -> None: ...
    def seleccionar_modelo(self) -> None: ...
    def enviar_prompt(self, texto: str) -> None: ...
    def esperar_respuesta(self) -> str: ...
    def url_actual(self) -> str: ...
    def cerrar(self) -> None: ...
    # --- Fase 2B.1 ---
    def esperar_url_conversacion_especifica(self, timeout: Optional[float] = None) -> str: ...
    def tiene_mensaje_usuario(self) -> bool: ...
    def esperar_mensaje_usuario(self, timeout: Optional[float] = None) -> bool: ...
    def adjuntar_archivo(self, ruta: Any) -> None: ...
    def esperar_adjuntos_listos(self, nombres_esperados: list[str]) -> None: ...
    def hay_error_carga(self) -> bool: ...
    def nombres_adjuntos_presentes(self) -> list[str]: ...
    def textos_error_carga(self) -> list[str]: ...
    # --- fase 2026-09-15 (borrado de chats terminados) ---
    def eliminar_chat(self, chat_url: str) -> None: ...
    # --- 2026-11-23 (límite diario de Copilot Chat) ---
    def aviso_limite_diario(self) -> Optional[str]: ...


def _now() -> str:
    return datetime.now().isoformat()


# --------------------------------------------------------------------------
# Estado de proceso -- un backend, N workers (perfiles de Chrome
# independientes, misma cuenta de Copilot). Cada worker tiene su propio
# `_WorkerState`: su propio `_driver_lock` (hilos de ESTE proceso), su propio
# `_driver`, su propio candado interproceso (Fase 2C, un archivo de lock
# DISTINTO por worker -- ver `copilot_process_lock.ruta_lock_worker`) y su
# propio `_ultimo_error`. `worker_id=0` es EXACTAMENTE el worker único de
# antes de esta fase (mismo perfil, mismo nombre de archivo de lock) --
# ningún deploy de un solo worker cambia de comportamiento.
#
# La cola en sí (`togroup_batch_items`) sigue siendo GLOBAL y compartida: no
# hay "cola del worker 1" -- cualquier worker libre puede tomar cualquier
# item elegible (misma cuenta de Copilot, cualquier perfil logueado puede
# reabrir cualquier conversación). Lo único que impide que DOS workers tomen
# el MISMO item es `_claim_lock` (ver `procesar_siguiente_de_cola`).
# --------------------------------------------------------------------------

@dataclass
class _WorkerState:
    driver_lock: threading.Lock = field(default_factory=threading.Lock)
    driver: Optional[CopilotDriverPort] = None
    #: Diagnóstico del último resultado no exitoso de ESTE worker, para
    #: `GET /status` -- nunca rutas del servidor ni texto de excepción crudo.
    ultimo_error: Optional[str] = None
    #: batch_id/codigo_ingresado que el hilo de fondo de ESTE worker tiene
    #: activo ahora mismo, solo para reporte (la fuente de verdad de la
    #: exclusión mutua EN ESTE PROCESO es `driver_lock`, no este diccionario).
    en_curso: dict[str, str] = field(default_factory=dict)
    #: Candado INTERPROCESO (Fase 2C) de ESTE worker -- distinto de
    #: `driver_lock`, que solo protege hilos de ESTE proceso. Se adquiere en
    #: `iniciar_envio`/`procesar_siguiente_de_cola` (el mismo punto donde ya
    #: se adquiere `driver_lock`) y se libera en el `finally` de
    #: `_procesar_envio_inicial`/`_conducir_reanudacion_auditoria` -- vive más
    #: tiempo que la función que lo adquiere porque el trabajo real corre en
    #: un hilo de fondo. Nunca se reserva un item, se cambia su estado, se
    #: genera un token ni se incrementan intentos sin haberlo adquirido.
    candado_interproceso: Optional[copilot_process_lock.CandadoAbierto] = None
    #: Incidente 2026-09-14 (SKU 28036/TIDLI209689): mientras un item de ESTE
    #: worker está ESPERANDO_AUDITORIA, nada más debe tocar su sesión de
    #: Copilot -- ni un item nuevo de la cola, ni otro worker. Reabrir la
    #: MISMA conversación en una sesión reusada por OTRO trabajo mientras
    #: tanto es justo lo que rompía la continuidad y hacía que Copilot
    #: repitiera la misma pregunta sin importar la respuesta. `(batch_id,
    #: codigo_ingresado)` mientras el worker está "reservado" para esa
    #: auditoría -- nunca toma otro item (nuevo o reanudado de OTRO item)
    #: hasta que ESTE se resuelva (LISTO/ERROR/ERROR_REQUIERE_REVISION).
    #: En memoria a propósito: si el backend se reinicia con una auditoría
    #: pendiente, la reserva se pierde y cualquier worker libre puede
    #: retomarla cuando el usuario responda -- mejor eso que un item varado
    #: para siempre esperando un worker que ya no existe.
    reservado_para: Optional[tuple[str, str]] = None
    #: Pedido 2026-09-26: fallos seguidos al abrir el navegador ANTES de tomar
    #: un modelo, y desde cuándo se puede volver a intentar (monotonic) --
    #: ver `_navegador_listo_para_tomar_item`.
    fallos_apertura: int = 0
    no_abrir_antes_de: float = 0.0
    #: Cerebro del `driver` abierto ("copilot"/"aistudio"/"gemini"): si se
    #: pide otro, se cierra y se abre el que corresponde.
    cerebro: Optional[str] = None
    #: Modelo de Gemini del driver abierto (solo cerebro "gemini"): si en Estado
    #: técnico se elige otro, el driver se recrea al tomar el siguiente modelo.
    modelo_gemini: Optional[str] = None


#: Pedido 2026-09-26: los N workers abrían Chrome todos a la vez. Un worker
#: abre su navegador y espera a que Copilot cargue ANTES de que el siguiente
#: empiece a abrir el suyo -- nunca protege el envío en sí, solo la apertura.
_apertura_lock = threading.Lock()
#: Tras un navegador que no abrió bien, el worker no reintenta abrirlo hasta
#: pasado este tiempo -- nunca en bucle cada tick (misma regla que TG10911576).
ESPERA_TRAS_FALLO_APERTURA_S = 300.0

_workers: dict[int, _WorkerState] = {}
_workers_lock = threading.Lock()
#: Única sección crítica compartida entre TODOS los workers: reclamar un item
#: de la cola (leer cuál sigue + marcarlo tomado) tiene que ser atómico entre
#: hilos worker distintos, o dos workers podrían leer el mismo item elegible
#: antes de que cualquiera de los dos lo marque tomado. Nunca protege trabajo
#: real de Selenium -- solo el tramo de lectura+escritura en SQLite que decide
#: quién se queda con qué item (`procesar_siguiente_de_cola`, y el mismo
#: check+transición de `iniciar_envio`, que corre la misma carrera contra el
#: coordinador).
_claim_lock = threading.Lock()

#: 2026-11-23: cuándo se vio el aviso de límite diario de Copilot (o None).
#: Mientras esté puesto, la cola no toma ningún modelo y el coordinador se
#: detiene solo (`togroup_copilot_coordinator._bucle`). Lo limpia únicamente
#: `coordinator.iniciar()`, un paso explícito del usuario -- nunca se reanuda
#: solo al día siguiente. En memoria a propósito: reiniciar el backend también
#: arranca con el coordinador apagado.
_limite_diario_visto_en: Optional[str] = None
_limite_lock = threading.Lock()


def limite_diario_alcanzado() -> bool:
    return _limite_diario_visto_en is not None


def limpiar_limite_diario() -> None:
    global _limite_diario_visto_en
    with _limite_lock:
        _limite_diario_visto_en = None


def _registrar_limite_diario(settings: Settings, worker_id: int, aviso: str) -> None:
    """Pausa la cola y avisa UNA sola vez por pausa (varios workers pueden ver
    el mismo aviso casi a la vez)."""
    global _limite_diario_visto_en
    _estado(worker_id).ultimo_error = f"{aviso} La cola quedó en pausa."
    with _limite_lock:
        primera = _limite_diario_visto_en is None
        if primera:
            _limite_diario_visto_en = _now()
    if not primera:
        return
    logger.warning("IA: aviso de límite o error (worker %s), cola en pausa: %s", worker_id, aviso)
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.enviar(
            settings, conn, "COPILOT_LIMITE_DIARIO",
            f"{aviso} La cola quedó en pausa: reanuda el coordinador cuando la IA vuelva a responder.",
            "/administracion/fichas-togroup",
        )


def _estado(worker_id: int) -> _WorkerState:
    with _workers_lock:
        st = _workers.get(worker_id)
        if st is None:
            st = _WorkerState()
            _workers[worker_id] = st
        return st


def _perfil_dir_worker(base: Path, worker_id: int) -> Path:
    """worker 0 = el perfil configurado tal cual (compatibilidad total con
    deploys de un solo worker). worker N>=1 = un directorio HERMANO
    dedicado -- nunca se comparte un `--user-data-dir` de Chrome entre dos
    workers, cada uno necesita el suyo."""
    if worker_id == 0:
        return base
    return base.parent / f"{base.name}_w{worker_id}"


def _settings_para_worker(
    settings: Settings, worker_id: int, cerebro: Optional[str] = None, modelo_gemini: Optional[str] = None,
) -> Settings:
    """Copia lógica de `Settings` (mismo patrón ya usado en
    import_service.py/dashboard_service.py/audit_service.py) con el perfil de
    Chrome propio de este worker -- nunca toca `LOCK_DIR` completo (romperia
    otros candados no relacionados con Copilot que viven ahí); el candado
    interproceso de Copilot se deriva aparte, por worker, en
    `_ruta_candado_copilot`. `cerebro` va en `AI_BRAIN` de la copia: así
    `_crear_driver` sigue recibiendo solo `settings` (y el modelo de Gemini en
    `GEMINI_MODEL`)."""
    cambios: dict[str, Any] = {"AI_BRAIN": cerebro} if cerebro else {}
    if modelo_gemini:
        cambios["GEMINI_MODEL"] = modelo_gemini
    if worker_id != 0:
        for campo in ("COPILOT_CHROME_PROFILE_DIR", "AISTUDIO_CHROME_PROFILE_DIR"):
            if getattr(settings, campo) is not None:
                cambios[campo] = _perfil_dir_worker(getattr(settings, campo), worker_id)
    return settings.model_copy(update=cambios) if cambios else settings


def _ruta_candado_copilot(settings: Settings, worker_id: int = 0) -> Any:
    return copilot_process_lock.ruta_lock_worker(settings.LOCK_DIR, worker_id)


def _liberar_candado_interproceso(worker_id: int = 0) -> None:
    """Idempotente: `CandadoAbierto.liberar()` ya lo es, y acá además tolera
    que nunca se haya adquirido (rutas que fallan antes de adquirirlo)."""
    st = _estado(worker_id)
    if st.candado_interproceso is not None:
        st.candado_interproceso.liberar()
        st.candado_interproceso = None


def _crear_driver(settings: Settings) -> CopilotDriverPort:
    if settings.AI_BRAIN == "gemini":
        from app.services.gemini_api_driver import GeminiApiDriver  # import perezoso, igual que el de Selenium

        return GeminiApiDriver(settings)
    if settings.AI_BRAIN == "aistudio":
        from app.services.aistudio_selenium_driver import AiStudioSeleniumDriver  # import perezoso

        return AiStudioSeleniumDriver(settings)
    from app.services.copilot_selenium_driver import SeleniumCopilotDriver  # import perezoso: ver docstring del módulo

    return SeleniumCopilotDriver(settings)


#: Cerebros elegibles desde Estado técnico. AI Studio por navegador queda a la
#: vista pero Google rechaza el Chrome automatizado (2026-11-24, «Permiso denegado»).
CEREBROS_ELEGIBLES = {
    "copilot": "Microsoft Copilot",
    "gemini": "Google AI Studio por API (Gemini, gratis)",
    "aistudio": "Google AI Studio por navegador (Google lo bloquea)",
}
_NO_CONFIGURADO = (
    "El cerebro de IA no está configurado: COPILOT_CHROME_PROFILE_DIR (copilot), "
    "AISTUDIO_CHROME_PROFILE_DIR (aistudio) o GEMINI_API_KEY (gemini); ver .env.example."
)


def cerebro_activo(settings: Settings) -> str:
    """El elegido en Estado técnico (tabla `ia_cerebro`); si nunca se eligió,
    `AI_BRAIN` del .env."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_ia_cerebro(conn)
    return fila["cerebro"] if fila is not None else settings.AI_BRAIN


def modelo_gemini_activo(settings: Settings) -> str:
    """El elegido en Estado técnico (tabla `ia_gemini_modelo`); si nunca se
    eligió, `GEMINI_MODEL` del .env."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_ia_gemini_modelo(conn)
    return fila["modelo"] if fila is not None else settings.GEMINI_MODEL


def _cerebro_de_url(chat_url: str) -> str:
    """Una conversación se reanuda SIEMPRE con el cerebro que la creó, aunque
    después se haya elegido otro."""
    if chat_url.startswith("gemini://"):
        return "gemini"
    if chat_url.startswith("https://aistudio.google.com/"):
        return "aistudio"
    return "copilot"


def _configurado(settings: Settings, cerebro: str) -> bool:
    if cerebro == "gemini":
        return settings.GEMINI_API_KEY is not None
    if cerebro == "aistudio":
        return settings.AISTUDIO_CHROME_PROFILE_DIR is not None
    return settings.COPILOT_CHROME_PROFILE_DIR is not None


def _ia_configurada(settings: Settings) -> bool:
    return _configurado(settings, cerebro_activo(settings))


def _nombre_modelo_ia(settings: Settings) -> str:
    cerebro = cerebro_activo(settings)
    if cerebro == "gemini":
        return modelo_gemini_activo(settings)
    return settings.AISTUDIO_MODEL if cerebro == "aistudio" else settings.COPILOT_MODEL_NOMBRE


def opciones_cerebro(settings: Settings) -> dict[str, Any]:
    modelo = modelo_gemini_activo(settings)
    # Un GEMINI_MODEL del .env fuera del catálogo se muestra igual (es el que se usa).
    modelos = MODELOS_GEMINI if modelo in MODELOS_GEMINI else {modelo: modelo, **MODELOS_GEMINI}
    return {
        "cerebro": cerebro_activo(settings),
        "opciones": [
            {"id": k, "nombre": v, "configurado": _configurado(settings, k)} for k, v in CEREBROS_ELEGIBLES.items()
        ],
        "modelo_gemini": modelo,
        "modelos_gemini": [{"id": k, "nombre": v} for k, v in modelos.items()],
    }


def cambiar_modelo_gemini(settings: Settings, modelo: str, usuario: str) -> dict[str, Any]:
    """Solo guarda la elección: lo que ya está en curso termina con su modelo y
    el siguiente modelo de la cola sale con el nuevo (`_abrir_driver`)."""
    if modelo not in MODELOS_GEMINI:
        raise ValueError(f"Modelo de Gemini desconocido: {modelo!r}.")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.set_ia_gemini_modelo(conn, modelo=modelo, usuario=usuario, ahora=_now())
    return opciones_cerebro(settings)


def cambiar_cerebro(settings: Settings, cerebro: str, usuario: str) -> dict[str, Any]:
    """Solo guarda la elección. Los navegadores abiertos del otro cerebro se
    cierran solos la próxima vez que un worker trabaje (`_asegurar_driver_listo`),
    y lo ya empezado sigue con el cerebro de su conversación."""
    if cerebro not in CEREBROS_ELEGIBLES:
        raise ValueError(f"Cerebro desconocido: {cerebro!r}.")
    if not _configurado(settings, cerebro):
        raise TogroupCopilotNoConfiguradoError(
            f"{CEREBROS_ELEGIBLES[cerebro]} no está configurado en el .env del servidor."
        )
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.set_ia_cerebro(conn, cerebro=cerebro, usuario=usuario, ahora=_now())
    return opciones_cerebro(settings)


def _liberar_reserva_si_es_este_item(worker_id: int, batch_id: str, codigo_ingresado: str) -> None:
    """Libera `reservado_para` SOLO si sigue apuntando a este mismo item --
    nunca pisa la reserva de un item distinto que este worker haya tomado
    mientras tanto (no debería poder pasar dado `_claim_lock`, pero es una
    guarda barata contra pisar la reserva equivocada)."""
    st = _estado(worker_id)
    if st.reservado_para == (batch_id, codigo_ingresado):
        st.reservado_para = None


def _liberar_reserva_en_cualquier_worker(batch_id: str, codigo_ingresado: str) -> None:
    """Igual que `_liberar_reserva_si_es_este_item`, pero sin asumir qué
    worker la sostiene. La usa `reintentar_manualmente_tras_revision` al
    abandonar una auditoría en curso: el llamador (un clic manual desde la
    interfaz) no tiene el worker_id que originó esa reserva, y sin liberarla
    ese worker quedaría creyéndose reservado para un item que ya volvió a
    ESPERANDO_COPILOT -- rechazando cualquier otro envío indefinidamente."""
    with _workers_lock:
        for st in _workers.values():
            if st.reservado_para == (batch_id, codigo_ingresado):
                st.reservado_para = None


def _eliminar_chat_best_effort(worker_id: int, chat_url: Optional[str]) -> None:
    """Fase 2026-09-15: borra de la lista de Copilot el chat de un item que
    ya llegó a un estado terminal de verdad (LISTO/ERROR_REQUIERE_REVISION --
    nunca ESPERANDO_AUDITORIA, que reabre esta MISMA conversación más tarde
    vía `_conducir_reanudacion_auditoria`). Mejor esfuerzo, nunca bloqueante
    (mismo criterio que las notificaciones push, CLAUDE.md sección 2): si
    falla, el resultado ya guardado en SQLite no se toca, solo se registra
    acá para diagnóstico. Se llama SIEMPRE antes de `_descartar_driver_roto`
    -- después de eso el driver puede estar cerrado."""
    if not chat_url:
        return
    st = _estado(worker_id)
    if st.driver is None or st.cerebro != _cerebro_de_url(chat_url):
        return
    try:
        st.driver.eliminar_chat(chat_url)
    except Exception as exc:  # noqa: BLE001 -- best-effort, nunca tumba el resultado ya guardado
        logger.warning("No se pudo borrar el chat de Copilot (%s): %s", chat_url, exc)


def _descartar_driver_roto(worker_id: int = 0) -> None:
    """Se llama SOLO tras un fallo que puede significar que la ventana/sesión
    de Chrome ya no sirve (excepción genérica de Selenium, resultado
    incierto, URL de conversación no disponible) -- NUNCA tras un rechazo
    limpio de Copilot (adjunto rechazado, composer no vacío), donde la
    sesión sigue sana y descartarla sería puro desperdicio. Sin esto, un
    driver roto se reintenta contra CADA item siguiente de la cola y todos
    fallan igual hasta que alguien reinicie el backend a mano (incidente
    2026-09-14)."""
    st = _estado(worker_id)
    if st.driver is not None:
        try:
            st.driver.cerrar()
        except Exception:  # noqa: BLE001 -- best-effort, ya se está descartando
            pass
        st.driver = None


def _abrir_driver(settings: Settings, worker_id: int, cerebro: Optional[str] = None) -> None:
    """Deja en el worker un driver del cerebro pedido (o el activo): si el
    abierto es de otro cerebro, o de otro modelo de Gemini, lo cierra primero
    (para Gemini es instantáneo: no hay navegador)."""
    st = _estado(worker_id)
    deseado = cerebro or cerebro_activo(settings)
    modelo = modelo_gemini_activo(settings) if deseado == "gemini" else None
    if st.driver is not None and (st.cerebro != deseado or st.modelo_gemini != modelo):
        _descartar_driver_roto(worker_id)
    if st.driver is None:
        st.driver = _crear_driver(_settings_para_worker(settings, worker_id, deseado, modelo))
        st.cerebro, st.modelo_gemini = deseado, modelo
        st.driver.abrir_sesion()


def _asegurar_driver_listo(settings: Settings, worker_id: int = 0, cerebro: Optional[str] = None) -> None:
    st = _estado(worker_id)
    _abrir_driver(settings, worker_id, cerebro)
    # Antes que `sesion_iniciada`: el aviso ocupa el lugar de la caja de mensaje
    # y se confundiría con una sesión perdida.
    aviso = st.driver.aviso_limite_diario()
    if aviso:
        raise TogroupCopilotLimiteDiarioError(f"La IA mostró su aviso de límite: «{aviso}»")
    if not st.driver.sesion_iniciada():
        raise TogroupCopilotSesionNoIniciadaError(
            f"No hay una sesión iniciada en el perfil dedicado de {CEREBROS_ELEGIBLES.get(st.cerebro, st.cerebro)}. "
            "Abrí el perfil (POST /api/admin/copilot/profile/open) e iniciá sesión manualmente antes de enviar."
        )


def _navegador_listo_para_tomar_item(settings: Settings, worker_id: int) -> bool:
    """Pedido 2026-09-26: el coordinador marcaba el modelo ENVIANDO_COPILOT y
    RECIÉN DESPUÉS abría Chrome -- con un navegador que no cargaba (ventana
    en blanco, `DevToolsActivePort`), los modelos quedaban tomados y dando
    vueltas cada tick. Ahora el navegador se abre y se confirma Copilot
    cargado (caja de mensaje) ANTES de tocar ningún modelo; si falla, no se
    toma nada, se avisa una vez y no se reintenta hasta
    `ESPERA_TRAS_FALLO_APERTURA_S`. La apertura va bajo `_apertura_lock`:
    un navegador a la vez entre todos los workers."""
    st = _estado(worker_id)
    if time.monotonic() < st.no_abrir_antes_de:
        return False
    try:
        if st.driver is None:
            with _apertura_lock:
                _asegurar_driver_listo(settings, worker_id)
        else:
            _asegurar_driver_listo(settings, worker_id)
    except TogroupCopilotLimiteDiarioError as exc:
        # El navegador está bien: no se descarta ni cuenta como fallo de apertura.
        _registrar_limite_diario(settings, worker_id, str(exc))
        return False
    except Exception as exc:  # noqa: BLE001 -- cualquier fallo de apertura se trata igual
        logger.warning("Copilot worker %s: el navegador no abrió bien: %s", worker_id, exc)
        _descartar_driver_roto(worker_id)
        st.fallos_apertura += 1
        st.no_abrir_antes_de = time.monotonic() + ESPERA_TRAS_FALLO_APERTURA_S
        st.ultimo_error = (
            f"El navegador de Copilot no abrió bien ({st.fallos_apertura} vez/veces seguidas). "
            f"No se tomó ningún modelo; se reintenta en {ESPERA_TRAS_FALLO_APERTURA_S / 60:.0f} min."
        )
        if st.fallos_apertura == 1:
            with history_db.session(settings.META_DB_PATH) as conn:
                notification_service.enviar(
                    settings, conn, "COPILOT_NAVEGADOR_NO_ABRE",
                    f"Copilot (worker {worker_id + 1}): el navegador no abrió bien. "
                    "Ningún modelo se tomó; se reintenta solo cada 5 min.",
                    "/administracion/fichas-togroup",
                )
        return False
    st.fallos_apertura = 0
    return True


# --------------------------------------------------------------------------
# Perfil / sesión (PASO "preparación del perfil", sin enviar nada).
# --------------------------------------------------------------------------

def abrir_perfil(settings: Settings, worker_id: int = 0) -> None:
    if not _ia_configurada(settings):
        raise TogroupCopilotNoConfiguradoError(
            _NO_CONFIGURADO
        )
    st = _estado(worker_id)
    if not st.driver_lock.acquire(blocking=False):
        raise TogroupCopilotOcupadoError("Hay una ejecución de Copilot activa; esperá a que termine.")
    try:
        if st.driver is None or st.cerebro != cerebro_activo(settings):
            # El candado interproceso solo hace falta ALREDEDOR de abrir un
            # Chrome nuevo -- una vez abierto, el candado NATIVO de Chrome
            # sobre `--user-data-dir` protege la sesión mientras siga viva
            # (confirmado empíricamente, Fase 2B/2C: una segunda apertura
            # sobre el mismo perfil falla con `SessionNotCreatedException`).
            try:
                with copilot_process_lock.adquirir(
                    _ruta_candado_copilot(settings, worker_id), proposito="abrir_perfil",
                    timeout_seconds=settings.COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS,
                ):
                    _abrir_driver(settings, worker_id)
            except copilot_process_lock.CopilotProcessLockOcupadoError as exc:
                raise TogroupCopilotOcupadoError(str(exc)) from exc
    except Exception:
        # Si Chrome llegó a lanzarse, cerrarlo: soltarlo sin `quit()` dejaba un
        # Chrome huérfano con el perfil tomado (pedido 2026-10-28).
        _descartar_driver_roto(worker_id)
        raise
    finally:
        st.driver_lock.release()


def _navegador_sigue_abierto(driver: CopilotDriverPort) -> bool:
    """Si el usuario cerró la ventana de Chrome por fuera, cualquier comando
    de Selenium falla (acotado por COPILOT_COMMAND_TIMEOUT_SECONDS)."""
    try:
        driver.url_actual()
        return True
    except Exception:  # noqa: BLE001 -- cualquier fallo == ventana muerta
        return False


def cerrar_perfil(settings: Settings, worker_id: int = 0) -> None:
    st = _estado(worker_id)
    if not st.driver_lock.acquire(blocking=False):
        raise TogroupCopilotOcupadoError("Hay una ejecución de Copilot activa; no se puede cerrar el navegador ahora.")
    try:
        if st.driver is None:
            raise TogroupCopilotNavegadorNoAbiertoError("No hay ningún navegador de Copilot abierto.")
        if st.reservado_para is not None and _navegador_sigue_abierto(st.driver):
            # Incidente 2026-09-14: cerrar el navegador acá destruiría la
            # MISMA sesión que una auditoría pendiente necesita reabrir tal
            # cual -- ver `_WorkerState.reservado_para`.
            raise TogroupCopilotOcupadoError(
                "Este worker tiene una auditoría pendiente de respuesta -- no se puede cerrar "
                "el navegador hasta que se responda (perdería la conversación)."
            )
        # Pedido 2026-10-28: si el usuario ya cerró la ventana a mano, no hay
        # sesión que proteger -- se descarta el driver muerto y se suelta la
        # reserva (mismo caso que un reinicio del backend, ver
        # `reservado_para`): el item sigue en ESPERANDO_AUDITORIA con su
        # `copilot_chat_url` y cualquier worker lo retoma cuando se responda.
        _descartar_driver_roto(worker_id)
        st.reservado_para = None
    finally:
        st.driver_lock.release()


def estado_bridge(settings: Settings, worker_id: int = 0, solo_propio: bool = False) -> dict[str, Any]:
    """Nunca expone rutas del servidor, hashes, tokens ni texto de excepción
    -- solo banderas y el resumen ya armado en `ultimo_error`. El item activo es
    el de ESTE worker; si no tiene, el de cualquiera (salvo `solo_propio`)."""
    st = _estado(worker_id)
    propio = dict(st.en_curso)  # copia: el hilo del worker la vacía al terminar
    with history_db.session(settings.META_DB_PATH) as conn:
        if propio:
            activo = history_db.get_togroup_batch_item(conn, propio["batch_id"], propio["codigo_ingresado"])
        else:
            activo = None if solo_propio else history_db.get_togroup_item_copilot_activo(conn)

    navegador_abierto = st.driver is not None
    sesion: Optional[bool] = None
    if navegador_abierto and st.driver_lock.acquire(blocking=False):
        # Nunca se llama al WebDriver mientras el lock está tomado por el
        # hilo de fondo -- dos hilos no pueden usar la misma sesión Selenium
        # a la vez. Si no se puede adquirir, se reporta "desconocido", no se
        # espera ni se fuerza.
        try:
            sesion = st.driver.sesion_iniciada()
        except Exception:
            sesion = None
        finally:
            st.driver_lock.release()

    from app.services import togroup_copilot_coordinator as coordinator  # import perezoso: evita ciclo de import

    cola = cola_pendiente(settings)
    return {
        "worker_id": worker_id,
        "configurado": _ia_configurada(settings),
        "cerebro": cerebro_activo(settings),
        "navegador_abierto": navegador_abierto,
        "sesion_aparentemente_iniciada": sesion,
        "ejecucion_activa": activo is not None,
        "batch_id_activo": activo["batch_id"] if activo is not None else None,
        "modelo_activo": activo["modelo_resuelto"] if activo is not None else None,
        "estado_item_activo": activo["estado"] if activo is not None else None,
        "ultimo_error": st.ultimo_error,
        # Solo el driver de Gemini lo tiene (sin navegador, es lo único que muestra que avanza).
        # Y solo si el item activo es el de este worker: el paso de otro no describe lo que hace este.
        "paso": getattr(st.driver, "paso", None) if propio else None,
        "paso_segundos": (
            int(time.time() - st.driver.paso_desde) if propio and getattr(st.driver, "paso", None) else None
        ),
        # --- Fase 2B.1: visibilidad del coordinador, nunca rutas ni tokens --
        "coordinador_habilitado": settings.COPILOT_COORDINATOR_ENABLED,
        "coordinador_corriendo": coordinator.esta_corriendo(),
        "coordinador_n_workers": coordinator.n_workers_corriendo(),
        "cola_lista_para_reanudar": cola["lista_para_reanudar"],
        "cola_esperando_copilot": cola["esperando_copilot"],
        # Fase 2B.2: qué plantilla acepta hoy la cola. Es la barrera que
        # mantiene fuera a todo item histórico (todos preparados con v1).
        "cola_prompt_version_autorizada": togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
        # Incidente 2026-09-14: si no es None, este worker está reservado
        # para una auditoría pendiente -- no toma nada más hasta resolverla
        # (ver `_WorkerState.reservado_para`).
        "reservado_para_batch_id": st.reservado_para[0] if st.reservado_para else None,
        "reservado_para_codigo": st.reservado_para[1] if st.reservado_para else None,
        # Fase 2C: lectura en memoria, nunca toca el archivo de lock.
        "candado_interproceso_ocupado": st.candado_interproceso is not None,
        "candado_interproceso_proposito": (
            st.candado_interproceso.info.proposito if st.candado_interproceso is not None else None
        ),
    }


def estado_bridge_workers(settings: Settings, n_workers: int) -> list[dict[str, Any]]:
    """Solo lectura: estado de cada worker `0..n_workers-1`, para la grilla de
    la UI (fase de paralelización) -- nunca dispara nada, reusa `estado_bridge`.
    Con varios, cada uno muestra solo SU modelo (antes todos mostraban el mismo)."""
    return [estado_bridge(settings, worker_id=i, solo_propio=n_workers > 1) for i in range(n_workers)]


# --------------------------------------------------------------------------
# Envío inicial.
# --------------------------------------------------------------------------

def verificar_apto_para_envio(item: Any) -> None:
    """QUINTA PARTE (fase 2B.2): prevención absoluta de envíos duplicados.
    Rechaza CUALQUIER rastro de un envío anterior, no solo el estado actual.

    Los cuatro rastros son independientes a propósito -- un fallo raro podría
    dejar uno sin los otros, y cualquiera de ellos por sí solo significa que
    un mensaje ya pudo haber salido:
      - `copilot_intentos > 0`      : se pasó por el punto de no retorno;
      - `copilot_execution_token`   : ídem, con identidad del intento;
      - `copilot_chat_url`          : hay una conversación asociada;
      - `respuesta_cruda_copilot`   : Copilot ya contestó algo alguna vez.
    Ninguno se limpia nunca, así que este chequeo no caduca."""
    estado = item["estado"]
    if estado in ("ENVIANDO_COPILOT", "PROCESANDO_COPILOT"):
        raise TogroupCopilotEnvioDuplicadoError(
            f"El item '{item['codigo_ingresado']}' ya está en curso ({estado}) -- no se envía otra vez."
        )
    rastros = []
    if int(item["copilot_intentos"] or 0) > 0:
        rastros.append(f"copilot_intentos={item['copilot_intentos']}")
    if item["copilot_execution_token"]:
        rastros.append("token de ejecución previo")
    if item["copilot_chat_url"]:
        rastros.append("conversación de Copilot ya asociada")
    if item["respuesta_cruda_copilot"]:
        rastros.append("respuesta cruda previa")
    if rastros:
        raise TogroupCopilotEnvioDuplicadoError(
            f"El item '{item['codigo_ingresado']}' ya tuvo un envío a Copilot ({', '.join(rastros)}) "
            "-- nunca se reenvía automáticamente."
        )


def encolar_items(
    settings: Settings, batch_id: str, codigos_ingresados: list[str]
) -> dict[str, dict[str, Any]]:
    """Habilita varios items `ESPERANDO_COPILOT` para el coordinador
    (`copilot_queue_enabled=1`) SIN dispararlos -- nunca toca `_driver_lock`
    ni el candado interproceso, nunca cambia `estado`: es
    `procesar_siguiente_de_cola` quien los toma de a uno, en el orden que ya
    impone `get_togroup_item_esperando_copilot_mas_antiguo`
    (`copilot_queued_at ASC`). Mismas validaciones que `iniciar_envio` ANTES
    de tocar el driver lock, por item -- un item inválido no aborta a los
    demás, se reporta su motivo de rechazo."""
    autorizada = togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA
    resultados: dict[str, dict[str, Any]] = {}
    with history_db.session(settings.META_DB_PATH) as conn:
        if history_db.get_togroup_batch(conn, batch_id) is None:
            raise TogroupBatchNotFoundError(f"No existe el lote '{batch_id}'.")
        for codigo in codigos_ingresados:
            item = history_db.get_togroup_batch_item(conn, batch_id, codigo)
            try:
                if item is None:
                    raise TogroupBatchNotFoundError(
                        f"No existe el item '{codigo}' en el lote '{batch_id}'."
                    )
                if item["estado"] != "ESPERANDO_COPILOT":
                    raise TogroupCopilotItemEstadoInvalidoError(
                        f"El item '{codigo}' no está en ESPERANDO_COPILOT (estado actual: {item['estado']})."
                    )
                if not item["prompt_preparado"] or not item["prompt_version"]:
                    raise TogroupFuentesNoDisponiblesError(
                        f"El item '{codigo}' todavía no tiene fuentes/prompt preparados."
                    )
                if item["prompt_version"] != autorizada:
                    raise TogroupCopilotItemEstadoInvalidoError(
                        f"El item '{codigo}' está preparado con la plantilla '{item['prompt_version']}' y "
                        f"la autorizada para enviar es '{autorizada}'. Re-prepará el item con la plantilla "
                        "autorizada antes de encolarlo."
                    )
                verificar_apto_para_envio(item)
            except (
                TogroupBatchNotFoundError,
                TogroupCopilotItemEstadoInvalidoError,
                TogroupFuentesNoDisponiblesError,
                TogroupCopilotEnvioDuplicadoError,
            ) as exc:
                resultados[codigo] = {"encolado": False, "motivo": str(exc)}
                continue
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo, copilot_queue_enabled=1, copilot_queued_at=_now(),
            )
            resultados[codigo] = {"encolado": True, "motivo": None}
    return resultados


_ESTADOS_RECUPERABLES_MANUALMENTE = ("ERROR_REQUIERE_REVISION", "ESPERANDO_AUDITORIA", "ERROR")


def reintentar_manualmente_tras_revision(
    settings: Settings, batch_id: str, codigo_ingresado: str, usuario: str,
) -> None:
    """Recuperación MANUAL de un item en ERROR_REQUIERE_REVISION, o de una
    auditoría/corrección varada porque la conversación de Copilot ya no es
    recuperable (reportado 2026-09-18: el usuario cierra o borra el chat de
    Copilot a mitad de una auditoría, y `_conducir_reanudacion_auditoria`
    vuelve a dejar el item en ESPERANDO_AUDITORIA sobre esa MISMA
    conversación muerta -- sin esta salida, cada respuesta que el usuario
    escribe repite el mismo error para siempre, ver AuditoriaForm/
    CorreccionForm). Exige un clic explícito del usuario, nunca se dispara
    sola (misma regla dura que el resto del coordinador, sección 1 del
    encargo). `verificar_apto_para_envio` (arriba) rechaza de forma absoluta
    cualquier item con rastro de un envío anterior y ese chequeo "nunca
    caduca" -- así que solo mover el `estado` de vuelta a ESPERANDO_COPILOT
    no alcanza, el item volvería a rebotar la próxima vez que se intente
    encolar. Esta función limpia esos 4 rastros (`copilot_intentos`,
    `copilot_execution_token`, `copilot_chat_url`, `respuesta_cruda_copilot`)
    para ESE item puntual, además de `pregunta_auditoria` (si no, "Auditoría
    pendiente" seguiría marcando "Sí" para un item que ya volvió a
    ESPERANDO_COPILOT) y cualquier reserva de worker que lo tuviera
    apartado. El coordinador reenvía el MISMO `prompt_preparado` original en
    una conversación NUEVA -- nunca reconstruye ni edita el prompt acá.

    Decisión EXPLÍCITA de Jhordy (2026-09-16): acepta el riesgo real de que
    el mensaje original SÍ haya llegado a Copilot y este reintento genere un
    envío duplicado en una conversación nueva -- lo prefiere sobre no tener
    ninguna forma de recuperar el item. `copilot_error` queda con quién y
    cuándo hizo la limpieza manual y el motivo con el que venía el item, así
    queda trazable si algún día hay que investigar un duplicado real en
    Copilot."""
    with history_db.session(settings.META_DB_PATH) as conn:
        item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
        if item is None:
            raise TogroupBatchNotFoundError(f"No existe el item '{codigo_ingresado}' en el lote '{batch_id}'.")
        if item["estado"] not in _ESTADOS_RECUPERABLES_MANUALMENTE:
            raise TogroupCopilotItemEstadoInvalidoError(
                f"El item '{codigo_ingresado}' no está en un estado recuperable "
                f"({', '.join(_ESTADOS_RECUPERABLES_MANUALMENTE)}; estado actual: {item['estado']}) -- "
                "no hay nada que reintentar."
            )
        motivo_anterior = item["copilot_error"] or "(sin motivo registrado)"
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo_ingresado, estado="ESPERANDO_COPILOT",
            copilot_intentos=0, copilot_execution_token=None, copilot_chat_url=None,
            respuesta_cruda_copilot=None, pregunta_auditoria=None,
            # Incidente 2026-09-18: sin esto, un item que ya había pasado por
            # enviar_respuesta_auditoria/enviar_correccion_manual (ambas dejan
            # copilot_queue_enabled=1) volvía a ESPERANDO_COPILOT TODAVÍA
            # encolado -- el coordinador lo agarraba solo en su próximo tick y
            # lo reenviaba sin que nadie lo pidiera, exactamente lo que esta
            # función existe para evitar ("nunca se dispara sola"). Ahora
            # queda inerte hasta que alguien lo vuelva a encolar a mano.
            copilot_queue_enabled=0, copilot_queued_at=None,
            copilot_error=f"Reenviado a mano por {usuario} ({_now()}) tras: {motivo_anterior}",
            actualizado_at=_now(),
        )
    _liberar_reserva_en_cualquier_worker(batch_id, codigo_ingresado)


def iniciar_envio(settings: Settings, batch_id: str, codigo_ingresado: str, worker_id: int = 0) -> None:
    if not _ia_configurada(settings):
        raise TogroupCopilotNoConfiguradoError(
            _NO_CONFIGURADO
        )
    st = _estado(worker_id)
    if st.reservado_para is not None:
        # Incidente 2026-09-14: este worker tiene una auditoría propia
        # pendiente -- nunca se le da otro item, ni siquiera un envío manual,
        # hasta que esa se resuelva (ver `_WorkerState.reservado_para`).
        raise TogroupCopilotOcupadoError(
            "Este worker está reservado para una auditoría pendiente de otro item -- "
            "esperá a que se responda antes de enviar otro."
        )
    # Fase de paralelización: el check (leer estado del item) y la transición
    # (marcarlo ENVIANDO_COPILOT) tienen que ser atómicos frente al
    # coordinador -- con un solo worker esta ventana nunca se disparaba en la
    # práctica (todo corría serializado por el único `driver_lock`), pero con
    # N hilos coordinador corriendo la probabilidad deja de ser despreciable.
    # `_claim_lock` es la MISMA sección crítica que usa
    # `procesar_siguiente_de_cola` para reclamar un item -- nunca hace
    # trabajo de Selenium adentro, solo SQLite + los locks (rápido).
    with _claim_lock:
        with history_db.session(settings.META_DB_PATH) as conn:
            if history_db.get_togroup_batch(conn, batch_id) is None:
                raise TogroupBatchNotFoundError(f"No existe el lote '{batch_id}'.")
            item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
            if item is None:
                raise TogroupBatchNotFoundError(f"No existe el item '{codigo_ingresado}' en el lote '{batch_id}'.")
            if item["estado"] != "ESPERANDO_COPILOT":
                raise TogroupCopilotItemEstadoInvalidoError(
                    f"El item '{codigo_ingresado}' no está en ESPERANDO_COPILOT (estado actual: {item['estado']})."
                )
            if not item["prompt_preparado"] or not item["prompt_version"]:
                raise TogroupFuentesNoDisponiblesError(
                    f"El item '{codigo_ingresado}' todavía no tiene fuentes/prompt preparados."
                )
            # Misma barrera de versión que la cola (fase 2B.2): el envío manual
            # tampoco puede mandar un item preparado con una plantilla que no está
            # autorizada. Así "ningún item histórico se envía" vale para los DOS
            # caminos, no solo para el coordinador.
            autorizada = togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA
            if item["prompt_version"] != autorizada:
                raise TogroupCopilotItemEstadoInvalidoError(
                    f"El item '{codigo_ingresado}' está preparado con la plantilla "
                    f"'{item['prompt_version']}' y la autorizada para enviar es '{autorizada}'. "
                    "Re-prepará el item con la plantilla autorizada antes de enviarlo."
                )
            verificar_apto_para_envio(item)
            intentos_previos = int(item["copilot_intentos"] or 0)

        if not st.driver_lock.acquire(blocking=False):
            raise TogroupCopilotOcupadoError(
                "Ya hay un item activo en Copilot en este worker (enviando o procesando). Esperá a que termine."
            )
        # Candado INTERPROCESO (Fase 2C), adquirido ANTES de cualquier mutación de
        # SQLite -- si otro proceso (ej. el diagnóstico manual) tiene la sesión de
        # Copilot, NUNCA se reserva el item, NUNCA cambia su estado. Se libera en
        # el `finally` de `_procesar_envio_inicial` (el hilo de fondo que arranca
        # más abajo), no acá: hay que conservarlo durante todo el envío real.
        candado = copilot_process_lock.intentar_adquirir_manual(
            _ruta_candado_copilot(settings, worker_id), proposito="envio_manual",
            timeout_seconds=settings.COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS,
        )
        if candado is None:
            st.driver_lock.release()
            raise TogroupCopilotOcupadoError(
                "El candado interproceso de Copilot está en uso por otro proceso (por ejemplo, un "
                "diagnóstico manual) -- no se reserva el item."
            )
        st.candado_interproceso = candado
        try:
            with history_db.session(settings.META_DB_PATH) as conn:
                # `copilot_queue_enabled`/`copilot_queued_at` (fase 2B.1): esta
                # es la acción administrativa explícita que habilita el item
                # para el coordinador -- nunca se enciende sola por llegar a
                # ESPERANDO_COPILOT ni por una migración. Un envío manual como
                # este ya es, en sí mismo, la autorización.
                history_db.update_togroup_batch_item(
                    conn, batch_id, codigo_ingresado, estado="ENVIANDO_COPILOT",
                    copilot_error=None, copilot_queue_enabled=1, copilot_queued_at=_now(),
                    actualizado_at=_now(),
                )
        except Exception:
            _liberar_candado_interproceso(worker_id)
            st.driver_lock.release()
            raise

    st.en_curso.update(batch_id=batch_id, codigo_ingresado=codigo_ingresado)
    try:
        hilo = threading.Thread(
            target=_procesar_envio_inicial,
            args=(settings, batch_id, codigo_ingresado, intentos_previos, worker_id), daemon=True,
        )
        hilo.start()
    except Exception:
        # Fase 2C.1: si el hilo de fondo nunca arranca (ej. el intérprete no
        # puede crear más hilos), nadie más va a liberar los candados ni a
        # revertir el estado -- `_procesar_envio_inicial` es quien hace las
        # dos cosas, y nunca llegó a correr. Se hace acá mismo, síncronamente,
        # ANTES de responder al HTTP: nunca se responde éxito con el item
        # atascado en ENVIANDO_COPILOT y nada trabajando de verdad.
        #
        # Esto NO pretende ser una garantía de atomicidad perfecta contra
        # cualquier fallo (un crash del proceso justo entre el UPDATE de
        # arriba y esta línea seguiría dejando el item en ENVIANDO_COPILOT
        # sin nada corriendo) -- para ESE caso, ya existe la red de seguridad
        # de `recuperar_copilot_interrumpidos()` al reiniciar el backend, que
        # trata cualquier item así como incierto y exige revisión manual, en
        # vez de asumir que es seguro reintentarlo solo.
        st.en_curso.clear()
        _liberar_candado_interproceso(worker_id)
        st.driver_lock.release()
        with history_db.session(settings.META_DB_PATH) as conn:
            # Mismo patrón que `_revertir_a_esperando`: no se toca
            # `copilot_queue_enabled`/`copilot_queued_at` -- esta autorización
            # ya se dio (es la acción administrativa explícita de este mismo
            # `iniciar_envio`) y sigue siendo válida para un reintento futuro.
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="ESPERANDO_COPILOT",
                copilot_error="No se pudo iniciar el hilo de trabajo de Copilot -- no se envió nada.",
                actualizado_at=_now(),
            )
        raise


def _resolver_adjuntos_del_item(settings: Settings, modelo: str, fuentes: dict[str, Any]) -> list:
    """Resuelve imagen/manual (si existen) a `AdjuntoSeguro` -- nunca acepta
    una ruta del cliente, siempre reconstruida del `fuentes_json` ya
    calculado por el servidor. Bloquea con excepción de dominio si hay
    conflicto (varias coincidencias) en vez de elegir una arbitrariamente."""
    resultado = []
    if "Conflicto" in " ".join(fuentes.get("observaciones") or []):
        raise TogroupCopilotFuenteConflictivaError(
            "Hay una fuente con múltiples coincidencias (imagen o manual) -- se requiere resolución manual."
        )
    # `origen` viene de `construir_fuentes` (BIGDATA si hay una captura del
    # equipo, BASURA_UI si no -- ver docs/CAPTURA_FUENTES_EQUIPO.md); un
    # `fuentes_json` de un item encolado ANTES de este cambio no lo tiene y
    # cae en BASURA_UI, su comportamiento de siempre.
    if fuentes["imagen"]["encontrada"]:
        # ALLI puede llegar como PDF (varias fotos del producto, fase 1 de
        # captura por el equipo) o como el jpg único de siempre (portal).
        es_pdf = fuentes["imagen"].get("tipo") == "pdf"
        resultado.append(attachments.resolver_adjunto_seguro(
            settings, modelo=modelo, ruta_relativa=fuentes["imagen"]["ruta_relativa"],
            extensiones_permitidas=attachments.EXTENSIONES_MANUAL if es_pdf else attachments.EXTENSIONES_IMAGEN,
            tipo="imagen", regla_seleccion=fuentes["imagen"].get("regla_seleccion") or "MODELO_A.*",
            origen=fuentes["imagen"].get("origen") or attachments.ORIGEN_BASURA_UI,
        ))
    if fuentes["manual"]["encontrada"]:
        resultado.append(attachments.resolver_adjunto_seguro(
            settings, modelo=modelo, ruta_relativa=fuentes["manual"]["ruta_relativa"],
            extensiones_permitidas=attachments.EXTENSIONES_MANUAL,
            tipo="manual", regla_seleccion=fuentes["manual"].get("regla_seleccion") or "MODELO_UNIDO.pdf",
            origen=fuentes["manual"].get("origen") or attachments.ORIGEN_BASURA_UI,
        ))
    if (fuentes.get("espec") or {}).get("encontrada"):
        resultado.append(attachments.resolver_adjunto_seguro(
            settings, modelo=modelo, ruta_relativa=fuentes["espec"]["ruta_relativa"],
            extensiones_permitidas=attachments.EXTENSIONES_MANUAL,
            tipo="espec", regla_seleccion="MODELO_ESPEC_UNIDO.pdf",
            origen=fuentes["espec"].get("origen") or attachments.ORIGEN_BASURA_UI,
        ))
    return resultado


def _adjuntar_todo_o_nada(driver: CopilotDriverPort, adjuntos: list) -> None:
    """Corrección 4 + protección TOCTOU: revalida tamaño/mtime/hash de CADA
    adjunto justo antes de subirlo (pudo cambiar en disco entre el snapshot
    y este momento) y sube todos antes de escribir el prompt -- nunca antes
    de que el ANTERIOR termine, nunca dos envíos, nunca en mensajes
    separados (el prompt+texto se escribe recién después de esta función)."""
    # Pedido 2026-09-26 (cruce de información entre modelos): el composer
    # tiene que arrancar SIN adjuntos, y terminar con EXACTAMENTE los de este
    # modelo -- nunca uno que quedó de un intento anterior de otro modelo.
    ajenos = driver.nombres_adjuntos_presentes()
    if ajenos:
        raise TogroupCopilotAdjuntoRechazadoError(
            f"El chat nuevo ya tenía adjuntos de otro intento ({ajenos}) -- no se envía."
        )
    if not adjuntos:
        return
    for adjunto in adjuntos:
        if not attachments.verificar_adjunto_sin_cambios(adjunto):
            raise TogroupCopilotAdjuntoCargaFallidaError(
                f"El adjunto '{adjunto.nombre}' cambió en disco desde que se preparó -- no se sube."
            )
        driver.adjuntar_archivo(adjunto.ruta)
    driver.esperar_adjuntos_listos([a.nombre for a in adjuntos])
    if driver.hay_error_carga():
        raise TogroupCopilotAdjuntoRechazadoError("Copilot reportó un error al cargar un adjunto.")
    presentes = driver.nombres_adjuntos_presentes()
    if sorted(presentes) != sorted(a.nombre for a in adjuntos):
        raise TogroupCopilotAdjuntoRechazadoError(
            f"Los adjuntos del chat ({presentes}) no son exactamente los de este modelo -- no se envía."
        )


def _procesar_envio_inicial(
    settings: Settings, batch_id: str, codigo_ingresado: str, intentos_previos: int, worker_id: int = 0,
) -> None:
    st = _estado(worker_id)
    try:
        try:
            prompt_datos = pipeline.obtener_prompt(settings, batch_id, codigo_ingresado)
        except Exception as exc:
            _revertir_a_esperando(
                settings, batch_id, codigo_ingresado, f"No se pudo reconstruir el prompt: {exc}", worker_id,
            )
            return

        with history_db.session(settings.META_DB_PATH) as conn:
            item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
        modelo_resuelto = item["modelo_resuelto"] if item is not None else None
        fuentes = prompt_datos["fuentes"]

        # Reglas de disponibilidad (corrección 4), ANTES de tocar Selenium:
        # texto técnico faltante o fuente conflictiva bloquean el envío.
        if not fuentes.get("especificaciones"):
            _revertir_a_error_requiere_revision(
                settings, batch_id, codigo_ingresado,
                "Sin texto técnico (especificaciones) -- no se envía automáticamente.", worker_id,
            )
            return
        try:
            adjuntos = _resolver_adjuntos_del_item(settings, modelo_resuelto or "", fuentes)
        except Exception as exc:
            _revertir_a_error_requiere_revision(settings, batch_id, codigo_ingresado, str(exc), worker_id)
            return

        # Snapshot de adjuntos ANTES de tocar Selenium (auditable incluso si
        # falla algo después).
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado,
                adjuntos_snapshot_json=json.dumps(
                    attachments.construir_snapshot_adjuntos(
                        modelo_resuelto or "", adjuntos, codigo_ingresado=codigo_ingresado,
                        prompt_version=prompt_datos["prompt_version"],
                        preparado_en=prompt_datos["preparado_en"],
                        manual_disponible=bool(fuentes["manual"]["encontrada"]),
                    ),
                    ensure_ascii=False,
                ),
                actualizado_at=_now(),
            )

        try:
            _asegurar_driver_listo(settings, worker_id)
            assert st.driver is not None
            st.driver.nuevo_chat()
            if not st.driver.sesion_iniciada():
                raise TogroupCopilotSesionNoIniciadaError("La sesión de Copilot se perdió justo antes de enviar.")
            st.driver.seleccionar_modelo()
            # Mismo turno (corrección 4): adjuntar TODO antes de escribir una
            # sola letra del prompt.
            _adjuntar_todo_o_nada(st.driver, adjuntos)
        except TogroupCopilotAdjuntoRechazadoError as exc:
            # Copilot rechazó el archivo en sí (no un problema de sesión ni
            # de selector) -- el archivo en disco no cambia solo, así que
            # reintentarlo automáticamente falla siempre de la misma forma.
            # ERROR_REQUIERE_REVISION lo saca de la cola del coordinador
            # (nunca vuelve a ESPERANDO_COPILOT solo) en vez de repetir el
            # mismo intento sin fin.
            # Pedido 2026-09-26: y el navegador se descarta -- el chip
            # rechazado/ajeno puede quedar en el composer y colarse en el
            # modelo siguiente de la cola.
            _descartar_driver_roto(worker_id)
            _revertir_a_error_requiere_revision(settings, batch_id, codigo_ingresado, str(exc), worker_id)
            return
        except TogroupCopilotLimiteDiarioError as exc:
            # Nada se envió: el modelo vuelve a la cola tal cual y la cola se pausa
            # (nunca se reintenta solo, ver `procesar_siguiente_de_cola`).
            _revertir_a_esperando(settings, batch_id, codigo_ingresado, str(exc), worker_id)
            _registrar_limite_diario(settings, worker_id, str(exc))
            return
        except Exception as exc:
            # Genérico -- a diferencia del rechazo de adjunto de arriba, acá
            # no se sabe si la ventana/sesión sigue sana (ver
            # `_descartar_driver_roto`): se descarta para que el próximo
            # intento abra un Chrome nuevo en vez de heredar uno roto.
            _descartar_driver_roto(worker_id)
            _revertir_a_esperando(settings, batch_id, codigo_ingresado, str(exc), worker_id)
            return

        # --- punto de no retorno: a partir de acá, cualquier fallo es incierto ---
        # El token y el incremento se persisten JUNTOS y UNA sola vez, en la
        # misma escritura, ANTES del clic: si el proceso muere en el clic
        # mismo, el rastro ya está en disco y `verificar_apto_para_envio`
        # bloqueará cualquier reintento. El orden inverso (clic y después
        # registrar) dejaría un envío real sin rastro.
        token = uuid.uuid4().hex
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, copilot_intentos=intentos_previos + 1,
                copilot_execution_token=token, copilot_enviado_en=_now(), actualizado_at=_now(),
            )
        try:
            assert st.driver is not None
            # Un solo clic en Enviar -- `enviar_prompt` escribe el texto Y
            # hace clic, nunca dos llamadas separadas.
            st.driver.enviar_prompt(prompt_datos["prompt"])
        except (TogroupCopilotComposerNoVacioError, TogroupCopilotComposerEstructuraInvalidaError) as exc:
            # Ambas se lanzan ANTES de `boton.click()` dentro de
            # `enviar_prompt` -- cero clic, cero envío, estado 100% conocido.
            # NUNCA `_revertir_a_esperando` (auto-reintentable por el
            # coordinador): un composer ajeno no vacío o una estructura
            # inválida no se resuelven solos con un segundo intento -- sería
            # el mismo bucle de TG10911576 con otra causa. Exige revisión
            # humana, igual que una fuente conflictiva.
            _revertir_a_error_requiere_revision(settings, batch_id, codigo_ingresado, str(exc), worker_id)
            return
        except Exception as exc:
            _marcar_incierto(settings, batch_id, codigo_ingresado, exc, worker_id)
            return

        # Corrección 2: esperar la URL ESPECÍFICA de conversación antes de
        # persistirla y antes de esperar la respuesta -- nunca la URL base.
        try:
            assert st.driver is not None
            chat_url = st.driver.esperar_url_conversacion_especifica()
        except TogroupCopilotLimiteDiarioError as exc:
            _marcar_limite_tras_envio(settings, batch_id, codigo_ingresado, exc, worker_id)
            return
        except Exception as exc:
            _marcar_url_no_disponible(settings, batch_id, codigo_ingresado, exc, worker_id)
            return

        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="PROCESANDO_COPILOT",
                copilot_chat_url=chat_url, perfil_copilot=_nombre_modelo_ia(settings),
                actualizado_at=_now(),
            )
        try:
            assert st.driver is not None
            crudo = st.driver.esperar_respuesta()
        except TogroupCopilotLimiteDiarioError as exc:
            _marcar_limite_tras_envio(settings, batch_id, codigo_ingresado, exc, worker_id, chat_url=chat_url)
            return
        except Exception as exc:
            _marcar_incierto(settings, batch_id, codigo_ingresado, exc, worker_id, chat_url=chat_url)
            return

        st.ultimo_error = None
        _anotar_modelo_usado(settings, batch_id, codigo_ingresado, worker_id)
        _aplicar_respuesta(settings, batch_id, codigo_ingresado, modelo_resuelto, crudo, worker_id, chat_url=chat_url)
    finally:
        st.en_curso.clear()
        _liberar_candado_interproceso(worker_id)
        st.driver_lock.release()


def _revertir_a_esperando(
    settings: Settings, batch_id: str, codigo_ingresado: str, motivo: str, worker_id: int = 0,
) -> None:
    """Fallo ANTES de hacer clic en Enviar -- nada se envió, es seguro volver
    a ESPERANDO_COPILOT para que el usuario pueda reintentar a mano."""
    _estado(worker_id).ultimo_error = motivo
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo_ingresado, estado="ESPERANDO_COPILOT",
            copilot_error=motivo, actualizado_at=_now(),
        )


def _avisar_item_requiere_revision(
    settings: Settings, conn: Any, batch_id: str, codigo_ingresado: str, motivo: str,
) -> None:
    """Notificación INMEDIATA de un fallo puntual -- a diferencia de
    `avisar_si_lote_listo` (que solo avisa cuando el LOTE ENTERO termina),
    en un lote grande el usuario podía no enterarse de un fallo puntual
    hasta mucho después. Mismo `conn`/misma transacción que ya hizo el
    UPDATE del item (ver el docstring de `avisar_si_lote_listo` para el
    porqué). `motivo` ya es texto curado por las excepciones de dominio de
    este módulo (nunca un traceback crudo -- ver el docstring del archivo),
    así que se muestra tal cual, sin traducir de nuevo."""
    notification_service.enviar(
        settings, conn, "COPILOT_ITEM_REQUIERE_REVISION",
        f"Copilot: {codigo_ingresado} requiere revisión manual -- {motivo}",
        f"/administracion/fichas-togroup?batch={batch_id}&item={codigo_ingresado}",
        referencia=f"{batch_id}:{codigo_ingresado}:revision",
    )


def _revertir_a_error_requiere_revision(
    settings: Settings, batch_id: str, codigo_ingresado: str, motivo: str, worker_id: int = 0,
) -> None:
    """Regla de disponibilidad (corrección 4) que bloquea ANTES de tocar
    Selenium -- texto técnico faltante o fuente conflictiva. No es un
    resultado incierto (nada se envió), pero tampoco es seguro reintentar
    solo: exige revisión humana de las fuentes."""
    _estado(worker_id).ultimo_error = motivo
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo_ingresado, estado="ERROR_REQUIERE_REVISION",
            copilot_error=motivo, actualizado_at=_now(),
        )
        pipeline.avisar_si_lote_listo(settings, conn, batch_id)
        _avisar_item_requiere_revision(settings, conn, batch_id, codigo_ingresado, motivo)
    _liberar_reserva_si_es_este_item(worker_id, batch_id, codigo_ingresado)


def _marcar_incierto(
    settings: Settings, batch_id: str, codigo_ingresado: str, exc: Exception, worker_id: int = 0,
    chat_url: Optional[str] = None,
) -> None:
    """Fallo DESPUÉS de hacer clic en Enviar -- no se sabe si Copilot recibió
    el mensaje. Nunca se reintenta solo (ver docstring del módulo).

    `chat_url`: solo se conoce con certeza cuando este fallo ocurre al
    reanudar una auditoría (`_conducir_reanudacion_auditoria` ya tenía la URL
    de la conversación reabierta) -- en un envío inicial nuevo (`_procesar_
    envio_inicial`) la URL específica todavía no se confirmó en este punto,
    así que se pasa `None` y el borrado del chat queda como no-op."""
    mensaje = f"Resultado incierto tras enviar/procesar: {exc}"
    _estado(worker_id).ultimo_error = mensaje
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo_ingresado, estado="ERROR_REQUIERE_REVISION",
            copilot_error=mensaje, actualizado_at=_now(),
        )
        pipeline.avisar_si_lote_listo(settings, conn, batch_id)
        # El más confuso de los tres casos (ver docstring de más arriba): el
        # usuario no sabe si el mensaje llegó a Copilot o no -- se avisa
        # apenas pasa, nunca solo al terminar el lote entero.
        _avisar_item_requiere_revision(settings, conn, batch_id, codigo_ingresado, mensaje)
    _liberar_reserva_si_es_este_item(worker_id, batch_id, codigo_ingresado)
    _eliminar_chat_best_effort(worker_id, chat_url)
    _descartar_driver_roto(worker_id)


def _anotar_modelo_usado(settings: Settings, batch_id: str, codigo_ingresado: str, worker_id: int) -> None:
    """Con Gemini puede haber respondido el modelo de respaldo y no el elegido (`GeminiApiDriver.modelo_usado`):
    la ficha guarda el que la escribió de verdad. Los demás cerebros no lo informan y no cambia nada."""
    modelo = getattr(_estado(worker_id).driver, "modelo_usado", None)
    if modelo:
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(conn, batch_id, codigo_ingresado, perfil_copilot=modelo)


def _marcar_limite_tras_envio(
    settings: Settings, batch_id: str, codigo_ingresado: str, exc: Exception, worker_id: int = 0,
    chat_url: Optional[str] = None,
) -> None:
    """El prompt YA salió (clic en Enviar hecho) y Copilot contestó con su aviso
    de límite diario en vez de la ficha. Como el envío quedó registrado
    (token/intentos), NUNCA vuelve solo a la cola -- `verificar_apto_para_envio`
    lo bloquearía y reenviarlo solo sería duplicar: queda ERROR_REQUIERE_REVISION
    para "Reintentar manualmente" cuando se renueve el límite. El navegador
    sigue sano: no se descarta."""
    mensaje = f"{exc}. No hubo respuesta: usa \"Reintentar manualmente\" cuando la IA vuelva a responder."
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo_ingresado, estado="ERROR_REQUIERE_REVISION",
            copilot_error=mensaje, actualizado_at=_now(),
        )
        pipeline.avisar_si_lote_listo(settings, conn, batch_id)
    _liberar_reserva_si_es_este_item(worker_id, batch_id, codigo_ingresado)
    _eliminar_chat_best_effort(worker_id, chat_url)
    _registrar_limite_diario(settings, worker_id, str(exc))


def _marcar_url_no_disponible(
    settings: Settings, batch_id: str, codigo_ingresado: str, exc: Exception, worker_id: int = 0,
) -> None:
    """Corrección 2: la SPA no cambió a una URL específica de conversación
    dentro del timeout. Intenta igual capturar la respuesta si ya está lista
    (nunca se descarta un resultado que ya existe), pero SIEMPRE queda
    ERROR_REQUIERE_REVISION -- aunque la ficha de este turno haya salido
    bien, no se puede garantizar la continuidad de una auditoría futura
    sobre una URL sin confirmar, así que nunca se aplica automáticamente."""
    st = _estado(worker_id)
    mensaje = (
        f"No se pudo garantizar la continuidad de la conversación "
        f"(URL específica no disponible): {exc}"
    )
    st.ultimo_error = mensaje
    crudo: Optional[str] = None
    try:
        assert st.driver is not None
        crudo = st.driver.esperar_respuesta()
    except Exception:
        crudo = None  # no había nada listo todavía -- no es un error nuevo, solo no hay nada que conservar
    with history_db.session(settings.META_DB_PATH) as conn:
        campos: dict[str, Any] = {
            "estado": "ERROR_REQUIERE_REVISION", "copilot_error": mensaje, "actualizado_at": _now(),
        }
        if crudo:
            campos["respuesta_cruda_copilot"] = crudo
            campos["copilot_respondido_en"] = _now()
        history_db.update_togroup_batch_item(conn, batch_id, codigo_ingresado, **campos)
        pipeline.avisar_si_lote_listo(settings, conn, batch_id)
        _avisar_item_requiere_revision(settings, conn, batch_id, codigo_ingresado, mensaje)
    # `chat_url` nunca se confirmó (por eso se llegó acá) -- se usa la URL
    # actual del navegador como mejor esfuerzo: puede ser la conversación real
    # que tardó en confirmarse, o puede no serlo; `eliminar_chat` valida el id
    # antes de tocar nada y no hace nada si no es una URL de conversación.
    try:
        chat_url_mejor_esfuerzo = st.driver.url_actual() if st.driver is not None else None
    except Exception:  # noqa: BLE001 -- best-effort, nunca bloquea el resultado ya guardado
        chat_url_mejor_esfuerzo = None
    _eliminar_chat_best_effort(worker_id, chat_url_mejor_esfuerzo)
    _descartar_driver_roto(worker_id)


def _aplicar_respuesta(
    settings: Settings, batch_id: str, codigo_ingresado: str, modelo: Optional[str], crudo: str,
    worker_id: int = 0, chat_url: Optional[str] = None,
) -> None:
    """Interpreta con el parser puro ya existente y persiste según la
    categoría -- nunca reimplementa las reglas de `togroup_prompt_parser`.

    Corrección 1: `crudo` (lo que capturó el driver, ya excluyendo el bloque
    de razonamiento por DOM -- ver `copilot_selectors.MENSAJE_COPILOT_RESPUESTA_FINAL`)
    se guarda SIEMPRE tal cual en `respuesta_cruda_copilot`, intacto. Antes
    de parsear se le aplican las dos redes de seguridad de
    `togroup_response_normalizer` (encabezado de razonamiento y etiquetas
    pegadas), que en el camino normal no deberían tener nada que corregir; si
    sí corrigieron algo, se registra cada una en su propia columna.

    Incidente 2026-09-14: `ResultadoAuditoria` RESERVA este worker para este
    item (`reservado_para`, ver `_WorkerState`) -- ningún item nuevo ni de
    otra auditoría lo toca hasta que ESTE se resuelva. Los otros dos
    resultados son terminales para el ciclo de auditoría (si lo había):
    liberan la reserva."""
    sin_razonamiento, razonamiento_aplicado = normalizar_encabezado_razonamiento(crudo)
    with history_db.session(settings.META_DB_PATH) as conn:
        item_previo = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    otras_marcas = pipeline.es_otras_marcas(item_previo)
    normalizado, etiquetas_aplicado = normalizar_etiquetas_sin_salto_de_linea(
        sin_razonamiento, otras_marcas=otras_marcas)
    resultado = togroup_prompt_parser.parsear_respuesta_copilot(normalizado, otras_marcas=otras_marcas)
    ahora = _now()
    #: Fase 2026-09-15: se decide DENTRO del `with` (según la categoría real
    #: del resultado) pero se ejecuta DESPUÉS de cerrarlo -- borrar un chat es
    #: una acción de Selenium que puede tardar segundos, y nunca debe
    #: mantener la conexión SQLite abierta mientras tanto.
    eliminar_chat_al_terminar = False
    with history_db.session(settings.META_DB_PATH) as conn:
        if isinstance(resultado, ResultadoAuditoria):
            audit_id = history_db.insert_togroup_item_audit(
                conn, batch_id=batch_id, codigo_ingresado=codigo_ingresado, modelo=modelo or "",
                pregunta=resultado.pregunta, preguntado_en=ahora,
            )
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="ESPERANDO_AUDITORIA",
                pregunta_auditoria=resultado.pregunta, respuesta_cruda_copilot=crudo,
                copilot_respondido_en=ahora, actualizado_at=ahora,
                normalizacion_reasoning_aplicada=int(razonamiento_aplicado),
                normalizacion_etiquetas_aplicada=int(etiquetas_aplicado),
            )
            # Con Gemini cada conversación es un archivo aparte (`abrir_chat` la lee entera):
            # no hay sesión que cuidar y una pregunta no tiene por qué parar la cola.
            if not (chat_url or "").startswith("gemini://"):
                _estado(worker_id).reservado_para = (batch_id, codigo_ingresado)
            if _debe_responder_auditoria_por_fotos(settings, conn, batch_id, codigo_ingresado, modelo):
                # Sin notificación: nadie tiene que intervenir. La reserva se
                # mantiene -- el coordinador reanuda ESTE item en el próximo tick.
                _marcar_auditoria_para_reanudar(
                    conn, batch_id, codigo_ingresado, audit_id, AUTO_FOTOS_RESPUESTA, ahora,
                )
            else:
                notification_service.enviar(
                    settings, conn, "COPILOT_ESPERANDO_AUDITORIA",
                    f"Copilot necesita auditoría: {codigo_ingresado}",
                    f"/administracion/fichas-togroup?batch={batch_id}&item={codigo_ingresado}",
                    referencia=f"{batch_id}:{codigo_ingresado}",
                )
        elif isinstance(resultado, ResultadoFicha):
            campos_ficha: dict[str, Any] = dict(
                estado="LISTO",
                especificaciones=resultado.especificaciones, aplicacion=resultado.aplicacion,
                recomendacion=resultado.recomendacion, observacion=resultado.observacion,
                accesorios=resultado.accesorios, empaque=resultado.empaque,
                pregunta_auditoria=None, respuesta_cruda_copilot=crudo,
                copilot_respondido_en=ahora, actualizado_at=ahora,
                normalizacion_reasoning_aplicada=int(razonamiento_aplicado),
                normalizacion_etiquetas_aplicada=int(etiquetas_aplicado),
            )
            # Corrección de Descripción (fase 2026-09-28): solo si Copilot la
            # incluyó -- nunca borra una corrección previa por reenviar sin
            # DESCRIPCION (ausencia = "la original sigue valiendo", no "borrar
            # la corrección de un turno anterior"). Nunca toca ninguna fuente
            # real, solo este item -- mismo espíritu que un borrador.
            if resultado.descripcion is not None:
                campos_ficha["descripcion_corregida"] = resultado.descripcion
            if otras_marcas:
                campos_ficha.update(pipeline.peso_y_medida_de_la_ia(item_previo, resultado.medida, resultado.peso))
            history_db.update_togroup_batch_item(conn, batch_id, codigo_ingresado, **campos_ficha)
            _liberar_reserva_si_es_este_item(worker_id, batch_id, codigo_ingresado)
            pipeline.avisar_si_lote_listo(settings, conn, batch_id)
            # LISTO es un estado terminal de verdad -- este chat nunca se
            # reabre (a diferencia de ESPERANDO_AUDITORIA, que sí lo hace vía
            # `_conducir_reanudacion_auditoria`).
            eliminar_chat_al_terminar = True
        else:  # ResultadoInvalido -- respuesta real, pero mal formada. Nunca se inventa ni completa.
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="ERROR",
                respuesta_cruda_copilot=crudo, copilot_error=resultado.motivo,
                copilot_respondido_en=ahora, actualizado_at=ahora,
                normalizacion_reasoning_aplicada=int(razonamiento_aplicado),
                normalizacion_etiquetas_aplicada=int(etiquetas_aplicado),
            )
            _liberar_reserva_si_es_este_item(worker_id, batch_id, codigo_ingresado)
            # 2026-09-18: a diferencia de LISTO, ERROR por respuesta mal
            # formada SÍ puede reabrirse -- `enviar_correccion_manual` reusa
            # esta MISMA `copilot_chat_url` para pedirle a Copilot que
            # reformatee. Si se borrara acá no habría nada que reabrir. El
            # chat recién se borra cuando la corrección termine (nueva LISTO
            # o nuevo ERROR, mismo camino de arriba/abajo).
            eliminar_chat_al_terminar = False

    if eliminar_chat_al_terminar:
        _eliminar_chat_best_effort(worker_id, chat_url)


# --------------------------------------------------------------------------
# Respuesta de auditoría (fase 2B.1: nunca toca el lock ni Selenium dentro
# del request -- guarda, marca LISTA_PARA_REANUDAR y responde de inmediato;
# el coordinador de cola es quien la reanuda cuando le toca el turno).
# --------------------------------------------------------------------------

def enviar_respuesta_auditoria(
    settings: Settings, batch_id: str, codigo_ingresado: str, modelo: str, respuesta: str,
) -> None:
    if not _ia_configurada(settings):
        raise TogroupCopilotNoConfiguradoError(
            _NO_CONFIGURADO
        )
    respuesta = respuesta.strip()
    if not respuesta:
        raise TogroupCopilotItemEstadoInvalidoError("La respuesta de auditoría no puede estar vacía.")

    # Incidente 2026-09-14: esta función nunca toca Selenium, solo escribe en
    # SQLite (`estado="LISTA_PARA_REANUDAR"` prepara trabajo real para el
    # coordinador) -- pero estaba atada SIEMPRE al candado INTERPROCESO del
    # worker 0, el MISMO que un envío real sostiene durante minutos
    # (razonamiento profundo). Con el coordinador corriendo, responder una
    # auditoría mientras el worker 0 procesaba OTRO item fallaba en bucle con
    # "candado ocupado" -- nunca alcanzaba a escribir la respuesta.
    #
    # `st.en_curso` (memoria de ESTE proceso) distingue los dos casos que el
    # candado por sí solo no separa: si ESTE proceso ya tiene el worker 0
    # ocupado (coordinador o un envío manual propio), no hace falta el
    # candado para escribir SQLite -- alcanza con `_claim_lock`, la misma
    # sección que usan `iniciar_envio`/`procesar_siguiente_de_cola` para su
    # reclamo de item. Si en cambio `en_curso` está vacío, cualquier candado
    # ocupado es un proceso EXTERNO de verdad (ej. diagnóstico manual, Fase
    # 2C.1) -- ahí sí se bloquea, igual que antes.
    if not _estado(0).en_curso:
        candado = copilot_process_lock.intentar_adquirir_manual(
            _ruta_candado_copilot(settings, 0), proposito="respuesta_auditoria",
            timeout_seconds=settings.COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS,
        )
        if candado is None:
            raise TogroupCopilotOcupadoError(
                "El candado interproceso de Copilot está en uso por otro proceso (por ejemplo, un "
                "diagnóstico manual) -- no se guarda la respuesta de auditoría."
            )
        candado.liberar()  # solo confirma que no hay un proceso externo -- no hace falta sostenerlo para escribir SQLite

    with _claim_lock:
        with history_db.session(settings.META_DB_PATH) as conn:
            if history_db.get_togroup_batch(conn, batch_id) is None:
                raise TogroupBatchNotFoundError(f"No existe el lote '{batch_id}'.")
            item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
            if item is None:
                raise TogroupBatchNotFoundError(f"No existe el item '{codigo_ingresado}' en el lote '{batch_id}'.")
            if item["estado"] != "ESPERANDO_AUDITORIA":
                raise TogroupCopilotItemEstadoInvalidoError(
                    f"El item '{codigo_ingresado}' no tiene una auditoría pendiente (estado actual: {item['estado']})."
                )
            if (item["modelo_resuelto"] or "").strip().upper() != modelo.strip().upper():
                raise TogroupCopilotAuditoriaModeloInvalidoError(
                    f"La respuesta llegó para el modelo '{modelo}', pero la auditoría pendiente de "
                    f"'{codigo_ingresado}' es del modelo '{item['modelo_resuelto']}'."
                )
            pendiente = history_db.get_togroup_item_audit_pendiente(conn, batch_id, codigo_ingresado)
            if pendiente is None:
                raise TogroupCopilotItemEstadoInvalidoError(
                    f"No hay una pregunta de auditoría pendiente registrada para '{codigo_ingresado}'."
                )
            if not item["copilot_chat_url"]:
                raise TogroupCopilotItemEstadoInvalidoError(
                    f"El item '{codigo_ingresado}' no tiene una conversación de Copilot asociada."
                )
            audit_id = pendiente["id"]

            # Bajo `_claim_lock`: responder la pregunta es una escritura de
            # datos, no una acción sobre el navegador -- pero sigue siendo
            # una escritura que debe quedar serializada contra el reclamo de
            # item del coordinador.
            _marcar_auditoria_para_reanudar(conn, batch_id, codigo_ingresado, audit_id, respuesta, _now())


#: Respuesta fija de la auto-auditoría por fotos (`TOGROUP_AUTO_AUDITORIA_FOTOS`).
#: El prefijo es el marcador que reconoce la UI (`AuditoriaForm.tsx`) -- se
#: guarda y se envía tal cual, sin quitarlo.
AUTO_FOTOS_MARCADOR = "[AUTO-FOTOS]"
#: Solo las fotos del EQUIPO (`<MODELO>_ALLI.pdf`/`<MODELO>_ESPEC.pdf` de BIGDATA)
#: prevalecen -- desde 2026-10-02 pueden llegar junto a la imagen/ESPEC del portal
#: (`_A.*`, `_ESPEC_UNIDO.pdf`), que no ganan nada. Producto distinto en las fotos
#: = error de captura (caso TABLI2078, packing 85): vuelve al humano.
#: 2026-10-19: la respuesta lleva adjunto `<MODELO>_FOTOS_EQUIPO.pdf` (todas
#: las fotos de Control Packing UL, armado al reanudar -- ver
#: `_conducir_reanudacion_auditoria`).
AUTO_FOTOS_RESPUESTA = (
    f"{AUTO_FOTOS_MARCADOR} Te adjunto en un PDF (terminado en _FOTOS_EQUIPO.pdf) todas las fotos que nuestro "
    "equipo tomó del producto físico al recibirlo: manual, placa/etiqueta y producto. Decide según esas "
    "fotos: prevalecen sobre las especificaciones en texto, el manual del portal, la descripción y cualquier "
    "otra imagen. Si con ellas ves el dato en conflicto, responde con la ficha completa. Si el dato no se ve "
    "en esas fotos, o si muestran un producto distinto, responde de nuevo únicamente con la línea AUDITORIA."
)


def _marcar_auditoria_para_reanudar(
    conn, batch_id: str, codigo_ingresado: str, audit_id: int, respuesta: str, ahora: str,
) -> None:
    """Guarda la respuesta de la auditoría y deja el item LISTA_PARA_REANUDAR.
    Compartido por la respuesta humana (`enviar_respuesta_auditoria`) y la
    automática por fotos (`_aplicar_respuesta`)."""
    history_db.responder_togroup_item_audit(conn, audit_id, respuesta=respuesta, respondido_en=ahora)
    # `copilot_queue_enabled`/`copilot_queued_at`: la habilitación es
    # EXPLÍCITA y por item -- responder ESTA auditoría autoriza reanudar
    # ESTA conversación, nada más (ver clarificación de seguridad de la
    # cola). `pregunta_auditoria` NO se toca acá a propósito: si
    # reabrir la conversación falla (`_conducir_reanudacion_auditoria`),
    # el item vuelve a ESPERANDO_AUDITORIA y debe seguir mostrando la
    # pregunta original -- se limpia recién en el punto de no retorno,
    # justo antes de enviar.
    history_db.update_togroup_batch_item(
        conn, batch_id, codigo_ingresado, estado="LISTA_PARA_REANUDAR",
        copilot_error=None, copilot_queue_enabled=1, copilot_queued_at=ahora, actualizado_at=ahora,
    )


def _debe_responder_auditoria_por_fotos(
    settings: Settings, conn, batch_id: str, codigo_ingresado: str, modelo: Optional[str],
) -> bool:
    """Setting encendido + el modelo tiene HOY fotos del equipo (Control
    Packing UL, última captura -- nunca el `fuentes_json` congelado al
    preparar: por eso nunca disparaba, 0 de 51 el 2026-10-02) + PRIMERA
    auditoría del item (la recién insertada). Una segunda siempre va al
    humano: nunca hay bucle automático (incidente TG10911576)."""
    if not settings.TOGROUP_AUTO_AUDITORIA_FOTOS:
        return False
    if len(history_db.list_togroup_item_audits(conn, batch_id, codigo_ingresado)) != 1:
        return False
    item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    if item is None or not item["copilot_chat_url"] or not modelo:
        return False  # sin conversación no hay nada que reanudar
    if pipeline.es_otras_marcas(item):
        return False  # ya recibió las fotos que escogió la persona: la duda que queda la decide ella
    from app.services import foto_fuentes_service  # perezoso: importa togroup_pipeline_service
    try:
        return foto_fuentes_service.hay_fotos_del_equipo(settings, modelo)
    except Exception:  # noqa: BLE001 -- modelo inválido/carpeta de red caída: va al humano
        return False


def _adjuntar_fotos_del_equipo(settings: Settings, driver: CopilotDriverPort, modelo: str) -> None:
    """Adjunta `<MODELO>_FOTOS_EQUIPO.pdf` (todas las fotos de la última
    captura) al composer, con las mismas verificaciones que el envío inicial
    (`resolver_adjunto_seguro` + `_adjuntar_todo_o_nada`). Sin fotos -> error:
    la respuesta automática las nombra, nunca sale sin ellas."""
    from app.services import foto_fuentes_service  # perezoso: importa togroup_pipeline_service
    pdf = foto_fuentes_service.pdf_fotos_del_equipo(settings, modelo)
    if pdf is None:
        raise TogroupCopilotItemEstadoInvalidoError(
            "El modelo ya no tiene fotos del equipo -- la respuesta automática no se envía."
        )
    adjunto = attachments.resolver_adjunto_seguro(
        settings, modelo=modelo, ruta_relativa=str(pdf.relative_to(settings.BIGDATA_DIR)),
        extensiones_permitidas=attachments.EXTENSIONES_MANUAL, tipo="fotos_equipo",
        regla_seleccion="MODELO_FOTOS_EQUIPO.pdf", origen=attachments.ORIGEN_BIGDATA,
    )
    _adjuntar_todo_o_nada(driver, [adjunto])


def enviar_correccion_manual(
    settings: Settings, batch_id: str, codigo_ingresado: str, mensaje: str, usuario: str,
) -> None:
    """Recuperación MANUAL de un item en ERROR por respuesta mal formada
    (`_aplicar_respuesta`, rama `ResultadoInvalido`) -- exige un clic
    explícito y un mensaje escrito a mano, nunca se dispara sola (misma
    regla dura que el resto del coordinador, sección 1 del encargo).

    A diferencia de `reintentar_manualmente_tras_revision` (que arranca una
    conversación NUEVA porque nunca se sabe si el mensaje original llegó),
    acá la conversación SÍ está confirmada -- Copilot ya contestó algo, solo
    que mal formado -- así que se reabre la MISMA (`copilot_chat_url`, que
    `_aplicar_respuesta` deja de borrar justamente para esto) en vez de
    perder la discusión ya tenida.

    Reusa el mecanismo de reanudación existente (`LISTA_PARA_REANUDAR` +
    fila en `togroup_item_audits`, mismo camino que
    `enviar_respuesta_auditoria`) en vez de duplicar la lógica de
    Selenium/coordinador: la 'pregunta' que se registra es el motivo por el
    que el item cayó en ERROR, no una pregunta real de Copilot, pero deja el
    intento igual de trazable. También fija `pregunta_auditoria` con ese
    mismo motivo -- si `_conducir_reanudacion_auditoria` no logra reabrir el
    chat, su rescate ya existente deja el item en ESPERANDO_AUDITORIA con
    una pregunta coherente (no vacía) en vez de un estado inconsistente."""
    if not _ia_configurada(settings):
        raise TogroupCopilotNoConfiguradoError(
            _NO_CONFIGURADO
        )
    mensaje = mensaje.strip()
    if not mensaje:
        raise TogroupCopilotItemEstadoInvalidoError("El mensaje de corrección no puede estar vacío.")

    # Mismo criterio que `enviar_respuesta_auditoria`: si ESTE proceso ya
    # tiene el worker 0 ocupado, alcanza con `_claim_lock` para escribir
    # SQLite; si no, un candado ocupado es un proceso externo de verdad.
    if not _estado(0).en_curso:
        candado = copilot_process_lock.intentar_adquirir_manual(
            _ruta_candado_copilot(settings, 0), proposito="correccion_manual",
            timeout_seconds=settings.COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS,
        )
        if candado is None:
            raise TogroupCopilotOcupadoError(
                "El candado interproceso de Copilot está en uso por otro proceso (por ejemplo, un "
                "diagnóstico manual) -- no se guarda la corrección."
            )
        candado.liberar()  # solo confirma que no hay un proceso externo -- no hace falta sostenerlo para escribir SQLite

    with _claim_lock:
        with history_db.session(settings.META_DB_PATH) as conn:
            if history_db.get_togroup_batch(conn, batch_id) is None:
                raise TogroupBatchNotFoundError(f"No existe el lote '{batch_id}'.")
            item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
            if item is None:
                raise TogroupBatchNotFoundError(f"No existe el item '{codigo_ingresado}' en el lote '{batch_id}'.")
            if item["estado"] != "ERROR":
                raise TogroupCopilotItemEstadoInvalidoError(
                    f"El item '{codigo_ingresado}' no está en ERROR (estado actual: {item['estado']}) "
                    "-- no hay nada que corregir."
                )
            if not item["copilot_chat_url"]:
                raise TogroupCopilotItemEstadoInvalidoError(
                    f"El item '{codigo_ingresado}' no tiene una conversación de Copilot asociada."
                )
            motivo_anterior = item["copilot_error"] or "(sin motivo registrado)"
            motivo_para_auditoria = f"[CORRECCIÓN MANUAL de {usuario}] Respuesta inválida: {motivo_anterior}"
            ahora = _now()
            audit_id = history_db.insert_togroup_item_audit(
                conn, batch_id=batch_id, codigo_ingresado=codigo_ingresado,
                modelo=item["modelo_resuelto"] or "", pregunta=motivo_para_auditoria, preguntado_en=ahora,
            )
            history_db.responder_togroup_item_audit(conn, audit_id, respuesta=mensaje, respondido_en=ahora)
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, estado="LISTA_PARA_REANUDAR",
                pregunta_auditoria=motivo_para_auditoria,
                copilot_error=None, copilot_queue_enabled=1, copilot_queued_at=ahora, actualizado_at=ahora,
            )


def _conducir_reanudacion_auditoria(
    settings: Settings, batch_id: str, codigo_ingresado: str, modelo: Optional[str],
    chat_url: str, audit_id: int, respuesta: str, worker_id: int = 0,
) -> None:
    """Trabajo real de Selenium para reanudar una conversación tras una
    auditoría respondida. Asume que el LLAMADOR ya tiene `driver_lock` Y
    `candado_interproceso` de ESTE worker tomados (el coordinador, o -- si se
    agrega en el futuro -- un endpoint manual explícito) y libera ambos en su
    propio `finally`, igual que `_procesar_envio_inicial`. Nunca reimplementa
    el envío/interpretación: reusa `_aplicar_respuesta`. Cualquier worker
    logueado en la misma cuenta puede reabrir esta conversación -- no tiene
    que ser el mismo que la originó."""
    st = _estado(worker_id)
    try:
        try:
            _asegurar_driver_listo(settings, worker_id, _cerebro_de_url(chat_url))
            assert st.driver is not None
            st.driver.abrir_chat(chat_url)
            if st.driver.url_actual() != chat_url or not st.driver.sesion_iniciada():
                raise TogroupCopilotItemEstadoInvalidoError(
                    "No se pudo reabrir la conversación de Copilot esperada -- no se envió nada."
                )
            # Corrección 2: nunca contestar sobre un chat en blanco. Espera
            # real (TG10911576, 2026-09-09) -- el historial de la conversación
            # reabierta puede tardar en pintarse en el DOM, un solo intento
            # sin esperar es una condición de carrera.
            if not st.driver.esperar_mensaje_usuario():
                raise TogroupCopilotItemEstadoInvalidoError(
                    "La conversación reabierta no tiene ningún mensaje de usuario -- no se envía nada."
                )
            # Respuesta automática por fotos: el PDF va adjunto. Subirlo no
            # envía nada todavía -- si falla, cae abajo y la auditoría vuelve
            # al humano (nunca se reintenta sola).
            if respuesta.startswith(AUTO_FOTOS_MARCADOR):
                _adjuntar_fotos_del_equipo(settings, st.driver, modelo or "")
        except Exception as exc:
            # Nada se envió -- seguro volver a ESPERANDO_AUDITORIA. La
            # respuesta ya quedó guardada en togroup_item_audits (se
            # reintentará sobre la MISMA respuesta, no se pierde). TG10911576
            # (2026-09-09): sin esto, la auditoría ya RESPONDIDA queda como
            # único registro y `enviar_respuesta_auditoria` nunca vuelve a
            # encontrar una PENDIENTE -- callejón sin salida. Se deja una
            # auditoría nueva PENDIENTE con la MISMA pregunta para que el
            # usuario pueda responderla de nuevo desde la interfaz; la vieja
            # queda RESPONDIDA como registro del intento fallido.
            if isinstance(exc, TogroupCopilotLimiteDiarioError):
                _registrar_limite_diario(settings, worker_id, str(exc))
            st.ultimo_error = str(exc)
            with history_db.session(settings.META_DB_PATH) as conn:
                item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
                pregunta = item["pregunta_auditoria"] if item else None
                if pregunta:
                    history_db.insert_togroup_item_audit(
                        conn, batch_id=batch_id, codigo_ingresado=codigo_ingresado,
                        modelo=modelo or "", pregunta=pregunta, preguntado_en=_now(),
                    )
                history_db.update_togroup_batch_item(
                    conn, batch_id, codigo_ingresado, estado="ESPERANDO_AUDITORIA",
                    copilot_error=str(exc), actualizado_at=_now(),
                )
            return

        # --- punto de no retorno --- `pregunta_auditoria` se limpia acá
        # (nunca antes, ver `enviar_respuesta_auditoria`): a partir de este
        # punto ya no aplica -- la respuesta está a punto de salir.
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(
                conn, batch_id, codigo_ingresado, pregunta_auditoria=None, actualizado_at=_now(),
            )
        try:
            assert st.driver is not None
            st.driver.enviar_prompt(respuesta)
        except (TogroupCopilotComposerNoVacioError, TogroupCopilotComposerEstructuraInvalidaError) as exc:
            # Mismo criterio que `_procesar_envio_inicial`: ambas se lanzan
            # ANTES de `boton.click()` -- cero clic, cero envío. La
            # respuesta ya está guardada (togroup_item_audits), así que no
            # se pierde nada al exigir revisión humana antes de reintentar.
            _revertir_a_error_requiere_revision(settings, batch_id, codigo_ingresado, str(exc), worker_id)
            return
        except Exception as exc:
            _marcar_incierto(settings, batch_id, codigo_ingresado, exc, worker_id, chat_url=chat_url)
            return
        try:
            crudo = st.driver.esperar_respuesta()
        except TogroupCopilotLimiteDiarioError as exc:
            _marcar_limite_tras_envio(settings, batch_id, codigo_ingresado, exc, worker_id, chat_url=chat_url)
            return
        except Exception as exc:
            _marcar_incierto(settings, batch_id, codigo_ingresado, exc, worker_id, chat_url=chat_url)
            return

        st.ultimo_error = None
        _anotar_modelo_usado(settings, batch_id, codigo_ingresado, worker_id)
        _aplicar_respuesta(settings, batch_id, codigo_ingresado, modelo, crudo, worker_id, chat_url=chat_url)
    finally:
        st.en_curso.clear()
        _liberar_candado_interproceso(worker_id)
        st.driver_lock.release()


# --------------------------------------------------------------------------
# Coordinador de cola no bloqueante (fase 2B.1, corrección 5). Único punto
# de entrada que el coordinador llama en cada tick -- ver
# `togroup_copilot_coordinator.py`. Síncrono a propósito: quien llama a esta
# función YA ES el hilo de fondo del coordinador, así que procesa el item
# completo antes de volver (nunca spawnea un hilo nuevo acá).
# --------------------------------------------------------------------------

def procesar_siguiente_de_cola(
    settings: Settings, worker_id: int = 0, solo_reanudar: bool = False, solo_gemini: bool = False,
) -> bool:
    """Devuelve True si tomó y procesó un item (LISTA_PARA_REANUDAR primero,
    luego ESPERANDO_COPILOT), False si no había nada elegible, si el
    `driver_lock` de ESTE worker ya estaba ocupado por un envío/respuesta
    manual concurrente EN ESE WORKER, o si el candado INTERPROCESO (Fase 2C)
    de ESTE worker está en uso por otro proceso (ej. el diagnóstico manual)
    -- en NINGUNO de esos casos de "False" se leyó ni se modificó ningún
    item: el candado interproceso se adquiere ANTES de la consulta que
    selecciona `item_reanudar`/`item_nuevo`. Nunca toca un item sin
    `copilot_queue_enabled=1` -- ver los filtros de
    `history_db.get_togroup_item_lista_para_reanudar`/
    `get_togroup_item_esperando_copilot_mas_antiguo`.

    `_claim_lock` (compartido entre TODOS los workers, no por-worker) envuelve
    exactamente la lectura + transición de estado que decide qué item se lleva
    ESTE worker -- así dos workers corriendo esta función al mismo tiempo
    nunca pueden llevarse el mismo item. El trabajo real de Selenium
    (`_conducir_reanudacion_auditoria`/`_procesar_envio_inicial`) corre
    DESPUÉS de soltar `_claim_lock`, bajo el `driver_lock`/candado propios de
    este worker únicamente -- nunca bloquea a los demás workers mientras
    Copilot responde.

    Incidente 2026-09-14: si `st.reservado_para` está seteado, este worker
    SOLO considera ese item específico (ni un item nuevo, ni el reanudar de
    otro) hasta que se resuelva -- ver `_WorkerState.reservado_para`.

    Con el límite diario de Copilot alcanzado no toma nada (ver
    `_limite_diario_visto_en`): reintentar solo gastaría modelos contra el
    mismo aviso.

    `solo_gemini` (2026-12-12): worker extra de `GEMINI_COORDINATOR_WORKERS`.
    Con otro cerebro elegido no toma nada, y nunca reanuda una conversación de
    otro: un paralelo pensado para la API no abre Chromes de más."""
    if limite_diario_alcanzado():
        return False
    if solo_gemini and cerebro_activo(settings) != "gemini":
        return False
    st = _estado(worker_id)
    if not st.driver_lock.acquire(blocking=False):
        return False

    candado = copilot_process_lock.intentar_adquirir_manual(
        _ruta_candado_copilot(settings, worker_id), proposito="coordinador",
        timeout_seconds=settings.COPILOT_PROCESS_LOCK_TIMEOUT_SECONDS,
    )
    if candado is None:
        st.driver_lock.release()
        return False
    st.candado_interproceso = candado

    # Pedido 2026-09-26: navegador abierto y Copilot cargado ANTES de tomar
    # un modelo -- solo si hay algo en la cola (sin trabajo no se abre Chrome).
    cola = cola_pendiente(settings)
    hay_trabajo = cola["lista_para_reanudar"] if solo_reanudar else any(cola.values())
    if not hay_trabajo or not _navegador_listo_para_tomar_item(settings, worker_id):
        _liberar_candado_interproceso(worker_id)
        st.driver_lock.release()
        return False

    trabajo: Optional[tuple] = None
    with _claim_lock:
        reserva = st.reservado_para
        with history_db.session(settings.META_DB_PATH) as conn:
            if reserva is not None:
                # Incidente 2026-09-14: este worker está reservado para una
                # auditoría propia (ver `_WorkerState.reservado_para`) --
                # nunca toma un item nuevo NI el de otra auditoría mientras
                # tanto, así nada más reabre/reutiliza su sesión de Copilot.
                # Si el item reservado ya no existe (borrado a mano) se
                # libera la reserva sola -- nunca queda un worker varado
                # esperando algo que ya no está.
                reservado_batch_id, reservado_codigo = reserva
                candidato = history_db.get_togroup_batch_item(conn, reservado_batch_id, reservado_codigo)
                if candidato is None:
                    st.reservado_para = None
                    item_reanudar = None
                elif candidato["estado"] == "LISTA_PARA_REANUDAR":
                    item_reanudar = candidato
                else:
                    item_reanudar = None  # todavía ESPERANDO_AUDITORIA -- nada que hacer este tick
                item_nuevo = None
            else:
                item_reanudar = history_db.get_togroup_item_lista_para_reanudar(conn)
                if (solo_gemini and item_reanudar is not None
                        and _cerebro_de_url(item_reanudar["copilot_chat_url"] or "") != "gemini"):
                    item_reanudar = None  # le toca a un worker con navegador
                item_nuevo = None
                if item_reanudar is None and not solo_reanudar:
                    item_nuevo = history_db.get_togroup_item_esperando_copilot_mas_antiguo(
                        conn, prompt_version_autorizada=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
                    )

        if item_reanudar is not None:
            batch_id, codigo_ingresado = item_reanudar["batch_id"], item_reanudar["codigo_ingresado"]
            with history_db.session(settings.META_DB_PATH) as conn:
                auditorias = history_db.list_togroup_item_audits(conn, batch_id, codigo_ingresado)
            ultima = auditorias[-1] if auditorias else None
            if ultima is None or ultima["estado"] != "RESPONDIDA" or not item_reanudar["copilot_chat_url"]:
                # Estado inconsistente -- no debería ocurrir nunca; no se
                # procesa a ciegas ni se inventa qué enviar.
                trabajo = None
            else:
                with history_db.session(settings.META_DB_PATH) as conn:
                    history_db.update_togroup_batch_item(
                        conn, batch_id, codigo_ingresado, estado="PROCESANDO_COPILOT",
                        copilot_error=None, actualizado_at=_now(),
                    )
                st.en_curso.update(batch_id=batch_id, codigo_ingresado=codigo_ingresado)
                trabajo = (
                    "reanudar", batch_id, codigo_ingresado, item_reanudar["modelo_resuelto"],
                    item_reanudar["copilot_chat_url"], ultima["id"], ultima["respuesta"] or "",
                )
        elif item_nuevo is not None:
            batch_id, codigo_ingresado = item_nuevo["batch_id"], item_nuevo["codigo_ingresado"]
            try:
                # Red de seguridad: la consulta ya filtra intentos/token, pero el
                # coordinador nunca debe depender de un solo punto de control
                # para el único fallo que no tiene vuelta atrás.
                verificar_apto_para_envio(item_nuevo)
            except TogroupCopilotEnvioDuplicadoError:
                trabajo = None
            else:
                intentos_previos = int(item_nuevo["copilot_intentos"] or 0)
                with history_db.session(settings.META_DB_PATH) as conn:
                    history_db.update_togroup_batch_item(
                        conn, batch_id, codigo_ingresado, estado="ENVIANDO_COPILOT",
                        copilot_error=None, actualizado_at=_now(),
                    )
                st.en_curso.update(batch_id=batch_id, codigo_ingresado=codigo_ingresado)
                trabajo = ("nuevo", batch_id, codigo_ingresado, intentos_previos)

    if trabajo is None:
        _liberar_candado_interproceso(worker_id)
        st.driver_lock.release()
        return False

    if trabajo[0] == "reanudar":
        _, batch_id, codigo_ingresado, modelo, chat_url, audit_id, respuesta = trabajo
        _conducir_reanudacion_auditoria(
            settings, batch_id, codigo_ingresado, modelo, chat_url, audit_id, respuesta, worker_id,
        )
    else:
        _, batch_id, codigo_ingresado, intentos_previos = trabajo
        _procesar_envio_inicial(settings, batch_id, codigo_ingresado, intentos_previos, worker_id)
    return True


_DRENAJE_MAX_S = 30 * 60


def _drenar_reanudaciones(settings: Settings) -> None:
    fin = time.monotonic() + _DRENAJE_MAX_S
    try:
        while time.monotonic() < fin and not limite_diario_alcanzado():
            with history_db.session(settings.META_DB_PATH) as conn:
                if history_db.get_togroup_item_lista_para_reanudar(conn) is None:
                    return
            with _workers_lock:
                ids = sorted({0, *_workers})
            # Sin corto-circuito: cada worker mira solo lo suyo (su reserva, o el más antiguo).
            if not any([procesar_siguiente_de_cola(settings, w, solo_reanudar=True) for w in ids]):
                time.sleep(5)  # navegador sin abrir (espera de 5 min) o worker ocupado: reintenta
    except Exception:  # noqa: BLE001 -- hilo de fondo, nunca debe morir en silencio
        logger.exception("Copilot: falló la reanudación de auditorías respondidas.")


def reanudar_respondidas_sin_coordinador(settings: Settings) -> None:
    """Responder una auditoría (o mandar una corrección) ya es la
    autorización explícita de ESE item: con el coordinador apagado, nadie
    más lo reanudaría y la respuesta quedaba varada en LISTA_PARA_REANUDAR.
    Hilo de fondo que solo reanuda (`solo_reanudar=True`, nunca toma un item
    ESPERANDO_COPILOT) y termina al vaciarse o tras `_DRENAJE_MAX_S`.
    Con el coordinador encendido no hace nada: él ya las toma."""
    if settings.COPILOT_COORDINATOR_ENABLED:
        return
    threading.Thread(
        target=_drenar_reanudaciones, args=(settings,), daemon=True, name="copilot-reanudar-respondidas",
    ).start()


def vaciar_cola(settings: Settings, usuario: str) -> int:
    """Saca de la cola los items ESPERANDO_COPILOT (ver
    `history_db.desencolar_togroup_items_esperando_copilot`). No toca el que
    ya se está enviando ni las auditorías respondidas (LISTA_PARA_REANUDAR)."""
    with history_db.session(settings.META_DB_PATH) as conn:
        n = history_db.desencolar_togroup_items_esperando_copilot(conn, ahora=_now())
    logger.warning("Copilot: %s vació la cola (%d item(s) desencolado(s)).", usuario, n)
    return n


def cola_pendiente(settings: Settings) -> dict[str, int]:
    """Conteos de solo lectura para `GET /status` -- nunca dispara nada."""
    with history_db.session(settings.META_DB_PATH) as conn:
        return history_db.contar_togroup_items_en_cola(
            conn, prompt_version_autorizada=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
        )


# --------------------------------------------------------------------------
# Recuperación tras reinicio (startup, ver `main.py` lifespan).
# --------------------------------------------------------------------------

def recuperar_copilot_interrumpidos(settings: Settings) -> list[str]:
    """Items que un reinicio deja en ENVIANDO_COPILOT/PROCESANDO_COPILOT --
    nunca se sabe con certeza si el mensaje llegó a salir, así que se marcan
    ERROR_REQUIERE_REVISION (nunca INTERRUMPIDO, que sugeriría que reintentar
    solo es seguro). ESPERANDO_AUDITORIA se conserva tal cual: no implica un
    envío en curso, y ya tiene `copilot_chat_url`/`pregunta_auditoria`
    persistidos para retomarla."""
    ahora = _now()
    recuperados: list[str] = []
    lotes_afectados: set[str] = set()
    with history_db.session(settings.META_DB_PATH) as conn:
        for it in history_db.list_togroup_items_copilot_activos(conn):
            history_db.update_togroup_batch_item(
                conn, it["batch_id"], it["codigo_ingresado"], estado="ERROR_REQUIERE_REVISION",
                copilot_error=(
                    "El backend se reinició mientras este item estaba en Copilot -- resultado "
                    "incierto, requiere revisión manual (no se reenvía solo)."
                ),
                actualizado_at=ahora,
            )
            recuperados.append(f"{it['batch_id']}/{it['codigo_ingresado']}")
            lotes_afectados.add(it["batch_id"])
        # DESPUÉS del loop -- recién ahí todos los items de cada lote afectado
        # ya están actualizados; revisarlo a mitad del loop vería items de ESE
        # MISMO lote todavía sin recuperar y se saltaría el aviso.
        for batch_id in lotes_afectados:
            pipeline.avisar_si_lote_listo(settings, conn, batch_id)
    return recuperados
