"""Lista de chats y personalización por chat (2026-12-02, docs/CHATS.md). Base auxiliar en tmp_path."""
from __future__ import annotations

from app.services import almacen_repuestos_service as alm
from app.services import chats_service, history_db, mis_avisos_service as avisos, packing_chat_service as pk
from tests.test_almacen_repuestos import _pedir, api, s, u  # noqa: F401 -- fixtures

URL = "/api/mis-avisos/chats"


def _escribir(s, quien, texto, numero=88):  # noqa: F811
    return pk.enviar(s, "P2026", numero, usuario=quien, texto=texto)[0]


def _chats(s, quien):  # noqa: F811
    return {c["chat"]: c for c in chats_service.listar(s, u(quien))}


def test_cada_quien_ve_solo_sus_chats(s):  # noqa: F811
    _escribir(s, "MLUIS", "hola")
    sid = _pedir(s)["id"]
    packing, solicitud = "packing:P2026-88", f"solicitud:{sid}"
    assert set(_chats(s, "JOLARTE")) == set(_chats(s, "JSERNA")) == {packing, solicitud}
    assert set(_chats(s, "MLUIS")) == {packing}  # calidad sin el almacén: no es su solicitud
    assert set(_chats(s, "TECNICO1")) == {solicitud}  # nunca los packings
    assert _chats(s, "RDIAZ") == {}  # GARANTIAS mira packings, pero no su chat
    alm.enviar_mensaje(s, u("JSERNA"), sid, "@RDIAZ mira esto")
    assert set(_chats(s, "RDIAZ")) == {solicitud}


def test_sin_leer_ultimo_mensaje_y_orden(s):  # noqa: F811
    _escribir(s, "MLUIS", "uno")
    ultimo = _escribir(s, "MLUIS", "dos")
    _escribir(s, "JOLARTE", "lo mío", numero=89)
    chats = chats_service.listar(s, u("JOLARTE"))
    assert [c["chat"] for c in chats] == ["packing:P2026-89", "packing:P2026-88"]
    assert (chats[0]["sin_leer"], chats[1]["sin_leer"]) == (0, 2)  # lo propio no cuenta
    assert chats[1]["ultimo"]["texto"] == "dos" and chats[1]["titulo"] == "Packing P2026-88"
    with history_db.session(s.META_DB_PATH) as conn:
        avisos.marcar_leido(conn, "JOLARTE", "packing:P2026-88", ultimo["id"])
        avisos.personalizar(conn, "JOLARTE", "packing:P2026-88", {"fijado": True})
    chats = chats_service.listar(s, u("JOLARTE"))
    assert [c["chat"] for c in chats] == ["packing:P2026-88", "packing:P2026-89"]  # fijado: arriba
    assert chats[0]["sin_leer"] == 0
    assert _chats(s, "JSERNA")["packing:P2026-88"]["sin_leer"] == 2  # lo leído es de cada uno


def test_una_solicitud_cuenta_mensajes_y_no_los_cambios_de_estado(s):  # noqa: F811
    sid = _pedir(s, mensaje="lo necesito hoy")["id"]
    chat = _chats(s, "JSERNA")[f"solicitud:{sid}"]
    assert chat["sin_leer"] == 1 and chat["detalle"] == "ENVIADA"
    assert chat["titulo"] == f"Solicitud #{sid} · MUELA P/ESMERIL MD-200A"


def test_un_chat_nunca_abierto_no_cuenta_toda_su_historia(s):  # noqa: F811
    _escribir(s, "MLUIS", "viejo")
    with history_db.session(s.META_DB_PATH) as conn:
        conn.execute("UPDATE packing_mensajes SET creado_at = '2020-01-01T00:00:00+00:00'")
    assert _chats(s, "JSERNA")["packing:P2026-88"]["sin_leer"] == 0


def test_personalizar_es_de_cada_uno_y_no_toca_lo_demas(api, s):  # noqa: F811
    _escribir(s, "MLUIS", "hola")
    tc, chat = api("JSERNA"), "packing:P2026-88"
    tc.post("/api/mis-avisos/silenciar", json={"chat": chat, "cuanto": "SIEMPRE"})
    r = tc.post(f"{URL}/{chat}/personalizar", json={"color": "morado", "nombre": "  El   grande "})
    assert r.status_code == 200
    tc.post(f"{URL}/{chat}/personalizar", json={"fondo": "liso", "letra": "grande", "fijado": True})
    mio = {c["chat"]: c for c in tc.get(URL).json()["data"]["chats"]}[chat]
    assert {c: mio[c] for c in avisos.PERSONALIZABLE} == {
        "nombre": "El grande", "color": "morado", "fondo": "liso", "letra": "grande", "fijado": True}
    assert mio["silenciado_hasta"] == "SIEMPRE"
    assert tc.post(f"{URL}/{chat}/personalizar", json={"color": None, "nombre": " "}).json()["data"]["color"] is None
    assert tc.get(f"{URL}/{chat}").json()["data"]["nombre"] is None
    assert _chats(s, "JOLARTE")[chat]["fondo"] is None  # nadie más lo ve


def test_personalizar_rechaza_lo_que_no_existe(api):  # noqa: F811
    tc = api("JSERNA")
    for cuerpo in ({"color": "#fff"}, {"fondo": "url(x)"}, {"letra": "99px"}, {"nombre": "x" * 41}):
        assert tc.post(f"{URL}/packing:P2026-88/personalizar", json=cuerpo).status_code == 422
    assert tc.post(f"{URL}/otro:1/personalizar", json={"color": "tinta"}).status_code == 400
    assert api("MKT").get(URL).status_code == 403


def test_pasado_el_tope_se_ven_los_mensajes_nuevos(s, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pk, "_MAX_LISTA", 3)
    for n in range(5):
        _escribir(s, "MLUIS", str(n))
    assert [m["texto"] for m in pk.listar(s, "P2026", 88)] == ["2", "3", "4"]
