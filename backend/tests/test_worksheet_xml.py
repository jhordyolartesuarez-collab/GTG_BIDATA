"""Pruebas unitarias de la edición quirúrgica de texto XML (Etapa 4).
100% en memoria, sobre fragmentos XML sintéticos -- no abren ningún Excel.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from app.utils import worksheet_xml as wx

SAMPLE_SHEET = (
    '<worksheet><dimension ref="A1:C3"/><sheetData>'
    '<row r="1" spans="1:3"><c r="A1" s="1" t="s"><v>0</v></c></row>'
    '<row r="2" spans="1:3" s="10" customFormat="1">'
    '<c r="A2" s="10"><v>123</v></c>'
    '<c r="C2" s="10" t="inlineStr"><is><t xml:space="preserve">hola</t></is></c>'
    '</row>'
    '</sheetData></worksheet>'
)


def test_get_dimension():
    assert wx.get_dimension(SAMPLE_SHEET) == "A1:C3"


def test_update_dimension():
    updated = wx.update_dimension(SAMPLE_SHEET, "A1:C4")
    assert wx.get_dimension(updated) == "A1:C4"
    assert '<dimension ref="A1:C4"/>' in updated


def test_update_dimension_falla_si_no_hay_dimension():
    with pytest.raises(wx.WorksheetXmlError):
        wx.update_dimension("<worksheet><sheetData></sheetData></worksheet>", "A1:C4")


def test_find_row_span_encuentra_fila_existente():
    span = wx.find_row_span(SAMPLE_SHEET, 2)
    assert span is not None
    _, _, raw = span
    assert raw.startswith('<row r="2"')
    assert raw.endswith("</row>")


def test_find_row_span_no_confunde_10_con_1():
    sheet = SAMPLE_SHEET.replace('<row r="2"', '<row r="10"')
    span1 = wx.find_row_span(sheet, 1)
    span10 = wx.find_row_span(sheet, 10)
    assert span1 is not None
    assert span10 is not None
    assert '<row r="1"' in span1[2] and '<row r="10"' not in span1[2]


def test_find_cell_span_celda_existente():
    span = wx.find_cell_span(SAMPLE_SHEET, "A2")
    assert span is not None


def test_find_cell_span_celda_inexistente_devuelve_none():
    assert wx.find_cell_span(SAMPLE_SHEET, "B2") is None


def test_get_cell_parsea_numero():
    cell = wx.get_cell(SAMPLE_SHEET, "A2")
    assert cell.t is None
    assert cell.s == "10"
    assert cell.value == "123"
    assert cell.formula is None


def test_get_cell_parsea_inline_str():
    cell = wx.get_cell(SAMPLE_SHEET, "C2")
    assert cell.t == "inlineStr"
    assert cell.inline_text == "hola"


def test_get_cell_celda_inexistente_devuelve_none():
    assert wx.get_cell(SAMPLE_SHEET, "Z99") is None


@pytest.mark.parametrize("value,expected", [
    ("0", True), ("5", True), ("-5", True), ("241208", True),
    ("007", False), ("", False), ("5.5", False), ("-0", False), ("12a", False),
])
def test_looks_like_clean_integer(value, expected):
    assert wx.looks_like_clean_integer(value) is expected


def test_build_value_cell_xml_vacio():
    xml_cell = wx.build_value_cell_xml("D5", "10", None)
    assert xml_cell == '<c r="D5" s="10"/>'
    assert wx.build_value_cell_xml("D5", "10", "   ") == '<c r="D5" s="10"/>'


def test_build_value_cell_xml_numerico():
    xml_cell = wx.build_value_cell_xml("D5", "10", "241208")
    assert xml_cell == '<c r="D5" s="10"><v>241208</v></c>'


def test_build_value_cell_xml_texto():
    xml_cell = wx.build_value_cell_xml("D5", "10", "Hola mundo")
    assert 't="inlineStr"' in xml_cell
    assert "<is><t" in xml_cell and "Hola mundo</t></is>" in xml_cell


def test_build_value_cell_xml_force_text_evita_numero():
    xml_cell = wx.build_value_cell_xml("A5", "10", "241208", force_text=True)
    assert 't="inlineStr"' in xml_cell
    assert "241208" in xml_cell


def test_build_value_cell_xml_preserva_ceros_iniciales_sin_force_text():
    # "007" ya NO es un entero "limpio" -> se escribe como texto aunque no se pida force_text.
    xml_cell = wx.build_value_cell_xml("J5", "10", "007")
    assert 't="inlineStr"' in xml_cell


def test_build_value_cell_xml_escapa_caracteres_especiales_xml():
    valor = 'Texto con & < > y "comillas" y áéíóú'
    xml_cell = wx.build_value_cell_xml("M5", "10", valor)
    # debe ser XML valido: se envuelve en un elemento raiz y se parsea
    wrapped = f"<root xmlns:xml='http://www.w3.org/XML/1998/namespace'>{xml_cell}</root>"
    root = ET.fromstring(wrapped)
    texto = root.find(".//{*}t").text
    assert texto == valor


def test_build_value_cell_xml_preserva_saltos_de_linea():
    valor = "Línea 1\nLínea 2"
    xml_cell = wx.build_value_cell_xml("M6", "10", valor)
    cell = wx.parse_cell_raw("M6", xml_cell)
    assert cell.inline_text == valor


def test_build_empty_cell_xml_conserva_estilo():
    assert wx.build_empty_cell_xml("CA700", "9") == '<c r="CA700" s="9"/>'
    assert wx.build_empty_cell_xml("CA700", None) == '<c r="CA700"/>'




def test_replace_or_insert_cell_in_row_reemplaza_existente():
    row_raw = '<row r="2"><c r="A2"><v>1</v></c></row>'
    new_row = wx.replace_or_insert_cell_in_row(row_raw, "A2", '<c r="A2"><v>999</v></c>')
    assert new_row == '<row r="2"><c r="A2"><v>999</v></c></row>'


def test_replace_or_insert_cell_in_row_inserta_en_medio():
    row_raw = '<row r="2"><c r="A2"><v>1</v></c><c r="C2"><v>3</v></c></row>'
    new_row = wx.replace_or_insert_cell_in_row(row_raw, "B2", '<c r="B2"><v>2</v></c>')
    assert new_row == '<row r="2"><c r="A2"><v>1</v></c><c r="B2"><v>2</v></c><c r="C2"><v>3</v></c></row>'


def test_replace_or_insert_cell_in_row_inserta_al_final():
    row_raw = '<row r="2"><c r="A2"><v>1</v></c></row>'
    new_row = wx.replace_or_insert_cell_in_row(row_raw, "Z2", '<c r="Z2"><v>26</v></c>')
    assert new_row == '<row r="2"><c r="A2"><v>1</v></c><c r="Z2"><v>26</v></c></row>'


def test_replace_or_insert_cell_in_row_fila_vacia_autocontenida():
    row_raw = '<row r="5"/>'
    new_row = wx.replace_or_insert_cell_in_row(row_raw, "A5", '<c r="A5"><v>1</v></c>')
    assert new_row == '<row r="5"><c r="A5"><v>1</v></c></row>'


def test_get_max_row_number():
    assert wx.get_max_row_number(SAMPLE_SHEET) == 2


def test_get_max_row_number_falla_sin_filas():
    with pytest.raises(wx.WorksheetXmlError):
        wx.get_max_row_number("<worksheet><sheetData></sheetData></worksheet>")


def test_build_row_xml_calcula_spans():
    cells = ['<c r="A3"><v>1</v></c>', '<c r="J3"><v>2</v></c>']
    row_xml = wx.build_row_xml(3, cells)
    assert 'r="3"' in row_xml
    assert 'spans="1:10"' in row_xml
    assert row_xml.startswith("<row ") and row_xml.endswith("</row>")


def test_append_row_inserta_antes_de_cierre_sheetdata():
    new_row = '<row r="3"><c r="A3"><v>9</v></c></row>'
    result = wx.append_row(SAMPLE_SHEET, new_row)
    assert result.index(new_row) < result.index("</sheetData>")
    assert wx.get_max_row_number(result) == 3


def test_get_sheet_data_span_falla_sin_sheetdata():
    with pytest.raises(wx.WorksheetXmlError):
        wx.get_sheet_data_span("<worksheet></worksheet>")


def test_parse_cell_raw_lee_un_v_con_atributos():
    """`<v xml:space="preserve">` es la forma que usa el archivo real cuando el
    valor cacheado tiene espacios significativos. Un patrón `<v>` literal la
    leía como celda VACÍA y perdía el texto -- defecto real encontrado el
    2026-08-07 al sanear fórmulas compartidas (los seguidores de CJ tenían
    `<v xml:space="preserve">Falta medidas, </v>`)."""
    raw = '<c r="CJ34" s="10" t="str"><f t="shared" si="0"/><v xml:space="preserve">Falta medidas, </v></c>'
    cell = wx.parse_cell_raw("CJ34", raw)
    assert cell.value == "Falta medidas, "
    assert cell.t == "str"
    assert cell.s == "10"


def test_parse_cell_raw_v_autocerrado_sigue_siendo_sin_valor():
    """`<v/>` no es un valor vacío mal leído: es una celda sin valor, y debe
    seguir dando None tras aceptar atributos en `<v>`."""
    cell = wx.parse_cell_raw("CJ5", '<c r="CJ5" s="10" t="str"><f t="shared" si="0"/><v/></c>')
    assert cell.value is None


def test_parse_cell_raw_distingue_maestra_de_seguidora_de_formula_compartida():
    maestra = wx.parse_cell_raw("CJ2", '<c r="CJ2" t="str"><f t="shared" ref="CJ2:CJ65" si="0">IF(A2="","x","")</f><v/></c>')
    assert maestra.formula_attrs == {"t": "shared", "ref": "CJ2:CJ65", "si": "0"}
    assert maestra.formula == 'IF(A2="","x","")'

    seguidora = wx.parse_cell_raw("CJ5", '<c r="CJ5" t="str"><f t="shared" si="0"/><v/></c>')
    assert seguidora.formula_attrs == {"t": "shared", "si": "0"}
    assert "ref" not in seguidora.formula_attrs
    assert seguidora.formula is None
