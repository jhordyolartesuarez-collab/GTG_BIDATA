"""Endpoints de ACTUALIZAR DATA (secciones 12 y 24 del encargo).

Se usan fuentes SINTÉTICAS (`Settings` sobreescrito en la app) para que estas
pruebas no dependan de los 7.500 productos reales ni tarden minutos. Ninguna
toca los Excel reales.
"""
from __future__ import annotations

import pytest

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.main import app as fastapi_app
from app.services import actualizar_data_service as ads
from app.core import rate_limit
from app.services import excel_reader, vigente_service, zk_consulta_service
from tests.test_actualizar_data_service import build_bd
from tests.test_zk_consulta_service import build_zk


@pytest.fixture
def ad_client(settings, tmp_path):
    """Cliente con fuentes sintéticas y un administrador simulado."""
    from fastapi.testclient import TestClient

    bd = build_bd(tmp_path / "bd.xlsm", [
        dict(modelo="IGUAL", sku="1", descripcion="A", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
        dict(modelo="CAMBIA", sku="2", descripcion="VIEJA", marca="M", codigo_familia="0002",
             familia="F", codigo_subfamilia="02", subfamilia="S", lnegocio="MAQUINARIA", orden="02"),
        dict(modelo="SOLOBD", sku="3", descripcion="C", marca="M", codigo_familia="0003",
             familia="F", codigo_subfamilia="03", subfamilia="S", lnegocio="OTROS", orden="03"),
    ])
    zk = build_zk(tmp_path / "zk.xlsx", [
        ["IGUAL", "1", "A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["CAMBIA", "2", "NUEVA", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
        ["SOLOZK", "9", "Z", "M", "F", "S", "OTROS", "09", "VIGENTE"],
    ], [
        ["IGUAL", "1", "0001", "F", "01", "S", "A", ""],
        ["CAMBIA", "2", "0002", "F", "02", "S", "B", ""],
    ])
    aislada = settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
        "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False,
    })

    prev_settings = fastapi_app.dependency_overrides.get(get_settings)
    prev_user = fastapi_app.dependency_overrides.get(get_current_user)
    fastapi_app.dependency_overrides[get_settings] = lambda: aislada
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "pytest", "role": "ADMINISTRADOR"}
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    ads.clear_analisis_cache()
    # `/analizar` está limitado a 6 por minuto en producción (es una operación
    # cara). Cada prueba de este archivo lo llama, así que el contador se
    # reinicia entre pruebas -- nunca se relaja el límite del servicio.
    rate_limit.reset_all()

    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, aislada
    tc.close()
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    ads.clear_analisis_cache()
    fastapi_app.dependency_overrides.pop(get_settings, None)
    fastapi_app.dependency_overrides.pop(get_current_user, None)
    if prev_settings is not None:
        fastapi_app.dependency_overrides[get_settings] = prev_settings
    if prev_user is not None:
        fastapi_app.dependency_overrides[get_current_user] = prev_user


def _analizar(tc) -> str:
    r = tc.post("/api/actualizar-data/analizar")
    assert r.status_code == 200, r.text
    return r.json()["data"]["analisis_id"]


# ------------------------------------------------------------- autorización

@pytest.mark.parametrize("metodo,ruta", [
    ("get", "/api/actualizar-data/campos"),
    ("post", "/api/actualizar-data/analizar"),
    ("get", "/api/actualizar-data/abc/resumen"),
    ("get", "/api/actualizar-data/abc/productos"),
    ("get", "/api/actualizar-data/abc/seleccionables"),
    ("get", "/api/actualizar-data/abc/exportar"),
    ("post", "/api/actualizar-data/preview"),
])
def test_todos_los_endpoints_requieren_sesion(real_client, metodo, ruta):
    r = real_client.post(ruta, json={}) if metodo == "post" else real_client.get(ruta)
    assert r.status_code == 401, f"{ruta} respondió {r.status_code}"


# -------------------------------------------------------------- estructura

def test_campos_declara_los_nueve_con_su_origen(ad_client):
    tc, _ = ad_client
    data = tc.get("/api/actualizar-data/campos").json()["data"]
    assert len(data) == 9
    por_campo = {d["campo"]: d for d in data}
    assert por_campo["codigo_familia"]["hoja_zk"] == "SISTEMAS"
    assert por_campo["lnegocio"]["encabezado_zk"] == "MAQUINARIA"


def test_analizar_devuelve_resumen_fingerprints_y_no_escribe(ad_client):
    import hashlib

    tc, s = ad_client
    antes = hashlib.sha256(s.EXCEL_PATH.read_bytes()).hexdigest()
    body = tc.post("/api/actualizar-data/analizar").json()["data"]

    assert body["solo_lectura"] is True
    assert body["version_algoritmo"] == ads.ALGORITHM_VERSION
    assert body["excel"]["hash_sha256"] and body["zk"]["hash_sha256"]
    # nunca se expone la ruta absoluta
    assert "\\" not in body["excel"]["ruta_redactada"]
    assert body["resumen"]["total_bd_productos"] == 3
    assert body["resumen"]["coincidentes_con_cambios"] == 1
    assert body["resumen"]["solo_en_bd_productos"] == 1
    assert body["resumen"]["solo_en_zk"] == 1
    assert hashlib.sha256(s.EXCEL_PATH.read_bytes()).hexdigest() == antes


def test_resumen_recupera_el_analisis(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    assert tc.get(f"/api/actualizar-data/{aid}/resumen").json()["data"]["analisis_id"] == aid


def test_analisis_inexistente_da_error_de_dominio(ad_client):
    tc, _ = ad_client
    r = tc.get("/api/actualizar-data/no-existe/resumen")
    assert r.status_code >= 400
    assert "Analizar cambios" in r.text


# ---------------------------------------------------------------- paginado

def test_productos_pagina_y_filtra_por_seccion(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    todos = tc.get(f"/api/actualizar-data/{aid}/productos").json()["data"]
    assert todos["total"] == 3 and len(todos["items"]) == 3

    cambios = tc.get(f"/api/actualizar-data/{aid}/productos", params={"seccion": "cambios"}).json()["data"]
    assert cambios["total"] == 1
    assert cambios["items"][0]["clave"] == "CAMBIA"

    solo_bd = tc.get(f"/api/actualizar-data/{aid}/productos", params={"seccion": "solo-bd"}).json()["data"]
    assert [i["clave"] for i in solo_bd["items"]] == ["SOLOBD"]


def test_productos_respeta_offset_y_limit(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    page = tc.get(f"/api/actualizar-data/{aid}/productos",
                  params={"offset": 1, "limit": 1}).json()["data"]
    assert page["total"] == 3 and len(page["items"]) == 1 and page["offset"] == 1


def test_productos_busca_por_modelo_sku_y_descripcion(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    for needle in ("CAMBIA", "2", "vieja"):
        page = tc.get(f"/api/actualizar-data/{aid}/productos", params={"buscar": needle}).json()["data"]
        assert any(i["clave"] == "CAMBIA" for i in page["items"]), needle


def test_productos_filtra_por_campo_con_cambio(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    page = tc.get(f"/api/actualizar-data/{aid}/productos", params={"campo": "descripcion"}).json()["data"]
    assert [i["clave"] for i in page["items"]] == ["CAMBIA"]
    vacio = tc.get(f"/api/actualizar-data/{aid}/productos", params={"campo": "marca"}).json()["data"]
    assert vacio["total"] == 0


def test_limit_maximo_esta_acotado(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    assert tc.get(f"/api/actualizar-data/{aid}/productos", params={"limit": 5000}).status_code == 422


def test_seleccionables_lista_claves_y_campos(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    data = tc.get(f"/api/actualizar-data/{aid}/seleccionables").json()["data"]
    assert data == [{"clave": "CAMBIA", "campos": ["descripcion"]}]


# ----------------------------------------------------------------- preview

def test_preview_crea_un_preview_inmutable_reutilizando_el_pipeline_edit(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    r = tc.post("/api/actualizar-data/preview", json={
        "analisis_id": aid, "usuario": "pytest",
        "seleccion": [{"clave": "CAMBIA", "campos": ["descripcion"]}],
    })
    assert r.status_code == 200, r.text
    body = r.json()
    data = body["data"]
    assert data["productos_seleccionados"] == 1
    assert data["celdas_seleccionadas"] == 1
    assert data["campos_involucrados"] == ["descripcion"]
    assert body["metadata"]["preview_id"] == data["preview_id"]
    assert body["metadata"]["expires_at"]

    auditoria = data["auditoria"]
    assert auditoria["modo"] == "EDIT"
    assert auditoria["resumen"]["celdas_borradas"] == 0
    assert auditoria["resumen"]["celdas_modificadas"] == 1
    assert auditoria["resumen"]["puede_guardarse"] is True
    cambios = auditoria["detalle"][0]["cambios"]
    assert len(cambios) == 1
    assert (cambios[0]["valor_anterior"], cambios[0]["valor_propuesto"]) == ("VIEJA", "NUEVA")


def test_preview_rechaza_una_columna_no_autorizada(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    r = tc.post("/api/actualizar-data/preview", json={
        "analisis_id": aid, "usuario": "pytest",
        "seleccion": [{"clave": "CAMBIA", "campos": ["observaciones"]}],
    })
    assert r.status_code >= 400
    assert "observaciones" in r.text


def test_preview_rechaza_un_campo_sin_cambio(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    r = tc.post("/api/actualizar-data/preview", json={
        "analisis_id": aid, "usuario": "pytest",
        "seleccion": [{"clave": "IGUAL", "campos": ["marca"]}],
    })
    assert r.status_code >= 400


def test_preview_rechaza_seleccion_vacia(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    r = tc.post("/api/actualizar-data/preview",
                json={"analisis_id": aid, "usuario": "pytest", "seleccion": []})
    assert r.status_code == 422


def test_preview_bloquea_si_la_fuente_cambio(ad_client):
    tc, s = ad_client
    aid = _analizar(tc)
    with open(s.EXCEL_PATH, "ab") as fh:
        fh.write(b"\x00")
    r = tc.post("/api/actualizar-data/preview", json={
        "analisis_id": aid, "usuario": "pytest",
        "seleccion": [{"clave": "CAMBIA", "campos": ["descripcion"]}],
    })
    assert r.status_code >= 400
    assert "PREVIEW_SOURCE_CHANGED" in r.text


# --------------------------------------------------------------- exportación

def test_exportar_devuelve_csv_con_encabezados_y_las_filas(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    r = tc.get(f"/api/actualizar-data/{aid}/exportar")
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    assert "attachment" in r.headers["content-disposition"]
    texto = r.content.decode("utf-8-sig")
    assert texto.startswith("Clasificacion;Modelo;SKU")
    assert "CAMBIA" in texto and "VIEJA" in texto and "NUEVA" in texto
    assert "SOLO_EN_BD_PRODUCTOS" in texto


def test_exportar_respeta_la_seccion(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    texto = tc.get(f"/api/actualizar-data/{aid}/exportar",
                   params={"seccion": "cambios"}).content.decode("utf-8-sig")
    assert "CAMBIA" in texto
    assert "SOLOBD" not in texto


def test_exportar_no_modifica_las_fuentes(ad_client):
    import hashlib

    tc, s = ad_client
    aid = _analizar(tc)
    antes = (hashlib.sha256(s.EXCEL_PATH.read_bytes()).hexdigest(),
             hashlib.sha256(s.ZK_PATH.read_bytes()).hexdigest())
    tc.get(f"/api/actualizar-data/{aid}/exportar")
    assert (hashlib.sha256(s.EXCEL_PATH.read_bytes()).hexdigest(),
            hashlib.sha256(s.ZK_PATH.read_bytes()).hexdigest()) == antes
