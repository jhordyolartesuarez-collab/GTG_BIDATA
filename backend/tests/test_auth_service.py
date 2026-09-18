"""Categoría A (Etapa 6): autenticación a nivel de servicio. Base aislada en
tmp_path -- nunca toca data/bd_mejorada_meta.sqlite3 real."""
from __future__ import annotations

import time

import pytest

from app.core.config import Settings
from app.core.exceptions import AccountLockedError, AuthenticationError
from app.services import auth_service, history_db


@pytest.fixture
def settings(tmp_path):
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    return Settings(
        EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest-pepper", MAX_LOGIN_ATTEMPTS=3, LOGIN_LOCKOUT_MINUTES=1, SESSION_EXPIRE_MINUTES=60,
    )


# --- hash de contraseña -----------------------------------------------------

def test_hash_password_nunca_es_texto_plano_y_usa_sal_distinta_cada_vez():
    h1, s1 = auth_service.hash_password("ClaveSegura123")
    h2, s2 = auth_service.hash_password("ClaveSegura123")
    assert h1 != "ClaveSegura123"
    assert s1 != s2  # sal aleatoria -> hashes distintos aunque la contraseña sea igual
    assert h1 != h2


def test_verify_password_correcta_e_incorrecta():
    h, s = auth_service.hash_password("ClaveSegura123")
    assert auth_service.verify_password("ClaveSegura123", h, s) is True
    assert auth_service.verify_password("otra-clave", h, s) is False


# --- usuarios ----------------------------------------------------------------

def test_bootstrap_administrador_crear_y_obtener(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
        row = auth_service.get_user(conn, "admin")
    assert row["role"] == "ADMINISTRADOR"
    assert row["active"] == 1
    assert row["password_hash"] != "ClaveSegura123"  # nunca texto plano


def test_crear_usuario_duplicado_falla(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
        with pytest.raises(auth_service.AuthError):
            auth_service.create_user(conn, username="admin", password="OtraClave123")


def test_set_password_invalida_la_anterior(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveVieja123")
        auth_service.set_password(conn, "admin", "ClaveNueva123")
        row = auth_service.get_user(conn, "admin")
    assert auth_service.verify_password("ClaveVieja123", row["password_hash"], row["password_salt"]) is False
    assert auth_service.verify_password("ClaveNueva123", row["password_hash"], row["password_salt"]) is True


def test_usuario_desactivado_no_puede_iniciar_sesion(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
        auth_service.set_active(conn, "admin", False)
    with pytest.raises(AuthenticationError):
        auth_service.login(settings, username="admin", password="ClaveSegura123", ip="127.0.0.1")


# --- bloqueo por intentos fallidos (prevención básica de fuerza bruta) ------

def test_login_correcto_crea_sesion(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
    result = auth_service.login(settings, username="admin", password="ClaveSegura123", ip="127.0.0.1")
    assert result.username == "admin"
    assert result.role == "ADMINISTRADOR"
    assert len(result.token) > 20


def test_login_es_insensible_a_mayusculas_en_el_usuario(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="JOLARTE", password="ClaveSegura123")
    result = auth_service.login(settings, username="jolarte", password="ClaveSegura123", ip="127.0.0.1")
    assert result.username == "JOLARTE"  # normaliza a la casing guardada, no a lo tecleado
    with history_db.session(settings.META_DB_PATH) as conn:
        session_row = conn.execute("SELECT username FROM sessions").fetchone()
    assert session_row["username"] == "JOLARTE"  # el JOIN de get_session_user es case-sensitive


def test_login_incorrecto_registra_intento_fallido(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
    with pytest.raises(AuthenticationError):
        auth_service.login(settings, username="admin", password="incorrecta", ip="127.0.0.1")
    with history_db.session(settings.META_DB_PATH) as conn:
        rows = conn.execute("SELECT success FROM login_attempts WHERE username='admin'").fetchall()
    assert len(rows) == 1
    assert rows[0]["success"] == 0


def test_bloqueo_tras_max_intentos_fallidos(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
    for _ in range(settings.MAX_LOGIN_ATTEMPTS):
        with pytest.raises(AuthenticationError):
            auth_service.login(settings, username="admin", password="incorrecta", ip="127.0.0.1")
    with pytest.raises(AccountLockedError):
        auth_service.login(settings, username="admin", password="ClaveSegura123", ip="127.0.0.1")


def test_login_exitoso_interrumpe_la_racha_de_fallidos(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
    for _ in range(settings.MAX_LOGIN_ATTEMPTS - 1):
        with pytest.raises(AuthenticationError):
            auth_service.login(settings, username="admin", password="incorrecta", ip="127.0.0.1")
    # Racha aún por debajo del máximo -- el login correcto debe funcionar.
    result = auth_service.login(settings, username="admin", password="ClaveSegura123", ip="127.0.0.1")
    assert result.username == "admin"
    # Y la racha de fallidos se reinició: 2 fallos más no deberían bloquear todavía.
    for _ in range(settings.MAX_LOGIN_ATTEMPTS - 1):
        with pytest.raises(AuthenticationError):
            auth_service.login(settings, username="admin", password="incorrecta", ip="127.0.0.1")


def test_bloqueo_se_libera_pasada_la_ventana(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
    for _ in range(settings.MAX_LOGIN_ATTEMPTS):
        with pytest.raises(AuthenticationError):
            auth_service.login(settings, username="admin", password="incorrecta", ip="127.0.0.1")
    with pytest.raises(AccountLockedError):
        auth_service.login(settings, username="admin", password="ClaveSegura123", ip="127.0.0.1")

    settings_ventana_expirada = Settings(
        EXCEL_PATH=settings.EXCEL_PATH, ZK_PATH=settings.ZK_PATH, META_DB_PATH=settings.META_DB_PATH,
        SESSION_SECRET=settings.SESSION_SECRET, MAX_LOGIN_ATTEMPTS=settings.MAX_LOGIN_ATTEMPTS,
        LOGIN_LOCKOUT_MINUTES=0,  # ventana "ya pasada" -- simula el paso del tiempo sin usar time.sleep
    )
    result = auth_service.login(settings_ventana_expirada, username="admin", password="ClaveSegura123", ip="127.0.0.1")
    assert result.username == "admin"


# --- sesiones ------------------------------------------------------------

def test_ciclo_de_vida_de_sesion(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
        token = auth_service.create_session(conn, username="admin", expire_minutes=60, pepper="pytest-pepper")
        row = auth_service.get_session_user(conn, token, pepper="pytest-pepper")
        assert row["username"] == "admin"
        assert row["role"] == "ADMINISTRADOR"

        auth_service.touch_session(conn, token, pepper="pytest-pepper")
        deleted = auth_service.delete_session(conn, token, pepper="pytest-pepper")
        assert deleted is True
        assert auth_service.get_session_user(conn, token, pepper="pytest-pepper") is None


def test_sesion_expirada_no_resuelve(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
        token = auth_service.create_session(conn, username="admin", expire_minutes=0, pepper="pytest-pepper")
    time.sleep(0.05)
    with history_db.session(settings.META_DB_PATH) as conn:
        assert auth_service.get_session_user(conn, token, pepper="pytest-pepper") is None


def test_resolve_session_sin_token_devuelve_none(settings):
    assert auth_service.resolve_session(settings, None) is None
    assert auth_service.resolve_session(settings, "token-inexistente") is None


def test_token_con_pepper_distinto_no_resuelve(settings):
    """El pepper (SESSION_SECRET) es defensa adicional: un hash calculado con
    un pepper distinto nunca coincide, aunque el token crudo sea el mismo."""
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
        token = auth_service.create_session(conn, username="admin", expire_minutes=60, pepper="pepper-correcto")
        assert auth_service.get_session_user(conn, token, pepper="pepper-incorrecto") is None
