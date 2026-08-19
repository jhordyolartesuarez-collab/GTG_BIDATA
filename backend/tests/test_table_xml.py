"""Pruebas de app/utils/table_xml.py sobre fragmentos sintéticos que
reproducen la forma real de xl/tables/table1.xml y del bloque
<definedNames> de xl/workbook.xml (ver investigación de Fase 1, Etapa 4)."""
from __future__ import annotations

import pytest

from app.utils import table_xml as tx

TABLE_XML = (
    '<table xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'id="1" name="data" displayName="data" ref="A1:CL7572" totalsRowShown="0">'
    '<autoFilter ref="A1:CL7572"/>'
    "</table>"
)

WORKBOOK_DEFINED_NAMES = (
    "<workbook><definedNames>"
    '<definedName name="_xlnm._FilterDatabase" localSheetId="4" hidden="1">AUX_DASHBOARD!$A$1:$Y$7542</definedName>'
    '<definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">BD_PRODUCTOS!$A$1:$CL$7572</definedName>'
    '<definedName name="Tabla1">[1]Hoja1!$C$5:$E$48</definedName>'
    "</definedNames></workbook>"
)


def test_get_table_ref():
    assert tx.get_table_ref(TABLE_XML) == "A1:CL7572"


def test_get_table_name():
    assert tx.get_table_name(TABLE_XML) == "data"


def test_update_table_range_actualiza_tabla_y_autofilter():
    updated = tx.update_table_range(TABLE_XML, "A1:CL7572", "A1:CL7573")
    assert 'ref="A1:CL7573"' in updated
    assert updated.count('ref="A1:CL7572"') == 0
    assert updated.count('ref="A1:CL7573"') == 2  # tabla + autoFilter


def test_update_table_range_falla_si_no_encuentra_ref():
    with pytest.raises(tx.TableXmlError):
        tx.update_table_range(TABLE_XML, "Z1:Z1", "Z1:Z2")


def test_update_bd_productos_filter_database_solo_toca_bd_productos():
    updated = tx.update_bd_productos_filter_database(WORKBOOK_DEFINED_NAMES, "BD_PRODUCTOS!$A$1:$CL$7573")
    assert "BD_PRODUCTOS!$A$1:$CL$7573" in updated
    assert "AUX_DASHBOARD!$A$1:$Y$7542" in updated  # intacto
    assert "Tabla1" in updated and "[1]Hoja1!$C$5:$E$48" in updated  # intacto


def test_update_bd_productos_filter_database_falla_si_no_existe():
    with pytest.raises(tx.TableXmlError):
        tx.update_bd_productos_filter_database("<workbook><definedNames/></workbook>", "X!$A$1:$B$2")
