"""Bandeja de las OT de Garantías (2026-11-30, docs/OT_ADJUNTOS.md).

Todo sobre una base auxiliar y un BIGDATA en tmp_path. Nada toca Garantías.
"""
from __future__ import annotations

import asyncio
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import auth_service, history_db
from app.services import ot_adjuntos_service as svc

EQUIPO = {"TECNICO": "SOLICITANTE", "MLUIS": "CONTROL_CALIDAD", "MKT": "MARKETING"}
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64


def u(nombre: str) -> dict:
    return {"username": nombre, "role": EQUIPO[nombre]}


def _jpeg(tamano=(800, 600)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", tamano, (200, 50, 50)).save(buf, "JPEG")
    return buf.getvalue()


async def _trozos(*partes: bytes):
    for p in partes:
        yield p


@pytest.fixture
def s(tmp_path) -> Settings:
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    settings = Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
                        BIGDATA_DIR=tmp_path / "bigdata", DATA_DIR=tmp_path / "data",
                        SESSION_SECRET="pytest", AUTH_ENABLED=True)
    with history_db.session(settings.META_DB_PATH) as conn:
        for nombre, rol in EQUIPO.items():
            auth_service.create_user(conn, username=nombre, password="Clave-Larga-1", role=rol)
    return settings


# --- servicio ---------------------------------------------------------------------------

@pytest.mark.parametrize("texto, esperado", [("3107", 3107), ("OT3107", 3107), ("OT-3107", 3107), (3107, 3107)])
def test_numero_de_ot_acepta_como_lo_escriben(texto, esperado):
    assert svc.numero_ot(texto) == esperado


@pytest.mark.parametrize("texto", ["", "OT", "0", "12345678901"])
def test_numero_de_ot_invalido(texto):
    with pytest.raises(svc.OtAdjuntoError):
        svc.numero_ot(texto)


def test_foto_se_recodifica_y_un_reintento_no_duplica(s):
    r = svc.agregar_foto(s, u("TECNICO"), "OT3107", _jpeg((4000, 3000)), cliente_id="foto-000001")
    assert r["repetida"] is False
    archivo, tipo, media = svc.ruta(s, 3107, r["id"])
    assert tipo == "FOTO" and media == "image/jpeg" and archivo.suffix == ".jpg"
    assert max(Image.open(archivo).size) <= 2000  # reducida, igual que las evidencias de los casos
    assert svc.agregar_foto(s, u("TECNICO"), 3107, _jpeg(), cliente_id="foto-000001") == {"id": r["id"], "repetida": True}
    adjuntos = svc.listar(s, 3107)
    assert [a["tipo"] for a in adjuntos] == ["FOTO"] and adjuntos[0]["subido_por"] == "TECNICO"
    assert "archivo" not in adjuntos[0]  # la ruta en disco nunca sale del servidor


def test_lo_que_no_es_imagen_no_se_guarda(s):
    with pytest.raises(Exception) as exc:
        svc.agregar_foto(s, u("TECNICO"), 3107, b"no soy una foto")
    assert getattr(exc.value, "status_code", None) == 400
    assert svc.listar(s, 3107) == []
    assert not (s.BIGDATA_DIR / "OT_ADJUNTOS" / "3107").exists() or not any((s.BIGDATA_DIR / "OT_ADJUNTOS" / "3107").iterdir())


def _video(s, contenido_en_trozos, cliente_id=None):
    return asyncio.run(svc.agregar_video(s, u("TECNICO"), 3107, _trozos(*contenido_en_trozos), cliente_id=cliente_id))


def test_video_se_reconoce_por_sus_bytes_y_no_duplica(s):
    r = _video(s, (MP4[:10], MP4[10:]), cliente_id="video-00001")
    archivo, tipo, media = svc.ruta(s, 3107, r["id"])
    assert tipo == "VIDEO" and media == "video/mp4" and archivo.read_bytes() == MP4
    assert _video(s, (MP4,), cliente_id="video-00001") == {"id": r["id"], "repetida": True}
    r2 = _video(s, (WEBM,))
    assert svc.ruta(s, 3107, r2["id"])[2] == "video/webm"
    assert not list((s.DATA_DIR / "subidas_video").iterdir())  # el temporal no queda


def test_video_que_no_es_video_se_rechaza(s):
    with pytest.raises(svc.OtAdjuntoError):
        _video(s, (b"hola, esto es texto",))
    assert svc.listar(s, 3107) == []


def test_cada_ot_tiene_su_bandeja_y_un_adjunto_no_se_ve_desde_otra(s):
    r = svc.agregar_foto(s, u("TECNICO"), 3107, _jpeg())
    svc.agregar_foto(s, u("TECNICO"), 3110, _jpeg())
    assert len(svc.listar(s, 3107)) == 1 and len(svc.listar(s, 3110)) == 1
    with pytest.raises(svc.OtAdjuntoNoEncontradoError):
        svc.ruta(s, 3110, r["id"])


def test_tope_de_fotos_por_ot(s, monkeypatch):
    monkeypatch.setitem(svc._MAXIMOS, "FOTO", 2)
    svc.agregar_foto(s, u("TECNICO"), 3107, _jpeg())
    svc.agregar_foto(s, u("TECNICO"), 3107, _jpeg())
    with pytest.raises(svc.OtAdjuntoError):
        svc.agregar_foto(s, u("TECNICO"), 3107, _jpeg())
    assert len(list((s.BIGDATA_DIR / "OT_ADJUNTOS" / "3107").iterdir())) == 2  # el rechazado no deja archivo


# --- API --------------------------------------------------------------------------------

@pytest.fixture
def api(s):
    previos = dict(fastapi_app.dependency_overrides)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    quien = {"nombre": "TECNICO"}
    fastapi_app.dependency_overrides[get_current_user] = lambda: u(quien["nombre"])
    client = TestClient(fastapi_app, base_url="http://127.0.0.1")

    def como(nombre):
        quien["nombre"] = nombre
        return client
    yield como
    fastapi_app.dependency_overrides.clear()
    fastapi_app.dependency_overrides.update(previos)


def test_api_tecnico_adjunta_y_calidad_ve(api):
    r = api("TECNICO").post("/api/ot/3107/fotos?cliente_id=foto-api-0001", content=_jpeg(),
                            headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 200 and r.json()["data"]["repetida"] is False
    foto = r.json()["data"]["id"]
    r = api("TECNICO").post("/api/ot/3107/fotos?cliente_id=foto-api-0001", content=_jpeg(),
                            headers={"Content-Type": "image/jpeg"})
    assert r.json()["data"] == {"id": foto, "repetida": True}
    r = api("TECNICO").post("/api/ot/3107/videos?cliente_id=video-api-001", content=MP4,
                            headers={"Content-Type": "video/mp4"})
    assert r.status_code == 200
    video = r.json()["data"]["id"]

    datos = api("MLUIS").get("/api/ot/OT3107/adjuntos").json()["data"]
    assert datos["ot"] == 3107 and [a["tipo"] for a in datos["adjuntos"]] == ["FOTO", "VIDEO"]
    mini = api("MLUIS").get(f"/api/ot/3107/adjuntos/{foto}/miniatura")
    assert mini.status_code == 200 and mini.headers["content-type"] == "image/jpeg"
    vid = api("MLUIS").get(f"/api/ot/3107/adjuntos/{video}")
    assert vid.status_code == 200 and vid.headers["content-type"] == "video/mp4" and vid.content == MP4
    assert api("MLUIS").get(f"/api/ot/3107/adjuntos/{video}/miniatura").status_code == 404


def test_api_rechaza_lo_que_no_corresponde(api):
    r = api("TECNICO").post("/api/ot/3107/fotos", content=b"<svg/>", headers={"Content-Type": "image/svg+xml"})
    assert r.status_code == 400
    r = api("TECNICO").post("/api/ot/abc/fotos", content=_jpeg(), headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 400
    assert api("TECNICO").get("/api/ot/3107/adjuntos/999").status_code == 404
    # MARKETING no es un rol del almacén ni de la bandeja.
    assert api("MKT").get("/api/ot/3107/adjuntos").status_code == 403
