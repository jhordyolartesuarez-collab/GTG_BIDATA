"""Candado interproceso real sobre la sesión/perfil de Copilot (Fase 2C).

Distinto de `app.services.lock_service` a propósito: ese usa `O_CREAT|O_EXCL`
+ TTL/heartbeat para el guardado del XLSM, donde un lock obsoleto se puede
recuperar de forma diferida sin riesgo grave. Acá NO: solo puede existir una
sesión de Copilot en todo el sistema, así que un lock fantasma bloquearía esa
única sesión hasta que expire un TTL -- inaceptable para un recurso que se
usa varias veces por hora. Este módulo exige liberación INMEDIATA garantizada
por el sistema operativo, no una fecha de expiración.

Mecanismo: un archivo ESTABLE (`<LOCK_DIR>/copilot_process.lock`, nunca se
crea ni se borra por cada intento) sobre el que se pide un bloqueo
consultivo del SISTEMA OPERATIVO -- `msvcrt.locking` en Windows (entorno
productivo real), `fcntl.flock` en Linux/pruebas -- mantenido por un
DESCRIPTOR DE ARCHIVO ABIERTO durante toda la sección crítica. Si el proceso
muere (crash, kill -9, cierre de la ventana) sin pasar por ningún `finally`,
el sistema operativo libera el bloqueo él mismo al cerrar el descriptor --
nunca depende de un TTL, de un heartbeat, ni de detectar un PID muerto
(`os.kill(pid, 0)` no es fiable en Windows). Confirmado empíricamente con dos
procesos Python reales (ver informe de la Fase 2C): el segundo proceso no
adquiere mientras el primero lo tiene, y un `kill -9` del primero libera el
candado de inmediato para un tercero, sin ninguna recuperación de "lock
obsoleto".

Dos formas de uso:
  - `adquirir()` -- context manager, para un flujo lineal en una sola función
    (lo usa el script de diagnóstico).
  - `intentar_adquirir_manual()` -- devuelve un `CandadoAbierto` (o `None` si
    no se pudo) para adquirir en una función y liberar en OTRA, más adelante
    -- lo necesita el bridge productivo: `iniciar_envio` adquiere en el hilo
    HTTP pero el trabajo real (y la liberación) ocurre en el hilo de fondo
    `_procesar_envio_inicial`, que corre después de que `iniciar_envio` ya
    retornó.

Los metadatos (PID, propósito, timestamp, id de adquisición) se escriben en
el mismo archivo SOLO para diagnóstico humano -- NUNCA son el mecanismo de
exclusión. Dos procesos pueden leer el mismo contenido de metadatos (por
ejemplo, si uno murió sin limpiar su texto) y aun así solo uno de ellos tiene
el bloqueo real del sistema operativo; `leer_metadatos` nunca se usa para
decidir si el recurso está libre, solo para mostrarle algo al operador.

Nunca contiene: tokens, prompts, respuestas de Copilot, URLs completas de
conversaciones, cookies, ni datos de ningún item -- solo PID, propósito
(cadena corta fija, ej. "envio_manual"), timestamp e id de adquisición. Los
logs de este módulo son igual de acotados (ver abajo): adquisición, ocupado,
liberación, timeout, PID y propósito -- nunca más que eso.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import IO, Iterator, Optional

_ES_WINDOWS = platform.system() == "Windows"

if _ES_WINDOWS:
    import msvcrt
else:
    import fcntl

logger = logging.getLogger("copilot_process_lock")

NOMBRE_ARCHIVO_LOCK = "copilot_process.lock"


class CopilotProcessLockOcupadoError(RuntimeError):
    """El candado interproceso de la sesión/perfil de Copilot ya está tomado
    por otro proceso (u otro intento del mismo proceso, ver `adquirir`)."""


@dataclass
class CopilotLockInfo:
    pid: int
    proposito: str
    adquirido_en: str
    id_adquisicion: str
    #: Fase 2C.1: diagnóstico puro (igual que pid/id_adquisicion) -- el hilo
    #: que hizo la adquisición real. NUNCA decide si el recurso está libre;
    #: solo ayuda a leer un log o un metadato cuando el candado se adquiere en
    #: un hilo HTTP y se libera en un hilo de fondo (ver `iniciar_envio`).
    thread_id_adquirente: int = 0

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @staticmethod
    def from_json(texto: str) -> "CopilotLockInfo":
        datos = json.loads(texto)
        datos.setdefault("thread_id_adquirente", 0)  # metadatos viejos, de antes de este campo
        return CopilotLockInfo(**datos)


class CandadoAbierto:
    """Candado ya adquirido, con el descriptor todavía abierto. Puede
    liberarse desde una función/hilo distinto de quien lo creó.

    `.liberar()` es IDEMPOTENTE por diseño (decisión explícita, no un
    descuido): una segunda llamada -- incluso concurrente, desde dos hilos a
    la vez, protegida por `_lock_interno` -- no hace nada la segunda vez. Se
    eligió idempotente en vez de lanzar en la segunda llamada porque el
    patrón real de uso (`_liberar_candado_interproceso` en el bridge) puede
    liberar desde más de un punto de un mismo flujo de excepciones sin que
    eso sea un error de programación -- lanzar ahí obligaría a un `try/except`
    extra en cada punto de liberación, por una situación que no es anómala.
    `thread_id_liberador` (diagnóstico puro, igual que el resto de los IDs)
    registra qué hilo liberó de verdad, la primera vez."""

    def __init__(self, fh: IO[bytes], info: CopilotLockInfo) -> None:
        self._fh = fh
        self.info = info
        self._liberado = False
        self._lock_interno = threading.Lock()
        self.thread_id_liberador: Optional[int] = None

    @property
    def liberado(self) -> bool:
        return self._liberado

    def liberar(self) -> None:
        with self._lock_interno:
            if self._liberado:
                return
            self._liberado = True
            self.thread_id_liberador = threading.get_ident()
        _desbloquear(self._fh)
        try:
            self._fh.close()
        except OSError:
            pass
        logger.info(
            "Candado de Copilot liberado (pid=%s, propósito=%r, hilo_adquirente=%s, hilo_liberador=%s).",
            self.info.pid, self.info.proposito, self.info.thread_id_adquirente, self.thread_id_liberador,
        )


def _intentar_bloquear(fh: IO[bytes]) -> bool:
    """Intenta el bloqueo NO BLOQUEANTE del sistema operativo sobre `fh`.
    True si se obtuvo, False si ya está tomado -- nunca lanza por "ocupado";
    eso lo decide el llamador según su propio timeout."""
    fh.seek(0)
    if _ES_WINDOWS:
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    else:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False


def _desbloquear(fh: IO[bytes]) -> None:
    try:
        fh.seek(0)
        if _ES_WINDOWS:
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass  # el descriptor se cierra de todas formas -- el SO libera igual


def ruta_lock(lock_dir: Path) -> Path:
    return lock_dir / NOMBRE_ARCHIVO_LOCK


def ruta_lock_worker(lock_dir: Path, worker_id: int) -> Path:
    """Fase de paralelización: cada worker (perfil de Chrome distinto, misma
    cuenta de Copilot) necesita su PROPIO archivo de lock -- son sesiones de
    navegador independientes, nunca deben competir por el mismo candado.
    `worker_id=0` devuelve exactamente `ruta_lock()` (mismo nombre de
    archivo de siempre) -- ningún deploy de un solo worker, ni el script de
    diagnóstico manual (que sigue usando `ruta_lock` directo, sin
    `worker_id`), ve un cambio de comportamiento."""
    if worker_id == 0:
        return ruta_lock(lock_dir)
    return lock_dir / f"copilot_process_w{worker_id}.lock"


def intentar_adquirir_manual(
    lock_path: Path, *, proposito: str, timeout_seconds: float = 2.0, intervalo_seconds: float = 0.1,
) -> Optional[CandadoAbierto]:
    """Adquiere el candado y devuelve un `CandadoAbierto` que OTRA función
    puede liberar más tarde -- o `None` si no se pudo dentro de
    `timeout_seconds` (NUNCA polling ilimitado: el bucle tiene un límite de
    tiempo duro). No lanza por "ocupado": el llamador decide qué excepción de
    dominio usar (este módulo no conoce las excepciones de `togroup`)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+b")
    fin = time.monotonic() + timeout_seconds
    obtenido = _intentar_bloquear(fh)
    while not obtenido and time.monotonic() < fin:
        time.sleep(intervalo_seconds)
        obtenido = _intentar_bloquear(fh)
    if not obtenido:
        fh.close()
        logger.info("Candado de Copilot OCUPADO -- no se adquirió (propósito solicitado=%r, timeout=%.1fs).", proposito, timeout_seconds)
        return None
    info = CopilotLockInfo(
        pid=os.getpid(), proposito=proposito,
        adquirido_en=datetime.now().isoformat(), id_adquisicion=uuid.uuid4().hex,
        thread_id_adquirente=threading.get_ident(),
    )
    try:
        fh.seek(0)
        fh.truncate()
        fh.write(info.to_json().encode("utf-8"))
        fh.flush()
        os.fsync(fh.fileno())
    except OSError:
        pass  # los metadatos son solo diagnóstico -- un fallo acá no invalida el lock real (ver docstring)
    logger.info("Candado de Copilot adquirido (pid=%s, propósito=%r).", info.pid, info.proposito)
    return CandadoAbierto(fh, info)


@contextmanager
def adquirir(
    lock_path: Path, *, proposito: str, timeout_seconds: float = 2.0, intervalo_seconds: float = 0.1,
) -> Iterator[CopilotLockInfo]:
    """Context manager sobre `intentar_adquirir_manual`, para un flujo lineal
    en una sola función: adquiere o lanza `CopilotProcessLockOcupadoError`, y
    libera SIEMPRE al salir del `with` (éxito, excepción o cancelación)."""
    candado = intentar_adquirir_manual(
        lock_path, proposito=proposito, timeout_seconds=timeout_seconds, intervalo_seconds=intervalo_seconds,
    )
    if candado is None:
        raise CopilotProcessLockOcupadoError(
            f"El candado de Copilot ya está en uso (propósito solicitado: {proposito!r})."
        )
    try:
        yield candado.info
    finally:
        candado.liberar()


def leer_metadatos(lock_path: Path) -> Optional[CopilotLockInfo]:
    """Solo para mostrarle algo al operador -- NUNCA se usa para decidir si
    el recurso está libre (ver docstring del módulo: el archivo puede tener
    contenido "viejo" de un proceso que murió sin limpiar, y el candado real
    ya estaría liberado por el sistema operativo de todas formas)."""
    try:
        contenido = lock_path.read_bytes()
        if not contenido:
            return None
        return CopilotLockInfo.from_json(contenido.decode("utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
