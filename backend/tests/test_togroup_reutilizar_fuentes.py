"""Fase 2B.3: reutilizar fuentes ya scrapeadas sin volver a tocar TOGroup.

`listar_items_con_fuentes` es el catálogo de solo lectura;
`reutilizar_fuentes` clona esas fuentes en un lote/ítem NUEVO con identidad
propia. Ninguna de las dos toca Selenium ni el scraper real -- son pruebas
puras de `history_db` + `togroup_pipeline_service`.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.exceptions import TogroupBatchNotFoundError, TogroupReprocesoInvalidoError
from app.services import history_db, togroup_pipeline_service as pipeline


def _settings(tmp_path: Path, **overrides) -> Settings:
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"sintetico")
    zk = tmp_path / "zk.xlsx"
    from tests.test_zk_consulta_service import build_zk
    build_zk(zk, total_zk_rows=[], sistemas_rows=[])
    defaults = dict(
        EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _crear_item(
    settings: Settings, batch_id: str, codigo: str, modelo: str, *,
    estado: str = "ESPERANDO_COPILOT", fuentes: dict | None = None,
    medida: str | None = "42x28x22 cm", peso: str | None = "1,64 kg",
    copilot_intentos: int = 0, prompt_version: str | None = None,
) -> None:
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        if history_db.get_togroup_batch(conn, batch_id) is None:
            history_db.create_togroup_batch(
                conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
                workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None,
                actualizado_at=ahora,
            )
        history_db.insert_togroup_batch_items(conn, batch_id, [{
            "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": estado,
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        campos: dict = {"medida": medida, "peso": peso, "copilot_intentos": copilot_intentos,
                        "prompt_version": prompt_version, "actualizado_at": ahora}
        if fuentes is not None:
            campos["fuentes_json"] = json.dumps(fuentes, ensure_ascii=False)
        history_db.update_togroup_batch_item(conn, batch_id, codigo, **campos)


FUENTES_TAC0501 = {
    "modelo": "TAC0501", "sku_ingresado": None,
    "descripcion": "BROCA DE BARRENA 5PCS 40CR",
    "especificaciones": ["5 brocas helicoidales"],
    "medida": "42x28x22 cm", "peso": "1,64 kg",
    "imagen": {"encontrada": True, "nombre_archivo": "TAC0501_A.png",
               "ruta_relativa": "TAC0501_ALLI\\TAC0501_A.png", "observacion": "OK"},
    "manual": {"encontrada": False, "nombre_archivo": None, "ruta_relativa": None,
               "observacion": "Carpeta de manual no encontrada"},
    "observaciones": [],
}


def test_listar_items_con_fuentes_incluye_items_con_fuentes_json(tmp_path):
    settings = _settings(tmp_path)
    _crear_item(settings, "b1", "TAC0501", "TAC0501", estado="ERROR",
                fuentes=FUENTES_TAC0501, copilot_intentos=1, prompt_version="v1")

    items = pipeline.listar_items_con_fuentes(settings)
    assert len(items) == 1
    assert items[0]["codigo_ingresado"] == "TAC0501"
    assert items[0]["modelo_resuelto"] == "TAC0501"
    assert items[0]["descripcion"] == "BROCA DE BARRENA 5PCS 40CR"
    assert items[0]["estado"] == "ERROR"
    assert items[0]["copilot_intentos"] == 1


def test_listar_items_con_fuentes_excluye_items_sin_fuentes(tmp_path):
    settings = _settings(tmp_path)
    _crear_item(settings, "b1", "SINFUENTE", "SINFUENTE", fuentes=None)

    assert pipeline.listar_items_con_fuentes(settings) == []


def test_listar_items_con_fuentes_deduplica_por_modelo_con_el_mas_reciente(tmp_path):
    settings = _settings(tmp_path)
    _crear_item(settings, "b1", "TAC0501", "TAC0501", fuentes=FUENTES_TAC0501, prompt_version="v1")
    fuentes_v2 = {**FUENTES_TAC0501, "descripcion": "VERSION MAS RECIENTE"}
    _crear_item(settings, "b2", "TAC0501", "TAC0501", fuentes=fuentes_v2, prompt_version="v2")

    items = pipeline.listar_items_con_fuentes(settings)
    assert len(items) == 1
    assert items[0]["batch_id"] == "b2"
    assert items[0]["descripcion"] == "VERSION MAS RECIENTE"


def test_listar_items_con_fuentes_corta_en_mostrar_limite(tmp_path):
    settings = _settings(tmp_path)
    for i in range(35):
        modelo = f"MOD{i:03d}"
        _crear_item(settings, f"b{i}", modelo, modelo, fuentes={**FUENTES_TAC0501, "modelo": modelo})

    items = pipeline.listar_items_con_fuentes(settings)
    assert len(items) == 30


def test_reutilizar_fuentes_crea_lote_nuevo_con_identidad_propia(tmp_path):
    settings = _settings(tmp_path)
    _crear_item(settings, "b1", "TAC0501", "TAC0501", estado="ERROR",
                fuentes=FUENTES_TAC0501, copilot_intentos=1, prompt_version="v1")

    nuevo_batch_id = pipeline.reutilizar_fuentes(
        settings, usuario="qa", batch_id_origen="b1", codigo_origen="TAC0501",
    )
    assert nuevo_batch_id != "b1"

    with history_db.session(settings.META_DB_PATH) as conn:
        nuevo_item = history_db.get_togroup_batch_item(conn, nuevo_batch_id, "TAC0501")
    assert nuevo_item["estado"] == "ESPERANDO_COPILOT"
    assert nuevo_item["copilot_intentos"] == 0
    assert nuevo_item["copilot_execution_token"] is None
    assert nuevo_item["prompt_preparado"] == 0
    assert nuevo_item["medida"] == "42x28x22 cm"
    assert nuevo_item["peso"] == "1,64 kg"
    assert json.loads(nuevo_item["fuentes_json"]) == FUENTES_TAC0501


def test_reutilizar_fuentes_no_toca_el_item_de_origen(tmp_path):
    settings = _settings(tmp_path)
    _crear_item(settings, "b1", "TAC0501", "TAC0501", estado="ERROR",
                fuentes=FUENTES_TAC0501, copilot_intentos=1, prompt_version="v1")

    pipeline.reutilizar_fuentes(settings, usuario="qa", batch_id_origen="b1", codigo_origen="TAC0501")

    with history_db.session(settings.META_DB_PATH) as conn:
        origen = history_db.get_togroup_batch_item(conn, "b1", "TAC0501")
    assert origen["estado"] == "ERROR"
    assert origen["copilot_intentos"] == 1
    assert origen["prompt_version"] == "v1"


def test_reutilizar_fuentes_queda_elegible_para_preparar_y_enviar(tmp_path):
    """El ítem nuevo debe pasar exactamente por el mismo camino que un ítem
    recién scrapeado: `repreparar_con_version` (lo que dispara "Preparar
    con plantilla vX" en la interfaz) tiene que aceptarlo sin quejarse."""
    settings = _settings(tmp_path)
    _crear_item(settings, "b1", "TAC0501", "TAC0501", estado="ERROR",
                fuentes=FUENTES_TAC0501, copilot_intentos=1, prompt_version="v1")

    nuevo_batch_id = pipeline.reutilizar_fuentes(
        settings, usuario="qa", batch_id_origen="b1", codigo_origen="TAC0501",
    )
    resultado = pipeline.repreparar_con_version(settings, nuevo_batch_id, "TAC0501", version="v3")
    assert resultado["prompt_version"] == "v3"


def test_reutilizar_fuentes_item_inexistente_lanza(tmp_path):
    settings = _settings(tmp_path)
    with pytest.raises(TogroupBatchNotFoundError):
        pipeline.reutilizar_fuentes(settings, usuario="qa", batch_id_origen="b1", codigo_origen="NOEXISTE")


def test_reutilizar_fuentes_sin_fuentes_guardadas_lanza(tmp_path):
    settings = _settings(tmp_path)
    _crear_item(settings, "b1", "SINFUENTE", "SINFUENTE", fuentes=None)
    with pytest.raises(TogroupReprocesoInvalidoError):
        pipeline.reutilizar_fuentes(settings, usuario="qa", batch_id_origen="b1", codigo_origen="SINFUENTE")
