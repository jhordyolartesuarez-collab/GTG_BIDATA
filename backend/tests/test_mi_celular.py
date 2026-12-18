"""«Es mi celular»: login, cookies y base reales (aislada), sin sobreescribir la autenticación."""
from __future__ import annotations

import re

import pytest

from app.services import auth_service, history_db, notification_service
from tests.test_devices_api import PASSWORD, UA_CELULAR, UA_PC, _cliente, _hacer_principal, entorno  # noqa: F401

API = "/api/mi-celular"


@pytest.fixture
def escena(entorno, monkeypatch):  # noqa: F811
    entorno.DEVICE_APPROVAL_REQUIRED = False  # como en producción
    avisos = []
    monkeypatch.setattr(notification_service, "push_a_usuario", lambda _s, quien, *a, **k: avisos.append((quien, a)))
    with history_db.session(entorno.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="CALI", password=PASSWORD, role="MARKETING")
    return entorno, avisos


def _entrar(cliente, usuario="CALI", clave=PASSWORD):
    return cliente.post("/api/auth/login", json={"username": usuario, "password": clave})


def _numero(r) -> str:
    assert r.status_code == 403 and r.json()["errors"][0]["codigo"] == "CONFIRMA_EN_TU_CELULAR", r.text
    return re.search(r"número (\d\d)", r.json()["errors"][0]["mensaje"]).group(1)


def _celular_marcado():
    celular = _cliente(UA_CELULAR)
    assert _entrar(celular).status_code == 200
    assert celular.post(f"{API}/marcar").json()["data"]["es_este"] is True
    return celular


def test_quien_no_marca_su_celular_entra_como_siempre(escena):
    assert _entrar(_cliente(UA_CELULAR)).status_code == 200
    pc = _cliente(UA_PC)
    assert _entrar(pc).status_code == 200
    datos = pc.get(API).json()["data"]
    assert datos == {"es_celular": False, "es_este": False, "celular": None, "pendientes": []}
    assert pc.post(f"{API}/marcar").status_code == 400  # solo desde un celular


def test_otro_dispositivo_espera_el_si_del_celular(escena):
    _settings, avisos = escena
    celular, pc = _celular_marcado(), _cliente(UA_PC)
    assert _entrar(pc, clave="otra").status_code == 401  # contraseña mala: ni pregunta ni avisa
    assert avisos == []

    r = _entrar(pc)
    numero = _numero(r)
    assert [quien for quien, _ in avisos] == ["CALI"] and numero not in str(avisos)
    assert pc.get("/api/auth/me").status_code == 401  # sin confirmar no hay sesión
    assert _numero(_entrar(pc)) == numero and len(avisos) == 1  # insistir no manda otro aviso
    assert pc.get("/api/auth/confirmacion").json()["data"] == {"estado": "PENDIENTE"}

    r = celular.get(API)
    [pedido] = r.json()["data"]["pendientes"]
    assert pedido["tipo"] == "Computadora" and f'"{numero}"' not in r.text  # el número solo está en la otra pantalla
    otro = "10" if numero != "10" else "11"
    ruta = f"{API}/ingresos/{pedido['id']}"
    assert celular.post(ruta, json={"aceptar": True, "numero": otro}).status_code == 400
    assert celular.post(ruta, json={"aceptar": True, "numero": numero}).json()["data"]["pendientes"] == []

    assert pc.get("/api/auth/confirmacion").json()["data"] == {"estado": "ACEPTADA"}
    assert _entrar(pc).status_code == 200
    pc.post("/api/auth/logout")
    assert _entrar(pc).status_code == 200  # ya confirmado: no vuelve a preguntar
    assert pc.get(API).json()["data"]["pendientes"] == []
    assert pc.post(f"{API}/quitar").status_code == 400  # solo desde el celular marcado


def test_no_fui_yo_frena_a_todo_dispositivo_sin_confirmar(escena):
    _settings, avisos = escena
    celular, ladron = _celular_marcado(), _cliente(UA_PC)
    _numero(_entrar(ladron))
    [pedido] = celular.get(API).json()["data"]["pendientes"]
    assert celular.post(f"{API}/ingresos/{pedido['id']}", json={"aceptar": False}).status_code == 200
    for cliente in (ladron, _cliente(UA_CELULAR)):  # también si borra sus cookies
        r = _entrar(cliente)
        assert r.status_code == 403 and "No fui yo" in r.json()["errors"][0]["mensaje"]
    assert len(avisos) == 1
    assert _entrar(celular).status_code == 200


def test_un_segundo_celular_no_reemplaza_al_primero(escena):
    celular, nuevo = _celular_marcado(), _cliente(UA_CELULAR)
    numero = _numero(_entrar(nuevo))
    [pedido] = celular.get(API).json()["data"]["pendientes"]
    celular.post(f"{API}/ingresos/{pedido['id']}", json={"aceptar": True, "numero": numero})
    assert _entrar(nuevo).status_code == 200
    assert nuevo.post(f"{API}/marcar").status_code == 400
    assert celular.post(f"{API}/quitar").json()["data"]["celular"] is None
    assert nuevo.post(f"{API}/marcar").json()["data"]["es_este"] is True


def test_celular_perdido_lo_quita_el_administrador_y_el_suyo_el_codigo_local(escena):
    settings, _avisos = escena
    _celular_marcado()
    pc = _cliente(UA_PC)
    _numero(_entrar(pc))

    admin = _cliente(UA_CELULAR)
    _hacer_principal(settings, admin)
    [fila] = [d for d in admin.get("/api/devices").json()["data"]["dispositivos"] if d["celular_de"]]
    assert fila["celular_de"] == "CALI"
    r = admin.post(f"/api/devices/{fila['device_id']}/quitar-celular")
    assert r.status_code == 200 and r.json()["data"]["celular_de"] is None
    assert _entrar(pc).status_code == 200

    assert admin.post(f"{API}/marcar").status_code == 200
    nuevo = _cliente(UA_CELULAR)
    _numero(_entrar(nuevo, history_db.ADMIN_USERNAME))
    _hacer_principal(settings, nuevo)  # perdió el suyo: código local
    assert nuevo.get(API).json()["data"]["celular"] is None
