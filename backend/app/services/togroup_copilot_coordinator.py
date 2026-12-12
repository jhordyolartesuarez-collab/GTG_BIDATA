"""Coordinador de cola no bloqueante de Copilot (fase 2B.1, corrección 5;
paralelización a N workers, fase posterior).

DESACTIVADO POR DEFECTO (`settings.COPILOT_COORDINATOR_ENABLED = False`):
en la base real hay items en ESPERANDO_COPILOT hoy (incluido TAC0501, en dos
lotes distintos) -- un coordinador activo que arranque solo al levantar el
backend les enviaría un prompt real a Copilot sin autorización explícita, y
eso es exactamente lo que este corte tiene prohibido. Encenderlo es una
decisión posterior y explícita del usuario (ver `main.py` lifespan, que solo
llama a `iniciar()` cuando el flag ya está en True -- arranca con 1 worker,
igual que siempre).

Un `n_workers` (1-5) hilos daemon, arrancados UNA VEZ por `iniciar()`. Cada
tick de cada hilo llama a `copilot_bridge_service.procesar_siguiente_de_cola`
con SU PROPIO `worker_id` (0..n_workers-1), que además exige
`copilot_queue_enabled=1` por item -- una habilitación explícita y
persistente, nunca encendida por una migración ni por llegar a
ESPERANDO_COPILOT/LISTA_PARA_REANUDAR por sí solo (ver
`history_db._TOGROUP_BATCH_ITEMS_NUEVAS_COLUMNAS`). Así, incluso con el
coordinador encendido, ningún item histórico se procesa solo. Cambiar la
cantidad de workers corriendo exige `detener()` + `iniciar()` de nuevo --
nunca se redimensiona en caliente.

Gemini va por API, sin Chrome: `n_gemini` (`GEMINI_COORDINATOR_WORKERS`) suma
workers que SOLO trabajan con ese cerebro. Si se elige Copilot quedan quietos,
y Copilot sigue con los `n_workers` de siempre."""
from __future__ import annotations

import threading
from typing import Optional

from app.core.config import Settings
from app.services import copilot_bridge_service as bridge

#: Techo duro (decisión del usuario, no configurable): más perfiles de Chrome
#: simultáneos de la MISMA cuenta de Copilot es más RAM/CPU y más riesgo de
#: que Copilot cierre la sesión más antigua por conflicto -- ver advertencias
#: progresivas en la UI (`CopilotCard`).
MAX_WORKERS = 5

_hilos: list[threading.Thread] = []
_detener = threading.Event()


def esta_corriendo() -> bool:
    return any(h.is_alive() for h in _hilos)


def n_workers_corriendo() -> int:
    return sum(1 for h in _hilos if h.is_alive())


def _bucle(settings: Settings, worker_id: int, solo_gemini: bool = False) -> None:
    extra = {"solo_gemini": True} if solo_gemini else {}
    while not _detener.wait(settings.COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS):
        try:
            bridge.procesar_siguiente_de_cola(settings, worker_id=worker_id, **extra)
        except Exception:
            # Un fallo en un tick no debe tumbar el coordinador entero -- el
            # próximo tick lo intenta de nuevo. El fallo real de un item ya
            # queda registrado en su propio `copilot_error` por
            # `procesar_siguiente_de_cola`/las funciones que llama.
            pass
        if bridge.limite_diario_alcanzado():
            # 2026-11-23: con el límite diario de Copilot agotado, el coordinador
            # se apaga solo (todos los workers) en vez de seguir girando.
            _detener.set()


def iniciar(settings: Settings, n_workers: int = 1, n_gemini: int = 0) -> None:
    """Idempotente: si ya está corriendo (cualquier cantidad de workers), no
    hace nada -- cambiar `n_workers` exige `detener()` primero, a propósito,
    para que la transición sea explícita y visible en vez de redimensionar
    en caliente. NUNCA se llama sin que `settings.COPILOT_COORDINATOR_ENABLED`
    sea True -- ese chequeo vive en el llamador (`main.py` lifespan), a
    propósito, para que la decisión de encenderlo quede visible ahí y no
    escondida en este módulo. `n_gemini`: total de workers con Gemini; se
    recorta al techo en vez de fallar (un número mal puesto en el .env no debe
    impedir que el backend arranque)."""
    if not 1 <= n_workers <= MAX_WORKERS:
        raise ValueError(f"n_workers debe estar entre 1 y {MAX_WORKERS} (recibido: {n_workers}).")
    global _hilos
    if esta_corriendo():
        return
    bridge.limpiar_limite_diario()  # encenderlo a mano ES la decisión de reanudar tras el límite
    _detener.clear()
    _hilos = [
        threading.Thread(
            target=_bucle, args=(settings, i, i >= n_workers), daemon=True,
            name=f"togroup-copilot-coordinator-w{i}",
        )
        for i in range(max(n_workers, min(n_gemini, MAX_WORKERS)))
    ]
    for hilo in _hilos:
        hilo.start()


def detener() -> None:
    _detener.set()
    for hilo in _hilos:
        hilo.join(timeout=5)
