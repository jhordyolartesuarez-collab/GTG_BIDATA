"""Fase Tailscale Funnel (2026-08-06): pruebas de la configuración de
seguridad remota -- host permitido/rechazado, cookie Secure dinámica,
rate limiting, documentación deshabilitada. Ninguna prueba de este archivo
llama a Tailscale de verdad (nunca hay red real ni subprocess aquí)."""
from __future__ import annotations

import time

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.api.deps import get_current_user
from app.api.routes.auth import _is_https
from app.core.config import Settings, get_settings
from app.core.exceptions import DomainError
from app.core.rate_limit import rate_limit, reset_all
from app.core.response import error_response
from app.main import app as fastapi_app, docs_kwargs
from tests.conftest import login_con_dispositivo_autorizado
from app.services import auth_service, history_db
from fastapi.responses import JSONResponse


def _build_probe_app() -> FastAPI:
    """App aislada con el mismo manejador de DomainError que app/main.py --
    sin esto, RateLimitExceededError (una DomainError) se propagaría como
    excepción no controlada en vez de convertirse en 429 JSON."""
    app = FastAPI()

    @app.exception_handler(DomainError)
    async def _handler(request: Request, exc: DomainError):
        response = JSONResponse(status_code=exc.status_code, content=error_response(exc.codigo, exc.mensaje))
        retry_after = getattr(exc, "retry_after_seconds", None)
        if retry_after is not None:
            response.headers["Retry-After"] = str(retry_after)
        return response

    return app


@pytest.fixture(autouse=True)
def _reset_rate_limit_buckets():
    reset_all()
    yield
    reset_all()


# --- Host permitido/rechazado (TrustedHostMiddleware, sección 15) -------

def test_host_no_permitido_es_rechazado(real_client):
    r = real_client.get("/api/health/live", headers={"Host": "evil-attacker.example.com"})
    assert r.status_code == 400


def test_host_127_0_0_1_es_permitido(real_client):
    r = real_client.get("/api/health/live", headers={"Host": "127.0.0.1"})
    assert r.status_code == 200


def test_allowed_hosts_list_parsea_lista_separada_por_comas(tmp_path):
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    settings = Settings(
        EXCEL_PATH=excel, ZK_PATH=zk,
        ALLOWED_HOSTS="127.0.0.1, localhost , desktop-qsrknno.tail7a3fb3.ts.net",
    )
    assert settings.allowed_hosts_list == ["127.0.0.1", "localhost", "desktop-qsrknno.tail7a3fb3.ts.net"]


# --- Cookie Secure dinámica (sección 13) --------------------------------

def _fake_settings(**overrides) -> Settings:
    # EXCEL_PATH/ZK_PATH solo necesitan existir como archivo -- __file__ sirve.
    base = dict(EXCEL_PATH=__file__, ZK_PATH=__file__, AUTH_COOKIE_SECURE=False)
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _fake_request(scheme: str) -> Request:
    scope = {
        "type": "http", "scheme": scheme, "method": "GET", "path": "/",
        "headers": [(b"host", b"127.0.0.1")], "server": ("127.0.0.1", 8000), "query_string": b"",
    }
    return Request(scope)


def test_is_https_false_cuando_el_esquema_es_http_y_no_se_fuerza():
    settings = _fake_settings(AUTH_COOKIE_SECURE=False)
    assert _is_https(_fake_request("http"), settings) is False


def test_is_https_true_cuando_el_esquema_es_https():
    settings = _fake_settings(AUTH_COOKIE_SECURE=False)
    assert _is_https(_fake_request("https"), settings) is True


def test_is_https_true_cuando_se_fuerza_por_configuracion_aunque_sea_http():
    settings = _fake_settings(AUTH_COOKIE_SECURE=True)
    assert _is_https(_fake_request("http"), settings) is True


def test_login_real_sobre_https_pone_cookie_secure(isolated_auth_settings):
    """Extremo a extremo: TestClient con base_url https:// simula el
    esquema que uvicorn --proxy-headers traduciría desde X-Forwarded-Proto
    (ver docs/TAILSCALE_FUNNEL_SECURITY.md)."""
    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    fastapi_app.dependency_overrides[get_settings] = lambda: isolated_auth_settings
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    with history_db.session(isolated_auth_settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
    try:
        client = TestClient(fastapi_app, base_url="https://127.0.0.1")
        # Desde la fase de dispositivos (2026-08-13) un login desde un
        # dispositivo desconocido responde 403 aunque las credenciales sean
        # correctas -- por diseño. Lo que esta prueba verifica es la cookie
        # Secure, no la barrera de dispositivo, así que usa el mismo ayudante
        # de dos pasos que el resto de pruebas de semántica de sesión.
        r = login_con_dispositivo_autorizado(
            client, isolated_auth_settings, "admin", "ClaveSegura123"
        )
        assert r.status_code == 200
        assert "secure" in r.headers.get("set-cookie", "").lower()
    finally:
        if previous_settings is not None:
            fastapi_app.dependency_overrides[get_settings] = previous_settings
        else:
            fastapi_app.dependency_overrides.pop(get_settings, None)
        if previous_user is not None:
            fastapi_app.dependency_overrides[get_current_user] = previous_user


# --- Rate limiting (sección 18) -----------------------------------------

def test_rate_limit_devuelve_429_y_retry_after_al_exceder():
    app = _build_probe_app()

    @app.get("/probe", dependencies=[Depends(rate_limit("test-probe", limit=3, window_seconds=60))])
    def probe():
        return {"ok": True}

    client = TestClient(app, base_url="http://127.0.0.1")
    for _ in range(3):
        assert client.get("/probe").status_code == 200
    r = client.get("/probe")
    assert r.status_code == 429
    assert r.json()["errors"][0]["codigo"] == "LIMITE_DE_TASA_EXCEDIDO"
    assert int(r.headers["retry-after"]) >= 1


def test_rate_limit_ventana_se_reinicia_tras_expirar():
    app = _build_probe_app()

    @app.get("/probe2", dependencies=[Depends(rate_limit("test-probe2", limit=1, window_seconds=1))])
    def probe():
        return {"ok": True}

    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get("/probe2").status_code == 200
    assert client.get("/probe2").status_code == 429
    time.sleep(1.1)
    assert client.get("/probe2").status_code == 200


def test_rate_limit_es_por_identidad_no_global():
    """Dos identidades distintas (usuario A vs usuario B, o IP A vs IP B) no
    comparten balde -- se prueba directamente sobre `_check`, ya que
    simular dos IPs de cliente distintas requeriría un proxy real (fuera de
    alcance de TestClient, que siempre reporta el mismo client.host)."""
    from app.core.rate_limit import _check

    _check("test-identidad:ip:1.1.1.1", limit=1, window_seconds=60)
    with pytest.raises(Exception):
        _check("test-identidad:ip:1.1.1.1", limit=1, window_seconds=60)
    # Identidad distinta -- balde independiente, no hereda el límite alcanzado.
    _check("test-identidad:ip:2.2.2.2", limit=1, window_seconds=60)


def test_login_no_bloqueado_por_rate_limit_en_uso_normal(isolated_auth_settings):
    """El único administrador no debe quedar bloqueado por tráfico normal
    (sección 18: no bloquear accidentalmente al único administrador)."""
    previous_settings = fastapi_app.dependency_overrides.get(get_settings)
    previous_user = fastapi_app.dependency_overrides.get(get_current_user)
    fastapi_app.dependency_overrides[get_settings] = lambda: isolated_auth_settings
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    with history_db.session(isolated_auth_settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="admin", password="ClaveSegura123")
    try:
        client = TestClient(fastapi_app, base_url="http://127.0.0.1")
        # El primer login autoriza el dispositivo (ver nota arriba); los cuatro
        # siguientes son ya "trafico normal" del mismo administrador, que es lo
        # que esta prueba mide: que el limitador no lo bloquee.
        r = login_con_dispositivo_autorizado(
            client, isolated_auth_settings, "admin", "ClaveSegura123"
        )
        assert r.status_code == 200
        for _ in range(4):
            r = client.post("/api/auth/login", json={"username": "admin", "password": "ClaveSegura123"})
            assert r.status_code == 200
    finally:
        if previous_settings is not None:
            fastapi_app.dependency_overrides[get_settings] = previous_settings
        else:
            fastapi_app.dependency_overrides.pop(get_settings, None)
        if previous_user is not None:
            fastapi_app.dependency_overrides[get_current_user] = previous_user


# --- Documentación de API deshabilitada (sección 19) --------------------

def test_docs_kwargs_deshabilitado_quita_las_tres_rutas():
    kwargs = docs_kwargs(False)
    assert kwargs == {"docs_url": None, "redoc_url": None, "openapi_url": None}


def test_docs_kwargs_habilitado_mantiene_las_tres_rutas():
    kwargs = docs_kwargs(True)
    assert kwargs == {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


# --- CORS (sección 16: origen único con Funnel, CORS solo para Vite dev) --

def test_cors_origen_permitido_recibe_access_control_allow_origin(real_client):
    r = real_client.get("/api/health/live", headers={"Origin": "http://127.0.0.1:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"


def test_cors_origen_no_permitido_no_recibe_el_header(real_client):
    r = real_client.get("/api/health/live", headers={"Origin": "https://evil-attacker.example.com"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_sin_origin_funciona_igual_navegacion_normal(real_client):
    r = real_client.get("/api/health/live")
    assert r.status_code == 200
    assert "access-control-allow-origin" not in r.headers


# --- HSTS condicional (sección 13: solo con HTTPS real) ------------------

def test_hsts_ausente_sobre_http_local(real_client):
    r = real_client.get("/api/health/live")
    assert "strict-transport-security" not in r.headers


def test_hsts_presente_sobre_https():
    client = TestClient(fastapi_app, base_url="https://127.0.0.1")
    r = client.get("/api/health/live", headers={"Host": "127.0.0.1"})
    assert "max-age=86400" in r.headers.get("strict-transport-security", "")
