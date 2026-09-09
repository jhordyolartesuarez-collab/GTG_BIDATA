"""Procesamiento de fondo de imágenes (sección 6-8 del encargo, fase
2026-08-29). Dos capas:

- `classify`/`process` (núcleo puro, sin E/S) contra imágenes SINTÉTICAS
  generadas con Pillow -- nunca contra el repositorio real.
- El endpoint HTTP, contra carpetas de imagen y base auxiliar SQLite en
  `tmp_path` (nunca las reales), verificando que el original nunca se
  modifica, que el derivado nunca se escribe sobre las carpetas de origen,
  y que la ficha solo llega a servir una variante APROBADA explícitamente.
"""
from __future__ import annotations

import io
import random

import pytest
from PIL import Image

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import image_background_service as svc
from app.services import image_service


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _imagen_alpha_real(size: int = 80) -> bytes:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = img.load()
    r = size * 0.35
    for x in range(size):
        for y in range(size):
            if (x - size / 2) ** 2 + (y - size / 2) ** 2 < r * r:
                px[x, y] = (200, 60, 60, 255)
    return _png(img)


def _imagen_fondo_uniforme(size: int = 80) -> bytes:
    img = Image.new("RGB", (size, size), (250, 250, 250))
    px = img.load()
    for x in range(size // 4, 3 * size // 4):
        for y in range(size // 4, 3 * size // 4):
            px[x, y] = (30, 90, 160)
    return _png(img)


def _imagen_checkerboard(size: int = 96, tile: int = 8) -> bytes:
    img = Image.new("RGB", (size, size), (255, 255, 255))
    px = img.load()
    for x in range(size):
        for y in range(size):
            px[x, y] = (240, 240, 240) if ((x // tile) + (y // tile)) % 2 == 0 else (200, 200, 200)
    for x in range(size // 3, 2 * size // 3):
        for y in range(size // 3, 2 * size // 3):
            px[x, y] = (20, 130, 40)
    return _png(img)


def _imagen_compleja(size: int = 80, seed: int = 1) -> bytes:
    rnd = random.Random(seed)
    img = Image.new("RGB", (size, size))
    px = img.load()
    for x in range(size):
        for y in range(size):
            px[x, y] = (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256))
    return _png(img)


# ---------------------------------------------------------------------------
# Núcleo puro: classify() / process()
# ---------------------------------------------------------------------------

class TestClassify:
    def test_alpha_real_se_clasifica_ok_y_no_genera_derivado(self):
        data = _imagen_alpha_real()
        assert svc.classify(data) == "ALPHA_TRANSPARENCY_OK"
        derivado, metodo = svc.process(data, "ALPHA_TRANSPARENCY_OK")
        assert derivado is None
        assert metodo == "NINGUNO"

    def test_fondo_uniforme_se_clasifica_y_el_derivado_tiene_alfa_real(self):
        data = _imagen_fondo_uniforme()
        assert svc.classify(data) == "UNIFORM_BACKGROUND"
        derivado, metodo = svc.process(data, "UNIFORM_BACKGROUND")
        assert derivado is not None
        assert metodo == "FLOOD_FILL_UNIFORME"
        resultado = Image.open(io.BytesIO(derivado)).convert("RGBA")
        assert resultado.getpixel((0, 0))[3] == 0  # esquina: fondo -> transparente
        cx = resultado.size[0] // 2
        assert resultado.getpixel((cx, cx))[3] == 255  # centro: producto -> intacto

    def test_checkerboard_se_detecta_y_se_remueve(self):
        data = _imagen_checkerboard()
        assert svc.classify(data) == "CHECKERBOARD_EMBEDDED"
        derivado, metodo = svc.process(data, "CHECKERBOARD_EMBEDDED")
        assert derivado is not None
        assert metodo == "CHECKERBOARD_TILE"
        resultado = Image.open(io.BytesIO(derivado)).convert("RGBA")
        assert resultado.getpixel((0, 0))[3] == 0
        cx = resultado.size[0] // 2
        assert resultado.getpixel((cx, cx))[3] == 255

    def test_fondo_complejo_no_genera_derivado_nunca_finge_eliminacion(self):
        data = _imagen_compleja()
        clasificacion = svc.classify(data)
        assert clasificacion == "COMPLEX_BACKGROUND"
        derivado, metodo = svc.process(data, clasificacion)
        assert derivado is None
        assert metodo == "NINGUNO"

    def test_bytes_no_decodificables_son_indeterminate(self):
        assert svc.classify(b"esto no es un PNG ni un JPG") == "INDETERMINATE"
        derivado, metodo = svc.process(b"no es una imagen", "INDETERMINATE")
        assert derivado is None
        assert metodo == "NINGUNO"

    def test_imagen_no_se_recorta_el_producto_sigue_completo(self):
        """El objeto (centro) nunca pierde píxeles -- solo el fondo alcanzable
        desde el borde se vuelve transparente (sección 6, regla 10)."""
        data = _imagen_fondo_uniforme(size=60)
        derivado, _m = svc.process(data, "UNIFORM_BACKGROUND")
        original_rgb = Image.open(io.BytesIO(data)).convert("RGB")
        resultado = Image.open(io.BytesIO(derivado)).convert("RGBA")
        # Cuenta píxeles opacos (parte del producto): deben coincidir con el
        # tamaño real del cuadrado central dibujado en el fixture (30x30).
        opacos = sum(
            1
            for x in range(resultado.size[0])
            for y in range(resultado.size[1])
            if resultado.getpixel((x, y))[3] == 255
        )
        assert opacos == 30 * 30
        # Y su color no cambió.
        cx = resultado.size[0] // 2
        assert resultado.getpixel((cx, cx))[:3] == original_rgb.getpixel((cx, cx))


# ---------------------------------------------------------------------------
# Endpoint HTTP
# ---------------------------------------------------------------------------

@pytest.fixture
def image_dirs(tmp_path):
    safari = tmp_path / "safari"
    autopartes = tmp_path / "autopartes"
    safari.mkdir()
    autopartes.mkdir()
    return safari, autopartes


@pytest.fixture
def bg_settings(tmp_path, image_dirs):
    safari, autopartes = image_dirs
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    return Settings(
        EXCEL_PATH=excel,
        ZK_PATH=zk,
        PRODUCT_IMAGES_SAFARI_DIR=safari,
        PRODUCT_IMAGES_AUTOPARTES_DIR=autopartes,
        META_DB_PATH=tmp_path / "meta.sqlite3",
        PRODUCT_IMAGE_DERIVED_DIR=tmp_path / "image_derivatives",
    )


@pytest.fixture
def bg_client(bg_settings):
    from fastapi.testclient import TestClient

    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    previous_device = fastapi_app.dependency_overrides.get(verify_device)
    fastapi_app.dependency_overrides[get_settings] = lambda: bg_settings
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "test-suite", "role": "ADMINISTRADOR"}
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    image_service.invalidate_cache()
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc
    tc.close()
    image_service.invalidate_cache()
    for dependencia, anterior in (
        (get_settings, previous_settings),
        (get_current_user, previous_user),
        (verify_device, previous_device),
    ):
        if anterior is not None:
            fastapi_app.dependency_overrides[dependencia] = anterior
        else:
            fastapi_app.dependency_overrides.pop(dependencia, None)


def test_analyze_clasifica_y_registra_pendiente_de_revision(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    r = bg_client.post("/api/products/24928/image/background/analyze")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["clasificacion"] == "UNIFORM_BACKGROUND"
    assert data["metodo"] == "FLOOD_FILL_UNIFORME"
    assert data["tiene_derivado"] is True
    assert data["estado_revision"] == "PENDIENTE_REVISION"


def test_el_original_nunca_se_modifica(image_dirs, bg_client):
    safari, _ = image_dirs
    original_bytes = _imagen_fondo_uniforme()
    path = safari / "24928.png"
    path.write_bytes(original_bytes)
    bg_client.post("/api/products/24928/image/background/analyze")
    assert path.read_bytes() == original_bytes


def test_el_derivado_nunca_se_escribe_en_las_carpetas_de_origen(image_dirs, bg_settings, bg_client):
    safari, autopartes = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    bg_client.post("/api/products/24928/image/background/analyze")
    assert list(safari.glob("*")) == [safari / "24928.png"]
    assert list(autopartes.glob("*")) == []
    assert bg_settings.PRODUCT_IMAGE_DERIVED_DIR.exists()


def test_reanalizar_sin_cambios_reutiliza_el_registro_no_reprocesa(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    r1 = bg_client.post("/api/products/24928/image/background/analyze").json()["data"]
    r2 = bg_client.post("/api/products/24928/image/background/analyze").json()["data"]
    assert r1["hash_derivado_corto"] == r2["hash_derivado_corto"]
    assert r1["creado_at"] == r2["creado_at"]  # misma fila, no una nueva


def test_force_regenera_aunque_el_original_no_cambio(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    bg_client.post("/api/products/24928/image/background/analyze")
    r2 = bg_client.post("/api/products/24928/image/background/analyze?force=true").json()["data"]
    assert r2["clasificacion"] == "UNIFORM_BACKGROUND"  # se reprocesó (no falló), aunque el resultado sea el mismo


def test_cambio_de_original_invalida_el_derivado_anterior(image_dirs, bg_client):
    safari, _ = image_dirs
    path = safari / "24928.png"
    path.write_bytes(_imagen_fondo_uniforme())
    r1 = bg_client.post("/api/products/24928/image/background/analyze").json()["data"]

    image_service.invalidate_cache()
    path.write_bytes(_imagen_checkerboard())
    r2 = bg_client.post("/api/products/24928/image/background/analyze").json()["data"]

    assert r1["hash_original_corto"] != r2["hash_original_corto"]
    assert r2["clasificacion"] == "CHECKERBOARD_EMBEDDED"
    assert r2["estado_revision"] == "PENDIENTE_REVISION"  # el nuevo análisis vuelve a pedir revisión


def test_variant_derived_da_404_hasta_que_se_aprueba(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    bg_client.post("/api/products/24928/image/background/analyze")

    pendiente = bg_client.get("/api/products/24928/image?variant=derived")
    assert pendiente.status_code == 404
    assert pendiente.json()["errors"][0]["codigo"] == "IMAGEN_DERIVADA_NO_DISPONIBLE"

    bg_client.post("/api/products/24928/image/background/decision", json={"decision": "APROBADA"})
    aprobada = bg_client.get("/api/products/24928/image?variant=derived")
    assert aprobada.status_code == 200
    assert aprobada.headers["content-type"] == "image/png"


def test_variant_derived_preview_sirve_el_candidato_sin_aprobar(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    bg_client.post("/api/products/24928/image/background/analyze")
    r = bg_client.get("/api/products/24928/image?variant=derived_preview")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"


def test_variant_original_sigue_sirviendo_el_original_sin_cambios(image_dirs, bg_client):
    safari, _ = image_dirs
    data = _imagen_fondo_uniforme()
    (safari / "24928.png").write_bytes(data)
    r = bg_client.get("/api/products/24928/image?variant=original")
    assert r.status_code == 200
    assert r.content == data


def test_decision_sin_analisis_previo_da_404(bg_client):
    r = bg_client.post("/api/products/24928/image/background/decision", json={"decision": "APROBADA"})
    assert r.status_code == 404


def test_decision_rechaza_valores_desconocidos(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    bg_client.post("/api/products/24928/image/background/analyze")
    r = bg_client.post("/api/products/24928/image/background/decision", json={"decision": "FORZAR"})
    assert r.status_code == 422  # nunca "forzar"/"ignorar" -- ni siquiera como valor válido del cuerpo


def test_rechazada_nunca_se_sirve_como_derived(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    bg_client.post("/api/products/24928/image/background/analyze")
    bg_client.post("/api/products/24928/image/background/decision", json={"decision": "RECHAZADA"})
    r = bg_client.get("/api/products/24928/image?variant=derived")
    assert r.status_code == 404


def test_usar_original_tampoco_se_sirve_como_derived(image_dirs, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    bg_client.post("/api/products/24928/image/background/analyze")
    bg_client.post("/api/products/24928/image/background/decision", json={"decision": "USAR_ORIGINAL"})
    r = bg_client.get("/api/products/24928/image?variant=derived")
    assert r.status_code == 404


def test_sku_invalido_se_rechaza_antes_de_tocar_disco(bg_client):
    # Igual que test_sku_con_path_traversal_devuelve_400 en
    # test_products_image_api.py: según cómo el router matchee la ruta con
    # "/" codificado, puede llegar como 400 (SKU_INVALIDO), 404 (no matcheó
    # ningún path) o 405 (matcheó un GET, no un POST) -- nunca 200.
    r = bg_client.post("/api/products/..%2F..%2Fetc/image/background/analyze")
    assert r.status_code in (400, 404, 405)
    r2 = bg_client.get("/api/products/24928.png/image/background")
    assert r2.status_code == 400
    assert r2.json()["errors"][0]["codigo"] == "SKU_INVALIDO"


def test_respuesta_nunca_incluye_ruta_fisica(image_dirs, bg_settings, bg_client):
    safari, _ = image_dirs
    (safari / "24928.png").write_bytes(_imagen_fondo_uniforme())
    r = bg_client.post("/api/products/24928/image/background/analyze")
    cuerpo = r.text
    assert str(safari) not in cuerpo
    assert str(bg_settings.PRODUCT_IMAGE_DERIVED_DIR) not in cuerpo
    assert "\\" not in cuerpo or "hash_derivado_corto" not in cuerpo  # sin fragmentos de ruta Windows


def test_status_sin_analisis_previo_no_falla(bg_client):
    r = bg_client.get("/api/products/000000/image/background")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["tiene_derivado"] is False
    assert data["clasificacion"] == "INDETERMINATE"


def test_endpoints_exigen_sesion_de_administrador(image_dirs, bg_settings):
    """Igual que el resto de /api/products -- sin sesión, 401/403, nunca 200."""
    from fastapi.testclient import TestClient

    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    fastapi_app.dependency_overrides[get_settings] = lambda: bg_settings
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    try:
        r = tc.post("/api/products/24928/image/background/analyze")
        assert r.status_code in (401, 403)
    finally:
        tc.close()
        if previous_settings is not None:
            fastapi_app.dependency_overrides[get_settings] = previous_settings
        else:
            fastapi_app.dependency_overrides.pop(get_settings, None)
        if previous_user is not None:
            fastapi_app.dependency_overrides[get_current_user] = previous_user
        else:
            fastapi_app.dependency_overrides.pop(get_current_user, None)


def test_endpoints_exigen_sesion_no_deja_la_app_sin_override_de_autenticacion(image_dirs, bg_settings):
    """REGRESIÓN: esta prueba retiraba `get_current_user` de
    `dependency_overrides` para simular "sin sesión", y su `finally`
    original solo restauraba `get_settings` -- nunca `get_current_user`.
    Como `client` (conftest.py) es session-scoped, esa fuga dejaba a
    CUALQUIER prueba que corriera después, en cualquier otro archivo, con la
    sesión de administrador simulada borrada (confirmado end-to-end: hacía
    fallar `test_listing_api.py` entero al correr la suite completa en orden
    alfabético). Se fija un override antes de invocar la prueba real y se
    confirma que sigue en pie después.

    Esta prueba en sí misma repitió la fuga que corrige (irónicamente): su
    primera versión hacía `pop()` incondicional en el `finally` en vez de
    restaurar lo que hubiera antes -- eso borraba el override REAL de
    sesión de la fixture `client` (session-scoped) para el resto de la
    suite. Corregido guardando y restaurando `previo`, igual que exige la
    prueba que esta verifica."""
    previo = fastapi_app.dependency_overrides.get(get_current_user)
    fastapi_app.dependency_overrides[get_current_user] = lambda: {
        "username": "test-suite", "role": "ADMINISTRADOR",
    }
    try:
        test_endpoints_exigen_sesion_de_administrador(image_dirs, bg_settings)
        assert fastapi_app.dependency_overrides.get(get_current_user) is not None, (
            "el override de autenticación desapareció -- la fuga volvió"
        )
    finally:
        if previo is not None:
            fastapi_app.dependency_overrides[get_current_user] = previo
        else:
            fastapi_app.dependency_overrides.pop(get_current_user, None)
