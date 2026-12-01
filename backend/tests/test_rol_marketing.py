"""Rol MARKETING (2026-11-24): ve los packings de fotos-fuentes y nunca escribe.

GARANTIAS (2026-11-27): igual en los packings y, además, pide repuestos.

Solo se mira la AUTORIZACIÓN (403 o no): sin datos reales, las rutas que pasan
pueden fallar después por otra cosa, y eso no es asunto de esta prueba.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_device_id, get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app

ROLES = {"MKT": "MARKETING", "GAR": "GARANTIAS", "MLUIS": "CONTROL_CALIDAD"}
SOLO_VEN = pytest.mark.parametrize("quien", ["MKT", "GAR"])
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
                 "/api/fotos-fuentes/packing/TX1234"):
        assert api(quien).get(ruta).status_code != 403, ruta
    # Arma el informe de marketing con sus textos: POST, pero no guarda nada.
    for ruta in (f"{PACKING}/informe-marketing", f"{PACKING}/informe-marketing/vista-previa"):
        assert api(quien).post(ruta, json={"textos": {}}).status_code != 403, ruta


@SOLO_VEN
def test_marketing_nunca_escribe(api, quien):
    for ruta in (f"{PACKING}/chat", f"{PACKING}/revisando/TX1234", "/api/fotos-fuentes/candado/TX1234/tomar",
                 "/api/fotos-fuentes/packing/TX1234/veredicto", "/api/fotos-fuentes/packing/TX1234/informe-marketing",
                 "/api/fotos-fuentes/importaciones/excel", "/api/fotos-fuentes/push/suscripcion"):
        assert api(quien).post(ruta, json={}).status_code == 403, ruta


def test_marketing_no_alcanza_nada_mas(api):
    for ruta in ("/api/ot-packing/mi-usuario", "/api/products", "/api/notifications", "/api/almacen/repuestos", "/api/drafts"):
        assert api("MKT").get(ruta).status_code == 403, ruta


def test_garantias_pide_repuestos_y_nada_mas(api):
    for ruta in ("/api/notifications", "/api/almacen/repuestos", "/api/almacen/solicitudes"):
        assert api("GAR").get(ruta).status_code != 403, ruta
    assert api("GAR").post("/api/almacen/solicitudes", json={}).status_code != 403
    for ruta in ("/api/ot-packing/mi-usuario", "/api/products", "/api/drafts"):
        assert api("GAR").get(ruta).status_code == 403, ruta


def test_calidad_sigue_escribiendo(api):
    assert api("MLUIS").post(f"{PACKING}/revisando/TX1234").status_code != 403
