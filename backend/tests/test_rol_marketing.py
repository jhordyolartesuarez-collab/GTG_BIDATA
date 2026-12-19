"""Rol MARKETING (2026-11-24): ve los packings de fotos-fuentes y solo escribe en su chat (2026-12-19, todas las áreas).

GARANTIAS (2026-11-27): igual en los packings y, además, pide repuestos.
IMPORTACIONES (2026-12-03): igual en los packings y, además, busca productos.
OPERACIONES (2026-12-19): lo mismo que IMPORTACIONES, más sus descargas.

Solo se mira la AUTORIZACIÓN (403 o no): sin datos reales, las rutas que pasan
pueden fallar después por otra cosa, y eso no es asunto de esta prueba.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_device_id, get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import history_db

ROLES = {"MKT": "MARKETING", "GAR": "GARANTIAS", "MLUIS": "CONTROL_CALIDAD", "IMP": "IMPORTACIONES", "OPE": "OPERACIONES"}
SOLO_VEN = pytest.mark.parametrize("quien", ["MKT", "GAR", "IMP", "OPE"])
PACKING = "/api/fotos-fuentes/packing/P2026/88"


@pytest.fixture
def api(tmp_path):
    excel, zk = tmp_path / "excel.xlsm", tmp_path / "zk.xlsx"
    excel.write_bytes(b"x")
    zk.write_bytes(b"x")
    s = Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
                 SESSION_SECRET="pytest", AUTH_ENABLED=True)
    previos = dict(fastapi_app.dependency_overrides)
    quien = {"nombre": "MKT"}
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    fastapi_app.dependency_overrides[get_current_device_id] = lambda: "pytest"  # desde 14fdd42 `ver()` lo pide
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": quien["nombre"], "role": ROLES[quien["nombre"]]}
    client = TestClient(fastapi_app, base_url="http://127.0.0.1", raise_server_exceptions=False)

    def como(nombre):
        quien["nombre"] = nombre
        return client
    yield como
    fastapi_app.dependency_overrides.clear()
    fastapi_app.dependency_overrides.update(previos)


@SOLO_VEN
def test_marketing_mira_los_packings(api, quien):
    for ruta in ("/api/fotos-fuentes/control", f"{PACKING}/catalogo", f"{PACKING}/informe-marketing",
                 "/api/fotos-fuentes/packing/TX1234", "/api/fotos-fuentes/ficha?modelo=TX1234"):
        assert api(quien).get(ruta).status_code != 403, ruta
    # Arma el informe de marketing con sus textos: POST, pero no guarda nada.
    for ruta in (f"{PACKING}/informe-marketing", f"{PACKING}/informe-marketing/vista-previa"):
        assert api(quien).post(ruta, json={"textos": {}}).status_code != 403, ruta


@SOLO_VEN
def test_marketing_nunca_escribe(api, quien):
    for ruta in (f"{PACKING}/revisando/TX1234", "/api/fotos-fuentes/candado/TX1234/tomar",
                 "/api/fotos-fuentes/packing/TX1234/veredicto", "/api/fotos-fuentes/packing/TX1234/informe-marketing",
                 "/api/fotos-fuentes/packing/TX1234/chat", "/api/fotos-fuentes/control/P2026-88/estado",
                 "/api/fotos-fuentes/importaciones/excel"):
        assert api(quien).post(ruta, json={}).status_code == 403, ruta


@pytest.mark.parametrize("quien", ["IMP", "OPE"])
def test_importaciones_y_operaciones_buscan_productos(api, quien):
    for ruta in (f"{PACKING}/importacion", "/api/fotos-fuentes/importaciones/excel", "/api/products?q=TX1",
                 "/api/products/by-model?modelo=TX1", "/api/mis-avisos/tarjetas?tipo=modelo&q=TX1"):
        assert api(quien).get(ruta).status_code != 403, ruta


@SOLO_VEN
def test_quien_ve_los_packings_conversa(api, quien):
    for ruta in (f"{PACKING}/chat", "/api/mis-avisos/chats", "/api/mis-avisos", "/api/notifications"):
        assert api(quien).get(ruta).status_code != 403, ruta
    assert api(quien).post("/api/fotos-fuentes/push/suscripcion", json={}).status_code != 403
    assert api(quien).post(f"{PACKING}/chat", json={"texto": "¿Cuándo llega?"}).status_code == 200
    assert [c["chat"] for c in api(quien).get("/api/mis-avisos/chats").json()["data"]["chats"]] == ["packing:P2026-88"]


def test_importaciones_no_alcanza_nada_mas(api):
    for ruta in ("/api/almacen/repuestos", "/api/almacen/solicitudes", "/api/ot-packing/mi-usuario", "/api/drafts",
                 "/api/products/facets", "/api/products/by-sku/1", "/api/dashboard/summary", "/api/history/operations", "/api/admin/usuarios",
                 "/api/mis-avisos/tarjetas?tipo=repuesto&q=bomba"):
        assert api("IMP").get(ruta).status_code == 403, ruta
    for ruta in ("/api/almacen/solicitudes", "/api/products/search-bulk", "/api/mis-avisos/chats/solicitud:1/adjuntos?nombre=a.pdf"):
        assert api("IMP").post(ruta, json={}).status_code == 403, ruta


def test_importaciones_no_ve_las_solicitudes_que_pidio_con_otro_rol(api):
    ROLES["IMP"] = "SOLICITANTE"
    try:
        settings = fastapi_app.dependency_overrides[get_settings]()
        with history_db.session(settings.META_DB_PATH) as conn:
            conn.execute("INSERT INTO repuesto_solicitudes (id, solicitante, area, motivo, ref_tipo, estado, creado_at, "
                         "actualizado_at) VALUES (1, 'IMP', 'A', 'M', 'NOTA', 'ENVIADA', '2026-12-01T10:00:00', '2026-12-01T10:00:00')")
            conn.execute("INSERT INTO repuesto_mensajes (solicitud_id, usuario, texto, creado_at) "
                         "VALUES (1, 'IMP', 'hola', '2026-12-01T10:00:00')")
        ve = lambda: [c["chat"] for c in api("IMP").get("/api/mis-avisos/chats").json()["data"]["chats"]]  # noqa: E731
        assert ve() == ["solicitud:1"]
        ROLES["IMP"] = "IMPORTACIONES"
        assert ve() == []
    finally:
        ROLES["IMP"] = "IMPORTACIONES"


def test_marketing_no_alcanza_nada_mas(api):
    for ruta in ("/api/ot-packing/mi-usuario", "/api/products", "/api/almacen/repuestos", "/api/drafts",
                 "/api/mis-avisos/tarjetas?tipo=modelo&q=TX1"):
        assert api("MKT").get(ruta).status_code == 403, ruta


def test_garantias_pide_repuestos_y_nada_mas(api):
    for ruta in ("/api/notifications", "/api/almacen/repuestos", "/api/almacen/solicitudes"):
        assert api("GAR").get(ruta).status_code != 403, ruta
    assert api("GAR").post("/api/almacen/solicitudes", json={}).status_code != 403
    for ruta in ("/api/ot-packing/mi-usuario", "/api/products", "/api/drafts"):
        assert api("GAR").get(ruta).status_code == 403, ruta


def test_calidad_sigue_escribiendo(api):
    assert api("MLUIS").post(f"{PACKING}/revisando/TX1234").status_code != 403
