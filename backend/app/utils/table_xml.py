"""Edición quirúrgica de `xl/tables/table1.xml` (tabla estructurada `data`
de BD_PRODUCTOS) y del nombre definido `_xlnm._FilterDatabase` asociado a
BD_PRODUCTOS en `xl/workbook.xml`. Mismo principio que worksheet_xml.py:
sustitución de substrings exactos, nunca reserialización completa.
"""
from __future__ import annotations

import re
from pathlib import Path


class TableXmlError(RuntimeError):
    """Error de dominio de edición de tabla estructurada. Mensaje en español."""


def get_table_ref(xml_text: str) -> str:
    m = re.search(r'<table\b[^>]*\bref="([^"]*)"', xml_text)
    if not m:
        raise TableXmlError("No se encontró el atributo ref= de la tabla.")
    return m.group(1)


def get_table_name(xml_text: str) -> str:
    m = re.search(r'<table\b[^>]*\bname="([^"]*)"', xml_text)
    return m.group(1) if m else ""


def update_table_range(xml_text: str, old_ref: str, new_ref: str) -> str:
    """Actualiza `ref="old_ref"` tanto en el elemento raíz `<table>` como en
    `<autoFilter ref="old_ref"/>` (ambos coinciden con el rango completo de
    la tabla en table1.xml, confirmado en la investigación de Fase 1).
    No toca `tableColumns` (agregar una FILA no cambia columnas)."""
    pattern = re.compile(rf'ref="{re.escape(old_ref)}"')
    new_text, count = pattern.subn(f'ref="{new_ref}"', xml_text)
    if count == 0:
        raise TableXmlError(f"No se encontró ningún ref=\"{old_ref}\" para actualizar en la tabla.")
    return new_text


_FILTERDB_RE = re.compile(
    r'(<definedName name="_xlnm\._FilterDatabase"[^>]*localSheetId="(\d+)"[^>]*>)([^<]*BD_PRODUCTOS[^<]*)(</definedName>)',
)


def update_bd_productos_filter_database(workbook_xml_text: str, new_range: str) -> str:
    """Actualiza el `_xlnm._FilterDatabase` de BD_PRODUCTOS (p.ej.
    `BD_PRODUCTOS!$A$1:$CL$7572` -> `BD_PRODUCTOS!$A$1:$CL$7573`). Deja
    intacto el `_xlnm._FilterDatabase` de AUX_DASHBOARD y el nombre `Tabla1`
    (vínculo externo roto) -- ver docs/XML_WRITER_PROTOTYPE.md sección 18
    sobre por qué SÍ se actualiza este nombre (pertenece directamente a
    BD_PRODUCTOS, no es una hoja auxiliar) y por qué las hojas auxiliares
    (AUX_DASHBOARD, RESUMEN_DASH, COMPLETITUD, DASHBOARD) NO se actualizan
    en este prototipo."""
    m = _FILTERDB_RE.search(workbook_xml_text)
    if not m:
        raise TableXmlError("No se encontró el nombre definido _xlnm._FilterDatabase de BD_PRODUCTOS.")
    old_body = m.group(3)
    new_body = re.sub(r'\$[A-Z]+\$\d+:\$[A-Z]+\$\d+', new_range, old_body)
    return workbook_xml_text[: m.start(3)] + new_body + workbook_xml_text[m.end(3):]


def read_text(zip_bytes: bytes) -> str:
    return zip_bytes.decode("utf-8")
