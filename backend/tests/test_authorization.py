"""Categoría B (Etapa 6): protección de rutas. Usa `real_client` (SIN
sobreescritura de autenticación, ver conftest.py) contra el backend REAL
(Excel real, en modo lectura) para confirmar que cada endpoint sensible
exige sesión, y `client` (ya autenticado) para confirmar que SÍ responde
cuando hay sesión válida -- sin repetir las 340 pruebas de negocio ya
existentes, que ya cubren ese caso positivo indirectamente."""
from __future__ import annotations

from tests.conftest import login_con_dispositivo_autorizado

import pytest

from app.api.deps import get_current_user, verify_device
from app.main import app as fastapi_app
from app.services import auth_service, history_db

PUBLIC_ENDPOINTS = [
    ("GET", "/"),
    ("GET", "/api/auth/status"),
    ("GET", "/docs"),
    ("GET", "/openapi.json"),
    # Fase PWA (2026-08-05): monitor externo sin sesión (ver test_health_live_ready.py).
    ("GET", "/api/health/live"),
    ("GET", "/api/health/ready"),
]

PROTECTED_GET_ENDPOINTS = [
    "/api/health",
    "/api/metadata/workbook",
    "/api/products/by-model/241208",
    "/api/products/by-model?modelo=241208",
    "/api/products",
    "/api/products/facets",
    "/api/dashboard/summary",
    "/api/history/operations",
    "/api/status/technical",
    "/api/auth/me",
    "/api/products/24928/image/status",
    # Descarga del PDF de fuentes (visor de fotos-fuentes): GET protegido.
    "/api/fotos-fuentes/packing/P2026/1/pdf/AB-1/MAN",
    # Informe de calidad del packing (QC-B): GET protegido.
    "/api/fotos-fuentes/packing/P2026/1/informe",
]


@pytest.mark.parametrize("method,path", PUBLIC_ENDPOINTS)
def test_endpoints_publicos_no_requieren_sesion(real_client, method, path):
    r = real_client.request(method, path)
    assert r.status_code != 401, f"{method} {path} debería ser público (sin sesión) y devolvió 401"


@pytest.mark.parametrize("path", PROTECTED_GET_ENDPOINTS)
def test_endpoints_protegidos_sin_sesion_es_401(real_client, path):
    r = real_client.get(path)
    assert r.status_code == 401
    body = r.json()
    assert body["success"] is False
    assert body["errors"][0]["codigo"] == "NO_AUTENTICADO"


def test_preview_edit_sin_sesion_es_401(real_client):
    r = real_client.post("/api/audit/preview-edit", json={"texto_pegado": "Modelo\n241208"})
    assert r.status_code == 401


def test_save_prepare_sin_sesion_es_401(real_client):
    r = real_client.post("/api/save/prepare", json={"preview_id": "no-importa"})
    assert r.status_code == 401


def test_endpoints_protegidos_con_sesion_valida_responden(client):
    """`client` (conftest.py) ya simula un administrador autenticado --
    confirma explícitamente que la protección deja pasar una sesión válida
    para cada endpoint sensible (no solo lo infiere de las 340 pruebas de
    negocio, que ya lo ejercitan indirectamente)."""
    for path in PROTECTED_GET_ENDPOINTS:
        if path == "/api/auth/me":
            continue  # /me exige un usuario real de la base de auth, no el bypass de rol
        r = client.get(path)
        assert r.status_code != 401, f"GET {path} con sesión válida no debería dar 401"


def test_rol_no_administrador_es_403(real_client):
    """No existe hoy ningún rol distinto de ADMINISTRADOR en los datos
    reales -- se simula inyectando un usuario con otro rol directamente en
    `get_current_user` para confirmar que `require_admin` lo rechaza con 403
    (acceso denegado), no con 401 (no autenticado) -- son casos distintos:
    401 = sin sesión, 403 = con sesión pero sin permiso.

    La barrera de DISPOSITIVO (2026-08-13) se simula superada: se comprueba
    antes que el rol, así que sin neutralizarla esta prueba mediría esa otra
    barrera en vez del rol. Que el dispositivo se compruebe primero es
    deliberado -- ante un dispositivo no autorizado no se revela nada sobre la
    cuenta ni sus permisos."""
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "otro", "role": "LECTOR"}
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    try:
        r = real_client.get("/api/dashboard/summary")
        assert r.status_code == 403
        assert r.json()["errors"][0]["codigo"] == "ACCESO_DENEGADO"
    finally:
        fastapi_app.dependency_overrides.pop(get_current_user, None)
        fastapi_app.dependency_overrides.pop(verify_device, None)


def test_commit_deshabilitado_devuelve_503_incluso_autenticado(client, settings):
    """Estar autenticado NO basta: con el doble candado en false, `/commit`
    responde 503 igual. Los interruptores se fuerzan aquí en vez de leerse del
    `.env` real, que desde el despliegue productivo (2026-08-07) puede tenerlos
    habilitados."""
    from app.core.config import get_settings
    from app.main import app

    bloqueados = settings.model_copy(update={
        "WRITE_ENABLED": False, "ALLOW_ORIGINAL_REPLACEMENT": False,
    })
    previo = app.dependency_overrides.get(get_settings)
    app.dependency_overrides[get_settings] = lambda: bloqueados
    try:
        r = client.post("/api/save/commit", json={"preview_id": "no-existe", "usuario": "pytest"})
        assert r.status_code == 503
        assert r.json()["errors"][0]["codigo"] == "WRITE_DISABLED"
    finally:
        app.dependency_overrides.pop(get_settings, None)
        if previo is not None:
            app.dependency_overrides[get_settings] = previo


def test_commit_sin_sesion_es_401_antes_de_evaluar_los_interruptores(real_client):
    """La autenticación se evalúa ANTES que la configuración de escritura: sin
    sesión nunca se llega a saber si el guardado está habilitado."""
    r = real_client.post("/api/save/commit", json={"preview_id": "x", "usuario": "y"})
    assert r.status_code == 401


def test_login_real_seguido_de_me_y_dashboard_responde_200(real_data_auth_client):
    """Regresión del defecto reportado 2026-08-05: tras un login real (no el
    bypass de `client`), la MISMA sesión debe poder leer /api/auth/me y las
    cuatro rutas de dashboard sin 401. `client`/`test_authorization` arriba
    ya prueba "sesión válida -> no 401" pero con `get_current_user`
    sobreescrito -- nunca ejercita el flujo real de cookie de sesión que es
    justamente donde se manifestó el defecto."""
    client, settings = real_data_auth_client
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="qa-regresion", password="ClaveSegura123")

    login = login_con_dispositivo_autorizado(client, settings, "qa-regresion", "ClaveSegura123")
    assert login.status_code == 200
    assert any(c.name == settings.AUTH_COOKIE_NAME for c in client.cookies.jar)

    r_me = client.get("/api/auth/me")
    assert r_me.status_code == 200
    assert r_me.json()["data"]["username"] == "qa-regresion"

    for path in (
        "/api/dashboard/summary",
        "/api/dashboard/by-brand",
        "/api/dashboard/by-family",
        "/api/dashboard/by-business-line",
    ):
        r = client.get(path)
        assert r.status_code == 200, f"GET {path} tras login real devolvió {r.status_code}: {r.text}"
