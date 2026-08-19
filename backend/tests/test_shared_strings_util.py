"""Pruebas de app/utils/shared_strings.py -- SOLO LECTURA. Confirma también
(por ausencia de método alguno de escritura) la decisión documentada de no
mutar sharedStrings.xml -- ver docs/XML_WRITER_PROTOTYPE.md sección 8."""
from __future__ import annotations

import zipfile

from app.utils import shared_strings as ss

SHARED_STRINGS_XML = (
    '<?xml version="1.0"?>'
    '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="3" uniqueCount="2">'
    "<si><t>Hola</t></si><si><t>Mundo</t></si></sst>"
)


def _make_xlsx_with_shared_strings(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/sharedStrings.xml", SHARED_STRINGS_XML)


def test_parse_shared_strings(tmp_path):
    path = tmp_path / "x.xlsx"
    _make_xlsx_with_shared_strings(path)
    assert ss.parse_shared_strings(path) == ["Hola", "Mundo"]


def test_parse_shared_strings_ausente_devuelve_lista_vacia(tmp_path):
    path = tmp_path / "sin_shared.xlsx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
    assert ss.parse_shared_strings(path) == []


def test_read_counts(tmp_path):
    path = tmp_path / "x.xlsx"
    _make_xlsx_with_shared_strings(path)
    count, unique_count = ss.read_counts(path)
    assert count == 3
    assert unique_count == 2


def test_resolve_cell_text_shared_string():
    strings = ["Hola", "Mundo"]
    assert ss.resolve_cell_text("s", "1", None, strings) == "Mundo"


def test_resolve_cell_text_inline_str():
    assert ss.resolve_cell_text("inlineStr", None, "texto en línea", []) == "texto en línea"


def test_resolve_cell_text_numerico_o_formula():
    assert ss.resolve_cell_text(None, "123", None, []) == "123"
    assert ss.resolve_cell_text("str", "VIGENTE", None, []) == "VIGENTE"


def test_resolve_cell_text_indice_fuera_de_rango():
    assert ss.resolve_cell_text("s", "99", None, ["a"]) is None
