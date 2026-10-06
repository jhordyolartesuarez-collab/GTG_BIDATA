"""Compresión gzip SOLO para respuestas JSON de /api (Fase 2 de rendimiento,
docs/RENDIMIENTO_FASE2.md).

Medido: un listado de 500 productos viajaba como 209 KB sin comprimir y la
campana de notificaciones (sondeo cada 15 s) como 441 KB con 2.000 filas.
Tailscale Funnel no comprime nada, así que cada byte cruza Internet tal cual.

Propio en vez de `starlette.middleware.gzip.GZipMiddleware` porque esa
cambia de comportamiento entre versiones (la 0.46, mínima que admite
FastAPI 0.141, comprime también respuestas parciales 206 -- el video -- y no
deja excluir tipos). Acá la regla es explícita y no depende de la versión:

- solo rutas `/api/`, salvo `/api/auth/` y `/api/admin/reconciliation`
  (devuelven tokens o secretos: comprimir junto a datos que el atacante
  controla es la base del ataque BREACH, y son respuestas chicas);
- solo `Content-Type: application/json` (siempre finito: se junta el cuerpo
  aunque llegue en varios bloques), estado distinto de 206, sin
  `Content-Encoding` previo y de 1 KB o más -- cualquier otro tipo (SSE,
  video, imágenes, PDF, Excel) pasa en el acto, bloque a bloque;
- solo si el navegador dijo `Accept-Encoding: gzip`.

Comprimir 1 MB de JSON a nivel 6 cuesta unos pocos ms; por encima de 256 KB
se hace en un hilo para no frenar el resto de las peticiones.
"""
from __future__ import annotations

import gzip

import anyio
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_MINIMO_BYTES = 1024
_EN_HILO_DESDE = 256 * 1024
_NIVEL = 6
_RUTAS_EXCLUIDAS = ("/api/auth/", "/api/admin/reconciliation")


def _comprimir(cuerpo: bytes) -> bytes:
    return gzip.compress(cuerpo, compresslevel=_NIVEL, mtime=0)


class CompresionJSONMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "") if scope["type"] == "http" else ""
        if (
            not path.startswith("/api/")
            or path.startswith(_RUTAS_EXCLUIDAS)
            or "gzip" not in Headers(scope=scope).get("accept-encoding", "")
        ):
            await self.app(scope, receive, send)
            return

        inicio: Message | None = None
        acumulado: list[bytes] | None = None  # None = no se comprime: todo pasa tal cual

        async def send_comprimiendo(message: Message) -> None:
            nonlocal inicio, acumulado
            if message["type"] == "http.response.start":
                cabeceras = Headers(raw=message["headers"])
                if (
                    message["status"] != 206
                    and "content-encoding" not in cabeceras
                    and cabeceras.get("content-type", "").startswith("application/json")
                ):
                    # JSON es siempre finito: se junta el cuerpo (puede llegar en
                    # varios bloques, p. ej. a través de BaseHTTPMiddleware).
                    inicio, acumulado = message, []
                    return
                await send(message)
                return
            if acumulado is None or message["type"] != "http.response.body":
                await send(message)
                return

            acumulado.append(message.get("body", b""))
            if message.get("more_body", False):
                return
            cuerpo = b"".join(acumulado)
            acumulado = None
            assert inicio is not None
            if len(cuerpo) < _MINIMO_BYTES:
                await send(inicio)
                await send({"type": "http.response.body", "body": cuerpo, "more_body": False})
                return
            comprimido = (
                await anyio.to_thread.run_sync(_comprimir, cuerpo)
                if len(cuerpo) >= _EN_HILO_DESDE else _comprimir(cuerpo)
            )
            nuevas = MutableHeaders(scope=inicio)
            nuevas["Content-Encoding"] = "gzip"
            nuevas["Content-Length"] = str(len(comprimido))
            nuevas.add_vary_header("Accept-Encoding")
            await send(inicio)
            await send({"type": "http.response.body", "body": comprimido, "more_body": False})

        await self.app(scope, receive, send_comprimiendo)
