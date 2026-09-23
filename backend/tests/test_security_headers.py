"""Cabeceras de seguridad (sección 20 del encargo de la fase PWA) --
app/core/security_headers.py, aplicado al `app` global real."""
from __future__ import annotations


def test_cabeceras_basicas_presentes_en_endpoint_publico(real_client):
    r = real_client.get("/api/auth/status")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert r.headers["permissions-policy"] == "camera=(self), microphone=(), geolocation=()"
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
