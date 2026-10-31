"""Peticiones lentas en segundo plano (2026-10-16, HTTP 504 al descargar informes).

El proxy de Netlify corta cualquier petición que no responda en 26 s, y un
informe de packing tarda más con el servidor ocupado. El cliente pide en
segundo plano (cabecera `X-En-Segundo-Plano: 1`), recibe 202 con el número de
trabajo y pregunta cada pocos segundos: cada consulta responde al instante.

Solo en memoria: un reinicio pierde los trabajos en curso y el cliente vuelve
a pedir. El resultado se entrega una sola vez y solo a quien lo pidió."""
from __future__ import annotations

import secrets
import threading
import time
from typing import Any, Callable, Optional

CABECERA = "x-en-segundo-plano"
_EXPIRA_S = 10 * 60  # un resultado nunca retirado (pestaña cerrada) se descarta

_trabajos: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def registrar(usuario: str) -> tuple[str, Callable[[Any, Optional[BaseException]], None]]:
    """Da de alta un trabajo que corre otro (p. ej. `app.core.respuesta_en_segundo_plano`) y
    devuelve su número y la función que lo marca terminado con su resultado o su error."""
    tid = secrets.token_urlsafe(16)
    ahora = time.monotonic()
    with _lock:
        for viejo in [t for t, v in _trabajos.items() if ahora - v["inicio"] > _EXPIRA_S]:
            del _trabajos[viejo]
        _trabajos[tid] = {"usuario": usuario, "inicio": ahora, "listo": False, "resultado": None, "error": None,
                          "avance": ""}

    def terminar(resultado: Any, error: Optional[BaseException] = None) -> None:
        with _lock:
            if tid in _trabajos:
                _trabajos[tid].update(listo=True, resultado=resultado, error=error)

    return tid, terminar


def iniciar(usuario: str, hacer: Callable[..., Any], *, con_avance: bool = False) -> str:
    """Corre `hacer` en un hilo propio y devuelve el número de trabajo. Con
    `con_avance`, `hacer` recibe una función para contar por dónde va (lo lee
    `avance()` mientras el cliente espera)."""
    tid, terminar = registrar(usuario)

    def reportar(texto: str) -> None:
        with _lock:
            if tid in _trabajos:
                _trabajos[tid]["avance"] = texto

    def correr() -> None:
        try:
            resultado, error = (hacer(reportar) if con_avance else hacer()), None
        except BaseException as exc:  # noqa: BLE001 -- se re-lanza al retirarlo, ahí lo traduce el manejador de siempre
            resultado, error = None, exc
        terminar(resultado, error)

    threading.Thread(target=correr, name=f"trabajo-{tid[:6]}", daemon=True).start()
    return tid


def retirar(tid: str, usuario: str) -> tuple[bool, Optional[Any]]:
    """(False, None) si sigue en curso; (True, resultado) si terminó, y lo
    olvida. Re-lanza el error del trabajo. Un trabajo ajeno, vencido o ya
    retirado es `KeyError`."""
    with _lock:
        t = _trabajos.get(tid)
        if t is None or t["usuario"] != usuario:
            raise KeyError(tid)
        if not t["listo"]:
            return False, None
        del _trabajos[tid]
    if t["error"] is not None:
        raise t["error"]
    return True, t["resultado"]


def avance(tid: str, usuario: str) -> str:
    """Último paso que contó un trabajo `con_avance` ("" si no contó nada o ya no existe)."""
    with _lock:
        t = _trabajos.get(tid)
        return t["avance"] if t is not None and t["usuario"] == usuario else ""
