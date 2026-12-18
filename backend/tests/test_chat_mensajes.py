"""Citar, reaccionar, destacar, reenviar, «leído por» y tarjetas de los chats (2026-12-03, docs/CHATS.md, parte 3)."""
from __future__ import annotations

import io
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from PIL import Image

from app.services import almacen_repuestos_service as alm
from app.services import chat_adjuntos_service as adj, chats_service, history_db, packing_chat_service as pk
from tests.test_almacen_repuestos import _avisos, _pedir, api, s, u  # noqa: F811,F401 -- fixtures

PACKING = "packing:P2026-88"
CHAT_PACKING = "/api/fotos-fuentes/packing/P2026/88/chat"


def _escribir(s, quien="MLUIS", texto="hola", numero=88, **extra):  # noqa: F811
    return pk.enviar(s, "P2026", numero, usuario=quien, texto=texto, **extra)[0]


def _url(chat, resto):
    return f"/api/mis-avisos/chats/{quote(chat, safe='')}/{resto}"


def _foto(s, quien, chat):  # noqa: F811
    datos = io.BytesIO()
    Image.new("RGB", (40, 20), "red").save(datos, "JPEG")
    return adj.guardar(s, quien, chat, "foto.jpg", datos.getvalue(), foto=True)


@pytest.fixture
def zk(monkeypatch):
    def fila(codigo, sku, nombre, marca):
        return SimpleNamespace(valores={"CODIGO": codigo, "SKU": sku, "NOMBRE": nombre, "MARCA": marca})
    modelos = {"TH308268": [fila("TH308268", "111", "ROTOMARTILLO 26MM", "TOTAL")],
               "XTH30": [fila("XTH30", "222", "OTRO", "TOTAL"), fila("XTH30", "223", "OTRO MAS", "TOTAL")]}
    monkeypatch.setattr(alm, "_zk", lambda _: ({}, modelos))
    monkeypatch.setattr(alm, "_skus_con_foto", lambda _: frozenset({"111"}))


# --- citar --------------------------------------------------------------------------------

def test_responder_cita_un_mensaje_de_ese_mismo_chat(s, api):  # noqa: F811
    primero = _escribir(s, texto="¿llegó el contenedor? " + "x" * 200)
    r = api("JSERNA").post(CHAT_PACKING, json={"texto": "sí", "responde_a": primero["id"]})
    cita = r.json()["data"]["cita"]
    assert (cita["id"], cita["usuario"], len(cita["texto"])) == (primero["id"], "MLUIS", 140)
    assert [m["cita"] for m in pk.listar(s, "P2026", 88)] == [None, cita]
    assert pk.listar(s, "P2026", 88, desde=primero["id"])[0]["cita"] == cita  # aunque lo citado no venga en la lista
    otro = _escribir(s, numero=89)
    for responde_a in (otro["id"], 999, "1", True, -1, 2**60):
        assert api("JSERNA").post(CHAT_PACKING, json={"texto": "sí", "responde_a": responde_a}).status_code == 404


def test_responder_en_una_solicitud_avisa_a_quien_se_cita_y_un_cambio_de_estado_no_se_cita(s):  # noqa: F811
    sid = _pedir(s)["id"]
    evento = alm.mensajes(s, u("TECNICO1"), sid)[0]
    with pytest.raises(Exception, match="no está en este chat"):
        alm.enviar_mensaje(s, u("TECNICO1"), sid, "qué pasó", responde_a=evento["id"])
    alm.enviar_mensaje(s, u("JSERNA"), sid, "@RDIAZ mira")
    mio = alm.enviar_mensaje(s, u("RDIAZ"), sid, "lo reviso")[0]
    alm.enviar_mensaje(s, u("TECNICO1"), sid, "gracias", responde_a=mio["id"])
    assert _avisos(s, "RDIAZ")[0]["mensaje"] == "TECNICO1: gracias"


# --- reaccionar y destacar ----------------------------------------------------------------

def test_una_reaccion_por_persona_se_cambia_y_se_quita(s, api):  # noqa: F811
    m = _escribir(s)
    ruta = _url(PACKING, f"mensajes/{m['id']}/reaccion")
    api("JSERNA").post(ruta, json={"emoji": "👍"})
    api("JSERNA").post(ruta, json={"emoji": "👍"})  # el mismo pedido dos veces no la quita
    r = api("JOLARTE").post(ruta, json={"emoji": "👍"}).json()["data"]["reacciones"]
    assert r == [{"emoji": "👍", "usuarios": ["JSERNA", "JOLARTE"]}] == pk.listar(s, "P2026", 88)[0]["reacciones"]
    api("JSERNA").post(ruta, json={"emoji": "❤️"})
    r = api("JOLARTE").post(ruta, json={"emoji": None}).json()["data"]["reacciones"]
    assert r == [{"emoji": "❤️", "usuarios": ["JSERNA"]}]
    assert api("JOLARTE").post(ruta, json={"emoji": "💣"}).status_code == 422
    assert api("JOLARTE").post(_url("packing:P2026-89", f"mensajes/{m['id']}/reaccion"), json={"emoji": "👍"}).status_code == 404
    assert api("TECNICO1").post(ruta, json={"emoji": "👍"}).status_code == 403
    assert api("RDIAZ").post(ruta, json={"emoji": "👍"}).status_code == 403  # mira el packing, pero no conversa


def test_destacados_son_de_cada_uno_y_solo_de_chats_que_todavia_ve(s, api):  # noqa: F811
    m, sid = _escribir(s, texto="guárdalo"), _pedir(s, mensaje="urgente")["id"]
    pedido = alm.mensajes(s, u("JSERNA"), sid)[-1]
    tc = api("JSERNA")
    tc.post(_url(PACKING, f"mensajes/{m['id']}/destacar"), json={"destacado": True})
    tc.post(_url(f"solicitud:{sid}", f"mensajes/{pedido['id']}/destacar"), json={"destacado": True})
    assert [(d["chat"], d["texto"], d["titulo"]) for d in tc.get("/api/mis-avisos/destacados").json()["data"]["destacados"]] == [
        (f"solicitud:{sid}", "urgente", f"Solicitud #{sid}"), (PACKING, "guárdalo", "Packing P2026-88")]
    assert pk.listar(s, "P2026", 88, usuario="JSERNA")[0]["destacado"] is True
    assert pk.listar(s, "P2026", 88, usuario="MLUIS")[0]["destacado"] is False
    with history_db.session(s.META_DB_PATH) as conn:  # dejó de ser encargado del almacén
        conn.execute("DELETE FROM permisos_funcionales WHERE username = 'JSERNA'")
    assert [d["chat"] for d in chats_service.destacados(s, u("JSERNA"))] == [PACKING]
    tc.post(_url(PACKING, f"mensajes/{m['id']}/destacar"), json={"destacado": False})
    assert chats_service.destacados(s, u("JSERNA")) == []


# --- reenviar -----------------------------------------------------------------------------

def test_reenviar_lleva_texto_y_fotos_sin_copiar_el_archivo_y_avisa_una_vez(s, api, monkeypatch):  # noqa: F811
    avisados = []
    monkeypatch.setattr(pk, "avisar", lambda *a: avisados.append(a[3]["texto"]))
    sid = _pedir(s)["id"]
    foto = _foto(s, "TECNICO1", f"solicitud:{sid}")
    m = alm.enviar_mensaje(s, u("TECNICO1"), sid, "así llegó", adjuntos=[foto["id"]])[0]
    antes = sorted((s.META_DB_PATH.parent / "chat_adjuntos").rglob("*"))
    pedido = {"origen": f"solicitud:{sid}", "mensaje_id": m["id"], "cliente_id": "c1"}
    for _ in range(2):  # el mismo pedido dos veces
        assert api("JSERNA").post(_url(PACKING, "reenviar"), json=pedido).status_code == 200
    copias = pk.listar(s, "P2026", 88)
    assert [(c["usuario"], c["texto"], c["reenviado"]) for c in copias] == [("JSERNA", "así llegó", True)]
    assert avisados == ["así llegó"] and sorted((s.META_DB_PATH.parent / "chat_adjuntos").rglob("*")) == antes
    copia = copias[0]["adjuntos"][0]
    assert copia["id"] != foto["id"]
    # MLUIS no ve la solicitud, pero sí lo que le reenviaron al packing.
    assert api("MLUIS").get(f"/api/mis-avisos/adjuntos/{copia['id']}", params={"mini": 1}).status_code == 200
    assert api("MLUIS").get(f"/api/mis-avisos/adjuntos/{foto['id']}").status_code == 404


def test_reenviar_exige_entrar_a_los_dos_chats_y_un_arroba_no_abre_la_solicitud(s, api):  # noqa: F811
    m, sid = _escribir(s, texto="@RDIAZ mira esto"), _pedir(s)["id"]
    pedido = {"origen": PACKING, "mensaje_id": m["id"], "cliente_id": "c1"}
    assert api("TECNICO1").post(_url(f"solicitud:{sid}", "reenviar"), json=pedido).status_code == 403  # no ve el packing
    assert api("MLUIS").post(_url(f"solicitud:{sid}", "reenviar"), json=pedido).status_code == 404  # no ve la solicitud
    assert api("JSERNA").post(_url(f"solicitud:{sid}", "reenviar"), json=pedido).status_code == 200
    assert alm.mensajes(s, u("TECNICO1"), sid)[-1]["texto"] == "@RDIAZ mira esto"
    with pytest.raises(alm.AlmacenNoEncontradoError):
        alm.mensajes(s, u("RDIAZ"), sid)


# --- leído por ----------------------------------------------------------------------------

def test_leido_por_es_la_gente_del_chat(s, api):  # noqa: F811
    m, sid = _escribir(s), _pedir(s)["id"]
    api("JSERNA").post(f"/api/mis-avisos/leido/{PACKING}/{m['id']}")
    api("MKT").post(f"/api/mis-avisos/leido/{PACKING}/{m['id']}")  # mira packings, pero no es del chat
    assert api("MLUIS").get(CHAT_PACKING).json()["data"]["leidos"] == {"JOLARTE": 0, "JSERNA": m["id"], "MLUIS": 0}
    ruta = f"/api/almacen/solicitudes/{sid}/mensajes"
    assert api("TECNICO1").get(ruta).json()["data"]["leidos"] == {"JSERNA": 0, "TECNICO1": 0}
    alm.enviar_mensaje(s, u("JSERNA"), sid, "@RDIAZ mira")
    alm.enviar_mensaje(s, u("JOLARTE"), sid, "ya lo veo")
    assert set(api("TECNICO1").get(ruta).json()["data"]["leidos"]) == {"JSERNA", "TECNICO1", "RDIAZ", "JOLARTE"}


# --- tarjetas -----------------------------------------------------------------------------

def test_tarjeta_de_repuesto_la_arma_el_servidor(s, api):  # noqa: F811
    tc = api("TECNICO1")
    hallados = tc.get("/api/mis-avisos/tarjetas", params={"tipo": "repuesto", "q": "muela md-200"}).json()["data"]["tarjetas"]
    assert [(t["clave"], t["titulo"], t["detalle"]) for t in hallados] == [("22749", "MUELA P/ESMERIL MD-200A", "Código 22749")]
    sid = _pedir(s)["id"]
    r = tc.post(f"/api/almacen/solicitudes/{sid}/mensajes", json={
        "tarjeta": {"tipo": "repuesto", "clave": "22749", "titulo": "inventado"}})
    assert r.json()["data"]["mensaje"]["tarjeta"] == hallados[0] and r.json()["data"]["mensaje"]["texto"] == ""
    ultimo = {c["chat"]: c for c in chats_service.listar(s, u("JSERNA"))}[f"solicitud:{sid}"]["ultimo"]
    assert ultimo["texto"] == "🔩 MUELA P/ESMERIL MD-200A" and "tarjeta" not in ultimo
    assert "🔩 MUELA" in _avisos(s, "JSERNA")[0]["mensaje"]
    for mala in ({"tipo": "repuesto", "clave": "no-existe"}, {"tipo": "otro", "clave": "22749"}, {"tipo": "repuesto"}):
        assert tc.post(f"/api/almacen/solicitudes/{sid}/mensajes", json={"texto": "x", "tarjeta": mala}).status_code == 400
    assert api("JOLARTE").post(CHAT_PACKING, json={"texto": "x", "tarjeta": "hola"}).status_code == 400


def test_tarjeta_de_modelo_solo_para_quien_ve_productos_y_sin_elegir_entre_filas(s, api, zk):  # noqa: F811
    tc = api("MLUIS")
    hallados = tc.get("/api/mis-avisos/tarjetas", params={"tipo": "modelo", "q": "th30"}).json()["data"]["tarjetas"]
    assert [(t["clave"], t["detalle"], t["foto_sku"]) for t in hallados] == [
        ("TH308268", "ROTOMARTILLO 26MM · TOTAL", "111"), ("XTH30", "TOTAL", None)]
    r = tc.post(CHAT_PACKING, json={"texto": "este", "tarjeta": {"tipo": "modelo", "clave": "th308268"}})
    assert r.json()["data"]["tarjeta"] == hallados[0]
    assert api("TECNICO1").get("/api/mis-avisos/tarjetas", params={"tipo": "modelo", "q": "th30"}).status_code == 403


def test_sin_zk_la_tarjeta_de_modelo_se_niega_y_la_de_repuesto_sigue(s, api):  # noqa: F811
    tc = api("MLUIS")
    assert tc.get("/api/mis-avisos/tarjetas", params={"tipo": "modelo", "q": "th30"}).status_code == 400
    assert len(tc.get("/api/mis-avisos/tarjetas", params={"tipo": "repuesto", "q": "polea"}).json()["data"]["tarjetas"]) == 1


# --- servidor que ya tenía mensajes --------------------------------------------------------

def test_los_mensajes_de_antes_se_leen_igual(s):  # noqa: F811
    sid = _pedir(s, mensaje="viejo")["id"]
    for m in alm.mensajes(s, u("TECNICO1"), sid):
        assert (m["reacciones"], m["destacado"], m["cita"], m["tarjeta"], m["reenviado"]) == ([], False, None, None, False)


# --- editar y eliminar, como en WhatsApp (2026-12-18) ---------------------------------------

def test_editar_solo_quien_lo_escribio_y_en_15_minutos_sin_tocar_el_original(s, api, monkeypatch):  # noqa: F811
    from datetime import timedelta
    from app.services import chat_mensajes_service as cm
    m = _escribir(s, texto="hola @JSERNA")
    ruta = _url(PACKING, f"mensajes/{m['id']}/editar")
    assert api("JSERNA").post(ruta, json={"texto": "no es mío"}).status_code == 409
    assert api("MLUIS").post(ruta, json={"texto": "   "}).status_code == 409  # sin fotos no queda vacío
    assert api("MLUIS").post(ruta, json={"texto": " hola, corregido "}).status_code == 200
    visto = pk.listar(s, "P2026", 88, usuario="JSERNA")[0]
    assert (visto["texto"], visto["editado"], visto["eliminado"]) == ("hola, corregido", True, False)
    with history_db.session(s.META_DB_PATH) as conn:
        assert conn.execute("SELECT texto FROM packing_mensajes WHERE id = ?", (m["id"],)).fetchone()[0] == "hola @JSERNA"
    monkeypatch.setattr(cm, "EDITAR_HASTA", timedelta(0))
    assert api("MLUIS").post(ruta, json={"texto": "tarde"}).status_code == 409


def test_eliminar_para_todos_deja_el_aviso_y_para_mi_lo_quita_solo_a_mi(s, api, monkeypatch):  # noqa: F811
    from datetime import timedelta
    from app.services import chat_mensajes_service as cm
    m = _escribir(s, texto="secreto", adjuntos=[_foto(s, "MLUIS", PACKING)["id"]])
    _escribir(s, quien="JSERNA", texto="ok", responde_a=m["id"])
    api("JSERNA").post(_url(PACKING, f"mensajes/{m['id']}/reaccion"), json={"emoji": "👍"})
    ruta = _url(PACKING, f"mensajes/{m['id']}/eliminar")
    assert api("JSERNA").post(ruta, json={"para_todos": True}).status_code == 409  # no es suyo
    monkeypatch.setattr(cm, "ELIMINAR_HASTA", timedelta(0))
    assert api("MLUIS").post(ruta, json={"para_todos": True}).status_code == 409  # fuera de plazo
    monkeypatch.undo()
    assert api("MLUIS").post(ruta, json={"para_todos": True}).status_code == 200
    borrado, respuesta = pk.listar(s, "P2026", 88, usuario="JSERNA")
    assert (borrado["eliminado"], borrado["texto"], borrado["adjuntos"], borrado["reacciones"]) == (True, "", [], [])
    assert respuesta["cita"]["texto"] == cm.ELIMINADO
    assert api("JSERNA").post(_url(PACKING, f"mensajes/{m['id']}/reaccion"), json={"emoji": "👍"}).status_code == 404
    assert chats_service.listar(s, u("JSERNA"))[0]["ultimo"]["texto"] == "ok"
    # «Para mí»: también el aviso de eliminado, y solo para quien lo pide.
    assert api("JSERNA").post(ruta, json={"para_todos": False}).status_code == 200
    assert [x["id"] for x in pk.listar(s, "P2026", 88, usuario="JSERNA")] == [respuesta["id"]]
    assert len(pk.listar(s, "P2026", 88, usuario="MLUIS")) == 2


def test_leido_en_un_equipo_quita_el_aviso_en_los_otros_menos_en_iphone(s, api):  # noqa: F811
    from unittest.mock import patch
    from app.services import notification_service as ns
    equipos = ["https://push.example/a", "https://push.example/b", "https://web.push.apple.com/c"]
    with history_db.session(s.META_DB_PATH) as conn:
        for e in equipos:
            ns.guardar_suscripcion(conn, e, "p", "a", usuario="JSERNA", rol="CONTROL_CALIDAD")
    with patch("app.services.notification_service.webpush") as push:
        pk.avisar(s, "P2026", 88, _escribir(s, texto="llegó"))
        assert push.call_count == 3
        push.reset_mock()
        api("JSERNA").post(f"/api/mis-avisos/leido/{quote(PACKING, safe='')}/999", json={"endpoint": equipos[0]})
        assert [c.kwargs["subscription_info"]["endpoint"] for c in push.call_args_list] == [equipos[1]]
        assert '"cerrar": "packing:P2026-88"' in push.call_args.kwargs["data"]
        push.reset_mock()
        api("JSERNA").post(f"/api/mis-avisos/leido/{quote(PACKING, safe='')}/999")  # ya no queda nada que quitar
        push.assert_not_called()
