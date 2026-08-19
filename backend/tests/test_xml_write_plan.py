"""Pruebas del modelo estricto XmlWritePlan/CellChange (Etapa 4, sección 11
del encargo). 100% en memoria -- no toca ningún archivo."""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.models.xml_write_plan import CellChange, RowAppend, XmlWritePlan


def _base_change(**overrides) -> dict:
    base = dict(
        row_number=2, column_header="Observaciones", column_letter="M",
        expected_old_value="antes", new_value="despues",
        change_type="UPDATE", editable=True, calculated=False, source="USER",
    )
    base.update(overrides)
    return base


def test_cell_change_valido():
    ch = CellChange(**_base_change())
    assert ch.change_type == "UPDATE"


def test_cell_change_rechaza_calculada_de_usuario():
    with pytest.raises(ValidationError):
        CellChange(**_base_change(column_header="AVANCE", calculated=True, source="USER"))


def test_cell_change_acepta_calculada_del_sistema():
    ch = CellChange(**_base_change(column_header="AVANCE", calculated=True, source="SYSTEM_CALCULATED"))
    assert ch.source == "SYSTEM_CALCULATED"


def test_cell_change_rechaza_no_editable():
    with pytest.raises(ValidationError):
        CellChange(**_base_change(editable=False))


def test_cell_change_rechaza_fila_menor_a_2():
    with pytest.raises(ValidationError):
        CellChange(**_base_change(row_number=1))


def _base_plan(**overrides) -> dict:
    base = dict(
        operation_id="op1", source_path=Path("origen.xlsm"), source_hash_expected="ABC",
        output_path=Path("temp/salida.xlsm"), mode="UPDATE_CELLS",
        changes=[CellChange(**_base_change())], reason="prueba",
    )
    base.update(overrides)
    return base


def test_plan_valido():
    plan = XmlWritePlan(**_base_plan())
    assert plan.sheet_name == "BD_PRODUCTOS"
    assert plan.table_name == "data"


def test_plan_rechaza_salida_igual_al_origen():
    with pytest.raises(ValidationError):
        XmlWritePlan(**_base_plan(source_path=Path("x.xlsm"), output_path=Path("x.xlsm")))


def test_plan_rechaza_extension_no_xlsm():
    with pytest.raises(ValidationError):
        XmlWritePlan(**_base_plan(output_path=Path("temp/salida.xlsx")))


def test_plan_rechaza_update_cells_con_rows_to_append():
    with pytest.raises(ValidationError):
        XmlWritePlan(**_base_plan(rows_to_append=[RowAppend(index_in_batch=1, values={"modelo": "X", "sku": "1"})]))


def test_plan_rechaza_append_rows_con_changes():
    with pytest.raises(ValidationError):
        XmlWritePlan(**_base_plan(
            mode="APPEND_ROWS",
            rows_to_append=[RowAppend(index_in_batch=1, values={"modelo": "X", "sku": "1"})],
        ))


def test_plan_rechaza_vacio():
    with pytest.raises(ValidationError):
        XmlWritePlan(**{**_base_plan(), "changes": []})


def test_plan_mixed_admite_changes_y_rows_to_append():
    plan = XmlWritePlan(**_base_plan(
        mode="MIXED",
        rows_to_append=[RowAppend(index_in_batch=1, values={"modelo": "X", "sku": "1"})],
    ))
    assert plan.mode == "MIXED"
    assert len(plan.changes) == 1
    assert len(plan.rows_to_append) == 1
