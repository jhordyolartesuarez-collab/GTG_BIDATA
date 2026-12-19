"""«Ver como» (2026-12-19): el administrador mira con los permisos reales de otro rol y sin guardar nada."""
from app.api.deps import COOKIE_VER_COMO
from app.services import auth_service, history_db
from tests.conftest import login_con_dispositivo_autorizado
from tests.test_auth_api import ADMIN, _crear_admin

CLAVE = "ClaveSegura123"


def test_el_administrador_ve_lo_que_ve_operaciones_y_no_guarda(auth_client):
    client, settings = auth_client
    _crear_admin(settings)
    login_con_dispositivo_autorizado(client, settings, ADMIN, CLAVE)
    assert client.get("/api/admin/usuarios").status_code == 200

    client.cookies.set(COOKIE_VER_COMO, "OPERACIONES")
    yo = client.get("/api/auth/me").json()["data"]
    assert (yo["username"], yo["role"], yo["viendo_como"], yo["permisos"]) == (ADMIN, "OPERACIONES", "OPERACIONES", [])
    assert client.get("/api/operaciones").status_code != 403
    assert client.get("/api/admin/usuarios").status_code == 403  # el permiso real del rol, no el del administrador
    r = client.post("/api/operaciones/packing/P2026-108", json={"personas": 3})
    assert r.status_code == 423 and "OPERACIONES" in r.json()["errors"][0]["mensaje"]
    r = client.post("/api/auth/change-password", json={"current_password": CLAVE, "new_password": "OtraClave12345"})
    assert r.status_code == 423

    client.cookies.delete(COOKIE_VER_COMO)
    assert client.get("/api/auth/me").json()["data"]["role"] == "ADMINISTRADOR"
    assert client.get("/api/admin/usuarios").status_code == 200

    client.cookies.set(COOKIE_VER_COMO, "OPERACIONES")
    assert client.post("/api/auth/logout").status_code == 200  # cerrar sesión siempre se puede


def test_la_cookie_nunca_sube_permisos(auth_client):
    client, settings = auth_client
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="MARKET", password=CLAVE, role="MARKETING")
    login_con_dispositivo_autorizado(client, settings, "MARKET", CLAVE)
    for rol in ("ADMINISTRADOR", "OPERACIONES", "INVENTADO"):
        client.cookies.set(COOKIE_VER_COMO, rol)
        yo = client.get("/api/auth/me").json()["data"]
        assert (yo["role"], yo["viendo_como"]) == ("MARKETING", None)
        assert client.get("/api/operaciones").status_code == 403


def test_operaciones_activa_sus_avisos_y_conversa(auth_client):
    client, settings = auth_client
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="OPERA", password=CLAVE, role="OPERACIONES")
    login_con_dispositivo_autorizado(client, settings, "OPERA", CLAVE)
    r = client.post("/api/fotos-fuentes/push/suscripcion",
                    json={"endpoint": "https://push.example/1", "keys": {"p256dh": "a", "auth": "b"}})
    assert r.status_code == 200
    r = client.post("/api/fotos-fuentes/packing/UL/1/chat", json={"texto": "hola", "cliente_id": "x"})
    assert r.status_code == 200 and r.json()["data"]["usuario"] == "OPERA"
