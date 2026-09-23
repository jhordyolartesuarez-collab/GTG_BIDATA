"""Sirve el frontend compilado (frontend/dist) bajo el mismo origen que la
API (sección 15/19 del encargo de la fase PWA). Ver docs/SINGLE_ORIGIN_ARCHITECTURE.md.

Prioridad de rutas (ya garantizada por el orden de registro en app/main.py,
donde esta función se llama AL FINAL, después de todos los routers /api/*):
1. Routers /api/* (ya registrados antes de llamar a `mount_frontend`).
2. /docs, /redoc, /openapi.json (rutas propias de FastAPI, ya registradas
   al construir `FastAPI(...)`).
3. /assets/* -- StaticFiles montado aquí, archivos con hash de Vite.
4. Fallback SPA (`_catch_all` de abajo) -- sirve cualquier otro archivo real
   de `dist/` (manifest, iconos, sw.js) o, si no hay archivo, index.html.

Nunca sirve nada fuera de FRONTEND_DIST_DIR (resuelto y comparado con
`relative_to` antes de abrir cualquier archivo) y nunca intercepta `/api/*`
-- una petición a una ruta de API inexistente recibe un 404 JSON (el mismo
`{"detail": "Not Found"}` genérico que ya devolvía FastAPI/Starlette para
cualquier ruta no registrada; `test_by_model_path_param_con_barra_no_soportado`
ya depende explícitamente de esa forma exacta, sin el envoltorio
success/data/errors -- este catch-all preserva ese comportamiento en vez de
sustituirlo por el envoltorio, para no romper esa prueba ya existente).
Nunca se sirve index.html para una ruta bajo `/api/*`.
"""
from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from app.core.config import Settings
from app.core.response import error_response

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")

# Nombres de nivel superior que SÍ pueden reenviarse a index.html cuando no
# existen como archivo -- son rutas de React Router, no intentos de acceder
# a un archivo. Cualquier segmento con "." se trata como intento de archivo
# (si no existe, 404 -- nunca se sirve index.html para un asset roto, sección
# 15 del encargo: "no debe ocultar 404 de API ni servir index.html para
# rutas de archivos inexistentes sensibles").
_NO_CACHE_HEADERS = {"Cache-Control": "no-cache"}
# La caché larga de /assets/* la aplica app/core/security_headers.py (misma
# cabecera para todo ese prefijo, tanto si lo sirve el mount de abajo como si
# no) -- no se repite aquí.


def _dist_unavailable_response() -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content=error_response(
            "FRONTEND_NO_COMPILADO",
            "No se encontró el build de producción del frontend (frontend/dist). "
            "Ejecuta CONSTRUIR_FRONTEND.cmd antes de iniciar el servidor de producción local.",
        ),
    )


def mount_frontend(app: FastAPI, settings: Settings) -> None:
    dist_dir = settings.FRONTEND_DIST_DIR
    if not dist_dir.is_dir():
        return  # modo API-only (desarrollo con Vite dev server aparte) -- no es un error

    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        # Fase 5 (2026-09-22): el chunk de OpenCV.js pesa ~15.5MB sin
        # comprimir -- por Tailscale Funnel al celular tardaba mucho.
        # `GZipMiddleware` envuelve SOLO este mount (no `app` entero): así es
        # imposible que toque la ruta SSE real de la API
        # (`text/event-stream`, ver togroup_pipeline.py) o cualquier otra
        # respuesta -- no hace falta revisar caso por caso, simplemente no
        # está en su camino. `minimum_size=1024`: no vale la pena comprimir
        # los assets chicos (JS/CSS normales ya vienen minificados).
        app.mount(
            "/assets",
            GZipMiddleware(StaticFiles(directory=str(assets_dir)), minimum_size=1024),
            name="frontend-assets",
        )

    index_path = dist_dir / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    def _catch_all(full_path: str):
        # Nunca ocultar un 404 de API ni servir index.html bajo /api/*.
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404)

        if not index_path.is_file():
            return _dist_unavailable_response()

        requested = (dist_dir / full_path).resolve()
        try:
            requested.relative_to(dist_dir.resolve())
        except ValueError:
            raise HTTPException(status_code=404)  # intento de path traversal

        if full_path and requested.is_file():
            # media_type explícito en vez de dejar que FileResponse lo
            # adivine implícitamente -- determinista y fácil de probar
            # (ver test_sw_js_se_sirve_con_content_type_javascript). Nota de
            # la fase Tailscale Funnel (2026-08-06): `curl -I`/`-sI` usa HEAD,
            # que esta ruta no soporta (405, cuerpo JSON del error genérico
            # de FastAPI) -- eso, no un problema real de content-type, es lo
            # que parecía "application/json para cualquier archivo" al
            # diagnosticar con `-I`. Con GET real (navegador, `curl` sin
            # `-I`) el content-type siempre fue correcto, con o sin este
            # cambio -- confirmado antes de fijarlo aquí.
            media_type = mimetypes.guess_type(str(requested))[0] or "application/octet-stream"
            return FileResponse(requested, media_type=media_type, headers=dict(_NO_CACHE_HEADERS))

        # Ruta de React Router (o "/") -- fallback SPA.
        return FileResponse(index_path, headers=dict(_NO_CACHE_HEADERS))
