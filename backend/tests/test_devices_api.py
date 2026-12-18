"""Flujo HTTP real de autorización de dispositivos (fase 2026-08-13).

Usa un cliente SIN sobreescritura de autenticación: se ejercita el login
real, la cookie de dispositivo real y las barreras reales.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core import rate_limit
from app.core.config import get_settings
from app.main import app as fastapi_app
from app.services import auth_service, device_service, history_db

PASSWORD = "Clave-De-Prueba-Larga-1"
UA_CELULAR = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
UA_PC = "Mozilla/5.0 (Windows NT 10.0; Win64) AppleWebKit/537.36 Chrome/120 Safari/537.36"


@pytest.fixture
def entorno(settings, tmp_path):
    """Backend real con base aislada. Se guarda y restaura cualquier
    sobreescritura previa de `get_current_user` (patrón ya usado en
    conftest.py) para no contaminar otros archivos de prueba."""
    # El limitador de tasa es estado GLOBAL de proceso y funciona como debe:
    # sin reiniciarlo, las decenas de logins de este archivo agotarían su
    # cuota y las pruebas se estorbarían entre sí. No se debilita el límite,
    # se aísla (test_remote_security.py sigue verificando que el 429 ocurre).
    rate_limit.reset_all()

    db = tmp_path / "meta.sqlite3"
    aislado = settings.model_copy(update={
        "META_DB_PATH": db, "SESSION_SECRET": "pepper-de-prueba-api", "AUTH_ENABLED": True,
        "DEVICE_APPROVAL_REQUIRED": True,
    })
    with history_db.session(db) as conn:
        auth_service.create_user(conn, username=history_db.ADMIN_USERNAME, password=PASSWORD)

    # Se retiran AMBAS sobreescrituras de la fixture `client` (de alcance de
    # sesión): sin quitar también `verify_device`, la barrera de dispositivo
    # quedaría anulada y estas pruebas -- que existen justo para ejercitarla --
    # pasarían sin comprobar nada. Se restauran al terminar.
    previo_user = fastapi_app.dependency_overrides.pop(get_current_user, None)
    previo_device = fastapi_app.dependency_overrides.pop(verify_device, None)
    previo_settings = fastapi_app.dependency_overrides.get(get_settings)
    fastapi_app.dependency_overrides[get_settings] = lambda: aislado
    try:
        yield aislado
    finally:
        if previo_user is not None:
            fastapi_app.dependency_overrides[get_current_user] = previo_user
        if previo_device is not None:
            fastapi_app.dependency_overrides[verify_device] = previo_device
        if previo_settings is not None:
            fastapi_app.dependency_overrides[get_settings] = previo_settings
        else:
            fastapi_app.dependency_overrides.pop(get_settings, None)


def _cliente(ua=UA_CELULAR) -> TestClient:
    c = TestClient(fastapi_app, base_url="http://127.0.0.1")
    c.headers.update({"user-agent": ua})
    return c


def _login(cliente) -> "object":
    return cliente.post("/api/auth/login",
                        json={"username": history_db.ADMIN_USERNAME, "password": PASSWORD})


def _hacer_principal(entorno, cliente) -> str:
    """Alta inicial: solicitud + código local + canje. Es el único camino."""
    _login(cliente)   # deja la solicitud pendiente y la cookie de dispositivo
    with history_db.session(entorno.META_DB_PATH) as conn:
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=entorno)
    r = cliente.post("/api/auth/device-recovery", json={
        "username": history_db.ADMIN_USERNAME, "password": PASSWORD,
        "codigo": codigo, "nombre": "Celular principal",
    })
    assert r.status_code == 200, r.text
    return codigo


# --------------------------------------------------------------------------
# Login y barrera de dispositivo
# --------------------------------------------------------------------------

def test_credenciales_correctas_desde_dispositivo_nuevo_no_conceden_acceso(entorno):
    cliente = _cliente()
    r = _login(cliente)
    assert r.status_code == 403
    cuerpo = r.json()
    assert cuerpo["success"] is False
    assert cuerpo["errors"][0]["codigo"] == "DISPOSITIVO_NO_AUTORIZADO"
    # Es deliberadamente distinto de credenciales inválidas.
    assert cuerpo["errors"][0]["codigo"] != "CREDENCIALES_INVALIDAS"


def test_login_fallido_no_crea_solicitud_de_dispositivo(entorno):
    cliente = _cliente()
    r = cliente.post("/api/auth/login",
                     json={"username": history_db.ADMIN_USERNAME, "password": "clave-incorrecta"})
    assert r.status_code == 401
    with history_db.session(entorno.META_DB_PATH) as conn:
        assert device_service.listar(conn) == []


def test_una_sesion_pendiente_no_accede_a_endpoints_protegidos(entorno):
    cliente = _cliente()
    _login(cliente)   # queda pendiente
    for ruta in ("/api/auth/me", "/api/products?page=1&page_size=1", "/api/dashboard/complete"):
        r = cliente.get(ruta)
        assert r.status_code in (401, 403), f"{ruta} respondió {r.status_code}"


def test_tras_aprobar_el_dispositivo_el_login_funciona(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)

    otro = _cliente(UA_PC)
    assert _login(otro).status_code == 403   # pendiente

    listado = principal.get("/api/devices").json()["data"]
    pendiente = next(d for d in listado["dispositivos"] if d["estado"] == "PENDIENTE")
    assert principal.post(f"/api/devices/{pendiente['device_id']}/aprobar").status_code == 200

    assert _login(otro).status_code == 200
    assert otro.get("/api/auth/me").status_code == 200


def test_rechazar_no_habilita_el_dispositivo(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)

    otro = _cliente(UA_PC)
    _login(otro)
    pendiente = next(d for d in principal.get("/api/devices").json()["data"]["dispositivos"]
                     if d["estado"] == "PENDIENTE")
    assert principal.post(f"/api/devices/{pendiente['device_id']}/rechazar").status_code == 200
    assert _login(otro).status_code == 403


def test_revocar_invalida_la_sesion_de_inmediato(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)

    otro = _cliente(UA_PC)
    _login(otro)
    pendiente = next(d for d in principal.get("/api/devices").json()["data"]["dispositivos"]
                     if d["estado"] == "PENDIENTE")
    principal.post(f"/api/devices/{pendiente['device_id']}/aprobar")
    _login(otro)
    assert otro.get("/api/auth/me").status_code == 200

    principal.post(f"/api/devices/{pendiente['device_id']}/revocar")
    # La sesión seguía viva; la revocación debe cortarla en la siguiente petición.
    assert otro.get("/api/auth/me").status_code == 403


# --------------------------------------------------------------------------
# Quién puede administrar
# --------------------------------------------------------------------------

def test_solo_el_dispositivo_principal_puede_aprobar(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)

    otro = _cliente(UA_PC)
    _login(otro)
    pendiente = next(d for d in principal.get("/api/devices").json()["data"]["dispositivos"]
                     if d["estado"] == "PENDIENTE")
    principal.post(f"/api/devices/{pendiente['device_id']}/aprobar")
    _login(otro)

    # `otro` es el mismo usuario administrador y tiene sesión válida, pero NO
    # es el dispositivo principal.
    assert otro.get("/api/devices").status_code == 403
    tercero = _cliente("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) Safari/605")
    _login(tercero)
    otra_pendiente = next(d for d in principal.get("/api/devices").json()["data"]["dispositivos"]
                          if d["estado"] == "PENDIENTE")
    assert otro.post(f"/api/devices/{otra_pendiente['device_id']}/aprobar").status_code == 403


def test_administracion_de_dispositivos_requiere_sesion(entorno):
    anonimo = _cliente()
    assert anonimo.get("/api/devices").status_code in (401, 403)


# --------------------------------------------------------------------------
# Recuperación
# --------------------------------------------------------------------------

def test_recuperacion_exige_credenciales_ademas_del_codigo(entorno):
    cliente = _cliente()
    _login(cliente)
    with history_db.session(entorno.META_DB_PATH) as conn:
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=entorno)

    r = cliente.post("/api/auth/device-recovery", json={
        "username": history_db.ADMIN_USERNAME, "password": "clave-incorrecta", "codigo": codigo,
    })
    assert r.status_code == 401, "el código por sí solo no debe bastar"


def test_recuperacion_con_codigo_invalido_se_rechaza(entorno):
    cliente = _cliente()
    _login(cliente)
    r = cliente.post("/api/auth/device-recovery", json={
        "username": history_db.ADMIN_USERNAME, "password": PASSWORD, "codigo": "AAAA-BBBB-CCCC",
    })
    assert r.status_code >= 400
    assert r.json()["success"] is False


def test_recuperacion_sustituye_al_principal_anterior(entorno):
    viejo = _cliente()
    _hacer_principal(entorno, viejo)

    nuevo = _cliente(UA_PC)
    _login(nuevo)
    with history_db.session(entorno.META_DB_PATH) as conn:
        codigo = device_service.crear_codigo_recuperacion(
            conn, username=history_db.ADMIN_USERNAME, settings=entorno)
    r = nuevo.post("/api/auth/device-recovery", json={
        "username": history_db.ADMIN_USERNAME, "password": PASSWORD,
        "codigo": codigo, "nombre": "Celular nuevo",
    })
    assert r.status_code == 200

    # El nuevo administra; el viejo ya no.
    assert nuevo.get("/api/devices").status_code == 200
    assert viejo.get("/api/devices").status_code == 403


# --------------------------------------------------------------------------
# Información expuesta
# --------------------------------------------------------------------------

def test_el_listado_no_expone_ningun_token(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)
    cuerpo = principal.get("/api/devices").text
    assert "token" not in cuerpo.lower()

    datos = principal.get("/api/devices").json()["data"]
    for d in datos["dispositivos"]:
        assert set(d.keys()) == {
            "device_id", "nombre", "estado", "es_principal", "tipo", "navegador",
            "sistema_operativo", "ip", "solicitado_at", "resuelto_at", "resuelto_por",
            "expira_at", "ultimo_acceso_at", "es_este_dispositivo", "celular_de",
        }


def test_el_listado_marca_el_dispositivo_actual_y_cuenta_pendientes(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)
    _login(_cliente(UA_PC))

    datos = principal.get("/api/devices").json()["data"]
    assert datos["pendientes"] == 1
    assert datos["hay_principal"] is True
    actuales = [d for d in datos["dispositivos"] if d["es_este_dispositivo"]]
    assert len(actuales) == 1 and actuales[0]["es_principal"] is True


def test_eventos_de_auditoria_disponibles(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)
    mio = next(d for d in principal.get("/api/devices").json()["data"]["dispositivos"]
               if d["es_este_dispositivo"])
    eventos = principal.get(f"/api/devices/{mio['device_id']}/eventos").json()["data"]
    assert [e["evento"] for e in eventos] == ["SOLICITADO", "PRINCIPAL_ASIGNADO"]


def test_renombrar_dispositivo(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)
    mio = next(d for d in principal.get("/api/devices").json()["data"]["dispositivos"]
               if d["es_este_dispositivo"])
    r = principal.patch(f"/api/devices/{mio['device_id']}", json={"nombre": "Mi celular"})
    assert r.status_code == 200
    assert r.json()["data"]["nombre"] == "Mi celular"


def test_aprobar_dos_veces_devuelve_error_claro(entorno):
    principal = _cliente()
    _hacer_principal(entorno, principal)
    _login(_cliente(UA_PC))
    pendiente = next(d for d in principal.get("/api/devices").json()["data"]["dispositivos"]
                     if d["estado"] == "PENDIENTE")
    assert principal.post(f"/api/devices/{pendiente['device_id']}/aprobar").status_code == 200
    segunda = principal.post(f"/api/devices/{pendiente['device_id']}/aprobar")
    assert segunda.status_code == 400
    assert segunda.json()["errors"][0]["codigo"] == "OPERACION_DISPOSITIVO_INVALIDA"


def test_sin_aprobacion_obligatoria_el_primer_login_ya_entra(entorno):
    """Por defecto desde 2026-10-29: sin pasar por JOLARTE."""
    fastapi_app.dependency_overrides[get_settings] = lambda: entorno.model_copy(
        update={"DEVICE_APPROVAL_REQUIRED": False})
    cliente = _cliente(UA_PC)
    r = _login(cliente)
    assert r.status_code == 200, r.text
    assert cliente.get("/api/auth/me").status_code == 200
