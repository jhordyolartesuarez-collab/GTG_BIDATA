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


def _cfg(horario="12345=08:00-18:00;6=08:00-14:00", libres="JOLARTE"):
    return SimpleNamespace(HORARIO_LABORAL=horario, HORARIO_LIBRE_USUARIOS=libres)


def _peru(dia, hh, mm=0):  # 2026-11-02 es lunes
    return datetime(2026, 11, dia, hh, mm, tzinfo=PERU)


@pytest.mark.parametrize("ahora, dentro", [
    (_peru(2, 7, 59), False),
    (_peru(2, 8, 0), True),
    (_peru(2, 17, 59), True),
    (_peru(2, 18, 0), False),
    (_peru(6, 17, 59), True),  # viernes
    (_peru(7, 13, 59), True),  # sábado
    (_peru(7, 14, 0), False),  # sábado tras las 14:00
    (_peru(8, 10), False),     # domingo, no listado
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
    comprobar_horario(_cfg(horario="08:00-18:00"), "MLUIS", _peru(8, 10))  # sin días = todos


@pytest.mark.parametrize("malo", ["8-18", "18:00-08:00", "08:00", "08:00-18:00-20:00", "8=08:00-18:00", "1-5=08:00-18:00"])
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

    # ...y deja de ser horario: solo se permite mañana (hoy no está listado).
    manana = datetime.now(PERU).isoweekday() % 7 + 1
    settings.HORARIO_LABORAL = f"{manana}=08:00-18:00"
    r = client.get("/api/notifications")
    assert r.status_code == 401 and r.json()["errors"][0]["codigo"] == "FUERA_DE_HORARIO"

    client.cookies.clear()
    r = client.post("/api/auth/login", json={"username": "MLUIS", "password": "ClaveSegura123"})
    assert r.status_code == 401 and r.json()["errors"][0]["codigo"] == "FUERA_DE_HORARIO"
    assert settings.AUTH_COOKIE_NAME not in r.cookies

    # JOLARTE sigue entrando.
    r = login_con_dispositivo_autorizado(client, settings, history_db.ADMIN_USERNAME, "ClaveSegura123")
    assert r.status_code == 200
