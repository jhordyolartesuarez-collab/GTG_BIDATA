"""Exportar "SELECCIONADOS" mezclando Modelos de BD_PRODUCTOS y candidatos
"Solo en ZK" (ALTA DESDE ZK, sección 6 de `docs/ADD_FROM_ZK.md`, antes
pendiente): la MISMA exportación por Modelo, no una aparte -- un Modelo que
no está en BD_PRODUCTOS se busca en ZK_ORDENAMIENTO.xlsx y, si resuelve a una
única coincidencia, entra como fila NUEVA en el mismo archivo.

Fuentes sintéticas (mismo patrón que test_add_from_zk_service.py): ninguna
prueba de este archivo toca el XLSM ni el ZK reales.
"""
from __future__ import annotations

import io

import openpyxl
import pytest

from app.core.exceptions import ProductNotFoundError, TooManyItemsError
from app.services import excel_reader, export_service, history_db, zk_consulta_service
from tests.test_actualizar_data_service import build_bd
from tests.test_zk_consulta_service import build_zk


@pytest.fixture(autouse=True)
def _clean_caches():
    excel_reader.invalidate_cache()
    zk_consulta_service.invalidate_cache()
    yield
    excel_reader.invalidate_cache()
    zk_consulta_service.invalidate_cache()


@pytest.fixture
def caso(settings, tmp_path):
    bd = build_bd(tmp_path / "bd.xlsm", [
        dict(modelo="EXISTE", sku="1", descripcion="Y", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
    ])
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["SOLO241", "500", "AMOLADORA", "LACELA", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
            ["AMBIG", "601", "A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
            ["ambig", "602", "B", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    return settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
    })


def _libro(resultado) -> openpyxl.Workbook:
    return openpyxl.load_workbook(io.BytesIO(resultado.contenido))


def test_exporta_bd_y_zk_juntos_en_el_mismo_archivo(caso):
    resultado = export_service.exportar(
        caso, usuario="pytest", selection_mode="SELECCIONADOS",
        identificadores=["EXISTE", "SOLO241"],
    )
    assert resultado.total_rows == 2

    wb = _libro(resultado)
    ws = wb["PRODUCTOS"]
    encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    filas = [
        {h: ws.cell(f, i + 1).value for i, h in enumerate(encabezados)}
        for f in range(2, ws.max_row + 1)
    ]
    wb.close()

    existe = next(f for f in filas if f["Modelo"] == "EXISTE")
    assert existe["Sku"] == "1"

    nuevo = next(f for f in filas if f["Modelo"] == "SOLO241")
    assert nuevo["Sku"] == "500"
    assert nuevo["Descripción Corta"] == "AMOLADORA"
    assert (nuevo.get("Observaciones") or "") == ""  # nunca precargado por ZK


def test_solo_la_fila_de_bd_queda_registrada_como_evidencia(caso):
    """La fila de BD sí es evidencia real para la comparación de 3 vías; la de
    ZK no -- si se registrara, la reimportación la trataría como
    SOURCE_PRODUCT_MISSING en vez de NUEVO."""
    resultado = export_service.exportar(
        caso, usuario="pytest", selection_mode="SELECCIONADOS",
        identificadores=["EXISTE", "SOLO241"],
    )
    assert len(resultado.filas_registro) == 1
    assert resultado.filas_registro[0]["modelo"] == "EXISTE"


def test_un_modelo_ambiguo_en_zk_sigue_bloqueando_todo_el_archivo(caso):
    with pytest.raises(ProductNotFoundError, match="AMBIG"):
        export_service.exportar(
            caso, usuario="pytest", selection_mode="SELECCIONADOS",
            identificadores=["EXISTE", "AMBIG"],
        )


def test_un_modelo_que_no_existe_en_ningun_lado_bloquea(caso):
    with pytest.raises(ProductNotFoundError, match="NO_EXISTE_EN_BD_NI_ZK"):
        export_service.exportar(
            caso, usuario="pytest", selection_mode="SELECCIONADOS",
            identificadores=["NOEXISTEJAMAS"],
        )


def test_el_limite_se_comprueba_antes_de_resolver_zk(caso):
    ajustado = caso.model_copy(update={"MAX_BULK_SEARCH_ITEMS": 1})
    with pytest.raises(TooManyItemsError):
        export_service.exportar(
            ajustado, usuario="pytest", selection_mode="SELECCIONADOS",
            identificadores=["EXISTE", "SOLO241"],
        )


def test_no_registra_evidencia_para_la_fila_de_zk(caso):
    resultado = export_service.exportar(
        caso, usuario="pytest", selection_mode="SELECCIONADOS", identificadores=["SOLO241"],
    )
    assert resultado.filas_registro == []
    with history_db.session(caso.META_DB_PATH) as conn:
        history_db.insert_export(
            conn, export_id=resultado.export_id, usuario="pytest",
            created_at="2026-08-31T00:00:00+00:00", expires_at="2026-09-30T00:00:00+00:00",
            file_name=resultado.file_name, source_hash=resultado.manifiesto["source_hash"],
            source_size=int(resultado.manifiesto["source_size"]),
            source_mtime=resultado.manifiesto["source_mtime"], zk_hash=resultado.manifiesto["zk_hash"],
            rules_version=resultado.manifiesto["rules_version"], code_version=resultado.manifiesto["code_version"],
            header_fingerprint=resultado.manifiesto["header_fingerprint"], selection_mode="SELECCIONADOS",
            filters_summary=resultado.manifiesto["filters_summary"], workspace_id=None,
            total_rows=resultado.total_rows, estado="CREATED",
        )
        history_db.insert_export_rows(conn, resultado.export_id, resultado.filas_registro)
        assert history_db.get_export_rows(conn, resultado.export_id) == []
