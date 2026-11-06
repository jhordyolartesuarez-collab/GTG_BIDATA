"""Horario laboral (2026-11-06): fuera de HORARIO_LABORAL solo entran los usuarios libres."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.api.deps import comprobar_horario
from app.core.config import horario_laboral
from app.core.exceptions import FueraDeHorarioError
from app.services import auth_service, history_db
from tests.conftest import login_con_dispositivo_autorizado

PERU = timezone(timedelta(hours=-5))


def _cfg(horario="08:00-18:00", dias="123456", libres="JOLARTE"):
    return SimpleNamespace(HORARIO_LABORAL=horario, HORARIO_DIAS=dias, HORARIO_LIBRE_USUARIOS=libres)


def _peru(dia, hh, mm=0):  # 2026-11-02 es lunes
    return datetime(2026, 11, dia, hh, mm, tzinfo=PERU)


@pytest.mark.parametrize("ahora, dentro", [
    (_peru(2, 7, 59), False),
    (_peru(2, 8, 0), True),
    (_peru(2, 17, 59), True),
    (_peru(2, 18, 0), False),
    (_peru(7, 10), True),     # sábado
    (_peru(8, 10), False),    # domingo, fuera de HORARIO_DIAS
    (datetime(2026, 11, 2, 23, 30, tzinfo=timezone.utc), False),  # = 18:30 en Perú
])
def test_rango_y_dias(ahora, dentro):
    if dentro:
        comprobar_horario(_cfg(), "MLUIS", ahora)
    else:
        with pytest.raises(FueraDeHorarioError):
            comprobar_horario(_cfg(), "MLUIS", ahora)


def test_usuario_libre_y_horario_vacio_no_restringen():
    comprobar_horario(_cfg(), "jolarte", _peru(8, 3))
    comprobar_horario(_cfg(horario=""), "MLUIS", _peru(8, 3))


@pytest.mark.parametrize("malo", ["8-18", "18:00-08:00", "08:00", "08:00-18:00-20:00"])
def test_formato_invalido_falla(malo):
    with pytest.raises(ValueError):
        horario_laboral(_cfg(horario=malo))


def _crear(settings, username, role):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username=username, password="ClaveSegura123", role=role)


def test_login_y_sesion_abierta_fuera_de_horario(auth_client):
    client, settings = auth_client
    _crear(settings, "MLUIS", "CONTROL_CALIDAD")
    _crear(settings, history_db.ADMIN_USERNAME, "ADMINISTRADOR")

    # Sesión abierta dentro del horario...
    assert login_con_dispositivo_autorizado(client, settings, "MLUIS", "ClaveSegura123").status_code == 200
    assert client.get("/api/notifications").status_code == 200

    # ...y llega la hora de salida (HORARIO_DIAS vacío = ningún día permitido).
    settings.HORARIO_LABORAL, settings.HORARIO_DIAS = "08:00-18:00", ""
    r = client.get("/api/notifications")
    assert r.status_code == 401 and r.json()["errors"][0]["codigo"] == "FUERA_DE_HORARIO"

    client.cookies.clear()
    r = client.post("/api/auth/login", json={"username": "MLUIS", "password": "ClaveSegura123"})
    assert r.status_code == 401 and r.json()["errors"][0]["codigo"] == "FUERA_DE_HORARIO"
    assert settings.AUTH_COOKIE_NAME not in r.cookies

    # JOLARTE sigue entrando.
    r = login_con_dispositivo_autorizado(client, settings, history_db.ADMIN_USERNAME, "ClaveSegura123")
    assert r.status_code == 200
