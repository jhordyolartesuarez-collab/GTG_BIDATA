"""Cabeceras de seguridad (sección 20 del encargo de la fase PWA) --
app/core/security_headers.py, aplicado al `app` global real."""
from __future__ import annotations

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from app.core.security_headers import install_security_headers


def test_cabeceras_basicas_presentes_en_endpoint_publico(real_client):
    r = real_client.get("/api/auth/status")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert r.headers["permissions-policy"] == "camera=(self), microphone=(self), geolocation=()"
    assert r.headers["x-frame-options"] == "DENY"


def test_csp_presente_en_endpoint_de_api(real_client):
    r = real_client.get("/api/auth/status")
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    # 'wasm-unsafe-eval' (compilar el WebAssembly de OpenCV.js, fase 2) SÍ
    # tiene que estar -- lo que nunca debe aparecer es el token completo
    # 'unsafe-eval' (JS arbitrario), que 'wasm-unsafe-eval' NO es aunque lo
    # contenga como subcadena -- por eso se compara con las comillas.
    assert "'wasm-unsafe-eval'" in csp
    assert "'unsafe-eval'" not in csp
    assert "frame-ancestors 'none'" in csp


def _directiva(csp: str, nombre: str) -> str:
    return next(d.strip() for d in csp.split(";") if d.strip().startswith(nombre + " "))


def test_csp_permite_imagenes_blob_solo_en_img_src(real_client):
    """Incidente 2026-09-25: la cámara de fotos-fuentes y la cola de subida
    muestran las tomas con `URL.createObjectURL` (<img src="blob:...">), y con
    `img-src 'self' data:` el navegador las bloqueaba (ícono de imagen rota).
    `blob:` va SOLO en img-src -- ni scripts ni el resto de fuentes."""
    csp = real_client.get("/api/auth/status").headers["content-security-policy"]
    assert "blob:" in _directiva(csp, "img-src").split()
    for otra in ("default-src", "script-src", "style-src", "connect-src", "font-src"):
        assert "blob:" not in _directiva(csp, otra), otra


def test_csp_ausente_en_docs_por_excepcion_documentada(real_client):
    r = real_client.get("/docs")
    assert "content-security-policy" not in r.headers
    # El resto de las cabeceras sí aplica incluso a /docs.
    assert r.headers["x-content-type-options"] == "nosniff"


def test_api_json_sin_cache_por_defecto(real_client):
    r = real_client.get("/api/auth/status")
    assert r.headers["cache-control"] == "no-store"


def test_no_hay_hsts_en_http_local(real_client):
    r = real_client.get("/api/auth/status")
    assert "strict-transport-security" not in r.headers


# --- Fase 5 (2026-09-22): CSP propia del worker del escáner --------------
# App aislada (mismo patrón que test_static_frontend.py), sin depender de un
# frontend/dist real construido con el worker adentro -- `install_security_
# headers` matchea por PATRÓN de nombre, no por que el archivo exista de
# verdad, así que una ruta sintética alcanza para probar la lógica.

def _app_con_cabeceras():
    app = FastAPI()
    install_security_headers(app)

    @app.get("/assets/scanner-worker-abc123.js")
    def _worker():
        return Response(content="// worker", media_type="text/javascript")

    @app.get("/assets/opencv-scanner-abc123.js")
    def _opencv_chunk():
        return Response(content="// opencv", media_type="text/javascript")

    @app.get("/api/algo")
    def _algo():
        return {"ok": True}

    return TestClient(app)


def test_csp_del_worker_del_escaner_permite_unsafe_eval_encerrado_ahi():
    client = _app_con_cabeceras()
    r = client.get("/assets/scanner-worker-abc123.js")
    csp = r.headers["content-security-policy"]
    assert "'unsafe-eval'" in csp
    assert "'wasm-unsafe-eval'" in csp
    assert "default-src 'self'" in csp


def test_csp_fuera_del_worker_no_cambia():
    """Ni el resto de /assets/* (el chunk de opencv-scanner-*.js en sí,
    que también hace eval pero no puede -- por eso corre DENTRO del worker)
    ni la API llevan 'unsafe-eval'."""
    client = _app_con_cabeceras()

    r_opencv = client.get("/assets/opencv-scanner-abc123.js")
    csp_opencv = r_opencv.headers["content-security-policy"]
    assert "'unsafe-eval'" not in csp_opencv
    assert "'wasm-unsafe-eval'" in csp_opencv

    r_api = client.get("/api/algo")
    csp_api = r_api.headers["content-security-policy"]
    assert "'unsafe-eval'" not in csp_api
    assert "'wasm-unsafe-eval'" in csp_api
