"""Cabeceras de seguridad para el modo de producción local de un solo origen
(sección 20 del encargo). Se aplican a TODA respuesta del backend, incluidas
las que sirven el frontend compilado.

`/docs` y `/redoc` quedan exentos de Content-Security-Policy: la UI de
Swagger/Redoc que trae FastAPI por defecto carga scripts desde CDN e inyecta
un <script> inline de arranque -- bajo `script-src 'self'` ambas cosas
quedarían bloqueadas y la página de documentación dejaría de funcionar.
Excepción documentada explícitamente (sección 20: "documenta cualquier
excepción"); antes de una publicación pública real, `API_DOCS_ENABLED=false`
retira `/docs`/`/redoc`/`/openapi.json` por completo (ver app/main.py), lo
que hace esta excepción irrelevante fuera de desarrollo/validación local.

`style-src` incluye 'unsafe-inline': React aplica estilos en línea vía el
atributo `style=""` (posiciones de fila/columna de AG Grid en particular),
que CSP gobierna con la misma directiva que las etiquetas <style>. El riesgo
de inyección vía estilos es mucho menor que vía script y no hay ningún punto
del frontend que inserte CSS de origen no confiable -- excepción aceptada y
documentada, sin `unsafe-eval` en ningún caso.
"""
from __future__ import annotations

import re

from fastapi import FastAPI, Request

_DOCS_PATHS = ("/docs", "/redoc")

_CSP = (
    "default-src 'self'; "
    # 'wasm-unsafe-eval' (no 'unsafe-eval'): el escáner en vivo (fase 2,
    # docs/CAPTURA_FUENTES_EQUIPO.md) compila OpenCV.js a WebAssembly -- sin
    # esto el navegador rechaza la compilación del .wasm (incidente real,
    # 2026-09-22: el escáner nunca cargaba). Permite SOLO compilar/ejecutar
    # WebAssembly, nunca `eval()`/`new Function()` de JS arbitrario.
    "script-src 'self' 'wasm-unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    # blob: -- la tira de tomas de la cámara (CameraCapture) y la cola de
    # subida de CapturaPanel muestran las fotos recién tomadas con
    # `URL.createObjectURL(file)`. Sin esto el navegador bloqueaba TODA
    # <img src="blob:..."> (incidente real, 2026-09-25: íconos de imagen rota
    # en el celular). Solo `img-src`: script-src/default-src siguen sin blob:.
    "img-src 'self' data: blob:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)

# Fase 5 (2026-09-22): 'wasm-unsafe-eval' NO alcanza para OpenCV.js -- el
# runtime de embind hace `eval()` real (no solo compilar el .wasm), y con la
# CSP de arriba el navegador lo bloqueaba de verdad ("EvalError: ...
# 'unsafe-eval' is not an allowed source of script", confirmado cargando el
# escáner en un navegador real). Agregar 'unsafe-eval' a `_CSP` expondría TODO
# el frontend a `eval()`/`new Function()` arbitrario -- en cambio, todo lo que
# toca OpenCV.js corre en un Web Worker propio (scannerWorker.ts), servido
# como un chunk con nombre determinista (`assets/scanner-worker-[hash].js`,
# ver vite.config.ts). Esta CSP alternativa se aplica SOLO a la respuesta de
# ESE archivo -- ninguna otra ruta (ni siquiera el resto de /assets/*, ni el
# chunk de opencv-scanner-*.js en sí) la recibe.
_WORKER_ASSET_PATTERN = re.compile(r"^/assets/scanner-worker-[^/]+\.js$")
_CSP_WORKER_ESCANER = "default-src 'self'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'"


def install_security_headers(app: FastAPI) -> None:
    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # camera=(self): la cámara integrada de captura de fuentes (fase 2,
        # docs/CAPTURA_FUENTES_EQUIPO.md) usa getUserMedia -- camera=() la
        # bloqueaba por completo (incidente real, 2026-09-22: el usuario
        # probó en su celular y la cámara nunca abrió). microphone=(self): el
        # sonido de los videos de Producto (2026-10-16; con microphone=() el
        # video salía mudo). Geolocalización sigue bloqueada.
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
        response.headers["X-Frame-Options"] = "DENY"
        if not request.url.path.startswith(_DOCS_PATHS):
            response.headers["Content-Security-Policy"] = (
                _CSP_WORKER_ESCANER if _WORKER_ASSET_PATTERN.match(request.url.path) else _CSP
            )
        if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
            # No pisa el Cache-Control que un endpoint ya haya fijado a
            # propósito (p. ej. GET /api/products/{sku}/image, que sí quiere
            # cachearse con ETag -- ver docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md).
            # El resto de la API (JSON de negocio) no fija ninguno, así que
            # cae aquí y queda en no-store por defecto.
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        # HSTS solo cuando la petición realmente llegó por HTTPS (Tailscale
        # Funnel, vía X-Forwarded-Proto ya traducido por uvicorn --proxy-headers
        # -- ver scripts remotos). Sobre HTTP local (127.0.0.1) nunca se agrega:
        # anunciaría una garantía falsa. max-age corto (1 día) a propósito --
        # esta es una publicación de PRUEBA que se apaga entre sesiones, no
        # queremos que un navegador seguido "recuerde" HTTPS obligatorio para
        # este host más allá de lo que dura la prueba.
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=86400; includeSubDomains"
        return response
