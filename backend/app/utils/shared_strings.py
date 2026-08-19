"""Lectura de `xl/sharedStrings.xml` -- SOLO LECTURA.

Decisión de diseño (Etapa 4, sección 9 del encargo -- "si es técnicamente
más seguro usar inlineStr solo para celdas nuevas, documenta la decisión"):

El escritor XML (`xlsm_xml_writer.py`) NUNCA escribe en `sharedStrings.xml`.
Toda celda de texto nueva o modificada se escribe como `t="inlineStr"`
(`worksheet_xml.build_value_cell_xml`). Motivo:

1. `sharedStrings.xml` es una tabla ÚNICA para las 9 hojas del libro
   (49,045 entradas `<si>`, 238,669 referencias totales, confirmado en la
   investigación de Fase 1). Mutar sus contadores `count`/`uniqueCount` o
   reordenar/reindexar entradas de forma incorrecta corrompería referencias
   de OTRAS hojas (AUX_DASHBOARD, RESUMEN_DASH, etc.) que este escritor no
   toca ni valida -- un radio de impacto muy superior al de la celda que se
   pretende editar.
2. `t="inlineStr"` es un tipo de celda válido del estándar OOXML, ya usado
   hoy por `openpyxl` en cualquier libro que lo prefiera, y Excel lo lee sin
   problema mezclado con `t="s"` en la misma hoja -- confirmado por prueba
   directa en `scripts/test_xlsm_xml_writer.py` (apertura con openpyxl
   `read_only=True` tanto `data_only=True` como `data_only=False`).
3. El costo (crecimiento marginal del archivo por no reutilizar cadenas
   repetidas) es aceptable para el volumen de edición de un solo
   administrador -- no para cargas masivas, donde SÍ valdría la pena
   implementar la mutación completa de sharedStrings (fuera de alcance de
   este prototipo, ver docs/XML_WRITER_PROTOTYPE.md sección 8).

Este módulo SOLO expone lectura: se usa para resolver el texto real de
celdas `t="s"` al validar `expected_old_value` contra el archivo, y para la
comparación de integridad reutilizada de la Etapa 3.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

_NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def parse_shared_strings(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        if "xl/sharedStrings.xml" not in z.namelist():
            return []
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    strings = []
    for si in root.findall("main:si", _NS):
        strings.append("".join(t.text or "" for t in si.iter("{%s}t" % _NS["main"])))
    return strings


def resolve_cell_text(cell_type: str | None, raw_value: str | None, inline_text: str | None,
                       shared_strings: list[str]) -> str | None:
    """Resuelve el texto/valor "de negocio" de una celda ya parseada
    (ver worksheet_xml.ParsedCell) sin volver a tocar el paquete ZIP."""
    if cell_type == "s":
        if raw_value is None:
            return None
        idx = int(raw_value)
        return shared_strings[idx] if idx < len(shared_strings) else None
    if cell_type == "inlineStr":
        return inline_text
    return raw_value


_COUNT_RE = re.compile(r'count="(\d+)"')
_UNIQUE_COUNT_RE = re.compile(r'uniqueCount="(\d+)"')


def read_counts(path: Path) -> tuple[int, int]:
    """Solo para el reporte de integridad -- confirma que no cambiaron."""
    with zipfile.ZipFile(path) as z:
        if "xl/sharedStrings.xml" not in z.namelist():
            return (0, 0)
        head = z.read("xl/sharedStrings.xml")[:500].decode("utf-8", errors="replace")
    count_m = _COUNT_RE.search(head)
    unique_m = _UNIQUE_COUNT_RE.search(head)
    return (
        int(count_m.group(1)) if count_m else 0,
        int(unique_m.group(1)) if unique_m else 0,
    )
