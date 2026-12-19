"""Fotos y archivos de los chats, y la foto y el fondo que cada persona le pone a un chat (2026-12-02, docs/CHATS.md)."""
from __future__ import annotations

import io
import sqlite3
from urllib.parse import quote

import pytest
from PIL import Image

from app.services import almacen_repuestos_service as alm
from app.services import chat_adjuntos_service as adj, chats_service, history_db, packing_chat_service as pk
from tests.test_almacen_repuestos import _pedir, api, s, u  # noqa: F811,F401 -- fixtures

PACKING = "packing:P2026-88"


def _foto(ancho=3000, alto=1500, formato="JPEG"):
    salida = io.BytesIO()
    img = Image.new("RGB", (ancho, alto), "red")
    exif = Image.Exif()
    exif[0x010F] = "MARCA DEL CELULAR"
    img.save(salida, formato, exif=exif)
    return salida.getvalue()


def _subir(s, quien="MLUIS", chat=PACKING, nombre="foto.jpg", datos=None, foto=True):  # noqa: F811
    return adj.guardar(s, quien, chat, nombre, datos or _foto(), foto=foto)


def _carpeta(s):  # noqa: F811
    return [p for p in (s.META_DB_PATH.parent / "chat_adjuntos").rglob("*") if p.is_file()]


def _url(chat, resto="adjuntos"):
    return f"/api/mis-avisos/chats/{quote(chat, safe='')}/{resto}"


def test_una_foto_se_reduce_sin_datos_del_celular_y_se_ve_en_el_chat(s, api):  # noqa: F811
    tc = api("MLUIS")
    subida = tc.post(_url(PACKING), params={"nombre": r"C:\fotos\DSC 01.png", "foto": 1}, content=_foto(formato="PNG")).json()["data"]
    assert (subida["nombre"], subida["ancho"], subida["alto"], subida["foto"]) == ("DSC 01.jpg", 2560, 1280, True)
    r = tc.post("/api/fotos-fuentes/packing/P2026/88/chat", json={"texto": "", "adjuntos": [subida["id"]]})
    assert r.status_code == 200 and r.json()["data"]["adjuntos"] == [subida]
    assert pk.listar(s, "P2026", 88)[0]["adjuntos"] == [subida]
    grande = tc.get(f"/api/mis-avisos/adjuntos/{subida['id']}")
    mini = tc.get(f"/api/mis-avisos/adjuntos/{subida['id']}", params={"mini": 1})
    assert grande.headers["content-type"] == "image/jpeg" and grande.headers["content-disposition"].startswith("inline")
    imagenes = [Image.open(io.BytesIO(r.content)) for r in (grande, mini)]
    assert [i.size for i in imagenes] == [(2560, 1280), (480, 240)] and not any(dict(i.getexif()) for i in imagenes)


def test_un_archivo_llega_tal_cual_y_nunca_se_abre_como_pagina(s, api):  # noqa: F811
    tc = api("MLUIS")
    datos = b"<html><script>alert(1)</script></html>"
    for nombre in ("falso.pdf", "notas.txt"):
        a = _subir(s, nombre=nombre, datos=datos, foto=False)
        r = tc.get(f"/api/mis-avisos/adjuntos/{a['id']}")
        assert r.content == datos and r.headers["content-type"] == "application/octet-stream"
        assert r.headers["content-disposition"].startswith("attachment") and r.headers["x-content-type-options"] == "nosniff"
    pdf = _subir(s, nombre="Lista de precios ñ.pdf", datos=b"%PDF-1.7 x", foto=False)
    r = tc.get(f"/api/mis-avisos/adjuntos/{pdf['id']}")
    assert r.headers["content-type"] == "application/pdf" and r.headers["content-disposition"].startswith("inline")


@pytest.mark.parametrize("nombre, datos, foto", [
    ("virus.exe", b"x", False), ("pagina.html", b"x", False), ("dibujo.svg", b"x", False), ("sin extension", b"x", False),
    ("factura.pdf\u202e.exe", b"x", False), ("a.pdf", b"", False), ("a.pdf", b"x" * (adj.MAX_BYTES + 1), False),
    ("no-es-foto.jpg", b"hola", True),
], ids=["exe", "html", "svg", "sin-extension", "extension-escondida", "vacio", "muy-pesado", "no-es-foto"])
def test_lo_que_no_se_puede_mandar(s, api, nombre, datos, foto):  # noqa: F811
    r = api("MLUIS").post(_url(PACKING), params={"nombre": nombre, "foto": foto}, content=datos)
    assert r.status_code == 400 and _carpeta(s) == []


def test_el_nombre_se_limpia(s):  # noqa: F811
    assert _subir(s, nombre='../../../etc/a<b>:"c.PDF', datos=b"x", foto=False)["nombre"] == "abc.pdf"
    assert len(_subir(s, nombre="n" * 300 + ".pdf", datos=b"x", foto=False)["nombre"]) == 104


def test_solo_quien_conversa_en_el_chat_sube_y_ve(s, api):  # noqa: F811
    sid = _pedir(s)["id"]
    chat = f"solicitud:{sid}"
    a = _subir(s, "TECNICO1", chat)
    alm.enviar_mensaje(s, u("TECNICO1"), sid, "", None, [a["id"]])
    ver = f"/api/mis-avisos/adjuntos/{a['id']}"
    assert {q: api(q).get(ver).status_code for q in ("TECNICO1", "JSERNA")} == {"TECNICO1": 200, "JSERNA": 200}
    assert api("MLUIS").get(ver).status_code in (403, 404)  # no es su solicitud
    assert api("MLUIS").post(_url(chat), params={"nombre": "a.pdf"}, content=b"x").status_code in (403, 404)
    # Conversa en los packings quien los ve: garantías sí, un técnico no.
    assert {q: api(q).post(_url(PACKING), params={"nombre": "a.pdf"}, content=b"x").status_code
            for q in ("TECNICO1", "RDIAZ")} == {"TECNICO1": 403, "RDIAZ": 200}
    assert api("TECNICO1").post(_url("packing:../x-1"), params={"nombre": "a.pdf"}, content=b"x").status_code in (400, 404)
    sin_mandar = _subir(s, "MLUIS")
    assert api("JSERNA").get(f"/api/mis-avisos/adjuntos/{sin_mandar['id']}").status_code == 404


def test_no_se_manda_lo_de_otro_ni_lo_de_otro_chat_y_el_mensaje_no_queda_a_medias(s):  # noqa: F811
    de_otro, de_otro_chat = _subir(s, "JSERNA"), _subir(s, "MLUIS", "packing:P2026-89")
    for a in (de_otro, de_otro_chat):
        with pytest.raises(adj.ChatAdjuntoError):
            pk.enviar(s, "P2026", 88, usuario="MLUIS", texto="mira", adjuntos=[a["id"]])
    assert pk.listar(s, "P2026", 88) == []
    with pytest.raises(adj.ChatAdjuntoError):
        adj.validar_ids(["a" * 32] * 11)
    with pytest.raises(adj.ChatAdjuntoError):
        adj.validar_ids(["../../x"])


def test_reintentar_el_mismo_mensaje_no_lo_duplica(s):  # noqa: F811
    a = _subir(s)
    uno, nuevo = pk.enviar(s, "P2026", 88, usuario="MLUIS", texto="", cliente_id="c1", adjuntos=[a["id"]])
    dos, otra_vez = pk.enviar(s, "P2026", 88, usuario="MLUIS", texto="", cliente_id="c1", adjuntos=[a["id"]])
    assert (nuevo, otra_vez) == (True, False) and uno == dos and uno["adjuntos"] == [a]
    sid = _pedir(s)["id"]
    b = _subir(s, "TECNICO1", f"solicitud:{sid}")
    uno, _ = alm.enviar_mensaje(s, u("TECNICO1"), sid, "", "c2", [b["id"]])
    dos, avisos = alm.enviar_mensaje(s, u("TECNICO1"), sid, "", "c2", [b["id"]])
    assert uno["id"] == dos["id"] and dos["adjuntos"] == [b] and avisos.push == []


def test_lo_enviado_no_se_cambia_ni_se_borra_y_lo_olvidado_si(s):  # noqa: F811
    enviado, olvidado = _subir(s), _subir(s)
    pk.enviar(s, "P2026", 88, usuario="MLUIS", texto="", adjuntos=[enviado["id"]])
    for sql in ("UPDATE chat_adjuntos SET nombre = 'x' WHERE id = ?", "DELETE FROM chat_adjuntos WHERE id = ?"):
        with pytest.raises(sqlite3.IntegrityError), history_db.session(s.META_DB_PATH) as conn:
            conn.execute(sql, (enviado["id"],))
    with history_db.session(s.META_DB_PATH) as conn:
        conn.execute("UPDATE chat_adjuntos SET creado_at = '2020-01-01T00:00:00' WHERE id = ?", (olvidado["id"],))
    _subir(s)
    nombres = {p.name for p in _carpeta(s)}
    assert enviado["id"] in nombres and f"{enviado['id']}.mini.jpg" in nombres
    assert not any(n.startswith(olvidado["id"]) for n in nombres)


def test_sin_espacio_en_el_disco_no_se_guarda_nada(s, monkeypatch):  # noqa: F811
    monkeypatch.setattr(adj, "MIN_LIBRE", 2**70)
    with pytest.raises(adj.ChatAdjuntoError):
        _subir(s)
    assert _carpeta(s) == []


def test_como_se_cuenta_en_la_lista_y_en_el_aviso(s):  # noqa: F811
    fotos = [_subir(s)["id"], _subir(s)["id"]]
    pk.enviar(s, "P2026", 88, usuario="MLUIS", texto="mira", adjuntos=fotos)
    assert chats_service.listar(s, u("JSERNA"))[0]["ultimo"]["texto"] == "📷 2 fotos · mira"
    sid = _pedir(s)["id"]
    a = _subir(s, "TECNICO1", f"solicitud:{sid}", "guía.pdf", b"%PDF-", foto=False)
    _, avisos = alm.enviar_mensaje(s, u("TECNICO1"), sid, "", None, [a["id"]])
    assert "📄 guía.pdf" in str(avisos.push)
    with pytest.raises(alm.AlmacenError):
        alm.enviar_mensaje(s, u("TECNICO1"), sid, "  ")


def test_foto_y_fondo_de_un_chat_son_de_cada_persona(s, api):  # noqa: F811
    pk.enviar(s, "P2026", 88, usuario="MLUIS", texto="hola")
    tc = api("MLUIS")
    assert tc.post(_url(PACKING, "imagen/FOTO"), content=_foto()).status_code == 200
    ajustes = tc.post(_url(PACKING, "imagen/FONDO"), content=_foto()).json()["data"]
    assert ajustes["fondo"] == "foto" and ajustes["foto"] and ajustes["foto_fondo"]
    tamanos = [Image.open(io.BytesIO(tc.get(ajustes[c]).content)).size for c in ("foto", "foto_fondo")]
    assert tamanos == [(192, 192), (1600, 800)]
    [chat] = chats_service.listar(s, u("MLUIS"))
    assert chat["foto"] == ajustes["foto"] and chat["foto_fondo"] == ajustes["foto_fondo"]
    [de_otro] = chats_service.listar(s, u("JSERNA"))
    assert de_otro["foto"] is None and api("JSERNA").get(ajustes["foto"]).status_code == 404
    tc = api("MLUIS")
    sin_fondo = tc.post(_url(PACKING, "imagen/FONDO/quitar")).json()["data"]
    assert sin_fondo["fondo"] is None and sin_fondo["foto_fondo"] is None and sin_fondo["foto"]
    assert tc.post(_url(PACKING, "imagen/FOTO"), content=b"x").status_code == 400
    assert tc.post(_url(PACKING, "imagen/OTRA"), content=_foto()).status_code == 422
    assert api("TECNICO1").post(_url(PACKING, "imagen/FOTO"), content=_foto()).status_code == 403
