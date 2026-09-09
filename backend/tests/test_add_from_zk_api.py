"""Endpoints de ALTA DESDE ZK: `/api/products/zk-identidad` y el enriquecimiento
de `/api/products/search-bulk` cuando una entrada no está en BD_PRODUCTOS.

Fuentes sintéticas (mismo patrón que test_actualizar_data_api.py): estas
pruebas nunca tocan el XLSM ni el ZK reales.
"""
from __future__ import annotations

import pytest

from app.api.deps import get_current_user, verify_device
from app.core.config import get_settings
from app.main import app as fastapi_app
from app.services import excel_reader, vigente_service, zk_consulta_service
from tests.test_actualizar_data_service import build_bd
from tests.test_zk_consulta_service import build_zk


@pytest.fixture
def zk_client(settings, tmp_path):
    from fastapi.testclient import TestClient

    bd = build_bd(tmp_path / "bd.xlsm", [
        dict(modelo="EXISTE", sku="1", descripcion="Y", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
    ])
    zk = build_zk(tmp_path / "zk.xlsx", [
        ["SOLO241", "500", "AMOLADORA", "LACELA", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["AMBIG", "601", "A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["ambig", "602", "B", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
    ], [])
    aislada = settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
    })

    prev_settings = fastapi_app.dependency_overrides.get(get_settings)
    prev_user = fastapi_app.dependency_overrides.get(get_current_user)
    prev_device = fastapi_app.dependency_overrides.get(verify_device)
    fastapi_app.dependency_overrides[get_settings] = lambda: aislada
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "pytest", "role": "ADMINISTRADOR"}
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()

    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc
    tc.close()
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    for dependencia, anterior in (
        (get_settings, prev_settings), (get_current_user, prev_user), (verify_device, prev_device),
    ):
        if anterior is not None:
            fastapi_app.dependency_overrides[dependencia] = anterior
        else:
            fastapi_app.dependency_overrides.pop(dependencia, None)


def test_zk_identidad_solo_en_zk(zk_client):
    r = zk_client.get("/api/products/zk-identidad", params={"modelo": "SOLO241"})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["clasificacion"] == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert data["datos"]["sku"] == "500"


def test_zk_identidad_existe_en_bd(zk_client):
    r = zk_client.get("/api/products/zk-identidad", params={"modelo": "EXISTE"})
    assert r.json()["data"]["clasificacion"] == "EXISTE_EN_BD"


def test_zk_identidad_ambiguo(zk_client):
    r = zk_client.get("/api/products/zk-identidad", params={"modelo": "AMBIG"})
    body = r.json()["data"]
    assert body["clasificacion"] == "MODELO_AMBIGUO_EN_ZK"
    assert body["total_coincidencias"] == 2


def test_zk_identidad_sin_parametros_es_identidad_incompleta(zk_client):
    r = zk_client.get("/api/products/zk-identidad")
    assert r.json()["data"]["clasificacion"] == "IDENTIDAD_INCOMPLETA"


def test_search_bulk_marca_encontrado_solo_en_zk(zk_client):
    r = zk_client.post(
        "/api/products/search-bulk",
        json={"texto_pegado": "SOLO241\nEXISTE\nNOEXISTE", "tipo": "modelo"},
    )
    assert r.status_code == 200, r.text
    resultados = r.json()["data"]["resultados"]

    solo241 = next(x for x in resultados if x["entrada_original"] == "SOLO241")
    assert solo241["estado"] == "NO_ENCONTRADO"
    assert solo241["zk"]["clasificacion"] == "SOLO_EN_ZK_COINCIDENCIA_UNICA"

    existe = next(x for x in resultados if x["entrada_original"] == "EXISTE")
    assert existe["estado"] == "ENCONTRADO_POR_MODELO"
    assert existe["zk"] is None  # ya se resolvió en BD; no hace falta consultar ZK

    noexiste = next(x for x in resultados if x["entrada_original"] == "NOEXISTE")
    assert noexiste["estado"] == "NO_ENCONTRADO"
    assert noexiste["zk"]["clasificacion"] == "NO_EXISTE_EN_BD_NI_ZK"
