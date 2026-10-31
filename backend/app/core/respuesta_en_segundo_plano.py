"""Cualquier petición lenta pasa a segundo plano (2026-10-31, HTTP 504 en un guardado real).

El proxy de Netlify corta a los 26 s. El 2026-10-31 un guardado de ACTUALIZAR DATA
siguió corriendo en el servidor tras el 504, el usuario lo repitió y el segundo
falló esperando la base auxiliar. Antes esto se resolvía ruta por ruta
(informes, mascota); acá vale para todas.

Si el cliente manda `X-En-Segundo-Plano: 1` y la sesión, y la ruta no empezó a
responder en `ESPERA_S`, se contesta 202 con `/api/trabajos/{id}` y la petición
sigue igual. Esa consulta da 202 mientras sigue y, al terminar, la respuesta
original tal cual, una sola vez y solo a la misma cookie de sesión. Lo que
empieza a responder antes (incluido SSE) pasa directo.

Solo en memoria, como `trabajos_en_segundo_plano`: un reinicio pierde el
resultado, no el trabajo que ya hizo (un guardado queda en el historial)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import uuid

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import get_logger
from app.core.response import error_response, success_response
from app.services import trabajos_en_segundo_plano as trabajos

ESPERA_S = 20.0  # por debajo de los 26 s de Netlify
_CONSULTA = "/api/trabajos/"
_en_curso: set[asyncio.Task] = set()  # asyncio solo guarda referencias débiles a las tareas


async def _json(send: Send, status: int, cuerpo: dict) -> None:
    datos = json.dumps(cuerpo).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(datos)).encode()),
        (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": datos})


class RespuestaEnSegundoPlanoMiddleware:
    def __init__(self, app: ASGIApp, cookie_sesion: str) -> None:
        self.app = app
        self.cookie_sesion = cookie_sesion

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        sesion = HTTPConnection(scope).cookies.get(self.cookie_sesion) if scope["type"] == "http" else None
        if not sesion:
            await self.app(scope, receive, send)
            return
        dueno = hashlib.sha256(sesion.encode()).hexdigest()
        path = scope["path"]
        if path.startswith(_CONSULTA):
            await self._consultar(path[len(_CONSULTA):], dueno, send)
            return
        if HTTPConnection(scope).headers.get(trabajos.CABECERA) != "1":
            await self.app(scope, receive, send)
            return

        modo = "esperando"  # -> "directo" si empieza a responder a tiempo, "fondo" si no
        empezo = asyncio.Event()
        guardado: list[Message] = []

        async def send_interno(message: Message) -> None:
            nonlocal modo
            if modo == "esperando" and message["type"] == "http.response.start":
                modo = "directo"
                empezo.set()
            if modo == "directo":
                await send(message)
            else:
                guardado.append(message)

        tarea = asyncio.create_task(self.app(scope, receive, send_interno))
        espera = asyncio.create_task(empezo.wait())
        await asyncio.wait({tarea, espera}, timeout=ESPERA_S, return_when=asyncio.FIRST_COMPLETED)
        espera.cancel()
        if modo == "directo" or tarea.done():
            await tarea
            return

        modo = "fondo"  # sin await desde la comprobación: no se cuela ningún mensaje entre medio
        tid, terminar = trabajos.registrar(dueno)
        _en_curso.add(tarea)

        def al_terminar(t: asyncio.Task) -> None:
            _en_curso.discard(t)
            exc = None if t.cancelled() else t.exception()
            if exc is not None:
                # Lo que haría el manejador de errores no controlados de main.py, que no ve esta tarea.
                referencia = uuid.uuid4().hex
                get_logger().error("Error no controlado en %s [referencia %s]", path, referencia, exc_info=exc)
                cuerpo = error_response("ERROR_INTERNO", "Ocurrió un error interno. Revisa los logs del backend.",
                                        request_id=referencia)
                terminar(("json", 500, cuerpo))
            else:
                terminar(("asgi", guardado))

        tarea.add_done_callback(al_terminar)
        await _json(send, 202, success_response({"trabajo": tid, "consulta": f"{_CONSULTA}{tid}"}))

    async def _consultar(self, tid: str, dueno: str, send: Send) -> None:
        try:
            listo, resultado = trabajos.retirar(tid, dueno)
        except KeyError:
            await _json(send, 404, error_response(
                "TRABAJO_NO_DISPONIBLE", "El resultado ya no está disponible; revisa el Historial antes de repetir."))
            return
        if not listo:
            await _json(send, 202, success_response({"trabajo": tid, "listo": False}))
        elif resultado[0] == "json":
            await _json(send, resultado[1], resultado[2])
        else:
            for message in resultado[1]:
                await send(message)
