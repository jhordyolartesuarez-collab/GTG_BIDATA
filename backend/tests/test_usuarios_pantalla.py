"""Pantalla «Usuarios» (2026-12-02): barreras del servidor. Base auxiliar
siempre en tmp_path, con login y sesión reales."""
from __future__ import annotations

import sqlite3
import threading

import pytest

from tests.conftest import login_con_dispositivo_autorizado

from app.core.exceptions import AuthorizationError, UsuarioOperationError
from app.services import auth_service, history_db, permisos_service, usuarios_service
from app.services.mascota_gemini_service import catalogo_lecturas

CLAVE = "clave-segura-1"
URL = "/api/admin/usuarios"


@pytest.fixture
def escena(auth_client):
    """ANA y BETO administran; CALI es de calidad. Sesión iniciada como ANA."""
    tc, settings = auth_client
    with history_db.session(settings.META_DB_PATH) as conn:
        for nombre, rol in (("ANA", "ADMINISTRADOR"), ("BETO", "ADMINISTRADOR"), ("CALI", "CONTROL_CALIDAD")):
            auth_service.create_user(conn, username=nombre, password=CLAVE, role=rol)
    assert login_con_dispositivo_autorizado(tc, settings, "ANA", CLAVE).status_code == 200
    return tc, settings


def _fila(settings, nombre):
    with history_db.session(settings.META_DB_PATH) as conn:
        return dict(auth_service.get_user(conn, nombre))


def _eventos(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        return [(f["actor"], f["usuario"], f["evento"], f["detalle"])
                for f in conn.execute("SELECT * FROM usuario_eventos ORDER BY id")]


def _suscribir(settings, nombre, rol):
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("INSERT INTO web_push_subscriptions VALUES (?, 'p', 'a', 'x', ?, ?)", (f"e-{nombre}", nombre, rol))


def _push(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        return {f["usuario"]: f["rol"] for f in conn.execute("SELECT usuario, rol FROM web_push_subscriptions")}


# --- acceso y lectura ------------------------------------------------------

def test_lista_sin_nada_de_contrasenas(escena):
    tc, settings = escena
    r = tc.get(URL)
    assert r.status_code == 200
    datos = r.json()["data"]
    assert [u["username"] for u in datos["usuarios"]] == ["ANA", "BETO", "CALI"]
    assert datos["usuarios"][0]["ultimo_ingreso"] and datos["usuarios"][2]["ultimo_ingreso"] is None
    assert [x["id"] for x in datos["roles"]] == list(auth_service.ROLES)
    # Los dos permisos de los casos (quitados) no se ofrecen.
    assert {x["id"] for x in datos["permisos"]} == {"ALMACEN_REPUESTOS", "MASCOTA", "MASCOTA_ARCHIVOS"}
    fila = _fila(settings, "BETO")
    for secreto in ("password", fila["password_hash"], fila["password_salt"]):
        assert secreto not in r.text


@pytest.mark.parametrize("metodo,ruta,cuerpo", [
    ("GET", URL, None),
    ("POST", f"{URL}/BETO/rol", {"rol": "MARKETING", "password": CLAVE}),
    ("POST", f"{URL}/BETO/activo", {"activo": False, "password": CLAVE}),
    ("POST", f"{URL}/BETO/permisos", {"permiso": "MASCOTA", "otorgado": True}),
])
def test_solo_administrador(escena, metodo, ruta, cuerpo):
    tc, settings = escena
    tc.post("/api/auth/logout")
    assert tc.request(metodo, ruta, json=cuerpo).status_code == 401
    assert login_con_dispositivo_autorizado(tc, settings, "CALI", CLAVE).status_code == 200
    assert tc.request(metodo, ruta, json=cuerpo).status_code == 403
    assert _fila(settings, "BETO")["role"] == "ADMINISTRADOR" and _eventos(settings) == []


def test_todo_permiso_vigente_se_ofrece():
    assert set(usuarios_service.PERMISOS_VISIBLES) == set(permisos_service.PERMISOS) - permisos_service.SIN_EFECTO


# --- rol ---------------------------------------------------------------------

def test_cambiar_rol_corta_al_instante_y_queda_registrado(escena):
    tc, settings = escena
    _suscribir(settings, "BETO", "ADMINISTRADOR")
    r = tc.post(f"{URL}/BETO/rol", json={"rol": "CONTROL_CALIDAD", "password": CLAVE})
    assert r.status_code == 200 and r.json()["data"]["usuario"]["role"] == "CONTROL_CALIDAD"
    assert _push(settings) == {"BETO": "CONTROL_CALIDAD"}  # ya no recibe los avisos de administración
    assert _eventos(settings) == [("ANA", "BETO", "ROL", "ADMINISTRADOR -> CONTROL_CALIDAD")]
    assert tc.get(URL).json()["data"]["eventos"][0]["actor"] == "ANA"
    tc.post("/api/auth/logout")
    login_con_dispositivo_autorizado(tc, settings, "BETO", CLAVE)
    assert tc.get(URL).status_code == 403


def test_el_mismo_rol_no_registra_nada(escena):
    tc, settings = escena
    assert tc.post(f"{URL}/BETO/rol", json={"rol": "ADMINISTRADOR", "password": CLAVE}).status_code == 200
    assert _eventos(settings) == []


@pytest.mark.parametrize("ruta,cuerpo", [
    ("rol", {"rol": "MARKETING", "password": "otra"}),
    ("activo", {"activo": False, "password": "otra"}),
])
def test_contrasena_mala_no_cambia_nada_y_bloquea(escena, ruta, cuerpo):
    tc, settings = escena
    for _ in range(settings.MAX_LOGIN_ATTEMPTS):
        r = tc.post(f"{URL}/BETO/{ruta}", json=cuerpo)
        # No es NO_AUTENTICADO: la pantalla no debe mandar al login por esto.
        assert r.status_code == 401 and r.json()["errors"][0]["codigo"] == "CREDENCIALES_INVALIDAS"
    r = tc.post(f"{URL}/BETO/{ruta}", json={**cuerpo, "password": CLAVE})  # ya ni con la buena
    assert r.json()["errors"][0]["codigo"] == "CUENTA_BLOQUEADA"
    fila = _fila(settings, "BETO")
    assert (fila["role"], fila["active"]) == ("ADMINISTRADOR", 1) and _eventos(settings) == []


def test_rol_o_usuario_que_no_existen(escena):
    tc, settings = escena
    assert tc.post(f"{URL}/BETO/rol", json={"rol": "JEFE", "password": CLAVE}).status_code == 400
    assert tc.post(f"{URL}/NADIE/rol", json={"rol": "MARKETING", "password": CLAVE}).status_code == 400
    assert _eventos(settings) == []


# --- a quién no se puede tocar ------------------------------------------------

@pytest.mark.parametrize("nombre", ["ANA", "ana", "JOLARTE", "jolarte"])
def test_ni_uno_mismo_ni_el_principal(escena, nombre):
    tc, settings = escena
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="JOLARTE", password=CLAVE)
    for ruta, cuerpo in (("rol", {"rol": "MARKETING"}), ("activo", {"activo": False})):
        r = tc.post(f"{URL}/{nombre}/{ruta}", json={**cuerpo, "password": CLAVE})
        assert r.status_code == 400 and r.json()["errors"][0]["codigo"] == "OPERACION_USUARIO_INVALIDA"
    fila = _fila(settings, nombre)
    assert (fila["role"], fila["active"]) == ("ADMINISTRADOR", 1) and _eventos(settings) == []
    bloqueos = {u["username"]: u["bloqueo"] for u in tc.get(URL).json()["data"]["usuarios"]}
    assert bloqueos["ANA"] and bloqueos["JOLARTE"] and bloqueos["BETO"] is None


# --- último administrador ---------------------------------------------------------

def test_dos_administradores_que_se_quitan_a_la_vez_dejan_uno(escena):
    """Los dos hilos parten con permiso; solo uno puede ganar."""
    _, settings = escena
    largada, resultados = threading.Barrier(2), []

    def quitar(actor, otro):
        largada.wait()
        try:
            usuarios_service.cambiar_rol(settings, actor=actor, username=otro, rol="MARKETING")
            resultados.append("ok")
        except AuthorizationError:
            resultados.append("rechazado")

    hilos = [threading.Thread(target=quitar, args=p) for p in (("ANA", "BETO"), ("BETO", "ANA"))]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert sorted(resultados) == ["ok", "rechazado"]
    assert sorted(_fila(settings, n)["role"] for n in ("ANA", "BETO")) == ["ADMINISTRADOR", "MARKETING"]
    assert len(_eventos(settings)) == 1


@pytest.mark.parametrize("cambio", [
    lambda s: usuarios_service.cambiar_rol(s, actor="ANA", username="ANA", rol="MARKETING"),
    lambda s: usuarios_service.cambiar_activo(s, actor="ANA", username="ANA", activo=False),
])
def test_nunca_queda_sin_administrador_aunque_fallen_las_otras_barreras(escena, monkeypatch, cambio):
    _, settings = escena
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.set_active(conn, "BETO", False)  # un administrador INACTIVO no cuenta
    monkeypatch.setattr(usuarios_service, "_bloqueo", lambda *_: None)
    with pytest.raises(UsuarioOperationError, match="al menos un administrador activo"):
        cambio(settings)
    fila = _fila(settings, "ANA")
    assert (fila["role"], fila["active"]) == ("ADMINISTRADOR", 1) and _eventos(settings) == []


# --- activar y desactivar ------------------------------------------------------------

def test_desactivar_cierra_sesiones_y_avisos_y_se_puede_reactivar(escena):
    tc, settings = escena
    _suscribir(settings, "BETO", "ADMINISTRADOR")
    _suscribir(settings, "CALI", "CONTROL_CALIDAD")
    with history_db.session(settings.META_DB_PATH) as conn:
        token = auth_service.create_session(conn, username="BETO", expire_minutes=60, pepper=settings.SESSION_SECRET)
    assert tc.post(f"{URL}/BETO/activo", json={"activo": False, "password": CLAVE}).json()["data"]["aviso"] is None
    assert auth_service.resolve_session(settings, token) is None
    assert _push(settings) == {"CALI": "CONTROL_CALIDAD"}
    assert tc.post(f"{URL}/BETO/activo", json={"activo": True, "password": CLAVE}).status_code == 200
    # La sesión vieja no revive al reactivar: entra de nuevo con su contraseña.
    assert auth_service.resolve_session(settings, token) is None
    assert [e[2] for e in _eventos(settings)] == ["DESACTIVADO", "ACTIVADO"]


def test_si_supabase_falla_queda_desactivado_y_avisa(escena, monkeypatch):
    tc, settings = escena
    from app.api.routes import usuarios as ruta
    monkeypatch.setattr(ruta.supabase_lectura, "revocar_si_activo", lambda *_: False)
    r = tc.post(f"{URL}/CALI/activo", json={"activo": False, "password": CLAVE})
    assert r.status_code == 200 and "Supabase" in r.json()["data"]["aviso"]
    assert _fila(settings, "CALI")["active"] == 0


# --- permisos --------------------------------------------------------------------------

def test_dar_y_quitar_permiso(escena):
    tc, settings = escena
    cuerpo = {"permiso": "ALMACEN_REPUESTOS", "otorgado": True}
    for _ in range(2):  # repetirlo no duplica el registro
        assert tc.post(f"{URL}/cali/permisos", json=cuerpo).json()["data"]["usuario"]["permisos"] == ["ALMACEN_REPUESTOS"]
    with history_db.session(settings.META_DB_PATH) as conn:
        assert permisos_service.tiene(conn, "CALI", "ALMACEN_REPUESTOS")
    assert tc.post(f"{URL}/CALI/permisos", json={**cuerpo, "otorgado": False}).json()["data"]["usuario"]["permisos"] == []
    assert _eventos(settings) == [
        ("ANA", "CALI", "PERMISO_OTORGADO", "ALMACEN_REPUESTOS"),
        ("ANA", "CALI", "PERMISO_REVOCADO", "ALMACEN_REPUESTOS"),
    ]


@pytest.mark.parametrize("permiso", ["INVENTADO", "AUTORIDAD_CASOS"])
def test_permiso_que_no_se_ofrece(escena, permiso):
    tc, settings = escena
    assert tc.post(f"{URL}/CALI/permisos", json={"permiso": permiso, "otorgado": True}).status_code == 400
    assert _eventos(settings) == []


# --- registro y mascota ---------------------------------------------------------------------

def test_el_registro_no_se_edita_ni_se_borra(escena):
    tc, settings = escena
    tc.post(f"{URL}/CALI/permisos", json={"permiso": "MASCOTA", "otorgado": True})
    for sql in ("UPDATE usuario_eventos SET actor = 'X'", "DELETE FROM usuario_eventos"):
        with pytest.raises(sqlite3.IntegrityError), history_db.session(settings.META_DB_PATH) as conn:
            conn.execute(sql)
    assert len(_eventos(settings)) == 1


def test_la_mascota_no_lee_la_lista_de_usuarios(escena):
    tc, _ = escena
    assert URL not in catalogo_lecturas(tc.app.openapi())


def test_en_linea_segun_la_ultima_actividad(escena):
    tc, settings = escena

    def ana():
        return next(u for u in tc.get(URL).json()["data"]["usuarios"] if u["username"] == "ANA")

    assert ana()["en_linea"] is True
    with history_db.session(settings.META_DB_PATH) as conn:
        usuarios = {u["username"]: u for u in usuarios_service.listar(conn, "ANA")["usuarios"]}
        assert usuarios["BETO"]["en_linea"] is False and usuarios["BETO"]["visto"] is None
        conn.execute("UPDATE sessions SET last_access_at = '2026-01-01T10:00:00'")
        [vieja] = [u for u in usuarios_service.listar(conn, "ANA")["usuarios"] if u["username"] == "ANA"]
        assert vieja["en_linea"] is False and vieja["visto"] == "2026-01-01T10:00:00"
