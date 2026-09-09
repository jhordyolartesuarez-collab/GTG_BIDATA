"""Pruebas de INTEGRACIÓN del escritor XML quirúrgico (Etapa 4) contra el
libro real. Cada prueba que escribe copia el original a `tmp_path`
(fixture de pytest, aislado por prueba) ANTES de tocarlo -- el archivo real
(`settings.EXCEL_PATH`) nunca se abre en modo escritura. Las pruebas de
solo-resolución de rutas reutilizan `settings.EXCEL_PATH` directamente en
modo lectura (zipfile), igual que ya hacían las pruebas de Etapa 2/3.
"""
from __future__ import annotations

import shutil
import uuid
import zipfile
from pathlib import Path

import openpyxl
import pytest

from app.models.xml_write_plan import CellChange, RowAppend, XmlWritePlan
from app.services import integrity_service
from app.services.xlsm_xml_writer import (
    XmlWriterError,
    resolve_bd_productos_sheet_path,
    resolve_table_path_for_sheet,
    write_plan,
)

# El ZK real del proyecto, en RUTA ABSOLUTA. Antes se pasaba
# `Path("ZK_ORDENAMIENTO.xlsx")`, relativa al directorio de trabajo: estas
# pruebas solo pasaban si la suite se lanzaba desde la raíz del proyecto, y
# desde `backend/` fallaban con ERROR_FUENTE las cuatro que recalculan
# VIGENTE -- un falso negativo que parece un defecto del escritor y no lo es.
ZK_REAL = Path(__file__).resolve().parents[2] / "ZK_ORDENAMIENTO.xlsx"


@pytest.fixture
def source_copy(settings, tmp_path):
    dest = tmp_path / "origen.xlsm"
    shutil.copy2(settings.EXCEL_PATH, dest)
    return dest


@pytest.fixture
def zk_fixture_valido(tmp_path):
    def _build(modelo: str, estado: str = "VIGENTE") -> Path:
        path = tmp_path / f"zk_fixture_{uuid.uuid4().hex[:8]}.xlsx"
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        ws = wb.create_sheet("TOTAL_ZK")
        ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
        ws.append([modelo, "999999", "PRUEBA", "MARCA_PRUEBA", "PRUEBAS", "PRUEBAS", "", 1, estado])
        wb.save(path)
        wb.close()
        return path
    return _build


def _plan(source_copy, tmp_path, **overrides) -> dict:
    base = dict(
        operation_id=uuid.uuid4().hex,
        source_path=source_copy,
        source_hash_expected=integrity_service.compute_sha256(source_copy),
        output_path=tmp_path / "salida.xlsm",
        mode="UPDATE_CELLS",
        reason="prueba automatizada",
    )
    base.update(overrides)
    return base


# --------------------------------------------------------------------------
# A. Resolución del paquete
# --------------------------------------------------------------------------

def test_resuelve_bd_productos_por_relacion(settings):
    with zipfile.ZipFile(settings.EXCEL_PATH) as z:
        path = resolve_bd_productos_sheet_path(z)
    assert path == "xl/worksheets/sheet1.xml"


def test_resuelve_tabla_data_por_relacion(settings):
    with zipfile.ZipFile(settings.EXCEL_PATH) as z:
        sheet_path = resolve_bd_productos_sheet_path(z)
        table_path = resolve_table_path_for_sheet(z, sheet_path)
    assert table_path == "xl/tables/table1.xml"


def test_resuelve_bd_productos_rechaza_libro_sin_esa_hoja(tmp_path):
    fake = tmp_path / "fake.xlsm"
    with zipfile.ZipFile(fake, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                                        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                        '<sheets><sheet name="OTRA" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                   "</Relationships>")
    with zipfile.ZipFile(fake) as z:
        with pytest.raises(XmlWriterError):
            resolve_bd_productos_sheet_path(z)


# --------------------------------------------------------------------------
# C. Seguridad
# --------------------------------------------------------------------------

def test_rechaza_output_fuera_del_directorio_permitido(source_copy, tmp_path):
    otro_dir = tmp_path / "otro"
    otro_dir.mkdir()
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, output_path=otro_dir / "salida.xlsm",
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=None, new_value="x", change_type="UPDATE",
                                                        editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="fuera del directorio permitido"):
        write_plan(plan, allowed_output_dir=tmp_path / "permitido", zk_path=ZK_REAL)


def test_rechaza_hash_de_origen_distinto(source_copy, tmp_path):
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, source_hash_expected="HASH_INCORRECTO",
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=None, new_value="x", change_type="UPDATE",
                                                        editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="hash del origen no coincide"):
        write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)


def test_rechaza_salida_ya_existente(source_copy, tmp_path):
    output = tmp_path / "salida.xlsm"
    output.write_bytes(b"lo que sea")
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, output_path=output,
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=None, new_value="x", change_type="UPDATE",
                                                        editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="No se sobrescribe"):
        write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)


def test_rechaza_columna_desconocida(source_copy, tmp_path):
    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=2, column_header="COLUMNA_INVENTADA", column_letter="ZZ",
                                                        expected_old_value=None, new_value="x", change_type="UPDATE",
                                                        editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="Columna desconocida"):
        write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)


def test_rechaza_fila_inexistente(source_copy, tmp_path):
    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=999999, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=None, new_value="x", change_type="UPDATE",
                                                        editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="no existe"):
        write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)


def test_rechaza_expected_old_value_desactualizado(source_copy, tmp_path):
    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value="ESTO NO ES EL VALOR ACTUAL", new_value="x",
                                                        change_type="UPDATE", editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="no coincide con"):
        write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)


def test_rechaza_path_traversal_en_output(source_copy, tmp_path):
    permitido = tmp_path / "permitido"
    permitido.mkdir()
    output_traversal = permitido / ".." / "fuera.xlsm"
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, output_path=output_traversal,
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=None, new_value="x", change_type="UPDATE",
                                                        editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="fuera del directorio permitido"):
        write_plan(plan, allowed_output_dir=permitido, zk_path=ZK_REAL)


def test_no_usa_openpyxl_save():
    """Regresión estática: el escritor NUNCA debe llamar wb.save()/save_as()
    para producir el resultado (esa fue la causa del rechazo de la Etapa 3).
    Se descarta el docstring del módulo (que SÍ menciona `.save()` al
    explicar por qué está prohibido) y se revisa solo el código real."""
    modulo = Path(__file__).resolve().parents[1] / "app" / "services" / "xlsm_xml_writer.py"
    codigo = modulo.read_text(encoding="utf-8")
    _, _, codigo_sin_docstring_modulo = codigo.partition('"""')
    _, _, codigo_real = codigo_sin_docstring_modulo.partition('"""')
    assert ".save(" not in codigo_real
    assert "save_as(" not in codigo_real


# --------------------------------------------------------------------------
# B/F. Escritura de celdas, fórmulas y cachés (UPDATE/CLEAR sobre fila real)
# --------------------------------------------------------------------------

def _current_cell(source_copy, ref):
    """Lee el estado ACTUAL de una celda de la copia origen -- necesario
    porque write_plan exige que expected_old_value coincida con el archivo
    real (control de concurrencia optimista, ver sección 11 del encargo)."""
    from app.utils import shared_strings as ss
    from app.utils import worksheet_xml as wx
    with zipfile.ZipFile(source_copy) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    shared = ss.parse_shared_strings(source_copy)
    cell = wx.get_cell(sheet_xml, ref)
    text = ss.resolve_cell_text(cell.t, cell.value, cell.inline_text, shared) if cell else None
    return cell, text


def test_update_texto_con_acentos_y_caracteres_especiales(source_copy, tmp_path):
    _, current = _current_cell(source_copy, "M2")
    valor = 'Prueba & <especial> "comillas" áéíóú ñ'
    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=current, new_value=valor,
                                                        change_type="UPDATE", editable=True, calculated=False)]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)
    wb = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    assert wb["BD_PRODUCTOS"]["M2"].value == valor
    wb.close()


def test_update_preserva_ceros_iniciales_en_columna_identificadora(source_copy, tmp_path):
    _, current = _current_cell(source_copy, "J2")
    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=2, column_header="ORDEN", column_letter="J",
                                                        expected_old_value=current, new_value="007",
                                                        change_type="UPDATE", editable=True, calculated=False)]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)
    wb = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    assert wb["BD_PRODUCTOS"]["J2"].value == "007"
    wb.close()


def test_clear_deja_celda_vacia_y_conserva_estilo(source_copy, tmp_path):
    cell_before, current = _current_cell(source_copy, "L3")
    style_before = cell_before.s

    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=3, column_header="Recomendaciones", column_letter="L",
                                                        expected_old_value=current, new_value=None,
                                                        change_type="CLEAR", editable=True, calculated=False)]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)

    wb = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    assert wb["BD_PRODUCTOS"]["L3"].value is None
    wb.close()

    from app.utils import worksheet_xml as wx
    with zipfile.ZipFile(result.manifest.output_path) as z:
        after = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert wx.get_cell(after, "L3").s == style_before


def test_update_recalcula_vigente_como_valor_pero_no_cambia_si_modelo_no_cambia(source_copy, tmp_path):
    """Decisión confirmada 2026-08-04: VIGENTE se recalcula SIEMPRE que se
    toca la fila (ya no se preserva la fórmula), pero si el Modelo no
    cambió, el VALOR resultante debe coincidir con el que tenía antes
    (mismo ZK, mismo Modelo) -- solo cambia la representación (fórmula ->
    valor de texto puro, sin <f>)."""
    _, ck_before = _current_cell(source_copy, "CK2")
    _, current_m2 = _current_cell(source_copy, "M2")

    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=current_m2, new_value="cambio de prueba",
                                                        change_type="UPDATE", editable=True, calculated=False)]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)

    wb_cached = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    assert wb_cached["BD_PRODUCTOS"]["CK2"].value == ck_before
    wb_cached.close()

    wb_formula = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=False)
    assert wb_formula["BD_PRODUCTOS"]["CK2"].value == ck_before  # sin <f>: data_only no debería cambiar nada
    wb_formula.close()

    with zipfile.ZipFile(result.manifest.output_path) as z:
        after = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    from app.utils import worksheet_xml as wx
    for ref in ("CJ2", "CK2", "CL2"):
        cell = wx.get_cell(after, ref)
        assert cell is not None
        assert cell.formula is None, f"{ref} todavía tiene fórmula -- se esperaba valor puro."


def test_update_bloquea_si_vigente_no_se_puede_determinar(source_copy, tmp_path, zk_fixture_valido):
    """Si el Modelo de la fila editada no está en ZK, la operación completa
    se bloquea (no se escribe nada) -- regla confirmada, igual que en ADD."""
    _, current_m2 = _current_cell(source_copy, "M2")
    zk_sin_ese_modelo = zk_fixture_valido(f"ZZZ-OTRO-MODELO-{uuid.uuid4().hex[:8]}")

    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                  changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                        expected_old_value=current_m2, new_value="cambio de prueba",
                                                        change_type="UPDATE", editable=True, calculated=False)]))
    with pytest.raises(XmlWriterError, match="VIGENTE"):
        write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk_sin_ese_modelo)
    assert not (tmp_path / "salida.xlsm").exists()


def test_append_valores_calculados_son_iguales_con_y_sin_data_only(source_copy, tmp_path, zk_fixture_valido):
    """Regla confirmada 2026-08-04: CJ/CK/CL ya no dependen de fórmula/caché
    -- data_only=True y data_only=False deben devolver el mismo valor."""
    modelo = f"ZZZ-PYTEST-DATAONLY-{uuid.uuid4().hex[:8]}"
    zk = zk_fixture_valido(modelo)
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS",
                                  rows_to_append=[_row_valida(modelo, "555010")]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)

    wb_cached = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    ws_cached = wb_cached["BD_PRODUCTOS"]
    fila_nueva = ws_cached.max_row
    valores_cached = {c: ws_cached.cell(row=fila_nueva, column=c).value for c in (88, 89, 90)}
    wb_cached.close()

    wb_formula = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=False)
    ws_formula = wb_formula["BD_PRODUCTOS"]
    valores_formula = {c: ws_formula.cell(row=fila_nueva, column=c).value for c in (88, 89, 90)}
    wb_formula.close()

    assert valores_cached == valores_formula


# --------------------------------------------------------------------------
# E/F. Alta de producto (APPEND): tabla, Nº ORDEN, AVANCE/VIGENTE/FT.WEB
# --------------------------------------------------------------------------

def _row_valida(modelo: str, sku: str) -> RowAppend:
    return RowAppend(index_in_batch=1, values={
        "modelo": modelo, "sku": sku, "descripcion": "Producto de prueba", "marca": "MARCA_PRUEBA",
        "lnegocio": "MERCHANDISING",  # siempre FT.WEB=SI, sin depender de AVANCE
        "aplicacion": "x", "recomendaciones": "x", "observaciones": "x",
        "campo1": "Voltaje", "valor1": "220 V",
    })


def test_append_asigna_norden_maximo_mas_uno(source_copy, tmp_path, zk_fixture_valido):
    modelo = f"ZZZ-PYTEST-{uuid.uuid4().hex[:8]}"
    sku = "555001"
    zk = zk_fixture_valido(modelo)
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS",
                                  rows_to_append=[_row_valida(modelo, sku)]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)
    assert result.manifest.rows_added == 1
    assert result.manifest.rows_blocked == 0

    wb = openpyxl.load_workbook(source_copy, read_only=True, data_only=True)
    max_antes = 0
    for row in wb["BD_PRODUCTOS"].iter_rows(min_row=2, values_only=True):
        if isinstance(row[86], (int, float)):
            max_antes = max(max_antes, int(row[86]))
    wb.close()

    wb2 = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    ws2 = wb2["BD_PRODUCTOS"]
    fila_nueva = ws2.max_row
    assert ws2.cell(row=fila_nueva, column=1).value == modelo
    assert ws2.cell(row=fila_nueva, column=87).value == max_antes + 1
    assert ws2.cell(row=fila_nueva, column=90).value == "SI"  # FT.WEB, MERCHANDISING siempre SI
    wb2.close()


def test_append_amplia_tabla_data_y_dimension(source_copy, tmp_path, zk_fixture_valido):
    from app.utils import table_xml as tx
    from app.utils import worksheet_xml as wx

    with zipfile.ZipFile(source_copy) as z:
        sheet_before = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        table_before = z.read("xl/tables/table1.xml").decode("utf-8")
    old_max = wx.get_max_row_number(sheet_before)
    old_table_ref = tx.get_table_ref(table_before)
    assert old_table_ref.endswith(str(old_max))

    modelo = f"ZZZ-PYTEST-{uuid.uuid4().hex[:8]}"
    zk = zk_fixture_valido(modelo)
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS",
                                  rows_to_append=[_row_valida(modelo, "555002")]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)

    with zipfile.ZipFile(result.manifest.output_path) as z:
        sheet_after = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        table_after = z.read("xl/tables/table1.xml").decode("utf-8")
    assert wx.get_max_row_number(sheet_after) == old_max + 1
    assert wx.get_dimension(sheet_after).endswith(str(old_max + 1))
    assert tx.get_table_ref(table_after).endswith(str(old_max + 1))


def test_append_bloqueado_si_modelo_no_esta_en_zk(source_copy, tmp_path, zk_fixture_valido):
    modelo_en_zk = f"ZZZ-PYTEST-EN-ZK-{uuid.uuid4().hex[:8]}"
    modelo_fuera_de_zk = f"ZZZ-PYTEST-FUERA-{uuid.uuid4().hex[:8]}"
    zk = zk_fixture_valido(modelo_en_zk)
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS",
                                  rows_to_append=[_row_valida(modelo_fuera_de_zk, "555003")]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)
    assert result.manifest.rows_added == 0
    assert result.manifest.rows_blocked == 1
    assert "VIGENTE" in result.rows_blocked_detail[0].errores[0]


def test_append_bloqueado_por_campo_sin_valor(source_copy, tmp_path, zk_fixture_valido):
    modelo = f"ZZZ-PYTEST-{uuid.uuid4().hex[:8]}"
    zk = zk_fixture_valido(modelo)
    fila = RowAppend(index_in_batch=1, values={
        "modelo": modelo, "sku": "555004", "lnegocio": "MERCHANDISING",
        "campo1": "Voltaje", "valor1": "",  # Campo con contenido, Valor vacío
    })
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS", rows_to_append=[fila]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)
    assert result.manifest.rows_added == 0
    assert result.manifest.rows_blocked == 1
    assert any("Valor1" in e or "especificaciones" in e for e in result.rows_blocked_detail[0].errores)


def test_append_bloqueado_por_conflicto_modelo_sku(source_copy, tmp_path, zk_fixture_valido):
    wb = openpyxl.load_workbook(source_copy, read_only=True, data_only=True)
    ws = wb["BD_PRODUCTOS"]
    modelo_existente = ws.cell(row=2, column=1).value
    sku_de_otra_fila = ws.cell(row=3, column=2).value
    wb.close()

    zk = zk_fixture_valido(str(modelo_existente))
    fila = RowAppend(index_in_batch=1, values={
        "modelo": str(modelo_existente), "sku": str(sku_de_otra_fila), "lnegocio": "MERCHANDISING",
    })
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS", rows_to_append=[fila]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)
    assert result.manifest.rows_added == 0
    assert result.manifest.rows_blocked == 1
    assert "conflicto" in result.rows_blocked_detail[0].errores[0].lower()


def test_append_bloqueado_por_duplicado_en_el_lote(source_copy, tmp_path, zk_fixture_valido):
    modelo = f"ZZZ-PYTEST-DUP-{uuid.uuid4().hex[:8]}"
    zk = zk_fixture_valido(modelo)
    filas = [
        RowAppend(index_in_batch=1, values=_row_valida(modelo, "555005").values),
        RowAppend(index_in_batch=2, values=_row_valida(modelo, "555005").values),
    ]
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS", rows_to_append=filas))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)
    assert result.manifest.rows_added == 1
    assert result.manifest.rows_blocked == 1
    assert "lote" in result.rows_blocked_detail[0].errores[0].lower()


# --------------------------------------------------------------------------
# I. Regresión: el original nunca se modifica
# --------------------------------------------------------------------------

def test_original_nunca_se_modifica(settings, source_copy, tmp_path, zk_fixture_valido):
    hash_antes = integrity_service.compute_sha256(settings.EXCEL_PATH)

    modelo = f"ZZZ-PYTEST-REGRESION-{uuid.uuid4().hex[:8]}"
    zk = zk_fixture_valido(modelo)
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS",
                                  rows_to_append=[_row_valida(modelo, "555006")]))
    write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk)

    assert integrity_service.compute_sha256(settings.EXCEL_PATH) == hash_antes


def test_append_no_deja_referencias_colgantes_ni_toca_el_vba(source_copy, tmp_path, zk_fixture_valido):
    """Regresión del defecto de producción del 2026-08-19.

    Al agregar filas el escritor elimina `xl/calcChain.xml`. Durante 12 días
    eliminó SOLO la parte, dejando su `<Override>` en `[Content_Types].xml` y
    su `<Relationship>` en `xl/_rels/workbook.xml.rels`. El paquete resultante
    seguía abriéndose en Excel, pero Power Query lo rechazaba entero con
    "[DataFormat.Error] No se puede reconocer la entrada como documento de
    Excel válido", confirmado a mano contra dos sondas idénticas salvo por
    esas dos referencias.
    """
    from app.utils import xlsx_package

    modelo = f"ZZZ-PYTEST-OPC-{uuid.uuid4().hex[:8]}"
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS",
                                rows_to_append=[_row_valida(modelo, "555007")]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk_fixture_valido(modelo))
    salida = Path(result.manifest.output_path)

    assert "xl/calcChain.xml" not in xlsx_package.list_entries(salida)
    assert xlsx_package.referencias_colgantes(salida) == []
    assert (xlsx_package.read_entry(salida, "xl/vbaProject.bin")
            == xlsx_package.read_entry(source_copy, "xl/vbaProject.bin"))


# --------------------------------------------------------------------------
# Celdas calculadas AUSENTES (defecto real de producción, 2026-08-13)
# --------------------------------------------------------------------------

def _quitar_celda(xlsm_path: Path, ref: str) -> None:
    """Elimina el nodo de una celda del sheet, reproduciendo el estado real
    del XLSM productivo: 47 filas suyas no tienen celda CJ. Omitir una celda
    es válido en OOXML (equivale a vacía), así que esto no corrompe nada."""
    import re as _re

    from app.utils import xlsx_package

    with zipfile.ZipFile(xlsm_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    nuevo = _re.sub(rf'<c r="{ref}"(?:[^>]*/>|[^>]*>.*?</c>)', "", sheet_xml, count=1, flags=_re.S)
    assert nuevo != sheet_xml, f"la celda {ref} no estaba en el archivo de prueba"
    destino = xlsm_path.with_name(xlsm_path.stem + "_sin_celda.xlsm")
    xlsx_package.build_package_with_replacements(
        xlsm_path, destino, {"xl/worksheets/sheet1.xml": nuevo.encode("utf-8")},
    )
    destino.replace(xlsm_path)


def test_celda_calculada_ausente_se_crea_en_vez_de_abortar(source_copy, tmp_path, zk_fixture_valido):
    """Regresión del defecto de producción del 2026-08-13.

    El XLSM productivo tenía 47 filas sin celda CJ (seguidoras de fórmula
    compartida sin valor cacheado, que el saneo de grupos huérfanos dejó sin
    nodo). El escritor abortaba con "La celda calculada CJ2 no existe" y, en
    consecuencia, esos 47 productos NO podían guardarse. Ahora la celda se
    crea, con el estilo de su propia columna.
    """
    from app.utils import worksheet_xml as wx

    _quitar_celda(source_copy, "CJ2")
    with zipfile.ZipFile(source_copy) as z:
        assert wx.get_cell(z.read("xl/worksheets/sheet1.xml").decode("utf-8"), "CJ2") is None

    _, current = _current_cell(source_copy, "M2")
    modelo = _current_cell(source_copy, "A2")[1]
    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                    expected_old_value=current, new_value="con CJ ausente",
                                                    change_type="UPDATE", editable=True, calculated=False)]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk_fixture_valido(modelo))

    with zipfile.ZipFile(result.manifest.output_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    celda = wx.get_cell(sheet_xml, "CJ2")
    assert celda is not None, "la celda calculada debía crearse, no faltar"

    wb = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    try:
        assert wb["BD_PRODUCTOS"]["M2"].value == "con CJ ausente"
        assert wb["BD_PRODUCTOS"]["CK2"].value == "VIGENTE"   # las otras calculadas siguen bien
    finally:
        wb.close()


def test_column_style_usa_el_predominante_y_no_el_del_encabezado(source_copy):
    """Estas columnas NO son uniformes en el libro real y la primera celda en
    orden de documento es la del ENCABEZADO. Tomar "la primera con estilo"
    daba el formato del encabezado; debe ganar el estilo predominante de las
    filas de datos."""
    import re as _re
    from collections import Counter

    from app.services.xlsm_xml_writer import _column_style

    with zipfile.ZipFile(source_copy) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")

    esperado = Counter()
    for m in _re.finditer(r'<c r="CJ(\d+)"([^>]*)', sheet_xml):
        if m.group(1) == "1":
            continue
        s = _re.search(r'\bs="([^"]+)"', m.group(2))
        if s:
            esperado[s.group(1)] += 1

    predominante = esperado.most_common(1)[0][0]
    assert _column_style(sheet_xml, "CJ") == predominante
    # Y no es el de la fila de encabezado, si esta declara uno distinto.
    encabezado = _re.search(r'<c r="CJ1"[^>]*\bs="([^"]+)"', sheet_xml)
    if encabezado and encabezado.group(1) != predominante:
        assert _column_style(sheet_xml, "CJ") != encabezado.group(1)


def test_celda_calculada_creada_hereda_el_estilo_de_su_columna(source_copy, tmp_path, zk_fixture_valido):
    """La celda nueva no queda con formato por defecto: toma el estilo que la
    columna ya usa en el resto del libro."""
    from app.services.xlsm_xml_writer import _column_style
    from app.utils import worksheet_xml as wx

    with zipfile.ZipFile(source_copy) as z:
        estilo_columna = _column_style(z.read("xl/worksheets/sheet1.xml").decode("utf-8"), "CJ")
    assert estilo_columna is not None, "la columna CJ declara estilo en el libro real"

    _quitar_celda(source_copy, "CJ2")
    _, current = _current_cell(source_copy, "M2")
    modelo = _current_cell(source_copy, "A2")[1]
    plan = XmlWritePlan(**_plan(source_copy, tmp_path,
                                changes=[CellChange(row_number=2, column_header="Observaciones", column_letter="M",
                                                    expected_old_value=current, new_value="estilo heredado",
                                                    change_type="UPDATE", editable=True, calculated=False)]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk_fixture_valido(modelo))

    with zipfile.ZipFile(result.manifest.output_path) as z:
        celda = wx.get_cell(z.read("xl/worksheets/sheet1.xml").decode("utf-8"), "CJ2")
    assert celda.s == estilo_columna


def test_append_siempre_escribe_las_cuatro_celdas_calculadas(source_copy, tmp_path, zk_fixture_valido):
    """Una fila nueva debe llevar SIEMPRE CI/CJ/CK/CL, aunque AVANCE quede
    vacío (que es el caso frecuente: producto sin pendientes).

    Motivo (2026-08-13): las 6 altas reales del XLSM productivo (filas
    7573-7578) tienen CI/CK/CL pero NO CJ, y esa ausencia es justo la que
    hacía fallar cualquier edición posterior de esos productos. Con esta
    prueba, si la fila nueva vuelve a perder una calculada se detecta aquí y
    no en producción meses después.
    """
    from app.utils import worksheet_xml as wx

    modelo = f"ZZZ-PYTEST-CALC-{uuid.uuid4().hex[:8]}"
    fila = _row_valida(modelo, "555011")
    # MERCHANDISING con todo relleno -> AVANCE propuesto vacío, el caso que
    # antes podía perder la celda por el filtro de "celdas vacías".
    fila.values.update({"carac1": "Accesorio", "valorpunto1": "x", "carac2": "Medida", "valorpunto2": "x",
                        "carac3": "Peso", "valorpunto3": "x", "carac4": "Empaque", "valorpunto4": "x"})
    plan = XmlWritePlan(**_plan(source_copy, tmp_path, mode="APPEND_ROWS", rows_to_append=[fila]))
    result = write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk_fixture_valido(modelo))

    wb = openpyxl.load_workbook(result.manifest.output_path, read_only=True, data_only=True)
    try:
        fila_nueva = wb["BD_PRODUCTOS"].max_row
        avance = wb["BD_PRODUCTOS"].cell(row=fila_nueva, column=88).value
    finally:
        wb.close()
    assert avance in (None, ""), "el caso que se quiere cubrir es AVANCE vacío"

    with zipfile.ZipFile(result.manifest.output_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    for col in ("CI", "CJ", "CK", "CL"):
        assert wx.get_cell(sheet_xml, f"{col}{fila_nueva}") is not None, (
            f"la fila nueva perdió la celda calculada {col}{fila_nueva}"
        )


# --------------------------------------------------------------------------
# Regresión (2026-08-25): `resolve_table_path_for_sheet` y los destinos
# ABSOLUTOS. `resolve_bd_productos_sheet_path` ya los contemplaba; su hermana
# no, y devolvía "/xl/tables/table1.xml" con barra inicial -- que no es el
# nombre de ninguna entrada de un ZIP, así que la lectura fallaba.
# --------------------------------------------------------------------------

def test_resolve_table_path_acepta_destino_absoluto(tmp_path):
    import zipfile as _zip

    from app.services.xlsm_xml_writer import resolve_table_path_for_sheet

    def _con_target(nombre: str, target: str):
        ruta = tmp_path / nombre
        with _zip.ZipFile(ruta, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
            z.writestr("xl/tables/table1.xml", "<table/>")
            z.writestr(
                "xl/worksheets/_rels/sheet1.xml.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="http://x/table" Target="{target}"/>'
                "</Relationships>",
            )
        return ruta

    esperado = "xl/tables/table1.xml"
    for nombre, target in (
        ("relativo.xlsm", "../tables/table1.xml"),
        ("absoluto.xlsm", "/xl/tables/table1.xml"),
        ("directo.xlsm", "xl/tables/table1.xml"),
    ):
        with _zip.ZipFile(_con_target(nombre, target)) as z:
            resuelto = resolve_table_path_for_sheet(z, "xl/worksheets/sheet1.xml")
            assert resuelto == esperado, f"{target} -> {resuelto}"
            z.read(resuelto)  # la ruta debe existir de verdad en el ZIP
