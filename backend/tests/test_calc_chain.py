"""Auditoría de `xl/calcChain.xml` (fase 2026-08-24).

Paquetes SINTÉTICOS minúsculos, no el libro real: lo que se prueba aquí es la
lógica de validación (herencia del atributo `i`, celdas autocontenidas,
índices de hoja, referencias huérfanas), y con un XLSM de 3,6 MB por caso
estas doce pruebas tardarían minutos en vez de milisegundos. La integración
contra el libro real vive en `test_xlsm_xml_writer_calcchain.py`.
"""
from __future__ import annotations

import zipfile

import pytest

from app.utils import calc_chain

CONTENT_TYPES_CON_CHAIN = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.ms-excel.sheet.macroEnabled.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    '<Override PartName="/xl/calcChain.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"/>'
    "</Types>"
)
CONTENT_TYPES_SIN_CHAIN = CONTENT_TYPES_CON_CHAIN.replace(
    '<Override PartName="/xl/calcChain.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"/>',
    "",
)

WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="BD_PRODUCTOS" sheetId="2" r:id="rId1"/></sheets>'
    "</workbook>"
)
RELS_CON_CHAIN = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type=".../worksheet" Target="worksheets/sheet1.xml"/>'
    '<Relationship Id="rId2" Type=".../calcChain" Target="calcChain.xml"/>'
    "</Relationships>"
)
RELS_SIN_CHAIN = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type=".../worksheet" Target="worksheets/sheet1.xml"/>'
    "</Relationships>"
)

#: A1 y B1 con fórmula; C1 con valor y SIN fórmula; D1 autocontenida (vacía).
SHEET = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<dimension ref="A1:D1"/><sheetData>'
    '<row r="1">'
    '<c r="A1"><f>SUM(1,2)</f><v>3</v></c>'
    '<c r="B1" t="str"><f t="shared" si="0" ref="B1:B2"/><v>x</v></c>'
    '<c r="C1" t="inlineStr"><is><t>VIGENTE</t></is></c>'
    '<c r="D1" s="10"/>'
    "</row></sheetData></worksheet>"
)


def _paquete(tmp_path, *, chain: str | None, content_types=None, rels=None, sheet=SHEET, nombre="libro.xlsm"):
    ruta = tmp_path / nombre
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr("[Content_Types].xml", content_types or (CONTENT_TYPES_CON_CHAIN if chain else CONTENT_TYPES_SIN_CHAIN))
        z.writestr("xl/workbook.xml", WORKBOOK)
        z.writestr("xl/_rels/workbook.xml.rels", rels or (RELS_CON_CHAIN if chain else RELS_SIN_CHAIN))
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        if chain is not None:
            z.writestr("xl/calcChain.xml", chain)
    return ruta


def _chain(cuerpo: str, cerrar: bool = True) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<calcChain xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        + cuerpo
        + ("</calcChain>" if cerrar else "")
    )


# --------------------------------------------------------------------------
# iter_cells: el defecto que hizo falta corregir para no contar de menos
# --------------------------------------------------------------------------

def test_iter_cells_no_se_traga_la_celda_siguiente_a_una_autocontenida():
    """Una expresión que delimite el cuerpo buscando `</c>` hace que
    `<c r="D1"/>` se coma la celda siguiente y esta desaparezca del recuento.
    Defecto real cometido al escribir esta auditoría."""
    xml = '<c r="A1" s="10"/><c r="B1"><f>SUM(1,2)</f><v>3</v></c><c r="C1"/>'
    celdas = dict(calc_chain.iter_cells(xml))
    assert set(celdas) == {"A1", "B1", "C1"}
    assert celdas["A1"] == "" and celdas["C1"] == ""
    assert "<f>" in celdas["B1"]


# --------------------------------------------------------------------------
# Casos de la auditoría
# --------------------------------------------------------------------------

def test_paquete_sin_calcchain_es_consistente(tmp_path):
    r = calc_chain.audit(_paquete(tmp_path, chain=None))
    assert r.present is False and r.consistent is True
    assert r.total_entries == 0
    assert "no contiene cadena" in r.describe()[0]


def test_cadena_totalmente_valida(tmp_path):
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="2"/><c r="B1"/>')))
    assert r.present and r.consistent
    assert (r.total_entries, r.valid_entries, r.invalid_entries) == (2, 2, [])
    assert r.formulas_missing_from_chain == 0


def test_entrada_a_celda_sin_formula_es_invalida(tmp_path):
    """El caso EXACTO del incidente: CJ/CK/CL convertidas de fórmula a valor
    mientras la cadena seguía listándolas."""
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="2"/><c r="C1"/>')))
    assert not r.consistent
    assert r.invalid_entries == [("C1", "2", "CELDA_SIN_FORMULA")]
    assert r.valid_entries == 1


def test_entrada_a_celda_inexistente(tmp_path):
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="ZZ999" i="2"/>')))
    assert r.invalid_entries == [("ZZ999", "2", "CELDA_INEXISTENTE")]


def test_indice_de_hoja_inexistente(tmp_path):
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="99"/>')))
    assert r.invalid_entries == [("A1", "99", "INDICE_DE_HOJA_INEXISTENTE")]


def test_el_indice_i_se_hereda_de_la_entrada_anterior(tmp_path):
    """Si no se heredara, la segunda entrada se leería con `i=None` y se
    reportaría como índice inexistente: un falso positivo."""
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="2"/><c r="B1"/>')))
    assert r.consistent and r.valid_entries == 2

    # Y al redefinirse, la herencia cambia a partir de ahí.
    r2 = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="2"/><c r="B1" i="99"/>'), nombre="b.xlsm"))
    assert r2.invalid_entries == [("B1", "99", "INDICE_DE_HOJA_INEXISTENTE")]


def test_entradas_duplicadas_se_cuentan(tmp_path):
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="2"/><c r="A1"/>')))
    assert r.duplicated_entries == 1


def test_xml_mal_formado_se_detecta(tmp_path):
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="2"/>', cerrar=False)))
    assert r.well_formed is False and r.consistent is False


def test_relacion_huerfana_sin_la_parte(tmp_path):
    ruta = _paquete(tmp_path, chain=None, content_types=CONTENT_TYPES_SIN_CHAIN, rels=RELS_CON_CHAIN)
    r = calc_chain.audit(ruta)
    assert r.orphan_relationship is True and r.consistent is False


def test_content_type_huerfano_sin_la_parte(tmp_path):
    ruta = _paquete(tmp_path, chain=None, content_types=CONTENT_TYPES_CON_CHAIN, rels=RELS_SIN_CHAIN)
    r = calc_chain.audit(ruta)
    assert r.orphan_content_type is True and r.consistent is False


def test_formulas_de_la_hoja_ausentes_de_la_cadena(tmp_path):
    """No es un error que Excel repare, pero sí señal de cadena desfasada."""
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="A1" i="2"/>')))
    assert r.consistent is True
    assert r.formulas_missing_from_chain == 1  # B1 tiene fórmula y no está listada


def test_describe_no_expone_rutas(tmp_path):
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain('<c r="C1" i="2"/>')))
    texto = " ".join(r.describe())
    assert "C1" in texto and "CELDA_SIN_FORMULA" in texto
    assert str(tmp_path) not in texto and ".xlsm" not in texto


@pytest.mark.parametrize("cuerpo, esperado", [
    ('<c r="A1" i="2"/><c r="B1"/>', True),
    ('<c r="A1" i="2"/><c r="C1"/>', False),
    ("", True),
])
def test_consistent_resume_el_veredicto(tmp_path, cuerpo, esperado):
    r = calc_chain.audit(_paquete(tmp_path, chain=_chain(cuerpo)))
    assert r.consistent is esperado


# --------------------------------------------------------------------------
# Regresión (2026-08-25): destinos ABSOLUTOS en las relaciones.
#
# `Target="/xl/worksheets/sheet1.xml"` es tan válido en OPC como la forma
# relativa, y es la que escribe openpyxl. `_sheet_parts` quitaba la barra
# inicial pero anteponía "xl/" igualmente, produciendo
# "xl/xl/worksheets/sheet1.xml": ninguna entrada de la cadena resolvía y la
# auditoría marcaba TODAS como HOJA_NO_PRESENTE_EN_EL_PAQUETE.
#
# Es el lado seguro del error (`consistent=False` hace que temp_verification
# rechace el reemplazo), pero es un falso negativo que habría bloqueado un
# guardado legítimo. Se descubrió al independizar
# test_xlsm_xml_writer_calcchain.py del libro productivo.
# --------------------------------------------------------------------------

RELS_DESTINO_ABSOLUTO = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type=".../worksheet" Target="/xl/worksheets/sheet1.xml"/>'
    '<Relationship Id="rId2" Type=".../calcChain" Target="/xl/calcChain.xml"/>'
    "</Relationships>"
)


def test_una_relacion_con_destino_absoluto_resuelve_igual_que_la_relativa(tmp_path):
    cadena = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<calcChain xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<c r="A1" i="2"/><c r="B1"/></calcChain>'
    )
    relativo = _paquete(tmp_path, chain=cadena, nombre="relativo.xlsm")
    absoluto = _paquete(tmp_path, chain=cadena, rels=RELS_DESTINO_ABSOLUTO, nombre="absoluto.xlsm")

    a, b = calc_chain.audit(relativo), calc_chain.audit(absoluto)
    assert a.consistent and b.consistent
    assert (b.valid_entries, b.invalid_entries) == (a.valid_entries, a.invalid_entries) == (2, [])
