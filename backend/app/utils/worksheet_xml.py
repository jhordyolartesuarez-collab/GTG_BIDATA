"""Edición QUIRÚRGICA de texto XML de una hoja (`xl/worksheets/sheetN.xml`).

Deliberadamente NO se parsea el archivo completo con `xml.etree`/`lxml` y se
vuelve a serializar entero -- eso es exactamente lo que causó el rechazo de
`openpyxl.save()` en la Etapa 3 (reordena atributos, cambia el formato de
serialización, expande fórmulas compartidas, etc., ver
`docs/ROUNDTRIP_XLSM.md`). En su lugar, se localizan y sustituyen
substrings exactos (`<c r="REF">...</c>` o `<row r="N">...</row>`) dentro
del texto original, dejando cada byte que no corresponde a una celda
tocada exactamente como estaba.

El archivo real (BD_PRODUCTOS) tiene prácticamente una sola línea de más de
13 MB (`\\r\\n` solo tras la declaración XML) -- no hay indentación que
preservar ni perder.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from openpyxl.utils import column_index_from_string
from openpyxl.utils.cell import coordinate_from_string


class WorksheetXmlError(RuntimeError):
    """Error de dominio de edición quirúrgica de hoja. Mensaje en español."""


_SHEETDATA_RE = re.compile(r"<sheetData(?:\s[^>]*)?>.*?</sheetData>", re.DOTALL)
_DIMENSION_RE = re.compile(r'<dimension ref="[^"]*"\s*/>')


@dataclass(frozen=True)
class ParsedCell:
    ref: str
    t: Optional[str]          # atributo t: None (=numérico implícito), "s", "str", "inlineStr", "b"
    s: Optional[str]          # índice de estilo
    formula: Optional[str]     # texto de <f> si lo trae (None en celdas seguidoras de fórmula compartida)
    formula_attrs: dict         # atributos de <f> (t="shared", ref=..., si=...)
    value: Optional[str]        # texto crudo de <v> (índice si t="s", literal si t="str"/"n")
    inline_text: Optional[str]   # texto de <is><t>...</t></is> si t="inlineStr"
    raw: str                    # el <c ...>...</c> completo tal cual aparece en el XML


def get_sheet_data_span(xml_text: str) -> tuple[int, int]:
    m = _SHEETDATA_RE.search(xml_text)
    if not m:
        raise WorksheetXmlError("No se encontró <sheetData>...</sheetData> en la hoja.")
    return m.start(), m.end()


def get_dimension(xml_text: str) -> str:
    m = _DIMENSION_RE.search(xml_text)
    if not m:
        raise WorksheetXmlError("No se encontró la etiqueta <dimension .../> en la hoja.")
    inner = re.search(r'ref="([^"]*)"', m.group(0))
    return inner.group(1)


def update_dimension(xml_text: str, new_ref: str) -> str:
    m = _DIMENSION_RE.search(xml_text)
    if not m:
        raise WorksheetXmlError("No se encontró la etiqueta <dimension .../> para actualizar.")
    return xml_text[: m.start()] + f'<dimension ref="{new_ref}"/>' + xml_text[m.end():]


def _row_pattern(row_number: int) -> re.Pattern:
    n = str(row_number)
    return re.compile(rf'<row r="{n}"(?: [^>]*)?/>|<row r="{n}"(?: [^>]*)?>.*?</row>', re.DOTALL)


def find_row_span(xml_text: str, row_number: int) -> Optional[tuple[int, int, str]]:
    m = _row_pattern(row_number).search(xml_text)
    if not m:
        return None
    return m.start(), m.end(), m.group(0)


def _cell_pattern(ref: str) -> re.Pattern:
    return re.compile(rf'<c r="{re.escape(ref)}"(?: [^>]*)?/>|<c r="{re.escape(ref)}"(?: [^>]*)?>.*?</c>', re.DOTALL)


def find_cell_span(xml_text: str, ref: str) -> Optional[tuple[int, int, str]]:
    """Busca la celda `ref` en TODO el texto (los refs son únicos en la hoja).
    Devuelve (inicio, fin, texto_crudo) o None si la celda no existe hoy
    (celda vacía sin nodo <c> -- convención confirmada por observación
    directa del archivo real, ver docs/XML_WRITER_PROTOTYPE.md sección 9)."""
    m = _cell_pattern(ref).search(xml_text)
    if not m:
        return None
    return m.start(), m.end(), m.group(0)


def parse_cell_raw(ref: str, raw: str) -> ParsedCell:
    t_m = re.search(r' t="([^"]*)"', raw[: raw.find(">") + 1] if ">" in raw else raw)
    s_m = re.search(r' s="([^"]*)"', raw[: raw.find(">") + 1] if ">" in raw else raw)
    f_m = re.search(r"<f([^>]*)>(.*?)</f>|<f([^>]*)/>", raw, re.DOTALL)
    # `<v ...>` puede traer atributos -- el archivo real usa
    # `<v xml:space="preserve">` cuando el valor cacheado tiene espacios
    # significativos ("Falta medidas, "). Un patrón `<v>` literal los leía
    # como celda VACÍA y perdía el texto (defecto real encontrado el
    # 2026-08-07 al sanear fórmulas compartidas). `<v/>` sigue sin coincidir,
    # que es lo correcto: es una celda sin valor.
    v_m = re.search(r"<v[^>]*>(.*?)</v>", raw, re.DOTALL)
    is_m = re.search(r"<is>.*?<t[^>]*>(.*?)</t>.*?</is>", raw, re.DOTALL)

    formula_attrs: dict = {}
    formula_text: Optional[str] = None
    if f_m:
        attrs_str = f_m.group(1) if f_m.group(1) is not None else (f_m.group(3) or "")
        for am in re.finditer(r'(\w+)="([^"]*)"', attrs_str):
            formula_attrs[am.group(1)] = am.group(2)
        if f_m.group(2) is not None:
            formula_text = _xml_unescape(f_m.group(2))

    return ParsedCell(
        ref=ref,
        t=(t_m.group(1) if t_m else None),
        s=(s_m.group(1) if s_m else None),
        formula=formula_text,
        formula_attrs=formula_attrs,
        value=(_xml_unescape(v_m.group(1)) if v_m else None),
        inline_text=(_xml_unescape(is_m.group(1)) if is_m else None),
        raw=raw,
    )


def get_cell(xml_text: str, ref: str) -> Optional[ParsedCell]:
    span = find_cell_span(xml_text, ref)
    if span is None:
        return None
    _, _, raw = span
    return parse_cell_raw(ref, raw)


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _xml_unescape(text: str) -> str:
    return (
        text.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
    )


_CLEAN_INT_RE = re.compile(r"^-?\d+$")


def looks_like_clean_integer(value: str) -> bool:
    """Un entero se puede representar como t="n" sin perder nada SOLO si su
    representación de texto no depende de formato (sin ceros a la izquierda
    salvo '0', sin signos redundantes). Ver política de tipos en
    docs/XML_WRITER_PROTOTYPE.md sección 7."""
    if not _CLEAN_INT_RE.match(value):
        return False
    if value == "-0":
        return False  # "-0" numérico se mostraría como "0", perdería el signo
    unsigned = value[1:] if value.startswith("-") else value
    return unsigned == "0" or not unsigned.startswith("0")


def build_value_cell_xml(ref: str, style: Optional[str], value: Optional[str], force_text: bool = False) -> str:
    """Construye el XML de una celda NO calculada (sin fórmula) a partir de
    un valor lógico. Política de tipos (ver docs/XML_WRITER_PROTOTYPE.md
    sección 7): vacío -> celda autocontenida sin valor (misma convención que
    12,987 celdas ya existentes en el archivo real, ver investigación de
    Fase 1); entero "limpio" y `force_text=False` -> numérico; cualquier
    otro texto -> `inlineStr` (nunca se toca sharedStrings.xml, decisión
    documentada en shared_strings.py)."""
    s_attr = f' s="{style}"' if style is not None else ""
    if value is None or str(value).strip() == "":
        return f'<c r="{ref}"{s_attr}/>'
    text = str(value)
    if not force_text and looks_like_clean_integer(text):
        return f'<c r="{ref}"{s_attr}><v>{text}</v></c>'
    escaped = _xml_escape(text)
    return f'<c r="{ref}"{s_attr} t="inlineStr"><is><t xml:space="preserve">{escaped}</t></is></c>'


def build_empty_cell_xml(ref: str, style: Optional[str]) -> str:
    """CLEAR: celda autocontenida sin valor, conservando su estilo actual.
    Política elegida y su evidencia: docs/XML_WRITER_PROTOTYPE.md sección 9."""
    s_attr = f' s="{style}"' if style is not None else ""
    return f'<c r="{ref}"{s_attr}/>'




def _row_cell_refs_in_order(row_raw: str) -> list[str]:
    return re.findall(r'<c r="([A-Z]+\d+)"', row_raw)


def replace_or_insert_cell_in_row(row_raw: str, ref: str, new_cell_xml: str) -> str:
    """Sustituye la celda `ref` dentro del bloque de fila si ya existe;
    si no existe (celda antes vacía, sin nodo <c>), la inserta respetando
    el orden ascendente de columnas que exige el formato OOXML."""
    existing = _cell_pattern(ref).search(row_raw)
    if existing:
        return row_raw[: existing.start()] + new_cell_xml + row_raw[existing.end():]

    target_col = column_index_from_string(coordinate_from_string(ref)[0])
    refs_in_row = _row_cell_refs_in_order(row_raw)
    insert_before_ref = None
    for existing_ref in refs_in_row:
        col_letters = coordinate_from_string(existing_ref)[0]
        if column_index_from_string(col_letters) > target_col:
            insert_before_ref = existing_ref
            break

    if insert_before_ref is None:
        # Va al final de la fila, justo antes de </row> (o antes de />).
        if row_raw.rstrip().endswith("/>"):
            close_idx = row_raw.rindex("/>")
            # Convertir la fila autocontenida (sin celdas) en una fila con contenido.
            opening = row_raw[:close_idx].rstrip()
            if opening.endswith("/"):
                opening = opening[:-1]
            return f"{opening}>{new_cell_xml}</row>"
        close_idx = row_raw.rindex("</row>")
        return row_raw[:close_idx] + new_cell_xml + row_raw[close_idx:]

    marker = f'<c r="{insert_before_ref}"'
    idx = row_raw.index(marker)
    return row_raw[:idx] + new_cell_xml + row_raw[idx:]


def replace_row_span(xml_text: str, row_number: int, new_row_raw: str) -> str:
    span = find_row_span(xml_text, row_number)
    if span is None:
        raise WorksheetXmlError(f"No se encontró la fila {row_number} para reemplazar.")
    start, end, _ = span
    return xml_text[:start] + new_row_raw + xml_text[end:]


def get_max_row_number(xml_text: str) -> int:
    refs = re.findall(r'<row r="(\d+)"', xml_text)
    if not refs:
        raise WorksheetXmlError("No se encontraron filas <row> en la hoja.")
    return max(int(r) for r in refs)


def build_row_xml(row_number: int, cells_xml_in_col_order: list[str], row_style: Optional[str] = "10",
                   height: Optional[str] = "25.5") -> str:
    """Construye una fila nueva completa. `cells_xml_in_col_order` debe venir
    ya ordenado ascendentemente por columna (responsabilidad del llamador,
    ver xlsm_xml_writer.py, que arma las celdas recorriendo column_map en
    orden)."""
    last_col = max(
        (column_index_from_string(coordinate_from_string(re.search(r'r="([A-Z]+\d+)"', c).group(1))[0])
         for c in cells_xml_in_col_order),
        default=1,
    )
    attrs = f'r="{row_number}" spans="1:{last_col}"'
    if row_style is not None:
        attrs += f' s="{row_style}" customFormat="1"'
    if height is not None:
        attrs += f' ht="{height}" customHeight="1"'
    return f"<row {attrs}>{''.join(cells_xml_in_col_order)}</row>"


def append_row(xml_text: str, new_row_raw: str) -> str:
    start, end = get_sheet_data_span(xml_text)
    sheetdata_block = xml_text[start:end]
    close_idx = sheetdata_block.rindex("</sheetData>")
    new_block = sheetdata_block[:close_idx] + new_row_raw + sheetdata_block[close_idx:]
    return xml_text[:start] + new_block + xml_text[end:]
