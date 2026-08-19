"""Fórmulas compartidas: no dejar grupos rotos, y sanear los que ya lo están.

Defecto real (2026-08-07): los dos primeros commits productivos reescribieron
CJ2/CL2 -- las celdas MAESTRAS de los grupos `CJ2:CJ65` y `CL2:CL65` -- sin
reparar el grupo. Las 122 celdas seguidoras quedaron apuntando a una fórmula
inexistente y **Excel pedía reparar el libro al abrirlo**, descartando esas
fórmulas por su cuenta ("Registros quitados: Fórmula compartida de
/xl/worksheets/sheet1.xml").
"""
from __future__ import annotations

import re
import shutil
import zipfile

import openpyxl
import pytest

from app.services import xlsm_xml_writer
from app.utils import shared_strings, worksheet_xml

# Hoja mínima que reproduce la estructura real: una maestra con `ref`+`si`,
# seguidoras sin `ref`, y un valor cacheado con espacios significativos.
HOJA = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<worksheet><dimension ref="A1:CL4"/><sheetData>'
    '<row r="2">'
    '<c r="A2" t="inlineStr"><is><t>241208</t></is></c>'
    '<c r="CJ2" s="10" t="str"><f t="shared" ref="CJ2:CJ4" si="0">IF(TRIM(K2)="","x","")</f>'
    '<v xml:space="preserve">Falta medidas, </v></c>'
    "</row>"
    '<row r="3">'
    '<c r="CJ3" s="10" t="str"><f t="shared" si="0"/><v xml:space="preserve">Falta medidas, </v></c>'
    "</row>"
    '<row r="4">'
    '<c r="CJ4" s="10" t="str"><f t="shared" si="0"/><v/></c>'
    "</row>"
    "</sheetData></worksheet>"
)


def test_detecta_los_grupos_huerfanos():
    sin_maestra = HOJA.replace(
        '<f t="shared" ref="CJ2:CJ4" si="0">IF(TRIM(K2)="","x","")</f>', ""
    )
    assert xlsm_xml_writer.find_orphan_shared_groups(HOJA) == {}
    assert xlsm_xml_writer.find_orphan_shared_groups(sin_maestra) == {"0": 2}


def test_reescribir_la_maestra_no_deja_seguidoras_huerfanas():
    nueva = worksheet_xml.build_value_cell_xml("CJ2", "10", "VALOR NUEVO", force_text=True)
    resultado = xlsm_xml_writer._set_cell_global(HOJA, 2, "CJ2", nueva, [])
    assert xlsm_xml_writer.find_orphan_shared_groups(resultado) == {}
    assert 't="shared"' not in resultado


def test_al_disolver_el_grupo_se_conserva_el_valor_cacheado_de_cada_seguidora():
    nueva = worksheet_xml.build_value_cell_xml("CJ2", "10", "VALOR NUEVO", force_text=True)
    resultado = xlsm_xml_writer._set_cell_global(HOJA, 2, "CJ2", nueva, [])

    cj3 = worksheet_xml.get_cell(resultado, "CJ3")
    assert shared_strings.resolve_cell_text(cj3.t, cj3.value, cj3.inline_text, []) == "Falta medidas, "
    assert cj3.formula_attrs == {}
    assert cj3.s == "10"  # el estilo se conserva

    # La seguidora que ya estaba vacía sigue vacía, no se inventa contenido.
    cj4 = worksheet_xml.get_cell(resultado, "CJ4")
    assert shared_strings.resolve_cell_text(cj4.t, cj4.value, cj4.inline_text, []) is None


def test_heal_sanea_un_grupo_ya_roto_sin_perder_valores():
    roto = HOJA.replace('<f t="shared" ref="CJ2:CJ4" si="0">IF(TRIM(K2)="","x","")</f>', "")
    assert xlsm_xml_writer.find_orphan_shared_groups(roto) == {"0": 2}

    sano, saneadas = xlsm_xml_writer.heal_orphan_shared_formulas(roto, [])
    assert saneadas == 2
    assert xlsm_xml_writer.find_orphan_shared_groups(sano) == {}
    cj3 = worksheet_xml.get_cell(sano, "CJ3")
    assert shared_strings.resolve_cell_text(cj3.t, cj3.value, cj3.inline_text, []) == "Falta medidas, "


def test_heal_sobre_una_hoja_sana_no_cambia_nada():
    sano, saneadas = xlsm_xml_writer.heal_orphan_shared_formulas(HOJA, [])
    assert saneadas == 0
    assert sano == HOJA


def test_no_toca_grupos_ajenos_al_que_se_rompe():
    dos_grupos = HOJA.replace(
        "</sheetData>",
        '<row r="5"><c r="CL5" s="10" t="str"><f t="shared" ref="CL5:CL6" si="1">IF(A5="","y","")</f><v>SI</v></c></row>'
        '<row r="6"><c r="CL6" s="10" t="str"><f t="shared" si="1"/><v>SI</v></c></row>'
        "</sheetData>",
    )
    nueva = worksheet_xml.build_value_cell_xml("CJ2", "10", "VALOR NUEVO", force_text=True)
    resultado = xlsm_xml_writer._set_cell_global(dos_grupos, 2, "CJ2", nueva, [])
    # El grupo si="1" sigue intacto: su maestra no se tocó.
    assert 'ref="CL5:CL6" si="1"' in resultado
    assert '<f t="shared" si="1"/>' in resultado
    assert xlsm_xml_writer.find_orphan_shared_groups(resultado) == {}


def test_el_xlsm_real_local_no_tiene_grupos_huerfanos(settings, tmp_path):
    """El XLSM local nunca fue escrito por la aplicación: es la referencia de
    lo que Excel considera sano."""
    local = settings.PROJECT_ROOT / "Información de datos técnicos.xlsm"
    if not local.exists():
        pytest.skip("El XLSM local de referencia no está disponible en este entorno.")
    with zipfile.ZipFile(local) as z:
        xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert xlsm_xml_writer.find_orphan_shared_groups(xml) == {}


def test_un_guardado_real_sobre_una_fila_con_maestra_deja_la_hoja_sana(settings, tmp_path):
    """Regresión de extremo a extremo: editar la fila 2 (que contiene las
    maestras CJ2/CL2 del libro real) no debe dejar ningún grupo huérfano."""
    from app.models.xml_write_plan import CellChange, XmlWritePlan
    from app.services import integrity_service

    # Se parte del XLSM LOCAL, que nunca fue escrito por la aplicación y por
    # tanto conserva CJ2/CL2 como celdas maestras -- es el único origen donde
    # esta regresión se puede demostrar. (El productivo ya arrastra los grupos
    # rotos que este arreglo previene; sanearlo es una operación aparte.)
    referencia = settings.PROJECT_ROOT / "Información de datos técnicos.xlsm"
    if not referencia.exists():
        pytest.skip("El XLSM local de referencia no está disponible en este entorno.")

    origen = tmp_path / "origen.xlsm"
    shutil.copy2(referencia, origen)
    with zipfile.ZipFile(origen) as z:
        antes = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    maestras_antes = set(re.findall(r'<f\b(?=[^>]*\bref=)[^>]*\bsi="(\d+)"', antes))
    assert xlsm_xml_writer.find_orphan_shared_groups(antes) == {}
    assert {"0", "1"} <= maestras_antes, "la fila 2 debe contener las maestras CJ2/CL2"

    valor_previo = worksheet_xml.get_cell(antes, "M2")
    previo = shared_strings.resolve_cell_text(
        valor_previo.t, valor_previo.value, valor_previo.inline_text,
        shared_strings.parse_shared_strings(origen),
    )

    salida = tmp_path / "salida.xlsm"
    plan = XmlWritePlan(
        operation_id="regresion-shared",
        source_path=origen,
        source_hash_expected=integrity_service.compute_sha256(origen),
        output_path=salida,
        mode="UPDATE_CELLS",
        reason="Regresión: editar la fila que contiene las maestras CJ2/CL2",
        changes=[CellChange(
            row_number=2, column_letter="M", column_header="Observaciones",
            change_type="UPDATE", expected_old_value=previo,
            new_value="Regresión de fórmula compartida",
            editable=True, calculated=False,
        )],
    )
    xlsm_xml_writer.write_plan(
        plan, allowed_output_dir=tmp_path, zk_path=settings.ZK_PATH,
        excel_cache_ttl=settings.EXCEL_CACHE_TTL_SECONDS,
    )

    with zipfile.ZipFile(salida) as z:
        despues = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert xlsm_xml_writer.find_orphan_shared_groups(despues) == {}
    # Ninguna otra maestra desapareció por efecto colateral.
    maestras_despues = set(re.findall(r'<f\b(?=[^>]*\bref=)[^>]*\bsi="(\d+)"', despues))
    assert maestras_antes - maestras_despues <= {"0", "1"}, "solo pueden disolverse los grupos de la fila tocada"

    wb = openpyxl.load_workbook(salida, read_only=True, data_only=True)
    try:
        assert wb["BD_PRODUCTOS"].max_row >= 7572
    finally:
        wb.close()
