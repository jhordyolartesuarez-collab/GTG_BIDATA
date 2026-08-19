"""Pruebas de GET /api/products/{sku}/image y /image/status -- sección 38 del
encargo. Siempre contra carpetas sintéticas en tmp_path (nunca los
repositorios reales de OneDrive) y con Settings aislado (nunca el Excel real)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import image_service

PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20


@pytest.fixture
def image_dirs(tmp_path):
    safari = tmp_path / "safari"
    autopartes = tmp_path / "autopartes"
    safari.mkdir()
    autopartes.mkdir()
    (safari / "_backup_originales").mkdir()
    return safari, autopartes


@pytest.fixture
def image_api_settings(tmp_path, image_dirs):
    safari, autopartes = image_dirs
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    return Settings(
        EXCEL_PATH=excel, ZK_PATH=zk,
        PRODUCT_IMAGES_SAFARI_DIR=safari, PRODUCT_IMAGES_AUTOPARTES_DIR=autopartes,
    )


@pytest.fixture
def image_client(image_api_settings):
    """Cliente con usuario administrador simulado (igual que la fixture
    `client` global) pero apuntando a las carpetas de imagen SINTÉTICAS de
    esta prueba, nunca a las reales configuradas en .env."""
    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    fastapi_app.dependency_overrides[get_settings] = lambda: image_api_settings
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "test-suite", "role": "ADMINISTRADOR"}
    image_service.invalidate_cache()
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc
    tc.close()
    image_service.invalidate_cache()
    if previous_settings is not None:
        fastapi_app.dependency_overrides[get_settings] = previous_settings
    else:
        fastapi_app.dependency_overrides.pop(get_settings, None)
    if previous_user is not None:
        fastapi_app.dependency_overrides[get_current_user] = previous_user
    else:
        fastapi_app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def image_real_client(image_api_settings):
    """Cliente SIN sobreescritura de autenticación -- para probar que la
    imagen exige sesión de administrador igual que el resto de la API."""
    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    fastapi_app.dependency_overrides[get_settings] = lambda: image_api_settings
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    image_service.invalidate_cache()
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc
    tc.close()
    if previous_settings is not None:
        fastapi_app.dependency_overrides[get_settings] = previous_settings
    else:
        fastapi_app.dependency_overrides.pop(get_settings, None)
    if previous_user is not None:
        fastapi_app.dependency_overrides[get_current_user] = previous_user


def test_imagen_encontrada_devuelve_bytes_y_content_type(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    r = image_client.get("/api/products/24928/image")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content == PNG_MAGIC


def test_imagen_ausente_devuelve_404_estructurado(image_client):
    r = image_client.get("/api/products/000000/image")
    assert r.status_code == 404
    body = r.json()
    assert body["success"] is False
    assert body["errors"][0]["codigo"] == "IMAGEN_NO_ENCONTRADA"


def test_imagen_vacia_devuelve_404(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "1111.png").write_bytes(b"")
    r = image_client.get("/api/products/1111/image")
    assert r.status_code == 404


def test_sku_con_path_traversal_devuelve_400(image_client):
    r = image_client.get("/api/products/..%2F..%2Fetc/image")
    assert r.status_code in (400, 404)  # 404 si el router no matchea la ruta con "/" codificado; 400 si sí matchea
    if r.status_code == 400:
        assert r.json()["errors"][0]["codigo"] == "SKU_INVALIDO"


def test_sku_con_caracteres_invalidos_devuelve_400(image_client):
    r = image_client.get("/api/products/24928.png/image")
    assert r.status_code == 400
    assert r.json()["errors"][0]["codigo"] == "SKU_INVALIDO"


def test_status_endpoint_siempre_200_incluso_sin_imagen(image_client):
    r = image_client.get("/api/products/000000/image/status")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["status"] == "NO_ENCONTRADA"
    assert data["sku"] == "000000"


def test_status_endpoint_reporta_encontrada(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    r = image_client.get("/api/products/24928/image/status")
    data = r.json()["data"]
    assert data["status"] == "ENCONTRADA"
    assert data["content_type"] == "image/png"
    assert data["size_bytes"] == len(PNG_MAGIC)


def test_status_nunca_revela_ruta_local(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    r = image_client.get("/api/products/24928/image/status")
    raw = r.text
    assert str(safari) not in raw
    assert "OneDrive" not in raw
    assert "Intel" not in raw
    assert "_backup_originales" not in raw


def test_imagen_binaria_nunca_revela_ruta_local_en_headers(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    r = image_client.get("/api/products/24928/image")
    headers_raw = str(r.headers)
    assert str(safari) not in headers_raw
    assert "OneDrive" not in headers_raw


def test_preferencia_autopartes_via_query_param(image_dirs, image_client):
    safari, autopartes = image_dirs
    (safari / "3333.png").write_bytes(PNG_MAGIC)
    (autopartes / "3333.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x01" * 20)  # contenido distinto para distinguir
    r = image_client.get("/api/products/3333/image?l_negocio=AUTOPARTES")
    assert r.status_code == 200
    assert r.content == b"\x89PNG\r\n\x1a\n" + b"\x01" * 20


def test_etag_presente_y_soporta_304(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    r1 = image_client.get("/api/products/24928/image")
    etag = r1.headers.get("etag")
    assert etag
    r2 = image_client.get("/api/products/24928/image", headers={"if-none-match": etag})
    assert r2.status_code == 304


def test_cache_control_presente(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    r = image_client.get("/api/products/24928/image")
    assert "max-age" in r.headers.get("cache-control", "")


def test_sin_sesion_requiere_autenticacion(image_dirs, image_real_client):
    safari, _autopartes = image_dirs
    (safari / "24928.png").write_bytes(PNG_MAGIC)
    r = image_real_client.get("/api/products/24928/image")
    assert r.status_code == 401
    r2 = image_real_client.get("/api/products/24928/image/status")
    assert r2.status_code == 401


def test_no_existe_endpoint_de_listado_de_directorio(image_client):
    """No debe existir ninguna ruta que sirva un listado del directorio de
    imágenes -- solo la resolución puntual por SKU."""
    r = image_client.get("/api/products/image")
    assert r.status_code in (404, 422)
    r2 = image_client.get("/api/products//image")
    assert r2.status_code in (404, 422)


def test_extension_no_admitida_es_ilegible(image_dirs, image_client):
    safari, _autopartes = image_dirs
    (safari / "7000.gif").write_bytes(b"GIF89a")
    r = image_client.get("/api/products/7000/image")
    assert r.status_code == 404
