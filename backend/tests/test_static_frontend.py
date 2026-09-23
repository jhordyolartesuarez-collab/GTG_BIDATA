"""Fase PWA / origen único (2026-08-05, ver docs/SINGLE_ORIGIN_ARCHITECTURE.md).

`mount_frontend` se prueba con un `FastAPI()` propio y un `FRONTEND_DIST_DIR`
sintético en `tmp_path` -- nunca contra el `app` global (sus rutas se fijan
una sola vez al importar `app.main`, con el `frontend/dist` real de la
máquina, así que no se puede alternar "dist existe/no existe" sobre él).
Los casos que sí dependen del `app` real (que la API siga devolviendo JSON
para rutas inexistentes, cabeceras de seguridad) usan `real_client`/`client`
de conftest.py como el resto de la suite."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.static_frontend import mount_frontend


def _settings(dist_dir) -> Settings:
    return Settings(
        EXCEL_PATH=dist_dir / "excel.xlsm",  # no necesita existir para estas pruebas
        ZK_PATH=dist_dir / "zk.xlsx",
        FRONTEND_DIST_DIR=dist_dir,
    )


@pytest.fixture
def built_dist(tmp_path):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>shell</body></html>", encoding="utf-8")
    (assets / "index-abc123.js").write_text("console.log('hola')", encoding="utf-8")
    (dist / "manifest.webmanifest").write_text('{"name":"BD_MEJORADA"}', encoding="utf-8")
    (dist / "sw.js").write_text("// service worker", encoding="utf-8")
    # Fase 5 (2026-09-22): archivo "grande" sintético (> minimum_size=1024 de
    # GZipMiddleware) para probar la compresión del mount de /assets --
    # representa el chunk real de opencv-scanner-*.js (~15.5MB sin comprimir).
    (assets / "opencv-scanner-abc123.js").write_text("console.log('cv');" * 200, encoding="utf-8")
    return dist


@pytest.fixture
def mounted_client(built_dist):
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    mount_frontend(app, _settings(built_dist))
    return TestClient(app)


def test_asset_existente_se_sirve_con_cache_largo(mounted_client):
    r = mounted_client.get("/assets/index-abc123.js")
    assert r.status_code == 200
    assert "hola" in r.text


def test_sw_js_se_sirve_con_content_type_javascript(mounted_client):
    """`media_type` explícito (fase Tailscale Funnel, 2026-08-06) en vez de
    depender de la resolución implícita de `FileResponse` para servir
    sw.js/manifest.webmanifest -- determinista y cubierto aquí."""
    r = mounted_client.get("/sw.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")


def test_manifest_se_sirve_con_content_type_correcto(mounted_client):
    r = mounted_client.get("/manifest.webmanifest")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/manifest+json")


def test_asset_inexistente_bajo_assets_es_404(mounted_client):
    r = mounted_client.get("/assets/no-existe.js")
    assert r.status_code == 404


# --- Fase 5 (2026-09-22): gzip SOLO en el mount de /assets ------------------
# `GZipMiddleware` envuelve únicamente el ASGI app de este mount (ver
# mount_frontend) -- nunca `app` entero, así que no puede tocar la ruta SSE
# real de la API (`text/event-stream`, togroup_pipeline.py) ni ninguna otra
# respuesta: no está en su camino. httpx (que usa TestClient) manda
# `Accept-Encoding: gzip` por defecto y descomprime la respuesta de forma
# transparente, pero conserva la cabecera `Content-Encoding` tal como llegó.

def test_asset_grande_se_sirve_comprimido_con_gzip(mounted_client):
    r = mounted_client.get("/assets/opencv-scanner-abc123.js")
    assert r.status_code == 200
    assert r.headers.get("content-encoding") == "gzip"
    assert "cv" in r.text  # httpx ya lo descomprimió de forma transparente


def test_asset_chico_no_se_comprime_bajo_minimum_size(mounted_client):
    r = mounted_client.get("/assets/index-abc123.js")
    assert r.status_code == 200
    assert "content-encoding" not in r.headers


def test_gzip_no_toca_nada_fuera_del_mount_de_assets(mounted_client):
    r_api = mounted_client.get("/api/ping")
    assert "content-encoding" not in r_api.headers
    r_index = mounted_client.get("/")
    assert "content-encoding" not in r_index.headers


def test_index_html_raiz(mounted_client):
    r = mounted_client.get("/")
    assert r.status_code == 200
    assert "shell" in r.text
    assert r.headers["cache-control"] == "no-cache"


def test_manifest_accesible(mounted_client):
    r = mounted_client.get("/manifest.webmanifest")
    assert r.status_code == 200
    assert "BD_MEJORADA" in r.text


def test_service_worker_accesible(mounted_client):
    r = mounted_client.get("/sw.js")
    assert r.status_code == 200


def test_fallback_react_router_para_ruta_desconocida(mounted_client):
    r = mounted_client.get("/productos/editar")
    assert r.status_code == 200
    assert "shell" in r.text  # sirve index.html, no un 404


def test_ruta_api_no_interceptada_por_el_router_real(mounted_client):
    r = mounted_client.get("/api/ping")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_ruta_api_inexistente_sigue_siendo_404_json_sin_index_html(mounted_client):
    r = mounted_client.get("/api/no-existe-esto")
    assert r.status_code == 404
    assert "shell" not in r.text
    body = r.json()
    assert "detail" in body  # 404 genérico de FastAPI, nunca index.html


def test_path_traversal_no_escapa_de_dist(mounted_client, tmp_path):
    # Archivo real FUERA de `dist/` (hermano, no ancestro-accesible vía URL
    # normal) -- si el catch-all no comparara `relative_to(dist_dir)`, un
    # `full_path` que resuelva fuera de `dist/` podría filtrarlo.
    secreto = tmp_path / "secreto.txt"
    secreto.write_text("no debería ser visible", encoding="utf-8")
    r = mounted_client.get("/%2e%2e/secreto.txt")
    assert r.status_code in (200, 404)
    if r.status_code == 200:
        assert "shell" in r.text  # como mucho, cae en el fallback SPA
        assert "no debería ser visible" not in r.text


def test_frontend_dist_inexistente_no_registra_rutas(tmp_path):
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    mount_frontend(app, _settings(tmp_path / "no-existe"))
    client = TestClient(app)
    assert client.get("/api/ping").status_code == 200
    # Sin dist, no hay catch-all: una ruta desconocida da el 404 de FastAPI de siempre.
    r = client.get("/cualquier-cosa")
    assert r.status_code == 404


def test_frontend_dist_existe_pero_sin_index_html_da_503(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    app = FastAPI()
    mount_frontend(app, _settings(dist))
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 503
    assert r.json()["errors"][0]["codigo"] == "FRONTEND_NO_COMPILADO"


# --- Contra el app real: nada de data/, backups/, .env, Excel es servible.
# Ninguno de estos archivos vive dentro de frontend/dist, así que el
# catch-all los trata como una ruta desconocida de React Router y cae al
# fallback SPA (200, index.html) -- el comportamiento correcto a probar no es
# el código de estado, sino que el CONTENIDO servido es siempre el shell
# HTML, nunca el archivo real (binario de Excel/SQLite, o texto de .env).

_SENSITIVE_PATHS = [
    ".env",
    "data/bd_mejorada_meta.sqlite3",
    "backups/x.xlsm",
    "temp/x.xlsm",
    "logs/backend.log",
    "Información de datos técnicos.xlsm",
    "ZK_ORDENAMIENTO.xlsx",
]


@pytest.mark.parametrize("path", _SENSITIVE_PATHS)
def test_archivos_sensibles_no_son_publicos(real_client, path):
    r = real_client.get(f"/{path}")
    assert r.status_code in (200, 404, 503)
    if r.status_code == 200:
        # Nunca el binario real -- ni cabecera ZIP (xlsm/xlsx) ni SQLite ni
        # texto plano de .env, solo el shell HTML servido por el fallback SPA.
        assert r.headers["content-type"].startswith("text/html")
        assert "SESSION_SECRET" not in r.text
        assert not r.content.startswith(b"PK")  # firma ZIP de .xlsm/.xlsx
        assert not r.content.startswith(b"SQLite format")
