"""Rol MARKETING (2026-11-24): ve los packings de fotos-fuentes y nunca escribe.

Solo se mira la AUTORIZACIÓN (403 o no): sin datos reales, las rutas que pasan
pueden fallar después por otra cosa, y eso no es asunto de esta prueba.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app

ROLES = {"MKT": "MARKETING", "MLUIS": "CONTROL_CALIDAD"}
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
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": quien["nombre"], "role": ROLES[quien["nombre"]]}
    client = TestClient(fastapi_app, base_url="http://127.0.0.1", raise_server_exceptions=False)

    def como(nombre):
        quien["nombre"] = nombre
        return client
    yield como
    fastapi_app.dependency_overrides.clear()
    fastapi_app.dependency_overrides.update(previos)


def test_marketing_mira_los_packings(api):
    for ruta in ("/api/fotos-fuentes/control", f"{PACKING}/catalogo", f"{PACKING}/informe-marketing",
                 "/api/fotos-fuentes/packing/TX1234"):
        assert api("MKT").get(ruta).status_code != 403, ruta
    # Arma el informe de marketing con sus textos: POST, pero no guarda nada.
    for ruta in (f"{PACKING}/informe-marketing", f"{PACKING}/informe-marketing/vista-previa"):
        assert api("MKT").post(ruta, json={"textos": {}}).status_code != 403, ruta


def test_marketing_nunca_escribe(api):
    for ruta in (f"{PACKING}/chat", f"{PACKING}/revisando/TX1234", "/api/fotos-fuentes/candado/TX1234/tomar",
                 "/api/fotos-fuentes/packing/TX1234/veredicto", "/api/fotos-fuentes/packing/TX1234/informe-marketing",
                 "/api/fotos-fuentes/importaciones/excel", "/api/fotos-fuentes/push/suscripcion"):
        assert api("MKT").post(ruta, json={}).status_code == 403, ruta


def test_marketing_no_alcanza_nada_mas(api):
    for ruta in ("/api/casos", "/api/products", "/api/notifications", "/api/almacen/repuestos", "/api/drafts"):
        assert api("MKT").get(ruta).status_code == 403, ruta


def test_calidad_sigue_escribiendo(api):
    assert api("MLUIS").post(f"{PACKING}/revisando/TX1234").status_code != 403
