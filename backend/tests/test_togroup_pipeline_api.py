"""API de Fichas TOGroup (fase 2A): superficie de fuentes/prompt y del error
específico de packing sin columna NEW. La lógica de negocio la cubren
`test_togroup_pipeline_service.py` y `test_togroup_prompt_parser.py`.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import history_db
from tests.test_zk_consulta_service import build_zk


@pytest.fixture
def togroup_client(tmp_path):
    """Cliente con administrador simulado y Settings AISLADOS (Excel/ZK
    sintéticos, base auxiliar en tmp_path) -- nunca los archivos reales."""
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"sintetico")
    zk = tmp_path / "zk.xlsx"
    build_zk(zk, total_zk_rows=[], sistemas_rows=[])
    aislado = Settings(
        EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest",
    )
    previos = {
        get_settings: fastapi_app.dependency_overrides.get(get_settings),
        get_current_user: fastapi_app.dependency_overrides.get(get_current_user),
        verify_device: fastapi_app.dependency_overrides.get(verify_device),
    }
    fastapi_app.dependency_overrides[get_settings] = lambda: aislado
    fastapi_app.dependency_overrides[get_current_user] = lambda: {
        "username": "test-admin", "role": "ADMINISTRADOR",
    }
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, aislado
    tc.close()
    for dep, previo in previos.items():
        if previo is not None:
            fastapi_app.dependency_overrides[dep] = previo
        else:
            fastapi_app.dependency_overrides.pop(dep, None)


def _crear_batch_directo(settings, batch_id: str, items: list[dict]) -> None:
    from datetime import datetime
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, batch_id, items)


def test_fuentes_y_prompt_exigen_administrador(togroup_client):
    tc, settings = togroup_client
    _crear_batch_directo(settings, "b1", [{
        "codigo_ingresado": "MOD1", "modelo_resuelto": "MOD1",
        "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None,
        "actualizado_at": "2026-01-01T00:00:00",
    }])
    fastapi_app.dependency_overrides[get_current_user] = lambda: None  # sin sesión

    r1 = tc.get("/api/admin/togroup-pipeline/batches/b1/items/MOD1/fuentes")
    assert r1.status_code == 401

    r2 = tc.get("/api/admin/togroup-pipeline/batches/b1/items/MOD1/prompt")
    assert r2.status_code == 401


def test_fuentes_no_disponibles_si_no_se_preparo(togroup_client):
    tc, settings = togroup_client
    _crear_batch_directo(settings, "b2", [{
        "codigo_ingresado": "MOD1", "modelo_resuelto": "MOD1",
        "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None,
        "actualizado_at": "2026-01-01T00:00:00",
    }])

    r = tc.get("/api/admin/togroup-pipeline/batches/b2/items/MOD1/fuentes")
    assert r.status_code == 404
    cuerpo = r.json()
    assert cuerpo["success"] is False
    assert cuerpo["errors"][0]["codigo"] == "TOGROUP_FUENTES_NO_DISPONIBLES"


def test_fuentes_disponibles_tras_preparar(togroup_client, tmp_path):
    """Prepara fuentes/prompt de verdad (mismo camino que
    `_finalizar_scraping`) y confirma que el endpoint las devuelve sin
    contenido binario -- solo texto/metadatos/rutas relativas."""
    from app.services import togroup_pipeline_service as pipeline
    from openpyxl import Workbook

    tc, settings = togroup_client
    pipeline_dir = tmp_path / "pipeline"
    basura_ui = pipeline_dir / "BASURA_UI"
    basura_ui.mkdir(parents=True)
    (pipeline_dir / "config.json").write_text(
        json.dumps({"paths": {"excel_input": str(tmp_path / "modelos.xlsx")}}), encoding="utf-8",
    )
    specs_path = tmp_path / "specs.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Modelo", "Datos", "Medida", "Peso"])
    ws.append(["MOD1", "Especificacion A", "10x10x10 cm", "1.5 kg"])
    wb.save(specs_path)

    s = settings.model_copy(update={
        "TOGROUP_PIPELINE_DIR": pipeline_dir, "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv.exe",
        "TOGROUP_SPECS_LINEAS_XLSX": specs_path,
        "LOG_DIR": tmp_path / "logs",
    })
    fastapi_app.dependency_overrides[get_settings] = lambda: s

    _crear_batch_directo(s, "b3", [{
        "codigo_ingresado": "MOD1", "modelo_resuelto": "MOD1",
        "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None,
        "actualizado_at": "2026-01-01T00:00:00",
    }])
    pipeline.preparar_fuentes_y_prompt(s, "b3", "MOD1")

    r = tc.get("/api/admin/togroup-pipeline/batches/b3/items/MOD1/fuentes")
    assert r.status_code == 200
    datos = r.json()["data"]
    assert datos["fuentes"]["modelo"] == "MOD1"
    assert datos["fuentes"]["especificaciones"] == ["Especificacion A"]
    assert datos["prompt_version"] == "v1"

    r2 = tc.get("/api/admin/togroup-pipeline/batches/b3/items/MOD1/prompt")
    assert r2.status_code == 200
    prompt_datos = r2.json()["data"]
    assert "MOD1" in prompt_datos["prompt"]
    assert "10x10x10" not in prompt_datos["prompt"]


def test_get_batch_devuelve_sku_ingresado_con_el_nombre_exacto(togroup_client, tmp_path):
    """Cierre 2026-09-07: el MISMO GET que alimenta la tabla de "Fichas
    técnicas TOGroup" (`estado()` en routes/togroup_pipeline.py) devuelve el
    SKU resuelto -- TG10911576 -> 24679, con el nombre de campo exacto
    `sku_ingresado` en el JSON (nunca `sku`/`SKU`/`codigo_sku`)."""
    from app.services import togroup_pipeline_service as pipeline

    tc, settings = togroup_client
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(
        json.dumps({"paths": {"excel_input": str(tmp_path / "modelos.xlsx")}}), encoding="utf-8",
    )
    zk_con_sku = tmp_path / "zk_con_sku.xlsx"
    build_zk(
        zk_con_sku,
        total_zk_rows=[
            ["TG10911576", "24679", "Desc", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    s = settings.model_copy(update={
        "TOGROUP_PIPELINE_DIR": pipeline_dir, "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv.exe",
        "ZK_PATH": zk_con_sku,
    })
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    from app.services import zk_consulta_service
    zk_consulta_service.invalidate_cache()

    _crear_batch_directo(s, "b-sku-http", [{
        "codigo_ingresado": "TG10911576", "modelo_resuelto": "TG10911576",
        "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None,
        "actualizado_at": "2026-01-01T00:00:00",
    }])
    pipeline.preparar_fuentes_y_prompt(s, "b-sku-http", "TG10911576")

    r = tc.get("/api/admin/togroup-pipeline/batches/b-sku-http")
    assert r.status_code == 200
    item = r.json()["data"]["items"][0]
    assert item["sku_ingresado"] == "24679"
    assert "sku" not in item  # nunca un alias corto sin normalizar, junto al real
    assert "SKU" not in item
    assert "codigo_sku" not in item


def test_packing_sin_columna_new_via_http(togroup_client, tmp_path, monkeypatch):
    """Desde 2026-11-26 la columna NEW es opcional para "Iniciar lote": sin ella entran
    los modelos sin ficha. Si todos tienen ficha, no hay nada que scrapear: 400 y sin lote."""
    from types import SimpleNamespace

    from openpyxl import Workbook

    from app.services import excel_reader
    from app.services.togroup_pipeline_service import normalize_modelo

    monkeypatch.setattr(excel_reader, "get_bd_productos_cache",
                        lambda _s: SimpleNamespace(index_modelo={normalize_modelo("MOD1").normalized: 0}))

    tc, settings = togroup_client
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    contenedores = tmp_path / "contenedores.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    for _ in range(3):
        ws.append([])
    ws.append(["Item", "CODIGO", "Nª PCK", "Nª DESC PCK"])  # sin NEW
    ws.append([1, "MOD1", 55, "P2026-55-001"])
    wb.save(contenedores)
    (pipeline_dir / "config.json").write_text(json.dumps({
        "paths": {"excel_input": str(tmp_path / "modelos.xlsx")},
        "packings": {"source_excel": str(contenedores), "sheet": "GNRL", "header_row": 4},
    }), encoding="utf-8")

    s = settings.model_copy(update={
        "TOGROUP_PIPELINE_DIR": pipeline_dir, "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv.exe",
    })
    fastapi_app.dependency_overrides[get_settings] = lambda: s

    r = tc.post("/api/admin/togroup-pipeline/batches", json={
        "modo": "packing", "codigos": [], "packing_prefix": "P2026", "packing_numero": 55,
    })
    assert r.status_code == 400
    cuerpo = r.json()
    assert cuerpo["success"] is False
    assert cuerpo["errors"][0]["codigo"] == "PACKING_TOGROUP_INVALIDO"
    assert "ni modelos sin ficha" in cuerpo["errors"][0]["mensaje"]
    # No se creó ningún lote real.
    with history_db.session(s.META_DB_PATH) as conn:
        assert history_db.batch_en_curso_existe(conn) is False


# --------------------------------------------------------------------------
# Fase 2B.1: reprocesamiento manual de una respuesta ya guardada (fixtures
# sintéticas -- nunca la fila real de TAC0501).
# --------------------------------------------------------------------------

_RESPUESTA_CONTAMINADA = (
    "Razonamiento completado en 1 paso\n"
    "ESPECIFICACIONES:Tipo;Taladro;Voltaje;220V\n"
    "APLICACION:Uso general.\n"
    "RECOMENDACION:Usar con cuidado.\n"
    "OBSERVACION:Ninguna.\n"
    "ACCESORIOS:No incluye accesorios adicionales\n"
    "EMPAQUE:No especificado"
)


def _crear_item_en_error(settings, batch_id, codigo, modelo):
    from datetime import datetime
    _crear_batch_directo(settings, batch_id, [{
        "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": "ESPERANDO_COPILOT",
        "observacion_resolucion": None, "actualizado_at": datetime.now().isoformat(),
    }])
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, estado="ERROR", copilot_intentos=1,
            respuesta_cruda_copilot=_RESPUESTA_CONTAMINADA,
            copilot_error="Texto extra antes de la primera etiqueta reconocida.",
            actualizado_at=datetime.now().isoformat(),
        )


def test_reprocesar_preview_no_persiste(togroup_client):
    tc, settings = togroup_client
    _crear_item_en_error(settings, "b1", "SINT001", "SINT001")

    r = tc.post("/api/admin/togroup-pipeline/batches/b1/items/SINT001/reprocesar-preview")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["resultado_tipo"] == "FICHA"
    assert data["normalizacion_aplicada"] is True

    # Nunca persistió -- el item sigue en ERROR.
    r2 = tc.get("/api/admin/togroup-pipeline/batches/b1")
    assert r2.json()["data"]["items"][0]["estado"] == "ERROR"


def test_reprocesar_confirmar_exige_flag_explicito(togroup_client):
    tc, settings = togroup_client
    _crear_item_en_error(settings, "b1", "SINT002", "SINT002")

    r = tc.post(
        "/api/admin/togroup-pipeline/batches/b1/items/SINT002/reprocesar-confirmar", json={"confirmar": False},
    )
    assert r.status_code == 409
    r2 = tc.get("/api/admin/togroup-pipeline/batches/b1")
    assert r2.json()["data"]["items"][0]["estado"] == "ERROR"


def test_reprocesar_confirmar_persiste_con_flag(togroup_client):
    tc, settings = togroup_client
    _crear_item_en_error(settings, "b1", "SINT003", "SINT003")

    r = tc.post(
        "/api/admin/togroup-pipeline/batches/b1/items/SINT003/reprocesar-confirmar", json={"confirmar": True},
    )
    assert r.status_code == 200
    item = r.json()["data"]["items"][0]
    assert item["estado"] == "LISTO"
    assert item["especificaciones"] == "Tipo;Taladro;Voltaje;220V"


# --------------------------------------------------------------------------
# Fase 2B.2: selección de plantilla POR ITEM. Nunca abre Copilot, nunca envía,
# nunca habilita la cola.
# --------------------------------------------------------------------------

def _crear_item_esperando(settings, batch_id, codigo, modelo, **campos):
    from datetime import datetime
    ahora = datetime.now().isoformat()
    _crear_batch_directo(settings, batch_id, [{
        "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": "ESPERANDO_COPILOT",
        "observacion_resolucion": None, "actualizado_at": ahora,
    }])
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, prompt_preparado=1, prompt_version="v1", preparado_en=ahora,
            fuentes_json=json.dumps({
                "modelo": modelo, "sku_ingresado": None, "descripcion": "d",
                "especificaciones": ["Spec A"], "medida": "10x10", "peso": "1kg",
                "imagen": {"encontrada": False}, "manual": {"encontrada": False},
                "observaciones": [],
            }),
            actualizado_at=ahora, **campos,
        )


def test_preparar_fija_v2_sin_habilitar_la_cola(togroup_client, monkeypatch):
    from app.services import togroup_pipeline_service as pipeline
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "21850", "PMST02B")
    monkeypatch.setattr(
        pipeline, "construir_fuentes",
        lambda s, *, modelo, codigo_ingresado: {
            "modelo": modelo, "sku_ingresado": codigo_ingresado, "descripcion": "d",
            "especificaciones": ["Spec A"], "medida": "10x10", "peso": "1kg",
            "imagen": {"encontrada": False}, "manual": {"encontrada": False},
            "observaciones": [],
        },
    )

    r = tc.post("/api/admin/togroup-pipeline/batches/b1/items/21850/preparar", json={"version": "v2"})

    assert r.status_code == 200
    assert r.json()["data"]["prompt_version"] == "v2"
    assert "MANUAL NO DISPONIBLE" in r.json()["data"]["prompt"]
    item = tc.get("/api/admin/togroup-pipeline/batches/b1").json()["data"]["items"][0]
    assert item["prompt_version"] == "v2"
    assert item["copilot_queue_enabled"] is False  # preparar NUNCA habilita la cola
    assert item["copilot_intentos"] == 0
    assert item["copilot_envio_registrado"] is False


def test_preparar_rechaza_un_item_ya_enviado(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501", copilot_intentos=1)

    r = tc.post("/api/admin/togroup-pipeline/batches/b1/items/TAC0501/preparar", json={"version": "v2"})

    assert r.status_code == 409
    assert r.json()["errors"][0]["codigo"] == "TOGROUP_PROMPT_VERSION_INVALIDA"
    item = tc.get("/api/admin/togroup-pipeline/batches/b1").json()["data"]["items"][0]
    assert item["prompt_version"] == "v1"  # intacto


def test_preparar_rechaza_una_version_inexistente(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "21850", "PMST02B")

    r = tc.post("/api/admin/togroup-pipeline/batches/b1/items/21850/preparar", json={"version": "v9"})

    assert r.status_code == 409
    assert tc.get("/api/admin/togroup-pipeline/batches/b1").json()["data"]["items"][0]["prompt_version"] == "v1"


def test_preparar_exige_administrador(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "21850", "PMST02B")
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.post("/api/admin/togroup-pipeline/batches/b1/items/21850/preparar", json={"version": "v2"})
    assert r.status_code == 401


# --------------------------------------------------------------------------
# Fase 2B.3: catálogo de fuentes reutilizables (sin repetir el scraping).
# --------------------------------------------------------------------------

def test_items_con_fuentes_lista_lo_ya_scrapeado(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501", copilot_intentos=1, estado="ERROR")

    r = tc.get("/api/admin/togroup-pipeline/items-con-fuentes")

    assert r.status_code == 200
    items = r.json()["data"]
    assert len(items) == 1
    assert items[0]["codigo_ingresado"] == "TAC0501"
    assert items[0]["copilot_intentos"] == 1


def test_items_con_fuentes_no_exige_administrador_para_leer(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501")
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.get("/api/admin/togroup-pipeline/items-con-fuentes")
    assert r.status_code == 401  # el router entero exige admin, ver docstring del módulo


def test_reutilizar_fuentes_crea_lote_nuevo_elegible_para_enviar(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501", copilot_intentos=1, estado="ERROR")

    r = tc.post(
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar",
        json={"batch_id": "b1", "codigo_ingresado": "TAC0501"},
    )
    assert r.status_code == 200
    nuevo_batch_id = r.json()["data"]["batch_id"]
    assert nuevo_batch_id != "b1"

    item = tc.get(f"/api/admin/togroup-pipeline/batches/{nuevo_batch_id}").json()["data"]["items"][0]
    assert item["estado"] == "ESPERANDO_COPILOT"
    assert item["copilot_intentos"] == 0
    assert item["copilot_envio_registrado"] is False


def test_reutilizar_fuentes_de_item_inexistente_da_404(togroup_client):
    tc, settings = togroup_client
    r = tc.post(
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar",
        json={"batch_id": "no-existe", "codigo_ingresado": "TAC0501"},
    )
    assert r.status_code == 404


def test_reutilizar_fuentes_exige_administrador(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501")
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.post(
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar",
        json={"batch_id": "b1", "codigo_ingresado": "TAC0501"},
    )
    assert r.status_code == 401


def test_reutilizar_fuentes_lote_junta_varios_origenes_en_un_solo_lote(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501")
    _crear_item_esperando(settings, "b2", "TAC0502", "TAC0502")

    r = tc.post(
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar-lote",
        json={"origenes": [
            {"batch_id": "b1", "codigo_ingresado": "TAC0501"},
            {"batch_id": "b2", "codigo_ingresado": "TAC0502"},
        ]},
    )
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["omitidos"] == []
    nuevo_batch_id = data["batch_id"]
    assert nuevo_batch_id not in ("b1", "b2")

    items = tc.get(f"/api/admin/togroup-pipeline/batches/{nuevo_batch_id}").json()["data"]["items"]
    codigos = {it["codigo_ingresado"] for it in items}
    assert codigos == {"TAC0501", "TAC0502"}
    assert all(it["estado"] == "ESPERANDO_COPILOT" and it["copilot_intentos"] == 0 for it in items)


def test_reutilizar_fuentes_lote_omite_origen_sin_fuentes_sin_tumbar_a_los_demas(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501")
    # b2/SIN_FUENTES existe pero nunca se le preparó fuentes_json.
    from datetime import datetime
    ahora = datetime.now().isoformat()
    _crear_batch_directo(settings, "b2", [{
        "codigo_ingresado": "SIN_FUENTES", "modelo_resuelto": "SIN_FUENTES", "estado": "ESPERANDO_COPILOT",
        "observacion_resolucion": None, "actualizado_at": ahora,
    }])

    r = tc.post(
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar-lote",
        json={"origenes": [
            {"batch_id": "b1", "codigo_ingresado": "TAC0501"},
            {"batch_id": "b2", "codigo_ingresado": "SIN_FUENTES"},
        ]},
    )
    assert r.status_code == 200
    data = r.json()["data"]
    assert len(data["omitidos"]) == 1
    assert data["omitidos"][0]["codigo_ingresado"] == "SIN_FUENTES"

    items = tc.get(f"/api/admin/togroup-pipeline/batches/{data['batch_id']}").json()["data"]["items"]
    assert [it["codigo_ingresado"] for it in items] == ["TAC0501"]


def test_reutilizar_fuentes_lote_exige_administrador(togroup_client):
    tc, settings = togroup_client
    _crear_item_esperando(settings, "b1", "TAC0501", "TAC0501")
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.post(
        "/api/admin/togroup-pipeline/items-con-fuentes/reutilizar-lote",
        json={"origenes": [{"batch_id": "b1", "codigo_ingresado": "TAC0501"}]},
    )
    assert r.status_code == 401


# --------------------------------------------------------------------------
# Fase 2026-09-03: plantilla de prompt editable desde la interfaz.
# --------------------------------------------------------------------------

def test_plantilla_personalizada_get_arranca_de_v3(togroup_client):
    tc, settings = togroup_client
    r = tc.get("/api/admin/togroup-pipeline/plantilla-personalizada")
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["personalizada"] is False
    assert '"modelo"' in body["texto"]


def test_plantilla_personalizada_post_guarda_y_rechaza_invalida(togroup_client):
    tc, settings = togroup_client

    editada = 'Modelo "modelo" Descripcion "descripcion" Specs "especificaciones" ' \
        'Manual "manual_estado" Imagen "imagen_estado"'
    r = tc.post("/api/admin/togroup-pipeline/plantilla-personalizada", json={"texto": editada})
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["personalizada"] is True
    assert body["texto"] == editada
    assert body["actualizado_por"] == "test-admin"

    r_invalida = tc.post("/api/admin/togroup-pipeline/plantilla-personalizada", json={"texto": "sin marcadores"})
    assert r_invalida.status_code == 422


def test_plantilla_personalizada_exige_administrador(togroup_client):
    tc, settings = togroup_client
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.get("/api/admin/togroup-pipeline/plantilla-personalizada")
    assert r.status_code == 401


# --------------------------------------------------------------------------
# Fase 2026-09-07: ruta configurable del Excel de packings.
# --------------------------------------------------------------------------

def _con_pipeline_dir(tc_settings, tmp_path):
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    contenedores = tmp_path / "contenedores.xlsx"
    contenedores.write_bytes(b"contenido")
    (pipeline_dir / "config.json").write_text(json.dumps({
        "packings": {"source_excel": str(contenedores), "sheet": "GNRL"},
    }), encoding="utf-8")
    s = tc_settings.model_copy(update={
        "TOGROUP_PIPELINE_DIR": pipeline_dir, "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv.exe",
    })
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    return s, contenedores


def test_packing_source_get_devuelve_la_ruta_configurada(togroup_client, tmp_path):
    tc, settings = togroup_client
    _s, contenedores = _con_pipeline_dir(settings, tmp_path)

    r = tc.get("/api/admin/togroup-pipeline/packing-source")
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["ruta"] == str(contenedores)
    assert body["existe"] is True


def test_packing_source_post_guarda_ruta_nueva(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)
    nuevo = tmp_path / "nuevo.xlsx"
    nuevo.write_bytes(b"contenido")

    r = tc.post("/api/admin/togroup-pipeline/packing-source", json={"ruta": str(nuevo)})
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["ruta"] == str(nuevo)
    assert body["actualizado_por"] == "test-admin"

    r2 = tc.get("/api/admin/togroup-pipeline/packing-source")
    assert r2.json()["data"]["ruta"] == str(nuevo)


def test_packing_source_post_rechaza_archivo_inexistente(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)

    r = tc.post(
        "/api/admin/togroup-pipeline/packing-source",
        json={"ruta": str(tmp_path / "no_existe.xlsx")},
    )
    assert r.status_code == 400
    assert r.json()["success"] is False


def test_packing_source_exige_administrador(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.get("/api/admin/togroup-pipeline/packing-source")
    assert r.status_code == 401


# --------------------------------------------------------------------------
# Fase 2026-09-16: ruta configurable del Excel de medida/peso + override de
# TOGROUP_PIPELINE_DIR -- mismo patrón que packing-source de arriba.
# --------------------------------------------------------------------------

def test_specs_lineas_source_get_devuelve_la_ruta_configurada(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)
    specs = tmp_path / "specs.xlsx"
    specs.write_bytes(b"contenido")
    r_post = tc.post("/api/admin/togroup-pipeline/specs-lineas-source", json={"ruta": str(specs)})
    assert r_post.status_code == 200

    r = tc.get("/api/admin/togroup-pipeline/specs-lineas-source")
    assert r.status_code == 200
    assert r.json()["data"]["ruta"] == str(specs)


def test_specs_lineas_source_post_rechaza_archivo_inexistente(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)

    r = tc.post(
        "/api/admin/togroup-pipeline/specs-lineas-source",
        json={"ruta": str(tmp_path / "no_existe.xlsx")},
    )
    assert r.status_code == 400
    assert r.json()["success"] is False


def test_specs_lineas_source_exige_administrador(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.get("/api/admin/togroup-pipeline/specs-lineas-source")
    assert r.status_code == 401


def test_pipeline_dir_source_get_sin_override_devuelve_el_valor_de_env(togroup_client, tmp_path):
    tc, settings = togroup_client
    s, _contenedores = _con_pipeline_dir(settings, tmp_path)

    r = tc.get("/api/admin/togroup-pipeline/pipeline-dir-source")
    assert r.status_code == 200
    assert r.json()["data"]["ruta"] == str(s.TOGROUP_PIPELINE_DIR)


def test_pipeline_dir_source_post_guarda_override_y_lo_devuelve_el_get(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)
    carpeta_nueva = tmp_path / "pipeline_nuevo"
    carpeta_nueva.mkdir()

    r = tc.post("/api/admin/togroup-pipeline/pipeline-dir-source", json={"ruta": str(carpeta_nueva)})
    assert r.status_code == 200
    assert r.json()["data"]["ruta"] == str(carpeta_nueva)
    assert r.json()["data"]["advertencia"] is not None  # sin BASURA_UI todavía

    r2 = tc.get("/api/admin/togroup-pipeline/pipeline-dir-source")
    assert r2.json()["data"]["ruta"] == str(carpeta_nueva)


def test_pipeline_dir_source_post_rechaza_un_archivo(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)
    archivo = tmp_path / "no_es_carpeta.txt"
    archivo.write_text("x")

    r = tc.post("/api/admin/togroup-pipeline/pipeline-dir-source", json={"ruta": str(archivo)})
    assert r.status_code == 400
    assert r.json()["success"] is False


def test_pipeline_dir_source_exige_administrador(togroup_client, tmp_path):
    tc, settings = togroup_client
    _con_pipeline_dir(settings, tmp_path)
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.get("/api/admin/togroup-pipeline/pipeline-dir-source")
    assert r.status_code == 401


def test_batches_ultimo_no_lo_tapa_el_path_param_batch_id(togroup_client):
    """`/batches/ultimo` es una ruta literal -- si quedara registrada después
    de `/batches/{batch_id}`, FastAPI la resolvería como batch_id="ultimo" y
    devolvería 404 (TogroupBatchNotFoundError) en vez de la lista real."""
    tc, settings = togroup_client

    r_vacio = tc.get("/api/admin/togroup-pipeline/batches/ultimo")
    assert r_vacio.status_code == 200
    assert r_vacio.json()["data"] is None

    _crear_batch_directo(settings, "b_ultimo", [{
        "codigo_ingresado": "MOD1", "modelo_resuelto": "MOD1",
        "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None,
        "actualizado_at": "2026-01-01T00:00:00",
    }])

    r = tc.get("/api/admin/togroup-pipeline/batches/ultimo")
    assert r.status_code == 200
    assert r.json()["data"]["batch_id"] == "b_ultimo"


def test_vista_compartida_entre_dispositivos(togroup_client):
    """2026-10-27: lo que guarda un dispositivo es lo que lee el otro; la versión sube."""
    tc, _settings = togroup_client
    url = "/api/admin/togroup-pipeline/vista"
    assert tc.get(url).json()["data"] is None

    estado = {"batch": "b1", "modo": "packing", "codigos": "", "packing_prefijo": "2026",
              "packing_numero": "95", "incluir_repuestos": False, "seleccionados": ["MOD1"]}
    assert tc.post(url, json=estado).json()["data"] == {"version": 1}
    assert tc.post(url, json={**estado, "seleccionados": []}).json()["data"] == {"version": 2}
    assert tc.get(url).json()["data"] == {"version": 2, "estado": {**estado, "seleccionados": []}}
    assert tc.post(url, json={**estado, "modo": "otro"}).status_code == 422


# --------------------------------------------------------------------------
# Fase 2026-09-17: SSE de sincronización entre dispositivos. Los chequeos
# previos (autenticación, batch_id inexistente) se prueban vía HTTP normal
# más abajo -- ninguno de los dos llega a devolver un StreamingResponse real,
# así que no pisan el problema de abajo. Para el cuerpo del stream en sí,
# `TestClient.stream()` se probó y quedó descartado: cuelga de forma
# reproducible (ver `httpx`/`starlette.testclient` -- el propio
# `testclient.py` avisa que esa combinación está deprecada), no es un bug de
# esta ruta -- por eso `test_stream_empuja_evento_nuevo_sin_pasar_por_http`
# llama al generador async directamente (`stream_estado` es una función
# Python común; `Depends(...)` en la firma no estorba si se le pasan los
# argumentos ya resueltos a mano), evitando esa capa por completo. La
# sincronización en tiempo real end-to-end también se verificó en vivo, con
# dos pestañas reales del navegador sobre el mismo lote.
# --------------------------------------------------------------------------

def test_stream_exige_administrador(togroup_client):
    tc, settings = togroup_client
    _crear_batch_directo(settings, "b_stream_auth", [{
        "codigo_ingresado": "MOD1", "modelo_resuelto": "MOD1",
        "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None,
        "actualizado_at": "2026-01-01T00:00:00",
    }])
    fastapi_app.dependency_overrides[get_current_user] = lambda: None

    r = tc.get("/api/admin/togroup-pipeline/batches/b_stream_auth/stream")
    assert r.status_code == 401


def test_stream_lote_inexistente_da_404_normal_antes_de_streamear(togroup_client):
    """`get_estado` se llama sincrónicamente ANTES de devolver el
    StreamingResponse -- un batch_id inexistente da el mismo 404 de siempre,
    nunca un stream vacío que el cliente no sabría interpretar."""
    tc, _ = togroup_client
    r = tc.get("/api/admin/togroup-pipeline/batches/no-existe/stream")
    assert r.status_code == 404
    assert r.json()["success"] is False


def test_stream_empuja_evento_nuevo_sin_pasar_por_http(tmp_path, monkeypatch):
    """El corazón del mecanismo: sin que nadie vuelva a pedir nada, un
    cambio real en la base (acá vía `update_togroup_batch_item`, el mismo
    helper que usa la capa de servicio -- nunca un UPDATE de SQL suelto)
    dispara un SEGUNDO evento por el mismo generador. Ver la nota de arriba
    sobre por qué esto llama a `stream_estado` directo en vez de pasar por
    `TestClient`."""
    import asyncio

    from app.api.routes import togroup_pipeline as route_module

    monkeypatch.setattr(route_module, "_SSE_INTERVALO_SEG", 0.01)

    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"sintetico")
    zk = tmp_path / "zk.xlsx"
    build_zk(zk, total_zk_rows=[], sistemas_rows=[])
    settings = Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3", SESSION_SECRET="pytest")
    ahora = "2026-01-01T00:00:00"
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="bg1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "bg1", [{
            "codigo_ingresado": "MOD1", "modelo_resuelto": "MOD1",
            "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None, "actualizado_at": ahora,
        }])

    async def correr():
        response = await route_module.stream_estado("bg1", user={"username": "qa"}, settings=settings)
        gen = response.body_iterator
        primero = await gen.__anext__()
        # Muta DESPUÉS del primer evento (estado inicial) y ANTES de pedir
        # el segundo -- si mutara antes, el "estado inicial" ya sería el
        # nuevo y esta prueba no distinguiría un push real de una casualidad.
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_togroup_batch_item(conn, "bg1", "MOD1", estado="LISTO")
        segundo = await gen.__anext__()
        await gen.aclose()
        return primero, segundo

    primero, segundo = asyncio.run(correr())
    assert json.loads(primero.removeprefix("data: ").strip())["data"]["items"][0]["estado"] == "ESPERANDO_COPILOT"
    assert json.loads(segundo.removeprefix("data: ").strip())["data"]["items"][0]["estado"] == "LISTO"


def test_preparar_lote_supera_el_rate_limit_por_item_en_un_solo_request(togroup_client, monkeypatch):
    # Regresion 2026-09-26: 27 requests por item vs limite 20/min -> 7 sin preparar.
    from app.services import togroup_pipeline_service as pipeline
    tc, settings = togroup_client
    from datetime import datetime
    codigos = [f"M{i}" for i in range(25)]
    _crear_batch_directo(settings, "b1", [{
        "codigo_ingresado": c, "modelo_resuelto": c, "estado": "ESPERANDO_COPILOT",
        "observacion_resolucion": None, "actualizado_at": datetime.now().isoformat(),
    } for c in [*codigos, "YA_ENVIADO"]])
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "YA_ENVIADO", copilot_intentos=1)
    monkeypatch.setattr(
        pipeline, "construir_fuentes",
        lambda s, *, modelo, codigo_ingresado: {
            "modelo": modelo, "sku_ingresado": codigo_ingresado, "descripcion": "d",
            "especificaciones": ["Spec A"], "medida": "10x10", "peso": "1kg",
            "imagen": {"encontrada": False}, "manual": {"encontrada": False},
            "observaciones": [],
        },
    )

    r = tc.post("/api/admin/togroup-pipeline/batches/b1/preparar",
                json={"version": "v2", "codigos": [*codigos, "YA_ENVIADO"]})

    assert r.status_code == 200
    assert r.json()["data"]["fallidos"] == 1
    assert r.json()["data"]["codigos_fallidos"] == ["YA_ENVIADO"]
    items = tc.get("/api/admin/togroup-pipeline/batches/b1").json()["data"]["items"]
    assert sum(1 for it in items if it["prompt_version"] == "v2") == 25


# --------------------------------------------------------------------------
# Ficha de repuestos TOTAL (2026-09-30)
# --------------------------------------------------------------------------

_FILA_REPUESTO = "\t".join([
    "TWLC1256-SP-55", "STATOR P/RANIRADORA TWLC1256", "AA048S00050", "pcs", "0.81", "Yes",
    "TWLC1256;Cortadora De Cerámica",
    "Número de parte|Número de repuesto|Código|AA048S00050|TWLC1256-SP-55|TG11512526-SP-33|"
    "TWLC1256|TG11512526",
])


def test_repuestos_total_generar_devuelve_fichas_y_errores_por_fila(togroup_client):
    client, _ = togroup_client
    r = client.post("/api/admin/togroup-pipeline/repuestos-total/generar",
                    json={"texto": _FILA_REPUESTO + "\nfila mala"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["resumen"] == {"recibidas": 2, "generadas": 1, "rechazadas": 1, "a_revisar": 0}
    ficha = data["fichas"][0]
    assert ficha["modelo"] == "TWLC1256-SP-55" and ficha["estado"] == "OK"
    assert all(61 <= n <= 79 for n in ficha["palabras"].values())
    assert data["errores"][0]["linea"] == 2
    assert data["tsv"].startswith("TWLC1256-SP-55\t")


def test_repuestos_total_generar_exceso_de_filas_es_422(togroup_client):
    client, _ = togroup_client
    r = client.post("/api/admin/togroup-pipeline/repuestos-total/generar",
                    json={"texto": "\n".join(["x"] * 400)})
    assert r.status_code == 422
    assert r.json()["errors"][0]["codigo"] == "TOGROUP_REPUESTOS_TOTAL_ENTRADA_INVALIDA"


def test_repuestos_total_generar_no_toca_la_base_auxiliar(togroup_client):
    client, settings = togroup_client
    client.post("/api/admin/togroup-pipeline/repuestos-total/generar", json={"texto": _FILA_REPUESTO})
    with history_db.session(settings.META_DB_PATH) as conn:
        assert history_db.batch_en_curso_existe(conn) is False
        assert conn.execute("SELECT COUNT(*) FROM togroup_batches").fetchone()[0] == 0


def test_repuestos_total_peso_nan_es_error_de_fila_no_500(togroup_client):
    client, _ = togroup_client
    fila_nan = _FILA_REPUESTO.replace("\t0.81\t", "\tnan\t")
    r = client.post("/api/admin/togroup-pipeline/repuestos-total/generar",
                    json={"texto": _FILA_REPUESTO + "\n" + fila_nan.replace("TWLC1256-SP-55", "OTRO-SP-1", 1)})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["resumen"]["generadas"] == 1 and data["resumen"]["rechazadas"] == 1
    assert "Peso no numérico" in data["errores"][0]["motivo"]


def test_repuestos_total_descripcion_vacia_se_completa_desde_zk(togroup_client):
    from tests.test_zk_consulta_service import build_zk
    client, settings = togroup_client
    build_zk(settings.ZK_PATH, total_zk_rows=[
        ["TWLC1256-SP-55", "10001", "STATOR P/RANIRADORA TWLC1256", "TOTAL", "F", "S", "REPUESTOS", "01", "VIGENTE"],
        ["AMBI-SP-1", "10002", "A P/X X1", "TOTAL", "F", "S", "REPUESTOS", "01", "VIGENTE"],
        ["AMBI-SP-1", "10003", "B P/Y Y1", "TOTAL", "F", "S", "REPUESTOS", "01", "VIGENTE"],
    ], sistemas_rows=[])
    sin_desc = _FILA_REPUESTO.replace("STATOR P/RANIRADORA TWLC1256", "", 1)
    ambigua = sin_desc.replace("TWLC1256-SP-55", "AMBI-SP-1", 1).replace("TWLC1256-SP-55|", "AMBI-SP-1|")
    ausente = sin_desc.replace("TWLC1256-SP-55", "NOESTA-SP-1", 1).replace("TWLC1256-SP-55|", "NOESTA-SP-1|")
    r = client.post("/api/admin/togroup-pipeline/repuestos-total/generar",
                    json={"texto": "\n".join([sin_desc, ambigua, ausente])})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["resumen"]["generadas"] == 1
    assert data["fichas"][0]["descripcion"] == "STATOR P/RANIRADORA TWLC1256"
    motivos = " | ".join(e["motivo"] for e in data["errores"])
    assert "ambiguo en TOTAL_ZK (2 filas)" in motivos and "no está en TOTAL_ZK" in motivos
    assert str(settings.ZK_PATH) not in r.text


def test_repuestos_total_zk_ilegible_no_tumba_el_lote(togroup_client):
    client, settings = togroup_client
    settings.ZK_PATH.write_bytes(b"no es un xlsx")
    sin_desc = _FILA_REPUESTO.replace("STATOR P/RANIRADORA TWLC1256", "", 1)
    r = client.post("/api/admin/togroup-pipeline/repuestos-total/generar",
                    json={"texto": _FILA_REPUESTO.replace("TWLC1256-SP-55", "OK-SP-1", 1).replace("TWLC1256-SP-55|", "OK-SP-1|") + "\n" + sin_desc})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["resumen"]["generadas"] == 1 and data["resumen"]["rechazadas"] == 1
    assert "No se pudo consultar ZK" in data["errores"][0]["motivo"]
    assert "zip" not in r.text.lower() and str(settings.ZK_PATH) not in r.text


def test_repuestos_total_zk_danado_a_medio_leer_no_da_500_ni_reintenta_por_fila(togroup_client, monkeypatch):
    from app.services import zk_consulta_service
    client, settings = togroup_client
    llamadas = []

    def falla(_settings, force_reload=False):
        llamadas.append(1)
        raise RuntimeError(f"XML truncado en {settings.ZK_PATH}")

    monkeypatch.setattr(zk_consulta_service, "get_consulta_cache", falla)
    sin_desc = _FILA_REPUESTO.replace("STATOR P/RANIRADORA TWLC1256", "", 1)
    filas = [sin_desc.replace("TWLC1256-SP-55", f"M{i}-SP-1", 1).replace("TWLC1256-SP-55|", f"M{i}-SP-1|") for i in range(5)]
    r = client.post("/api/admin/togroup-pipeline/repuestos-total/generar", json={"texto": "\n".join(filas)})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["resumen"]["rechazadas"] == 5 and len(llamadas) == 1
    assert all("No se pudo consultar ZK" in e["motivo"] for e in data["errores"])
    assert "truncado" not in r.text and str(settings.ZK_PATH) not in r.text


def test_rutas_por_item_aceptan_codigo_con_barra(togroup_client):
    """TB20078-SP-14/15 (2026-11-06): el navegador manda la "/" como %2F, el servidor
    la decodifica y sin `:path` ninguna ruta por item coincidía -- caía en la ruta
    comodín de la página y respondía 405. Ahora llega al servicio."""
    tc, settings = togroup_client
    codigo = "TB20078-SP-14/15"
    _crear_batch_directo(settings, "bb", [{
        "codigo_ingresado": codigo, "modelo_resuelto": codigo,
        "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None,
        "actualizado_at": "2026-01-01T00:00:00",
    }])
    base = "/api/admin/togroup-pipeline/batches/bb/items/TB20078-SP-14%2F15"

    r = tc.get(f"{base}/fuentes")
    assert r.status_code == 404
    assert r.json()["errors"][0]["codigo"] == "TOGROUP_FUENTES_NO_DISPONIBLES"

    r = tc.post(f"{base}/copilot/reintentar-manual")
    assert r.status_code != 405
    assert r.json()["success"] is False and r.json()["errors"][0]["codigo"].startswith("TOGROUP_")
