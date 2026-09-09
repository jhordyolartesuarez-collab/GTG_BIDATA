"""Coordinador de cola no bloqueante de Copilot (fase 2B.1, corrección 5).

DESACTIVADO POR DEFECTO (`settings.COPILOT_COORDINATOR_ENABLED = False`):
en la base real hay items en ESPERANDO_COPILOT hoy (incluido TAC0501, en dos
lotes distintos) -- un coordinador activo que arranque solo al levantar el
backend les enviaría un prompt real a Copilot sin autorización explícita, y
eso es exactamente lo que este corte tiene prohibido. Encenderlo es una
decisión posterior y explícita del usuario (ver `main.py` lifespan, que solo
llama a `iniciar()` cuando el flag ya está en True).

Un solo hilo daemon, arrancado UNA VEZ. Cada tick llama a
`copilot_bridge_service.procesar_siguiente_de_cola`, que además exige
`copilot_queue_enabled=1` por item -- una habilitación explícita y
persistente, nunca encendida por una migración ni por llegar a
ESPERANDO_COPILOT/LISTA_PARA_REANUDAR por sí solo (ver
`history_db._TOGROUP_BATCH_ITEMS_NUEVAS_COLUMNAS`). Así, incluso con el
coordinador encendido, ningún item histórico se procesa solo.
"""
from __future__ import annotations

import threading
from typing import Optional

from app.core.config import Settings
from app.services import copilot_bridge_service as bridge

_hilo: Optional[threading.Thread] = None
_detener = threading.Event()


def esta_corriendo() -> bool:
    return _hilo is not None and _hilo.is_alive()


def _bucle(settings: Settings) -> None:
    while not _detener.wait(settings.COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS):
        try:
            bridge.procesar_siguiente_de_cola(settings)
        except Exception:
            # Un fallo en un tick no debe tumbar el coordinador entero -- el
            # próximo tick lo intenta de nuevo. El fallo real de un item ya
            # queda registrado en su propio `copilot_error` por
            # `procesar_siguiente_de_cola`/las funciones que llama.
            pass


def iniciar(settings: Settings) -> None:
    """Idempotente: si ya está corriendo, no hace nada. NUNCA se llama sin
    que `settings.COPILOT_COORDINATOR_ENABLED` sea True -- ese chequeo vive
    en el llamador (`main.py` lifespan), a propósito, para que la decisión
    de encenderlo quede visible ahí y no escondida en este módulo."""
    global _hilo
    if esta_corriendo():
        return
    _detener.clear()
    _hilo = threading.Thread(target=_bucle, args=(settings,), daemon=True, name="togroup-copilot-coordinator")
    _hilo.start()


def detener() -> None:
    _detener.set()
    if _hilo is not None:
        _hilo.join(timeout=5)
