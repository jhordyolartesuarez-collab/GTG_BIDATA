"""Tanda A (2026-09-24): rol CONTROL_CALIDAD. Solo fotos-fuentes (`POST`
incluido) y los GET de la ficha en lectura; todo lo demás -- guardado,
Copilot/TOGroup, exportar, ACTUALIZAR DATA, conciliación, dispositivos y
cualquier escritura de products -- debe seguir dando 403, igual que para
cualquier rol que no sea ADMINISTRADOR (ver test_authorization.py).

Usa `real_client` (sin sobreescritura de auth) + `get_current_user`/
`verify_device` sobreescritos a mano, mismo patrón que
`test_rol_no_administrador_es_403`. `META_DB_PATH` se aísla en `tmp_path`
para no tocar la base auxiliar real (regla del encargo); Excel/ZK siguen
siendo los reales -- solo lectura, igual que el resto de pruebas de esta
categoría.
"""
from __future__ import annotations

import re

import pytest

from app.api.deps import get_current_device_id, get_current_user, verify_device
from app.api.routes import products as products_routes
from app.core.config import get_settings
from app.main import app as fastapi_app

MODELO_REAL = "241208"
SKU_REAL = "24928"

# (método, ruta) que deben dar 403 para CONTROL_CALIDAD.
RUTAS_PROHIBIDAS = [
    ("POST", "/api/save/prepare"),
    ("GET", "/api/admin/togroup-pipeline/batches/ultimo"),
    ("GET", "/api/admin/copilot/status"),
    ("GET", "/api/exports"),
    ("GET", "/api/actualizar-data/campos"),
    ("GET", "/api/admin/reconciliation/pending"),
    ("GET", "/api/devices"),
    ("POST", "/api/products/search-bulk"),  # el único POST de products, sigue admin-only
]

# (método, ruta) que deben responder (nunca 403) para CONTROL_CALIDAD.
RUTAS_PERMITIDAS = [
    ("GET", f"/api/fotos-fuentes/candado/{MODELO_REAL}"),
    ("GET", f"/api/fotos-fuentes/packing/P2026/1/pdf/{MODELO_REAL}/MAN"),  # descarga PDF (404 sin captura, nunca 403)
    # Informe de calidad (QC-B): packing inexistente -> error del dominio, nunca 403 (y falla rápido, sin dibujar nada).
    ("GET", "/api/fotos-fuentes/packing/P2026/9999999/informe"),
    ("GET", f"/api/products/by-model?modelo={MODELO_REAL}"),
    ("GET", f"/api/products/{SKU_REAL}/image/status"),
    ("GET", f"/api/products/{SKU_REAL}/image/background"),
    # Bug productivo Tanda 1 (2026-09-24): `listar` exigía require_admin
    # aunque el router ya exige calidad-o-admin -- 403 real en /buscar.
    ("GET", "/api/products?q=241208&q_campo=modelo"),
]


@pytest.fixture
def calidad_client(real_client, settings, tmp_path):
    """`real_client` con un usuario CONTROL_CALIDAD simulado (mismo patrón que
    `test_rol_no_administrador_es_403`) y `META_DB_PATH` aislado."""
    aislado = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    fastapi_app.dependency_overrides[get_current_user] = lambda: {
        "username": "calidad-test", "role": "CONTROL_CALIDAD",
    }
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    # fotos-fuentes es dueño de un candado POR DISPOSITIVO (get_current_device_id
    # hace su propia consulta de cookie, aparte de `verify_device`) -- sin esto
    # daría 403 DISPOSITIVO_NO_AUTORIZADO en vez de medir el rol, que es lo que
    # esta prueba quiere aislar.
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    fastapi_app.dependency_overrides[get_settings] = lambda: aislado
    yield real_client
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    fastapi_app.dependency_overrides.pop(verify_device, None)
    fastapi_app.dependency_overrides.pop(get_current_device_id, None)
    fastapi_app.dependency_overrides.pop(get_settings, None)


@pytest.mark.parametrize("method,path", RUTAS_PROHIBIDAS)
def test_control_calidad_recibe_403_fuera_de_su_alcance(calidad_client, method, path):
    r = calidad_client.request(method, path, json={} if method == "POST" else None)
    assert r.status_code == 403, f"{method} {path} debería dar 403 para CONTROL_CALIDAD, dio {r.status_code}"
    assert r.json()["errors"][0]["codigo"] == "ACCESO_DENEGADO"


@pytest.mark.parametrize("method,path", RUTAS_PERMITIDAS)
def test_control_calidad_no_recibe_403_en_fotos_fuentes_y_ficha(calidad_client, method, path):
    r = calidad_client.request(method, path)
    assert r.status_code != 403, f"{method} {path} no debería dar 403 para CONTROL_CALIDAD (dio 403: {r.text})"


def test_control_calidad_puede_dar_veredicto_de_calidad(calidad_client):
    """QC-A: el equipo de calidad es quien da el veredicto -- POST permitido.
    Se manda un cuerpo INVÁLIDO a propósito: la validación corre antes de
    resolver la captura, así que da 400 (no 403) sin crear ninguna carpeta en
    el BIGDATA real (esta fixture solo aísla META_DB_PATH)."""
    r = calidad_client.post(
        f"/api/fotos-fuentes/packing/{MODELO_REAL}/veredicto?prefijo=P2026&numero=1", json={"veredicto": ""},
    )
    assert r.status_code == 400, r.text
    assert r.json()["errors"][0]["codigo"] == "FOTO_FUENTE_INVALIDA"


def test_control_calidad_no_puede_forzar_liberar_candado_ajeno(calidad_client):
    """La excepción explícita del encargo: `forzar` (liberar el candado de
    OTRO dispositivo) queda solo para ADMINISTRADOR, aunque el resto de
    fotos-fuentes esté abierto a CONTROL_CALIDAD."""
    r = calidad_client.post(f"/api/fotos-fuentes/candado/{MODELO_REAL}/liberar?forzar=true")
    assert r.status_code == 403
    assert r.json()["errors"][0]["codigo"] == "ACCESO_DENEGADO"


def test_todas_las_rutas_de_products_exigen_al_menos_sesion(real_client):
    """Barrida fail-closed (revisión 2026-09-24): products.router se monta en
    main.py con `require_calidad_o_admin` a nivel de router precisamente para
    que una ruta nueva que alguien agregue a products.py sin pensar en el rol
    quede protegida IGUAL, nunca pública por descuido -- las rutas
    individuales que declaran `require_admin` son un endurecimiento sobre esa
    base, nunca la única barrera. Recorre `products.router.routes` en vez de
    una lista a mano: si mañana se agrega una ruta y esta prueba no cambia,
    la nueva ruta se mide igual. Sin sesión, TODAS deben dar 401 (la barrera
    de autenticación actúa antes que la de rol)."""
    for route in products_routes.router.routes:
        path = re.sub(r"\{[^}]+\}", "x", route.path)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            r = real_client.request(method, path, json={} if method == "POST" else None)
            assert r.status_code == 401, f"{method} {path} sin sesión debería dar 401, dio {r.status_code}"


def test_administrador_si_puede_forzar_liberar_candado_ajeno(client, tmp_path, settings):
    """Contraparte de la prueba anterior: para ADMINISTRADOR, `forzar` no
    debe dar 403 (puede seguir dando otro código si no hay candado que
    liberar -- lo que importa aquí es que el rol no sea el motivo)."""
    aislado = settings.model_copy(update={"META_DB_PATH": tmp_path / "meta.sqlite3"})
    previo_settings = fastapi_app.dependency_overrides.get(get_settings)
    previo_device = fastapi_app.dependency_overrides.get(get_current_device_id)
    fastapi_app.dependency_overrides[get_settings] = lambda: aislado
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest-device"
    try:
        r = client.post(f"/api/fotos-fuentes/candado/{MODELO_REAL}/liberar?forzar=true")
        assert r.status_code != 403
    finally:
        for dep, previo in ((get_settings, previo_settings), (get_current_device_id, previo_device)):
            if previo is not None:
                fastapi_app.dependency_overrides[dep] = previo
            else:
                fastapi_app.dependency_overrides.pop(dep, None)
