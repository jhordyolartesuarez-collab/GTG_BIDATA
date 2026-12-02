"""«Mis avisos» (2026-12-02): cada persona elige qué le llega al celular. Base auxiliar en tmp_path, sesión real."""
from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from tests.conftest import login_con_dispositivo_autorizado

from app.services import (
    almacen_repuestos_service, auth_service, history_db, mis_avisos_service as avisos, notification_service,
    packing_chat_service,
)
from app.services.mascota_gemini_service import catalogo_lecturas

CLAVE = "clave-segura-1"
URL = "/api/mis-avisos"
CHAT = "packing:P2026-88"


@pytest.fixture
def escena(auth_client, monkeypatch):
    """ANA administra; CALI y BETO son de calidad. Sesión de ANA; los push se guardan en vez de enviarse."""
    tc, settings = auth_client
    with history_db.session(settings.META_DB_PATH) as conn:
        for nombre, rol in (("ANA", "ADMINISTRADOR"), ("CALI", "CONTROL_CALIDAD"), ("BETO", "CONTROL_CALIDAD"),
                            ("MARK", "MARKETING")):
            auth_service.create_user(conn, username=nombre, password=CLAVE, role=rol)
            conn.execute("INSERT INTO web_push_subscriptions VALUES (?, 'p', 'a', 'x', ?, ?)", (f"e-{nombre}", nombre, rol))
        conn.execute("INSERT INTO web_push_subscriptions VALUES ('e-vieja', 'p', 'a', 'x', NULL, NULL)")
    enviados: dict = {}

    def _push(_s, _c, subs, payload):
        for s in subs:
            enviados[s["usuario"]] = json.loads(payload(s) if callable(payload) else payload)

    monkeypatch.setattr(notification_service, "_push", _push)
    assert login_con_dispositivo_autorizado(tc, settings, "ANA", CLAVE).status_code == 200
    return SimpleNamespace(tc=tc, settings=settings, enviados=enviados)


def _prefs(e, usuario, **cambios):
    with history_db.session(e.settings.META_DB_PATH) as conn:
        avisos.guardar_preferencias(conn, usuario, cambios)


def _mensaje(e, quien="ANA", texto="hola"):
    e.enviados.clear()
    mensaje, _ = packing_chat_service.enviar(e.settings, "P2026", 88, texto=texto, usuario=quien)
    packing_chat_service.avisar(e.settings, "P2026", 88, mensaje)
    return e.enviados


def _jpeg(lado=(800, 400)):
    b = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "dato privado"
    Image.new("RGB", lado, "red").save(b, "JPEG", exif=exif)
    return b.getvalue()


# --- a quién le llega -----------------------------------------------------

def test_sin_preferencias_todo_sigue_como_antes(escena):
    assert set(_mensaje(escena)) == {"CALI", "BETO", None}


def test_packing_todos_participo_o_ninguno(escena):
    _prefs(escena, "CALI", packing="PARTICIPO")
    _prefs(escena, "BETO", packing="NINGUNO")
    assert set(_mensaje(escena)) == {None}
    _mensaje(escena, "CALI", "yo también")  # CALI ya escribió en este chat
    assert set(_mensaje(escena)) == {"CALI", None}


def test_chat_silenciado_solo_calla_ese_chat_y_vence(escena):
    with history_db.session(escena.settings.META_DB_PATH) as conn:
        avisos.silenciar(conn, "CALI", CHAT, "8H")
        avisos.silenciar(conn, "BETO", "packing:P2026-89", "SIEMPRE")
    assert set(_mensaje(escena)) == {"BETO", None}
    with history_db.session(escena.settings.META_DB_PATH) as conn:
        conn.execute("UPDATE chat_ajustes SET silenciado_hasta = '2020-01-01T00:00:00' WHERE usuario = 'CALI'")
    assert set(_mensaje(escena)) == {"CALI", "BETO", None}


def test_texto_oculto_no_manda_ni_quien_ni_que(escena):
    _prefs(escena, "CALI", ocultar_texto=True)
    with history_db.session(escena.settings.META_DB_PATH) as conn:
        avisos.guardar_foto(conn, "ANA", avisos.preparar_foto(_jpeg()))
    e = _mensaje(escena, texto="secreto")
    crudo = json.dumps(e["CALI"])
    assert "secreto" not in crudo and "ANA" not in crudo and e["CALI"]["chat"]["oculto"] is True
    assert e["CALI"]["chat"]["leer"] == e["BETO"]["chat"]["leer"]
    assert "secreto" in json.dumps(e["BETO"]) and e["BETO"]["chat"]["foto"].startswith("/api/mis-avisos/foto/ANA?v=")


def test_almacen_apagado_y_texto_oculto(escena):
    e = escena
    _prefs(e, "CALI", almacen=False)
    _prefs(e, "BETO", ocultar_texto=True)
    for quien in ("CALI", "BETO"):
        notification_service.push_a_usuario(e.settings, quien, "📦 Solicitud #5", "ANA pidió 3", "/x")
    assert "CALI" not in e.enviados
    assert e.enviados["BETO"]["mensaje"] == "Tienes un aviso nuevo."


def test_administracion_se_apaga_pero_un_guardado_incierto_siempre_avisa(escena):
    e = escena
    _prefs(e, "ANA", administracion=False)
    with history_db.session(e.settings.META_DB_PATH) as conn:
        notification_service.enviar(e.settings, conn, "COPILOT_REVISION", "revisar", "/x")
        assert "ANA" not in e.enviados
        notification_service.enviar(e.settings, conn, "RECONCILIACION_PENDIENTE", "incierto", "/x")
        assert "ANA" in e.enviados
        assert conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 2  # la campana guarda las dos


def test_la_foto_de_quien_escribe_va_en_el_aviso_del_almacen(escena):
    with history_db.session(escena.settings.META_DB_PATH) as conn:
        avisos.guardar_foto(conn, "ANA", avisos.preparar_foto(_jpeg()))
        salida = almacen_repuestos_service.Avisos()
        almacen_repuestos_service._avisar(conn, salida, ["CALI"], 5, "ANA escribió", excluir="ANA", texto="hola")
    assert salida.push[0][4]["foto"].startswith("/api/mis-avisos/foto/ANA?v=")


# --- pantalla -------------------------------------------------------------

def test_preferencias_por_http(escena):
    tc = escena.tc
    assert tc.get(URL).json()["data"] == {
        "preferencias": {"packing": "TODOS", "almacen": True, "administracion": True, "ocultar_texto": False},
        "silenciados": [], "foto": None}
    tc.post(URL, json={"packing": "NINGUNO"})
    r = tc.post(URL, json={"ocultar_texto": True})
    assert r.json()["data"]["preferencias"] == {
        "packing": "NINGUNO", "almacen": True, "administracion": True, "ocultar_texto": True}
    assert tc.post(URL, json={"packing": "OTRO"}).status_code == 422
    with history_db.session(escena.settings.META_DB_PATH) as conn:  # solo lo mío
        assert avisos.preferencias(conn, "CALI")["packing"] == "TODOS"


def test_silenciar_y_quitar_por_http(escena):
    tc = escena.tc
    r = tc.post(f"{URL}/silenciar", json={"chat": CHAT, "cuanto": "SIEMPRE"})
    assert r.json()["data"]["silenciado_hasta"] == "SIEMPRE"
    tc.post(f"{URL}/silenciar", json={"chat": "solicitud:5", "cuanto": "1SEM"})
    s = tc.get(URL).json()["data"]["silenciados"]
    assert [(x["nombre"], x["enlace"]) for x in s] == [
        ("Packing P2026-88", "/fotos-fuentes/plantilla?prefijo=P2026&numero=88&chat=1"),
        ("Solicitud #5", "/almacen/solicitudes/5")]
    assert tc.post(f"{URL}/silenciar", json={"chat": CHAT}).json()["data"]["silenciado_hasta"] is None
    assert len(tc.get(URL).json()["data"]["silenciados"]) == 1
    for malo in ("otro:1", "packing:P2026", "solicitud:x", "packing:../a-1"):
        assert tc.post(f"{URL}/silenciar", json={"chat": malo, "cuanto": "8H"}).status_code == 400


def test_leido_nunca_retrocede_y_el_silencio_sigue(escena):
    tc = escena.tc
    tc.post(f"{URL}/silenciar", json={"chat": CHAT, "cuanto": "SIEMPRE"})
    assert tc.post(f"{URL}/leido/packing%3AP2026-88/9").json()["data"]["leido_hasta"] == 9
    assert tc.post(f"{URL}/leido/{CHAT}/4").json()["data"] == {**avisos.SIN_AJUSTES, "silenciado_hasta": "SIEMPRE", "leido_hasta": 9}
    assert tc.get(f"{URL}/chats/{CHAT}").json()["data"]["leido_hasta"] == 9
    assert tc.post(f"{URL}/leido/{CHAT}/{10**30}").status_code == 422
    assert tc.post(avisos.url_leido(CHAT, 12)).json()["data"]["leido_hasta"] == 12


def test_foto_se_reduce_sin_datos_privados_y_se_quita(escena):
    tc = escena.tc
    url = tc.post(f"{URL}/foto", content=_jpeg()).json()["data"]["foto"]
    r = tc.get(url)
    assert r.headers["content-type"] == "image/jpeg" and "private" in r.headers["cache-control"]
    img = Image.open(io.BytesIO(r.content))
    assert img.size == (192, 192) and not dict(img.getexif()) and b"dato privado" not in r.content
    assert tc.get(f"{URL}/fotos").json()["data"]["fotos"] == {"ANA": url}
    tc.post(f"{URL}/foto/quitar")
    assert tc.get(url).status_code == 404


@pytest.mark.parametrize("datos", [b"", b"<svg onload=alert(1)>", b"GIF89a" + b"0" * 50, _jpeg()[:200],
                                   b"x" * (avisos.MAX_FOTO_BYTES + 1)],
                         ids=["vacio", "svg", "gif", "cortada", "enorme"])
def test_lo_que_no_es_foto_se_rechaza(escena, datos):
    assert escena.tc.post(f"{URL}/foto", content=datos).status_code == 400
    assert escena.tc.get(URL).json()["data"]["foto"] is None


def test_aviso_de_prueba_ignora_lo_apagado(escena):
    _prefs(escena, "ANA", almacen=False, packing="NINGUNO", administracion=False)
    assert escena.tc.post(f"{URL}/probar").json()["data"] == {"dispositivos": 1}
    assert set(escena.enviados) == {"ANA"}


def test_marketing_no_entra_y_la_mascota_no_lo_lee(escena):
    assert login_con_dispositivo_autorizado(escena.tc, escena.settings, "MARK", CLAVE).status_code == 200
    assert escena.tc.get(URL).status_code == 403
    assert "mis-avisos" not in catalogo_lecturas(escena.tc.app.openapi())
