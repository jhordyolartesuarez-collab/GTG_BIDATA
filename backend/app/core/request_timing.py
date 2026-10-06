"""Tiempo de cada petición (Fase 2 de rendimiento, 2026-10-06, ver
docs/RENDIMIENTO_FASE2.md).

Dos salidas, ambas sin datos sensibles (ni usuario, ni query string, ni
cuerpo):

- Cabecera `Server-Timing: app;dur=<ms>` en cada respuesta (salvo las que
  reciben credenciales, ver `_SIN_CABECERA`): el navegador la
  muestra en DevTools (pestaña Red -> Tiempos), así se separa el tiempo del
  BACKEND del tiempo de RED (Tailscale Funnel, DNS, TLS) sin suponer nada.
- Una línea por petición en `LOG_DIR/tiempos_peticiones.log` (rotativo,
  5 MB x 3): método, plantilla de ruta (`/api/products/{modelo}`, nunca el
  valor), estado, ms hasta el primer byte, ms totales y bytes enviados. Lo
  resume `backend/scripts/resumir_tiempos.py`.

ASGI puro (no `BaseHTTPMiddleware`): nunca acumula el cuerpo, así que un
stream SSE pasa intacto -- su "total" es lo que duró la conexión y su
"inicio" es lo que tardó en abrirse.

Las peticiones de `TestClient` (cliente "testclient") no se registran: la
suite de pruebas no debe mezclarse con el uso real en el log.
"""
from __future__ import annotations

import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_LOGGER_NAME = "gtg_bidata.tiempos"
_ARCHIVO = "tiempos_peticiones.log"
#: Sin cabecera (sí en el log): reciben credenciales. Con Server-Timing se podría
#: medir sin el ruido de la red cuánto tarda en rechazar un usuario que existe
#: frente a uno que no.
_SIN_CABECERA = ("/api/auth/login", "/api/auth/device-recovery")


def _logger_tiempos(log_dir: Path) -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    if not logger.handlers:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(log_dir / _ARCHIVO, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def _ruta(scope: Scope) -> str:
    """Plantilla de la ruta, nunca el valor real (un modelo, un id): agrupa en
    el resumen y no deja datos de negocio en el log."""
    route = scope.get("route")
    plantilla = getattr(route, "path", None)
    if plantilla:
        return plantilla
    path = scope.get("path", "")
    if path.startswith("/assets/"):
        return "/assets/*"
    if path.startswith("/api/"):
        return "/api/(sin ruta)"
    return "(pagina)"


class RequestTimingMiddleware:
    def __init__(self, app: ASGIApp, log_dir: Optional[Path]) -> None:
        self.app = app
        self.log_dir = log_dir

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        t0 = time.perf_counter()
        estado = {"inicio_ms": None, "status": 0, "bytes": 0}
        con_cabecera = not scope.get("path", "").startswith(_SIN_CABECERA)

        async def send_con_tiempo(message: Message) -> None:
            if message["type"] == "http.response.start":
                inicio_ms = (time.perf_counter() - t0) * 1000
                estado["inicio_ms"] = inicio_ms
                estado["status"] = message["status"]
                if con_cabecera:
                    MutableHeaders(scope=message).append("Server-Timing", f"app;dur={inicio_ms:.1f}")
            elif message["type"] == "http.response.body":
                estado["bytes"] += len(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, receive, send_con_tiempo)
        finally:
            self._registrar(scope, estado, (time.perf_counter() - t0) * 1000)

    def _registrar(self, scope: Scope, estado: dict, total_ms: float) -> None:
        if self.log_dir is None:
            return
        cliente = scope.get("client")
        if cliente and cliente[0] == "testclient":
            return
        try:
            inicio = estado["inicio_ms"]
            _logger_tiempos(self.log_dir).info(
                "%s %s %s inicio=%sms total=%.1fms bytes=%d",
                scope.get("method", "?"), _ruta(scope), estado["status"],
                f"{inicio:.1f}" if inicio is not None else "-", total_ms, estado["bytes"],
            )
        except Exception:  # noqa: BLE001 -- medir nunca debe romper una respuesta
            pass
