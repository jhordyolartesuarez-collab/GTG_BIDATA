"""Categoría A/B (Etapa 6): endpoints de autenticación vía HTTP real
(TestClient), sobre configuración AISLADA (`auth_client`, ver conftest.py) --
nunca toca el Excel real ni data/bd_mejorada_meta.sqlite3 del proyecto."""
from __future__ import annotations

from tests.conftest import login_con_dispositivo_autorizado

from app.services import auth_service, history_db


#: El administrador se llama JOLARTE desde 2026-08-13. El renombrado del
#: usuario legacy `admin` es una migración de DATOS que se aplica UNA sola vez
#: por base y queda registrada (`schema_migrations`) -- no una regla que se
#: reevalúe en cada apertura, ver `history_db.aplicar_migraciones_pendientes`.
ADMIN = history_db.ADMIN_USERNAME


def _crear_admin(settings, username=ADMIN, password="ClaveSegura123"):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username=username, password=password)


def test_login_correcto_devuelve_usuario_y_setea_cookie_httponly(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    r = login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["data"]["user"]["username"] == ADMIN
    assert body["data"]["user"]["role"] == "ADMINISTRADOR"
    assert "password" not in body["data"]["user"]

    cookie = next(c for c in client.cookies.jar if c.name == settings.AUTH_COOKIE_NAME)
    assert cookie.value is not None
    set_cookie_header = r.headers.get("set-cookie", "")
    assert "httponly" in set_cookie_header.lower()
    assert "samesite=lax" in set_cookie_header.lower()


def test_login_credenciales_incorrectas_es_401(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    r = client.post("/api/auth/login", json={"username": ADMIN, "password": "incorrecta"})
    assert r.status_code == 401
    assert r.json()["errors"][0]["codigo"] == "CREDENCIALES_INVALIDAS"


def test_login_usuario_inexistente_es_401_mismo_mensaje_generico(auth_client):
    client, settings = auth_client
    r = client.post("/api/auth/login", json={"username": "no-existe", "password": "cualquiera"})
    assert r.status_code == 401
    assert r.json()["errors"][0]["codigo"] == "CREDENCIALES_INVALIDAS"


def test_login_bloqueo_temporal_tras_intentos_fallidos(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    for _ in range(settings.MAX_LOGIN_ATTEMPTS):
        r = client.post("/api/auth/login", json={"username": ADMIN, "password": "incorrecta"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"username": ADMIN, "password": "ClaveSegura123"})
    assert r.status_code == 401
    assert r.json()["errors"][0]["codigo"] == "CUENTA_BLOQUEADA"
    assert "segundos" in r.json()["errors"][0]["mensaje"]


def test_me_sin_sesion_es_401(auth_client):
    client, _settings = auth_client
    r = client.get("/api/auth/me")
    assert r.status_code == 401
    assert r.json()["errors"][0]["codigo"] == "NO_AUTENTICADO"


def test_me_con_sesion_devuelve_usuario(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    r = client.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json()["data"]["username"] == ADMIN


def test_status_nunca_expone_username_y_refleja_autenticacion(auth_client):
    client, settings = auth_client
    r = client.get("/api/auth/status")
    assert r.status_code == 200
    assert r.json()["data"] == {"auth_enabled": True, "authenticated": False}
    assert "username" not in r.json()["data"]

    _crear_admin(settings)
    login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    r = client.get("/api/auth/status")
    assert r.json()["data"]["authenticated"] is True
    assert "username" not in r.json()["data"]


def test_logout_invalida_la_sesion_en_el_servidor(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    assert client.get("/api/auth/me").status_code == 200

    r = client.post("/api/auth/logout")
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_logout_sin_sesion_es_no_op_exitoso(auth_client):
    client, _settings = auth_client
    r = client.post("/api/auth/logout")
    assert r.status_code == 200
    assert r.json()["success"] is True


def test_change_password_actual_incorrecta_es_401(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    r = client.post("/api/auth/change-password", json={"current_password": "mala", "new_password": "OtraClaveNueva123"})
    assert r.status_code == 401


def test_change_password_exitoso_permite_login_con_la_nueva(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    r = client.post("/api/auth/change-password", json={"current_password": "ClaveSegura123", "new_password": "OtraClaveNueva123"})
    assert r.status_code == 200

    client.post("/api/auth/logout")
    r = login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    assert r.status_code == 401  # la vieja ya no sirve
    r = login_con_dispositivo_autorizado(client, settings, ADMIN, "OtraClaveNueva123")
    assert r.status_code == 200


def test_lectura_web_solo_tras_login_completo_y_sin_contrasena_temporal(auth_client, monkeypatch):
    from app.services import supabase_lectura

    client, settings = auth_client
    concedidas = []
    monkeypatch.setattr(supabase_lectura, "conceder_en_segundo_plano", lambda s, u, p: concedidas.append((u, p)))
    _crear_admin(settings)
    monkeypatch.setattr(settings, "DEVICE_APPROVAL_REQUIRED", True)
    client.post("/api/auth/login", json={"username": ADMIN, "password": "ClaveSegura123"})  # dispositivo pendiente
    assert concedidas == []
    login_con_dispositivo_autorizado(client, settings, ADMIN, "ClaveSegura123")
    assert concedidas == [(ADMIN, "ClaveSegura123")]
    monkeypatch.setattr(settings, "DEVICE_APPROVAL_REQUIRED", False)
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.set_password(conn, ADMIN, "Temporal12345", temporal=True)
    client.post("/api/auth/logout")
    login_con_dispositivo_autorizado(client, settings, ADMIN, "Temporal12345")
    assert len(concedidas) == 1
