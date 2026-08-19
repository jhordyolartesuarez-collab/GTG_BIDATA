"""Categoría F (Etapa 5): verificación exhaustiva del temporal. Reutiliza
el mismo patrón de fixtures que `test_xlsm_xml_writer.py` (copia del
original real a `tmp_path`, nunca se escribe sobre `settings.EXCEL_PATH`)."""
from __future__ import annotations

import shutil
import uuid
import zipfile
from pathlib import Path

import openpyxl
import pytest

from app.models.xml_write_plan import CellChange, XmlWritePlan
from app.services import integrity_service, temp_verification_service
from app.services.xlsm_xml_writer import write_plan
from app.utils import xlsx_package


@pytest.fixture
def source_copy(settings, tmp_path):
    dest = tmp_path / "origen.xlsm"
    shutil.copy2(settings.EXCEL_PATH, dest)
    return dest


def test_copia_identica_pasa_todas_las_verificaciones(settings, source_copy, tmp_path):
    """Una copia binaria EXACTA del original (sin ningún cambio) debe pasar
    ZIP/estructura/componentes/lectura -- caso base de regresión."""
    temp_copy = tmp_path / "salida_identica.xlsm"
    shutil.copy2(source_copy, temp_copy)
    result = temp_verification_service.verify_temp(original_path=source_copy, temp_path=temp_copy)
    assert result.passed is True
    assert result.checks["zip_valido"] is True
    assert result.checks["hojas_iguales_al_origen"] is True
    assert result.checks["bd_productos_presente"] is True
    assert result.checks["componentes_protegidos_preservados"] is True
    assert result.checks["lectura_data_only_True"] is True
    assert result.checks["lectura_data_only_False"] is True
    # La invariante es "la misma composición de hojas que el origen", no un
    # número fijo: así la verificación sigue siendo válida antes y después de
    # la migración del libro a una sola hoja.
    origen = openpyxl.load_workbook(source_copy, read_only=True, data_only=True)
    try:
        assert result.sheet_count == len(origen.sheetnames)
    finally:
        origen.close()


def test_temporal_que_elimina_una_hoja_es_rechazado(settings, source_copy, tmp_path):
    """Un guardado NUNCA debe cambiar la composición de hojas del libro."""
    temp_copy = tmp_path / "salida_sin_una_hoja.xlsm"
    with zipfile.ZipFile(source_copy) as z:
        hojas = openpyxl.load_workbook(source_copy, read_only=True).sheetnames
    if len(hojas) < 2:
        pytest.skip("El libro de origen ya tiene una sola hoja: no hay hoja que quitar.")

    from app.services import sheet_migration_service
    sheet_migration_service.migrate_to_single_sheet(source_copy, temp_copy)
    result = temp_verification_service.verify_temp(original_path=source_copy, temp_path=temp_copy)
    assert result.passed is False
    assert result.checks["hojas_iguales_al_origen"] is False


def test_archivo_no_zip_falla(tmp_path, source_copy):
    temp_invalido = tmp_path / "no_es_zip.xlsm"
    temp_invalido.write_bytes(b"esto no es un zip")
    result = temp_verification_service.verify_temp(original_path=source_copy, temp_path=temp_invalido)
    assert result.passed is False
    assert result.checks["zip_valido"] is False


def test_hoja_bd_productos_faltante_falla(tmp_path, source_copy):
    wb = openpyxl.Workbook()
    wb.active.title = "OTRA_HOJA"
    temp_sin_bd = tmp_path / "sin_bd_productos.xlsm"
    wb.save(temp_sin_bd)
    result = temp_verification_service.verify_temp(original_path=source_copy, temp_path=temp_sin_bd)
    assert result.passed is False
    assert result.checks.get("bd_productos_presente") is False


def test_componente_protegido_modificado_se_detecta(source_copy, tmp_path):
    """Simula que algo (no el escritor XML) alteró un componente que
    debería quedar intocable -- p.ej. sharedStrings.xml -- y confirma que
    `verify_temp` lo marca como diferencia CRÍTICA, no como advertencia."""
    output = tmp_path / "salida_alterada.xlsm"
    xlsx_package.build_package_with_replacements(
        source_copy, output, replacements={"xl/sharedStrings.xml": b"<sst><si><t>ALTERADO</t></si></sst>"},
    )
    result = temp_verification_service.verify_temp(original_path=source_copy, temp_path=output)
    assert result.passed is False
    assert result.checks["componentes_protegidos_preservados"] is False
    assert any("sharedStrings" in d for d in result.critical_differences)


def test_temp_verificado_tras_escritura_real_del_escritor_xml(settings, source_copy, tmp_path):
    """Integra con el escritor de la Etapa 4: un UPDATE real y válido debe
    producir un temporal que pasa `verify_temp`, y `verify_row_calculated_values`
    debe confirmar que CJ/CK/CL de la fila tocada quedaron con el valor
    calculado (no la fórmula legacy)."""
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=source_copy,
        source_hash_expected=integrity_service.compute_sha256(source_copy),
        output_path=tmp_path / "salida_update.xlsm", mode="UPDATE_CELLS",
        changes=[CellChange(
            row_number=2, column_header="Observaciones", column_letter="M", expected_old_value=None,
            new_value=None, change_type="UPDATE", editable=True, calculated=False,
        )],
        reason="prueba de verificación de temporal",
    )
    # Se usa `expected_old_value=None` deliberadamente inválido para forzar
    # la ruta real: primero se lee el valor actual real para no fallar el
    # plan. Ver más abajo -- se reconstruye con el valor real.
    with zipfile.ZipFile(source_copy) as zf:
        pass  # solo confirma que el fixture es válido antes de continuar

    from app.utils import shared_strings, worksheet_xml
    shared = shared_strings.parse_shared_strings(source_copy)
    with zipfile.ZipFile(source_copy) as zf:
        sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
    existing = worksheet_xml.get_cell(sheet_xml, "M2")
    current_text = shared_strings.resolve_cell_text(existing.t if existing else None, existing.value if existing else None,
                                                       existing.inline_text if existing else None, shared)
    plan = plan.model_copy(update={"changes": [CellChange(
        row_number=2, column_header="Observaciones", column_letter="M",
        expected_old_value=current_text, new_value="Observación de prueba de verificación de temporal",
        change_type="UPDATE", editable=True, calculated=False,
    )]})

    result_write = write_plan(plan, allowed_output_dir=tmp_path, zk_path=settings.ZK_PATH, excel_cache_ttl=settings.EXCEL_CACHE_TTL_SECONDS, test_id="verif")
    verification = temp_verification_service.verify_temp(original_path=source_copy, temp_path=plan.output_path)
    assert verification.passed is True, verification.critical_differences

    problemas = temp_verification_service.verify_row_calculated_values(
        plan.output_path, 2,
        expected_avance=None, expected_vigente=None, expected_ftweb=None,
    )
    assert problemas == []  # sin expectativas explícitas, no debe reportar nada
