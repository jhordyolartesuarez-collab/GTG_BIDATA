"""Fase 3 (2026-10-06): usuario EVENTURA -- mismo rol que el equipo de
calidad (CONTROL_CALIDAD), contraseña TEMPORAL que obliga a cambiarla en el
primer ingreso, y permiso funcional AUTORIDAD_CASOS (no administrador).
Ver docs/USUARIO_EVENTURA.md. Base auxiliar siempre en tmp_path.
"""
from __future__ import annotations

import importlib.util
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from tests.conftest import login_con_dispositivo_autorizado
from tests.test_control_calidad_authorization import RUTAS_PERMITIDAS, RUTAS_PROHIBIDAS

from app.api.deps import get_current_user, require_permiso, verify_device
from app.core.config import get_settings
from app.core.exceptions import DomainError
from app.main import domain_error_handler
from app.services import auth_service, device_service, history_db, permisos_service
from app.services.auth_service import AuthError

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _modulo_crear_usuario():
    spec = importlib.util.spec_from_file_location("crear_usuario", _SCRIPTS / "crear_usuario.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def crear_usuario():
    return _modulo_crear_usuario()


def _fila(settings, username):
    with history_db.session(settings.META_DB_PATH) as conn:
        return dict(auth_service.get_user(conn, username))


def _crear_eventura(crear_usuario, settings) -> str:
    return crear_usuario.crear(settings, "EVENTURA", "CONTROL_CALIDAD", temporal=True, permisos=["AUTORIDAD_CASOS"])


# --- creación ------------------------------------------------------------------

def test_eventura_se_crea_con_contrasena_temporal_segura_hasheada(crear_usuario, isolated_auth_settings):
    temporal = _crear_eventura(crear_usuario, isolated_auth_settings)
    assert re.fullmatch(r"[A-Za-z2-9]{4}-[A-Za-z2-9]{4}-[A-Za-z2-9]{4}", temporal)
    assert len(temporal) >= 8 and any(c.isupper() for c in temporal) and any(c.islower() for c in temporal)
    assert any(c.isdigit() for c in temporal)
    assert temporal != "123456"  # la pedida incumple la política vigente (mínimo 8): ver docs/USUARIO_EVENTURA.md

    fila = _fila(isolated_auth_settings, "EVENTURA")
    assert fila["role"] == "CONTROL_CALIDAD"
    assert fila["debe_cambiar_password"] == 1
    assert fila["active"] == 1
    assert temporal not in str(fila.values())  # nunca en texto plano
    assert auth_service.verify_password(temporal, fila["password_hash"], fila["password_salt"])
    with history_db.session(isolated_auth_settings.META_DB_PATH) as conn:
        assert permisos_service.de_usuario(conn, "EVENTURA") == ["AUTORIDAD_CASOS"]


def test_dos_temporales_nunca_se_repiten():
    assert len({auth_service.generar_password_temporal() for _ in range(200)}) == 200


@pytest.mark.parametrize("nombre", ["EVENTURA", "eventura", "Eventura"])
def test_eventura_no_se_duplica_y_no_se_cambia_nada(crear_usuario, isolated_auth_settings, nombre):
    _crear_eventura(crear_usuario, isolated_auth_settings)
    antes = _fila(isolated_auth_settings, "EVENTURA")
    with pytest.raises(AuthError, match="ya existe"):
        crear_usuario.crear(isolated_auth_settings, nombre, "ADMINISTRADOR", temporal=True)
    assert _fila(isolated_auth_settings, "EVENTURA") == antes
    with history_db.session(isolated_auth_settings.META_DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE username = 'EVENTURA' COLLATE NOCASE").fetchone()[0] == 1


def test_un_permiso_desconocido_no_deja_un_usuario_a_medias(crear_usuario, isolated_auth_settings):
    with pytest.raises(permisos_service.PermisoError):
        crear_usuario.crear(isolated_auth_settings, "EVENTURA", "CONTROL_CALIDAD", temporal=True,
                            permisos=["ADMINISTRAR_TODO"])
    with history_db.session(isolated_auth_settings.META_DB_PATH) as conn:
        assert auth_service.get_user(conn, "EVENTURA") is None


def test_una_contrasena_elegida_corta_se_rechaza(crear_usuario, isolated_auth_settings):
    with pytest.raises(AuthError, match="8"):
        crear_usuario.crear(isolated_auth_settings, "OTRO", "CONTROL_CALIDAD", password="123456")


# --- inicio de sesión y cambio obligatorio --------------------------------------

def test_primer_ingreso_de_eventura_obliga_a_cambiar_la_contrasena(crear_usuario, auth_client):
    client, settings = auth_client
    temporal = _crear_eventura(crear_usuario, settings)

    # Sin aprobación obligatoria de dispositivos (2026-10-29): entra al primer intento.
    r = login_con_dispositivo_autorizado(client, settings, "EVENTURA", temporal)
    assert r.status_code == 200
    usuario = r.json()["data"]["user"]
    assert usuario == {"username": "EVENTURA", "role": "CONTROL_CALIDAD", "debe_cambiar_password": True, "viendo_como": None,
                       "permisos": ["AUTORIDAD_CASOS"]}

    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["data"]["debe_cambiar_password"] is True

    # El backend (no solo la pantalla) bloquea todo lo demás.
    bloqueada = client.get("/api/fotos-fuentes/candado/241208")
    assert bloqueada.status_code == 403
    assert bloqueada.json()["errors"][0]["codigo"] == "CAMBIO_DE_CONTRASENA_REQUERIDO"

    misma = client.post("/api/auth/change-password", json={"current_password": temporal, "new_password": temporal})
    assert misma.status_code == 401
    corta = client.post("/api/auth/change-password", json={"current_password": temporal, "new_password": "123456"})
    assert corta.status_code == 422

    ok = client.post("/api/auth/change-password", json={"current_password": temporal, "new_password": "Eventura-Propia-2026"})
    assert ok.status_code == 200
    assert client.get("/api/auth/me").json()["data"]["debe_cambiar_password"] is False
    assert client.get("/api/fotos-fuentes/candado/241208").status_code != 403
    assert _fila(settings, "EVENTURA")["debe_cambiar_password"] == 0

    # La temporal ya no sirve; la nueva sí.
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"username": "EVENTURA", "password": temporal}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "EVENTURA", "password": "Eventura-Propia-2026"}).status_code == 200


def test_cerrar_sesion_funciona_con_la_contrasena_temporal(crear_usuario, auth_client):
    client, settings = auth_client
    temporal = _crear_eventura(crear_usuario, settings)
    login_con_dispositivo_autorizado(client, settings, "EVENTURA", temporal)
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


# --- mismos permisos que el resto de CONTROL_CALIDAD -----------------------------

@pytest.fixture
def eventura_client(crear_usuario, real_data_auth_client):
    client, settings = real_data_auth_client
    temporal = _crear_eventura(crear_usuario, settings)
    login_con_dispositivo_autorizado(client, settings, "EVENTURA", temporal)
    assert client.post("/api/auth/change-password", json={
        "current_password": temporal, "new_password": "Eventura-Propia-2026"}).status_code == 200
    return client


@pytest.mark.parametrize("method,path", RUTAS_PROHIBIDAS)
def test_eventura_recibe_403_igual_que_el_equipo_de_calidad(eventura_client, method, path):
    r = eventura_client.request(method, path, json={} if method == "POST" else None)
    assert r.status_code == 403, f"{method} {path}: EVENTURA no tiene permisos de administración global, dio {r.status_code}"


@pytest.mark.parametrize("method,path", RUTAS_PERMITIDAS)
def test_eventura_alcanza_lo_mismo_que_el_equipo_de_calidad(eventura_client, method, path):
    r = eventura_client.request(method, path)
    assert r.status_code != 403, f"{method} {path} dio 403 a EVENTURA"


def test_eventura_no_administra_dispositivos(eventura_client):
    assert eventura_client.get("/api/devices").status_code == 403


# --- permiso funcional --------------------------------------------------------------

@pytest.fixture
def app_con_permiso(isolated_auth_settings):
    app = FastAPI()

    @app.get("/decision-final")
    def decision(user=Depends(require_permiso("AUTORIDAD_CASOS"))):
        return {"decidio": user["username"]}

    app.add_exception_handler(DomainError, domain_error_handler)  # el mismo 403 que la app real
    app.dependency_overrides[get_settings] = lambda: isolated_auth_settings
    app.dependency_overrides[verify_device] = lambda: None
    return app


@pytest.mark.parametrize("usuario,rol,esperado", [
    ("EVENTURA", "CONTROL_CALIDAD", 200),
    ("MLUIS", "CONTROL_CALIDAD", 403),
    ("JSERNA", "CONTROL_CALIDAD", 403),
    ("JOLARTE", "ADMINISTRADOR", 403),  # ser administrador NO da la autoridad final de los casos
])
def test_solo_quien_tiene_autoridad_casos_toma_la_decision_final(
    crear_usuario, app_con_permiso, isolated_auth_settings, usuario, rol, esperado,
):
    _crear_eventura(crear_usuario, isolated_auth_settings)
    app_con_permiso.dependency_overrides[get_current_user] = lambda: {"username": usuario, "role": rol}
    assert TestClient(app_con_permiso).get("/decision-final").status_code == esperado


def test_require_permiso_rechaza_un_permiso_inventado():
    with pytest.raises(ValueError):
        require_permiso("PERMISO_QUE_NO_EXISTE")


def test_otorgar_es_idempotente_y_revocar_lo_quita(isolated_auth_settings):
    with history_db.session(isolated_auth_settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="EVENTURA", password="Clave-Larga-1", role="CONTROL_CALIDAD")
        assert permisos_service.otorgar(conn, "eventura", "AUTORIDAD_CASOS", por="pytest")
        assert not permisos_service.otorgar(conn, "EVENTURA", "AUTORIDAD_CASOS", por="pytest")
        assert permisos_service.tiene(conn, "EVENTURA", "AUTORIDAD_CASOS")
        assert permisos_service.revocar(conn, "EVENTURA", "AUTORIDAD_CASOS")
        assert not permisos_service.tiene(conn, "EVENTURA", "AUTORIDAD_CASOS")
        with pytest.raises(permisos_service.PermisoError):
            permisos_service.otorgar(conn, "NADIE", "AUTORIDAD_CASOS", por="pytest")


def test_una_base_anterior_recibe_la_columna_y_la_tabla_sin_perder_usuarios(tmp_path):
    db = tmp_path / "vieja.sqlite3"
    with sqlite3.connect(str(db)) as c:  # tabla `users` como era antes de esta fase
        c.execute("CREATE TABLE users (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, "
                  "password_salt TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'ADMINISTRADOR', "
                  "active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login_at TEXT)")
        c.execute("INSERT INTO users VALUES ('MLUIS', 'h', 's', 'CONTROL_CALIDAD', 1, '2026-09-24', NULL)")
    with history_db.session(db) as conn:
        fila = conn.execute("SELECT * FROM users WHERE username = 'MLUIS'").fetchone()
        assert fila["debe_cambiar_password"] == 0  # nadie existente queda obligado a cambiar
        assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'permisos_funcionales'").fetchone()


# --- los scripts de verdad (como los corre CREAR_USUARIO_EVENTURA.cmd) ------------

def _correr(script, *args, settings):
    env = {**os.environ, "META_DB_PATH": str(settings.META_DB_PATH), "EXCEL_PATH": str(settings.EXCEL_PATH),
           "ZK_PATH": str(settings.ZK_PATH), "APP_ENV": "test", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, str(_SCRIPTS / script), *args], capture_output=True, text=True,
                          env=env, encoding="utf-8", timeout=120)


def test_el_script_crea_eventura_muestra_la_temporal_una_vez_y_no_duplica(isolated_auth_settings):
    s = isolated_auth_settings
    r = _correr("crear_usuario.py", "EVENTURA", "--rol", "CONTROL_CALIDAD", "--temporal",
                "--permiso", "AUTORIDAD_CASOS", settings=s)
    assert r.returncode == 0, r.stderr
    temporal = re.search(r"^\s+([A-Za-z2-9]{4}-[A-Za-z2-9]{4}-[A-Za-z2-9]{4})$", r.stdout, re.M).group(1)
    assert r.stdout.count(temporal) == 1
    fila = _fila(s, "EVENTURA")
    assert auth_service.verify_password(temporal, fila["password_hash"], fila["password_salt"])

    otra = _correr("crear_usuario.py", "EVENTURA", "--rol", "CONTROL_CALIDAD", "--temporal", settings=s)
    assert otra.returncode == 1 and "ya existe" in otra.stderr
    assert _fila(s, "EVENTURA") == fila

    listar = _correr("permisos_usuario.py", "eventura", settings=s)
    assert listar.returncode == 0 and "AUTORIDAD_CASOS" in listar.stdout
    assert _correr("permisos_usuario.py", "NADIE", settings=s).returncode == 1


def test_permisos_usuario_todos_otorga_a_cada_activo(isolated_auth_settings):
    """OTORGAR_PERMISO_MASCOTA.cmd: la mascota para todos los usuarios activos, nunca a un usuario dado de baja."""
    s = isolated_auth_settings
    with history_db.session(s.META_DB_PATH) as conn:
        for nombre in ("ANA", "LUIS", "BAJA"):
            auth_service.create_user(conn, username=nombre, password="Clave-de-prueba-1", role="CONTROL_CALIDAD")
        conn.execute("UPDATE users SET active = 0 WHERE username = 'BAJA'")
    r = _correr("permisos_usuario.py", "--todos", "--otorgar", "MASCOTA", settings=s)
    assert r.returncode == 0, r.stderr
    with history_db.session(s.META_DB_PATH) as conn:
        assert [permisos_service.tiene(conn, n, "MASCOTA") for n in ("ANA", "LUIS", "BAJA")] == [True, True, False]
    assert _correr("permisos_usuario.py", "--todos", settings=s).returncode == 2  # sin --otorgar/--revocar
    assert _correr("permisos_usuario.py", "ANA", "--todos", "--otorgar", "MASCOTA", settings=s).returncode == 2


def test_cambiar_la_contrasena_cierra_las_otras_sesiones(crear_usuario, auth_client, isolated_auth_settings):
    client, settings = auth_client
    temporal = _crear_eventura(crear_usuario, settings)
    login_con_dispositivo_autorizado(client, settings, "EVENTURA", temporal)
    with history_db.session(settings.META_DB_PATH) as conn:  # otra sesión abierta con la temporal
        otra = auth_service.create_session(conn, username="EVENTURA", expire_minutes=60, pepper=settings.SESSION_SECRET)
    assert auth_service.resolve_session(settings, otra) is not None

    assert client.post("/api/auth/change-password", json={
        "current_password": temporal, "new_password": "Eventura-Propia-2026"}).status_code == 200
    assert auth_service.resolve_session(settings, otra) is None  # la otra ya no sirve
    assert client.get("/api/auth/me").status_code == 200        # la que hizo el cambio, sí


def test_una_fila_de_sesion_sin_la_marca_falla_cerrado():
    from app.api.deps import debe_cambiar_password

    assert debe_cambiar_password({"username": "x"}) is False  # dobles de prueba / AUTH_ENABLED=false
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    fila = conn.execute("SELECT 'x' AS username, 'CONTROL_CALIDAD' AS role").fetchone()
    with pytest.raises(IndexError):
        debe_cambiar_password(fila)
