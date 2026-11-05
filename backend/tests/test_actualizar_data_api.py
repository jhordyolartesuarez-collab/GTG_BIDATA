"""Endpoints de ACTUALIZAR DATA (secciones 12 y 24 del encargo).

Se usan fuentes SINTÉTICAS (`Settings` sobreescrito en la app) para que estas
pruebas no dependan de los 7.500 productos reales ni tarden minutos. Ninguna
toca los Excel reales.
"""
from __future__ import annotations

import pytest

from app.api.deps import get_current_user, verify_device
from app.core.config import get_settings
from app.main import app as fastapi_app
from app.services import actualizar_data_service as ads
from app.core import rate_limit
from app.services import excel_reader, vigente_service, zk_consulta_service
from tests.test_actualizar_data_service import build_bd
from tests.test_zk_consulta_service import build_zk


def _bd_cambia_sin_specs(path, productos):
    """BD con tabla real (el escritor XML la exige para un guardado de verdad)
    y CAMBIA sin ninguna pareja Campo/Valor."""
    import openpyxl
    from tests.synthetic_workbook import SHEET_NAME
    from tests.test_update_data_dryrun import build_bd_con_tabla

    build_bd_con_tabla(path, productos)
    wb = openpyxl.load_workbook(path)
    ws = wb[SHEET_NAME]
    encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    for fila in range(2, ws.max_row + 1):
        if ws.cell(fila, 1).value == "CAMBIA":
            ws.cell(fila, encabezados.index("Campo1") + 1).value = None
            ws.cell(fila, encabezados.index("Valor1") + 1).value = None
    wb.save(path)
    wb.close()
    return path


@pytest.fixture
def ad_client(settings, tmp_path, request):
    """Cliente con fuentes sintéticas y un administrador simulado. Con
    `indirect` y param `"cambia_sin_specs"`, CAMBIA no tiene ninguna pareja
    Campo/Valor (bloqueado solo por esa regla)."""
    from fastapi.testclient import TestClient

    sin_specs = getattr(request, "param", None) == "cambia_sin_specs"

    bd = (_bd_cambia_sin_specs if sin_specs else build_bd)(tmp_path / "bd.xlsm", [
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
        "WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True,
    })

    prev_settings = fastapi_app.dependency_overrides.get(get_settings)
    prev_user = fastapi_app.dependency_overrides.get(get_current_user)
    prev_device = fastapi_app.dependency_overrides.get(verify_device)
    fastapi_app.dependency_overrides[get_settings] = lambda: aislada
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "pytest", "role": "ADMINISTRADOR"}
    # Igual que la fixture `client` de conftest: estas pruebas comprueban
    # ACTUALIZAR DATA, no el control de acceso por dispositivo -- que tiene sus
    # propias pruebas dedicadas. Sin esta sobreescritura, la barrera de
    # dispositivos (añadida despues que este archivo) responde 403 a todo.
    fastapi_app.dependency_overrides[verify_device] = lambda: None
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
    for dependencia, anterior in (
        (get_settings, prev_settings), (get_current_user, prev_user), (verify_device, prev_device),
    ):
        if anterior is not None:
            fastapi_app.dependency_overrides[dependencia] = anterior
        else:
            fastapi_app.dependency_overrides.pop(dependencia, None)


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
    ("get", "/api/actualizar-data/abc/solo-en-zk"),
    ("get", "/api/actualizar-data/abc/seleccionables"),
    ("get", "/api/actualizar-data/abc/exportar"),
    ("post", "/api/actualizar-data/preview"),
    ("get", "/api/actualizar-data/abc/modos"),
    ("get", "/api/actualizar-data/abc/candidatas"),
    ("post", "/api/actualizar-data/abc/plan"),
    ("get", "/api/actualizar-data/plan/abc"),
    ("post", "/api/actualizar-data/plan/abc/revalidar"),
    ("post", "/api/actualizar-data/plan/abc/dry-run"),
    ("get", "/api/actualizar-data/plan/abc/dry-runs"),
    ("get", "/api/actualizar-data/dry-run/abc"),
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


def test_solo_en_zk_lista_clave_sku_descripcion_y_busca(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    todos = tc.get(f"/api/actualizar-data/{aid}/solo-en-zk").json()["data"]
    assert todos["total"] == 1
    assert todos["items"][0] == {"clave": "SOLOZK", "sku": "9", "descripcion": "Z"}

    encontrado = tc.get(f"/api/actualizar-data/{aid}/solo-en-zk", params={"buscar": "solozk"}).json()["data"]
    assert encontrado["total"] == 1

    vacio = tc.get(f"/api/actualizar-data/{aid}/solo-en-zk", params={"buscar": "no-existe"}).json()["data"]
    assert vacio["total"] == 0


def test_seleccionables_lista_claves_y_campos(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    data = tc.get(f"/api/actualizar-data/{aid}/seleccionables").json()["data"]
    assert data == [{"clave": "CAMBIA", "campos": ["descripcion"]}]


def test_seleccionables_respeta_los_filtros_del_listado(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    url = f"/api/actualizar-data/{aid}/seleccionables"
    assert tc.get(url, params={"campo": "descripcion"}).json()["data"] == [
        {"clave": "CAMBIA", "campos": ["descripcion"]}
    ]
    assert tc.get(url, params={"campo": "familia"}).json()["data"] == []
    assert tc.get(url, params={"buscar": "no-existe"}).json()["data"] == []
    assert tc.get(url, params={"seccion": "cambios", "buscar": "cambia"}).json()["data"] == [
        {"clave": "CAMBIA", "campos": ["descripcion"]}
    ]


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


# --------------------------------------------------- modos, filtros y plan (Fase 4)

def test_modos_da_el_conteo_real_de_cada_modo(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    modos = tc.get(f"/api/actualizar-data/{aid}/modos").json()["data"]
    por_modo = {m["modo"]: m for m in modos}
    assert set(por_modo) == {"SOLO_CAMBIOS_SUSTANTIVOS", "SOLO_NORMALIZACIONES", "CAMBIOS_Y_NORMALIZACIONES"}
    assert por_modo["SOLO_CAMBIOS_SUSTANTIVOS"]["celdas"] == 1
    assert por_modo["SOLO_CAMBIOS_SUSTANTIVOS"]["campos"] == ["descripcion"]
    assert por_modo["SOLO_CAMBIOS_SUSTANTIVOS"]["advertencia"] is None
    # Sin cambios de formato en esta fixture: NORMALIZACIONES queda vacío, y por
    # eso no lleva advertencia (la advertencia solo tiene sentido con celdas).
    assert por_modo["SOLO_NORMALIZACIONES"]["celdas"] == 0


def test_candidatas_filtra_por_clasificacion_y_respeta_exclusion(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    todas = tc.get(f"/api/actualizar-data/{aid}/candidatas").json()["data"]
    assert todas["total"] == 1 and todas["items"][0]["clave"] == "CAMBIA"

    filtradas = tc.get(
        f"/api/actualizar-data/{aid}/candidatas",
        params={"clasificacion": "VALORES_EQUIVALENTES_NORMALIZADOS"},
    ).json()["data"]
    assert filtradas["total"] == 0

    excluida = tc.get(
        f"/api/actualizar-data/{aid}/candidatas", params={"excluidos": "CAMBIA"},
    ).json()["data"]
    assert excluida["items"][0]["incluida"] is False
    assert "administrador" in excluida["items"][0]["motivo_exclusion"]


def test_crear_plan_obtenerlo_y_revalidarlo(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    r = tc.post(f"/api/actualizar-data/{aid}/plan", json={"usuario": "pytest"})
    assert r.status_code == 200, r.text
    plan = r.json()["data"]
    assert plan["modo"] == "SOLO_CAMBIOS_SUSTANTIVOS"
    assert plan["productos"] == 1 and plan["celdas"] == 1
    assert len(plan["plan_fingerprint"]) == 64

    obtenido = tc.get(f"/api/actualizar-data/plan/{plan['plan_id']}").json()["data"]
    assert obtenido == plan

    revalidado = tc.post(f"/api/actualizar-data/plan/{plan['plan_id']}/revalidar").json()["data"]
    assert revalidado["fuente_cambio"] is False and revalidado["zk_cambio"] is False
    assert revalidado["puede_continuar"] is True
    assert revalidado["aplicables"] == 1 and revalidado["bloqueantes"] == 0


def test_plan_id_es_un_preview_real_utilizable_por_dry_run_y_commit(ad_client):
    """El plan ES un preview (sección 4): su plan_id debe resolver como
    preview_id real en la tabla que leen `/api/save/dry-run` y
    `/api/save/commit`, para que DryRunPanel/CommitPanel puedan usarlo tal
    cual sin una segunda vía de escritura."""
    from app.services import preview_service

    tc, s = ad_client
    aid = _analizar(tc)
    plan = tc.post(f"/api/actualizar-data/{aid}/plan", json={"usuario": "pytest"}).json()["data"]

    with preview_service.history_db.session(s.META_DB_PATH) as conn:
        preview = preview_service.history_db.get_preview(conn, plan["plan_id"])
    assert preview is not None
    assert preview["usuario"] == "pytest"


def test_crear_plan_con_modo_sin_celdas_es_error_de_dominio(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    r = tc.post(f"/api/actualizar-data/{aid}/plan", json={"usuario": "pytest", "modo": "SOLO_NORMALIZACIONES"})
    assert r.status_code == 400
    assert "no deja ninguna celda" in r.json()["errors"][0]["mensaje"]


def test_productos_filtra_por_familia_y_por_cl_cambia(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    por_familia = tc.get(f"/api/actualizar-data/{aid}/productos", params={"familia": "F"}).json()["data"]
    assert {p["clave"] for p in por_familia["items"]} == {"IGUAL", "CAMBIA", "SOLOBD"}

    sin_familia = tc.get(f"/api/actualizar-data/{aid}/productos", params={"familia": "NO_EXISTE"}).json()["data"]
    assert sin_familia["total"] == 0

    # Ningun L.NEGOCIO cambia en esta fixture (nadie sincroniza `lnegocio`
    # entre BD y ZK para estos productos): cl_cambia=True no debe traer nada.
    cl_cambia = tc.get(f"/api/actualizar-data/{aid}/productos", params={"cl_cambia": "true"}).json()["data"]
    assert cl_cambia["total"] == 0
    cl_no_cambia = tc.get(f"/api/actualizar-data/{aid}/productos", params={"cl_cambia": "false"}).json()["data"]
    assert cl_no_cambia["total"] == 3


def test_productos_filtra_por_seccion_errores(ad_client):
    """Fase 6: `errores` (ERROR_DE_FUENTE) ya existia en `_SECCIONES` y en el
    tipo de TypeScript, pero faltaba como chip en `ActualizarDataPage` -- se
    agrega el chip, no una vista nueva.

    `solo-en-zk` NO se agrega como chip: `analizar()` nunca crea un
    `ProductoComparado` para una clave que solo esta en ZK (se cuenta para el
    resumen y se listan aparte a proposito, para el flujo existente «Agregar
    productos» -- ver el comentario en `actualizar_data_service.analizar`).
    Un chip que filtra sobre una clasificacion que ningun producto tiene nunca
    seria una seccion vacia disfrazada de funcionalidad."""
    tc, _ = ad_client
    aid = _analizar(tc)
    errores = tc.get(f"/api/actualizar-data/{aid}/productos", params={"seccion": "errores"}).json()["data"]
    assert errores["total"] == 0  # sin duplicados en esta fixture, nadie cae en ERROR_DE_FUENTE


def test_candidatas_filtra_por_marca(ad_client):
    tc, _ = ad_client
    aid = _analizar(tc)
    con_marca = tc.get(f"/api/actualizar-data/{aid}/candidatas", params={"marca": "M"}).json()["data"]
    assert con_marca["total"] == 1
    sin_marca = tc.get(f"/api/actualizar-data/{aid}/candidatas", params={"marca": "OTRA_MARCA"}).json()["data"]
    assert sin_marca["total"] == 0


def test_obtener_plan_inexistente_es_error_de_dominio(ad_client):
    tc, _ = ad_client
    r = tc.get("/api/actualizar-data/plan/no-existe")
    assert r.status_code == 400
    assert "No existe el plan" in r.json()["errors"][0]["mensaje"]


# --------------------------------------------------- dry-run aislado (Fase 5)
#
# `ad_client` usa `build_bd` (sin tabla `data` real): suficiente para
# analisis/plan/revalidar, que nunca llegan a `xlsm_xml_writer.write_plan`.
# El dry-run SI llega -- necesita el fixture CON tabla de
# `test_update_data_dryrun.py` para no fallar por una carencia del fixture,
# no del endpoint.

@pytest.fixture
def ad_client_tabla(settings, tmp_path):
    """Igual que `ad_client`, pero con una tabla `data` real (Table de
    openpyxl) -- la que exige `xlsm_xml_writer.write_plan`."""
    from fastapi.testclient import TestClient

    from tests.test_update_data_dryrun import build_bd_con_tabla

    bd = build_bd_con_tabla(tmp_path / "bd.xlsm", [
        dict(modelo="SUSTANTIVO", sku="1", descripcion="VIEJA", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
        dict(modelo="IGUAL", sku="3", descripcion="C", marca="M", codigo_familia="0003",
             familia="F", codigo_subfamilia="03", subfamilia="S", lnegocio="OTROS", orden="03"),
    ])
    zk = build_zk(tmp_path / "zk.xlsx", [
        ["SUSTANTIVO", "1", "NUEVA", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["IGUAL", "3", "C", "M", "F", "S", "OTROS", "03", "VIGENTE"],
    ], [
        ["SUSTANTIVO", "1", "0001", "F", "01", "S", "A", ""],
        ["IGUAL", "3", "0003", "F", "03", "S", "C", ""],
    ])
    aislada = settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
        "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False,
    })

    prev_settings = fastapi_app.dependency_overrides.get(get_settings)
    prev_user = fastapi_app.dependency_overrides.get(get_current_user)
    prev_device = fastapi_app.dependency_overrides.get(verify_device)
    fastapi_app.dependency_overrides[get_settings] = lambda: aislada
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": "pytest", "role": "ADMINISTRADOR"}
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    ads.clear_analisis_cache()
    rate_limit.reset_all()

    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, aislada
    tc.close()
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    ads.clear_analisis_cache()
    for dependencia, anterior in (
        (get_settings, prev_settings), (get_current_user, prev_user), (verify_device, prev_device),
    ):
        if anterior is not None:
            fastapi_app.dependency_overrides[dependencia] = anterior
        else:
            fastapi_app.dependency_overrides.pop(dependencia, None)


def test_dry_run_ejecuta_lista_y_se_puede_consultar_por_id(ad_client_tabla):
    tc, _ = ad_client_tabla
    aid = _analizar(tc)
    plan = tc.post(f"/api/actualizar-data/{aid}/plan", json={"usuario": "pytest"}).json()["data"]

    r = tc.post(f"/api/actualizar-data/plan/{plan['plan_id']}/dry-run", json={"usuario": "pytest"})
    assert r.status_code == 200, r.text
    resultado = r.json()["data"]
    assert resultado["resultado"] == "OK", resultado["invariantes_fallos"]
    assert resultado["plan_id"] == plan["plan_id"]
    assert resultado["celdas_escritas"] == 1
    assert resultado["invariantes_fallos"] == []

    listado = tc.get(f"/api/actualizar-data/plan/{plan['plan_id']}/dry-runs").json()["data"]
    assert len(listado) == 1 and listado[0]["operation_id"] == resultado["operation_id"]

    detalle = tc.get(f"/api/actualizar-data/dry-run/{resultado['operation_id']}").json()["data"]
    assert detalle["resultado"] == "OK"


def test_dry_run_de_un_operation_id_inexistente_es_error_de_dominio(ad_client_tabla):
    tc, _ = ad_client_tabla
    r = tc.get("/api/actualizar-data/dry-run/no-existe")
    assert r.status_code == 400
    assert "No existe el dry-run" in r.json()["errors"][0]["mensaje"]


@pytest.mark.parametrize("ad_client", ["cambia_sin_specs"], indirect=True)
def test_campo_valor_incompleto_se_guarda_solo_con_revisado(ad_client):
    """Regla 2026-11-05: un producto EXISTENTE bloqueado solo por Campo/Valor
    se puede guardar, pero únicamente si el usuario escribe REVISADO."""
    tc, s = ad_client
    aid = _analizar(tc)
    r = tc.post("/api/actualizar-data/preview", json={
        "analisis_id": aid, "usuario": "pytest",
        "seleccion": [{"clave": "CAMBIA", "campos": ["descripcion"]}],
    })
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    resumen = data["auditoria"]["resumen"]
    assert resumen["puede_guardarse"] is False
    assert resumen["requiere_revision"] is True
    assert data["auditoria"]["detalle"][0]["bloqueado_solo_por_campo_valor"] is True
    preview_id = data["preview_id"]
    antes = s.EXCEL_PATH.read_bytes()

    sin = tc.post("/api/save/commit", json={"preview_id": preview_id, "usuario": "pytest"}).json()["data"]
    assert sin["status"] == "VALIDATION_FAILED"
    assert s.EXCEL_PATH.read_bytes() == antes

    mal = tc.post("/api/save/commit", json={"preview_id": preview_id, "usuario": "pytest", "revisado": "revisado?"})
    assert mal.json()["data"]["status"] == "VALIDATION_FAILED"

    ok = tc.post("/api/save/commit", json={"preview_id": preview_id, "usuario": "pytest", "revisado": "REVISADO"})
    res = ok.json()["data"]
    assert res["status"] == "COMPLETED", (res["errors"], res["warnings"], res.get("transitions"))
    assert any("REVISADO" in w for w in res["warnings"])
    assert s.EXCEL_PATH.read_bytes() != antes
