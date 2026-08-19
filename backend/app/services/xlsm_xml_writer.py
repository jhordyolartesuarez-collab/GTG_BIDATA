"""Escritor XML quirúrgico de BD_PRODUCTOS (Etapa 4 -- PROTOTIPO).

Reemplaza, para las pruebas de esta etapa, el mecanismo de escritura
rechazado en la Etapa 3 (`openpyxl.load_workbook(...).save(...)`, ver
docs/ROUNDTRIP_XLSM.md). Este módulo NUNCA llama a `Workbook.save()`.

Diseño:
- `openpyxl` (read_only=True) es el ORÁCULO de solo lectura: se usa
  exclusivamente para obtener el mapeo de columnas (encabezados) y el
  máximo Nº ORDEN actual -- nunca para escribir.
- La escritura real ocurre por sustitución quirúrgica de texto en
  `xl/worksheets/sheet1.xml` (y, solo si se agregan filas, también en
  `xl/tables/table1.xml` y `xl/workbook.xml`) vía `app.utils.worksheet_xml`
  / `app.utils.table_xml`, y el paquete final se ensambla copiando byte a
  byte todo lo demás vía `app.utils.xlsx_package`.
- Reutiliza sin duplicar: `column_mapping`, `editable_columns`,
  `validation_service`, `avance_service`, `ft_web_service`,
  `vigente_service` (con una salvedad documentada, ver
  `_consultar_vigente_aislado`), y el constructor de producto sintético de
  `audit_service` (`_build_synthetic_product`).

NUNCA escribe sobre `source_path`; siempre produce un archivo NUEVO en
`output_path` (validado por `XmlWritePlan`, y de nuevo aquí contra
`allowed_output_dir`).
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import openpyxl

from app.core.config import Settings
from app.models.xml_write_plan import CellChange, RowAppend, WriteManifest, XmlWritePlan
from app.services import audit_service, vigente_service
from app.services.avance_service import calcular_avance_propuesto
from app.services.ft_web_service import calcular_ft_web_propuesto
from app.services.integrity_service import compute_sha256
from app.services.validation_service import validar_producto
from app.utils import shared_strings, table_xml, worksheet_xml, xlsx_package
from app.utils.column_mapping import ColumnMap, build_column_map
from app.utils.editable_columns import CALCULATED_LOGICAL_NAMES, build_logical_to_header

SHEET_NAME = "BD_PRODUCTOS"


class XmlWriterError(RuntimeError):
    """Error de dominio del escritor XML. Mensaje siempre en español."""


@dataclass
class RowOutcome:
    row_number: Optional[int]
    modelo: Optional[str]
    sku: Optional[str]
    estado: str  # APLICADO / BLOQUEADO
    errores: list[str]


@dataclass
class WriteResult:
    manifest: WriteManifest
    rows_blocked_detail: list[RowOutcome]


# --------------------------------------------------------------------------
# Resolución del paquete (sección 8 del encargo) -- por relaciones, nunca
# asumiendo "sheet1.xml" por convención.
# --------------------------------------------------------------------------

def resolve_bd_productos_sheet_path(zf: zipfile.ZipFile) -> str:
    import xml.etree.ElementTree as ET

    NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
    rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rid_to_target = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root.findall("pr:Relationship", NS)}
    for sheet_el in wb_root.find("main:sheets", NS):
        if sheet_el.attrib.get("name") != SHEET_NAME:
            continue
        rid = sheet_el.attrib.get("{%s}id" % NS["r"])
        target = rid_to_target.get(rid, "")
        if target.startswith("/"):
            return target.lstrip("/")
        if target.startswith("xl/"):
            return target
        return "xl/" + target
    raise XmlWriterError(f"No se encontró la hoja '{SHEET_NAME}' en xl/workbook.xml (por relación, no por nombre de archivo).")


def resolve_table_path_for_sheet(zf: zipfile.ZipFile, sheet_path: str) -> str:
    sheet_filename = sheet_path.rsplit("/", 1)[-1]
    rels_path = f"xl/worksheets/_rels/{sheet_filename}.rels"
    if rels_path not in zf.namelist():
        raise XmlWriterError(f"La hoja '{sheet_path}' no tiene archivo de relaciones ('{rels_path}').")
    import xml.etree.ElementTree as ET
    NS = {"pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
    rels_root = ET.fromstring(zf.read(rels_path))
    for rel in rels_root.findall("pr:Relationship", NS):
        if rel.attrib.get("Type", "").endswith("/table"):
            target = rel.attrib["Target"]
            return target.replace("../", "xl/") if target.startswith("../") else target
    raise XmlWriterError(f"La hoja '{sheet_path}' no tiene una relación de tipo 'table'.")


# --------------------------------------------------------------------------
# Lectura de solo consulta (oráculo openpyxl) -- NUNCA se usa para escribir.
# --------------------------------------------------------------------------

@dataclass
class SourceIndex:
    headers: list
    max_norden: int
    index_modelo: dict[str, int]   # Modelo normalizado -> número de fila real (1-indexado, incluye encabezado)
    index_sku: dict[str, int]       # Sku normalizado -> número de fila real


def _read_source_index(source_path: Path, norden_header_candidates: tuple[str, ...]) -> SourceIndex:
    """Única pasada de solo lectura (oráculo openpyxl) para: encabezados
    (-> ColumnMap), máximo Nº ORDEN actual, e índices Modelo/Sku -> fila
    (para poder rechazar EXISTENTE/CONFLICTIVO al agregar filas, sección 11
    del encargo, reutilizando `hybrid_service.classify_entry` sin
    duplicar su lógica -- ver `_prepare_row_for_append`)."""
    from app.utils.normalization import normalize_modelo, normalize_sku

    wb = openpyxl.load_workbook(source_path, read_only=True, data_only=True)
    try:
        if SHEET_NAME not in wb.sheetnames:
            raise XmlWriterError(f"'{source_path}' no contiene la hoja '{SHEET_NAME}'.")
        ws = wb[SHEET_NAME]
        rows_iter = ws.iter_rows(values_only=True)
        headers = list(next(rows_iter, ()) or ())
        header_by_text = {str(h).strip(): i for i, h in enumerate(headers) if h is not None}
        norden_idx = next((header_by_text[c] for c in norden_header_candidates if c in header_by_text), None)
        if norden_idx is None:
            raise XmlWriterError(f"No se encontró la columna Nº ORDEN (se buscó: {norden_header_candidates}).")
        modelo_idx = header_by_text.get("Modelo")
        sku_idx = header_by_text.get("Sku", header_by_text.get("SKU"))
        if modelo_idx is None or sku_idx is None:
            raise XmlWriterError("No se encontraron las columnas 'Modelo'/'Sku'.")

        maximo = 0
        index_modelo: dict[str, int] = {}
        index_sku: dict[str, int] = {}
        row_number = 1
        for row in rows_iter:
            row_number += 1
            v_norden = row[norden_idx] if norden_idx < len(row) else None
            if isinstance(v_norden, (int, float)):
                maximo = max(maximo, int(v_norden))
            modelo_val = row[modelo_idx] if modelo_idx < len(row) else None
            sku_val = row[sku_idx] if sku_idx < len(row) else None
            if modelo_val not in (None, ""):
                index_modelo[normalize_modelo(modelo_val).normalized] = row_number
            if sku_val not in (None, ""):
                index_sku[normalize_sku(sku_val).normalized] = row_number
        return SourceIndex(headers=headers, max_norden=maximo, index_modelo=index_modelo, index_sku=index_sku)
    finally:
        wb.close()


def _consultar_vigente_aislado(zk_path: Path, modelo, excel_cache_ttl: int):
    """Consulta VIGENTE contra un `zk_path` arbitrario (real o fixture de
    prueba). Desde la Etapa 5, `vigente_service` cachea por RUTA RESUELTA
    (diccionario, no un único slot global) -- consultar una fixture ya NO
    contamina la caché del ZK real ni la de ninguna otra fuente concurrente,
    así que ya no hace falta invalidar nada al terminar (a diferencia del
    diseño de la Etapa 4, ver docs/XML_WRITER_PROTOTYPE.md sección 20,
    resuelto en docs/SAFE_SAVE_PIPELINE.md sección 16)."""
    fixture_settings = Settings(
        EXCEL_PATH=zk_path,  # no se usa para VIGENTE, pero Settings lo exige; se pasa el mismo path como relleno válido
        ZK_PATH=zk_path,
        EXCEL_CACHE_TTL_SECONDS=excel_cache_ttl,
    )
    return vigente_service.consultar_vigente(fixture_settings, modelo)


# --------------------------------------------------------------------------
# Validación del plan contra el ColumnMap real (rechazos, sección 11)
# --------------------------------------------------------------------------

def _validate_change_against_columns(change: CellChange, column_map: ColumnMap, logical_to_header: dict[str, str]) -> None:
    if change.column_header not in logical_to_header.values():
        raise XmlWriterError(f"Columna desconocida en el plan: '{change.column_header}'.")


# --------------------------------------------------------------------------
# Orquestador principal
# --------------------------------------------------------------------------

def write_plan(plan: XmlWritePlan, *, allowed_output_dir: Path, zk_path: Path,
                excel_cache_ttl: int = 300, test_id: str = "sin_id") -> WriteResult:
    t_start = datetime.now()

    # 1. Origen: existe, es .xlsm, hash coincide con lo esperado por el plan.
    if not plan.source_path.exists():
        raise XmlWriterError(f"El origen no existe: '{plan.source_path}'.")
    if plan.source_path.suffix.lower() != ".xlsm":
        raise XmlWriterError(f"El origen no es .xlsm: '{plan.source_path}'.")
    actual_hash = compute_sha256(plan.source_path)
    if actual_hash != plan.source_hash_expected:
        raise XmlWriterError(
            f"El hash del origen no coincide con el esperado por el plan "
            f"(esperado={plan.source_hash_expected[:16]}..., actual={actual_hash[:16]}...). "
            "El archivo cambió desde que se construyó el plan; operación rechazada."
        )

    # 2. Salida: nunca el origen, siempre dentro de allowed_output_dir, nunca sobrescribe.
    output_resolved = plan.output_path.resolve()
    allowed_resolved = allowed_output_dir.resolve()
    try:
        output_resolved.relative_to(allowed_resolved)
    except ValueError as exc:
        raise XmlWriterError(
            f"output_path ('{output_resolved}') está fuera del directorio permitido ('{allowed_resolved}')."
        ) from exc
    if output_resolved.exists():
        raise XmlWriterError(f"Ya existe un archivo en output_path: '{output_resolved}'. No se sobrescribe.")

    # 3. Column map real (oráculo openpyxl, solo lectura) + máximo Nº ORDEN
    #    actual + índices Modelo/Sku (para EXISTENTE/CONFLICTIVO en altas).
    from app.utils.column_mapping import CRITICAL_SINGLE_HEADERS
    norden_candidates = CRITICAL_SINGLE_HEADERS["norden"]
    source_index = _read_source_index(plan.source_path, norden_candidates)
    max_norden_actual = source_index.max_norden
    column_map = build_column_map(source_index.headers)
    logical_to_header = build_logical_to_header(column_map)

    for change in plan.changes:
        _validate_change_against_columns(change, column_map, logical_to_header)

    with zipfile.ZipFile(plan.source_path) as zf:
        sheet_path = resolve_bd_productos_sheet_path(zf)
        table_path = resolve_table_path_for_sheet(zf, sheet_path)
        sheet_xml = zf.read(sheet_path).decode("utf-8")
        table_xml_text = zf.read(table_path).decode("utf-8")
        shared = shared_strings.parse_shared_strings(plan.source_path)

    components_modified: set[str] = set()
    components_modified.add(sheet_path)

    rows_updated = 0
    cells_updated = 0
    cells_cleared = 0

    # 4. Cambios sobre filas existentes (UPDATE / CLEAR), agrupados por fila.
    changes_by_row: dict[int, list[CellChange]] = {}
    for ch in plan.changes:
        changes_by_row.setdefault(ch.row_number, []).append(ch)

    for row_number, row_changes in changes_by_row.items():
        row_span = worksheet_xml.find_row_span(sheet_xml, row_number)
        if row_span is None:
            raise XmlWriterError(f"La fila {row_number} no existe en la hoja -- no se puede actualizar.")

        user_changes = [c for c in row_changes if c.source == "USER"]
        touched_columns_logical: set[str] = set()

        for ch in user_changes:
            existing = worksheet_xml.get_cell(sheet_xml, ch.column_letter + str(row_number))
            current_text = shared_strings.resolve_cell_text(
                existing.t if existing else None,
                existing.value if existing else None,
                existing.inline_text if existing else None,
                shared,
            )
            current_norm = (current_text or "").strip()
            expected_norm = (ch.expected_old_value or "").strip()
            if current_norm != expected_norm:
                raise XmlWriterError(
                    f"Valor actual de {ch.column_letter}{row_number} ('{current_norm}') no coincide con "
                    f"expected_old_value ('{expected_norm}') -- el plan está desactualizado respecto al archivo."
                )

            ref = f"{ch.column_letter}{row_number}"
            style = existing.s if existing else None
            if ch.change_type == "CLEAR":
                new_cell = worksheet_xml.build_empty_cell_xml(ref, style)
                cells_cleared += 1
            elif ch.change_type == "UPDATE":
                force_text = logical_column_is_identifier(ch.column_header)
                new_cell = worksheet_xml.build_value_cell_xml(ref, style, ch.new_value, force_text=force_text)
                cells_updated += 1
            else:
                raise XmlWriterError(f"change_type '{ch.change_type}' no soportado sobre fila existente.")

            sheet_xml = _set_cell_global(sheet_xml, row_number, ref, new_cell, shared)
            touched_columns_logical.add(_header_to_logical(ch.column_header, logical_to_header))

        if touched_columns_logical:
            sheet_xml = _recompute_calculated_cells_for_row(
                sheet_xml, row_number, column_map, shared, zk_path, excel_cache_ttl,
            )
            rows_updated += 1

    # 5. Filas nuevas (APPEND), con validación previa por fila (bloqueo NO
    #    detiene el resto del lote -- sección 20 del encargo, lote mixto).
    rows_blocked_detail: list[RowOutcome] = []
    rows_added = 0
    next_row = worksheet_xml.get_max_row_number(sheet_xml) + 1
    next_norden = max_norden_actual + 1
    appended_rows_xml: list[str] = []
    seen_in_batch: dict[tuple[str, str], int] = {}

    for row_append in plan.rows_to_append:
        outcome, values, product_and_vigente = _prepare_row_for_append(
            row_append, column_map, zk_path, excel_cache_ttl, next_row,
            source_index.index_modelo, source_index.index_sku, seen_in_batch,
        )
        if outcome.estado == "BLOQUEADO":
            rows_blocked_detail.append(outcome)
            continue
        appended_rows_xml.append(_finalize_row_xml(values, next_row, next_norden, column_map, product_and_vigente))
        rows_added += 1
        next_row += 1
        next_norden += 1

    if appended_rows_xml:
        old_max_row = worksheet_xml.get_max_row_number(sheet_xml)
        for row_xml in appended_rows_xml:
            sheet_xml = worksheet_xml.append_row(sheet_xml, row_xml)
        new_max_row = old_max_row + len(appended_rows_xml)

        old_dimension = worksheet_xml.get_dimension(sheet_xml)
        new_dimension = re.sub(r":([A-Z]+)\d+$", rf":\g<1>{new_max_row}", old_dimension)
        sheet_xml = worksheet_xml.update_dimension(sheet_xml, new_dimension)

        old_table_ref = table_xml.get_table_ref(table_xml_text)
        new_table_ref = re.sub(r":([A-Z]+)\d+$", rf":\g<1>{new_max_row}", old_table_ref)
        table_xml_text = table_xml.update_table_range(table_xml_text, old_table_ref, new_table_ref)
        components_modified.add(table_path)

        with zipfile.ZipFile(plan.source_path) as zf:
            workbook_xml_text = zf.read("xl/workbook.xml").decode("utf-8")
        last_col_letters = re.match(r"[A-Z]+", new_table_ref.split(":")[1]).group(0)
        bd_range_new = f"$A$1:${last_col_letters}${new_max_row}"
        workbook_xml_text = table_xml.update_bd_productos_filter_database(workbook_xml_text, bd_range_new)
        components_modified.add("xl/workbook.xml")

    # 6. Ensamblar el paquete de salida (preservación binaria de todo lo demás).
    replacements = {sheet_path: sheet_xml.encode("utf-8")}
    removals: set[str] = set()
    if appended_rows_xml:
        replacements[table_path] = table_xml_text.encode("utf-8")
        replacements["xl/workbook.xml"] = workbook_xml_text.encode("utf-8")
        removals.add("xl/calcChain.xml")  # ver docs/XML_WRITER_PROTOTYPE.md sección 14

    allowed_output_dir.mkdir(parents=True, exist_ok=True)
    # `ajustadas` son las entradas que el ensamblador tocó para mantener la
    # coherencia OPC al eliminar partes (Overrides y Relationships colgantes).
    # Cuentan como modificadas en el manifiesto, no como intactas.
    ajustadas = xlsx_package.build_package_with_replacements(
        plan.source_path, output_resolved, replacements, removals
    )
    components_modified |= ajustadas

    output_hash = compute_sha256(output_resolved)
    with zipfile.ZipFile(plan.source_path) as zf:
        total_entries_source = len(zf.namelist())
    components_unchanged = total_entries_source - len(components_modified | removals)

    manifest = WriteManifest(
        test_id=test_id,
        operation_id=plan.operation_id,
        timestamp=t_start.isoformat(),
        source_path=str(plan.source_path),
        source_hash=actual_hash,
        output_path=str(output_resolved),
        output_hash=output_hash,
        mode=plan.mode,
        rows_updated=rows_updated,
        rows_added=rows_added,
        rows_blocked=len(rows_blocked_detail),
        cells_updated=cells_updated,
        cells_cleared=cells_cleared,
        components_modified=sorted(components_modified | removals),
        components_unchanged=components_unchanged,
        table_updated=bool(appended_rows_xml),
        validation_result="OK",
        classification="PASS",
    )
    return WriteResult(manifest=manifest, rows_blocked_detail=rows_blocked_detail)


# --------------------------------------------------------------------------
# Helpers internos
# --------------------------------------------------------------------------

_IDENTIFIER_LOGICAL_NAMES = {"modelo", "sku", "codigo_familia", "codigo_subfamilia", "orden"}


def logical_column_is_identifier(column_header: str) -> bool:
    """Modelo/Sku/CODIGO FAMILIA/CODIGO SUB-FAMILIA/ORDEN siempre se
    escriben como texto (inlineStr), nunca como numérico, aunque el valor
    parezca un entero limpio -- para no arriesgar ceros iniciales, guiones o
    espacios significativos (instrucción explícita, sección 12)."""
    header_upper = column_header.strip().upper()
    return header_upper in {"MODELO", "SKU", "CODIGO FAMILIA", "CODIGO SUB-FAMILIA", "ORDEN"}


def _header_to_logical(header: str, logical_to_header: dict[str, str]) -> str:
    for logical, h in logical_to_header.items():
        if h == header:
            return logical
    raise XmlWriterError(f"No se pudo resolver el nombre lógico de '{header}'.")


def _dissolve_shared_group(sheet_xml: str, si: str, shared: list[str]) -> tuple[str, int]:
    """Materializa las celdas SEGUIDORAS de un grupo de fórmula compartida.

    Una fórmula compartida vive en DOS clases de celda: la MAESTRA, que lleva
    el texto de la fórmula más `ref` (el rango que cubre) y `si` (el índice del
    grupo), y las SEGUIDORAS, que solo llevan `<f t="shared" si="N"/>` -- sin
    texto: lo toman de la maestra.

    Si se reescribe la maestra sin reparar el grupo, las seguidoras quedan
    apuntando a una fórmula que ya no existe y **Excel pide reparar el archivo
    al abrirlo**, descartando esas fórmulas por su cuenta ("Registros quitados:
    Fórmula compartida de /xl/worksheets/sheet1.xml"). Defecto real detectado
    el 2026-08-07 en el XLSM productivo: los dos primeros commits reescribieron
    CJ2/CL2 -- maestras de `CJ2:CJ65`/`CL2:CL65` -- y dejaron 122 seguidoras
    huérfanas.

    Esta función deja cada seguidora como una celda autocontenida con su VALOR
    CACHEADO actual y sin fórmula. No cambia ningún valor visible, y va en la
    misma dirección ya confirmada por el usuario para CJ/CK/CL (calculadas por
    la aplicación y almacenadas como valor de texto, ver `docs/REGLAS_NEGOCIO.md`
    sección 18): lo único que se adelanta es el momento en que esas filas dejan
    de llevar la fórmula legacy. La alternativa -- promover una seguidora a
    maestra -- exigiría traducir las referencias relativas de la fórmula a otra
    fila, un traductor nuevo cuyo error sería silencioso sobre 7.571 filas.
    """
    # Solo SEGUIDORAS: el lookahead descarta cualquier <f> que traiga `ref=`,
    # que es siempre la maestra.
    patron = re.compile(r'<f\b(?![^>]*\bref=)[^>]*\bsi="' + re.escape(si) + r'"[^>]*(?:/>|></f>)')
    reemplazos: list[tuple[int, int, str]] = []
    for m in patron.finditer(sheet_xml):
        inicio = sheet_xml.rfind("<c ", 0, m.start())
        fin = sheet_xml.find("</c>", m.end())
        if inicio == -1 or fin == -1:
            continue
        fin += len("</c>")
        raw = sheet_xml[inicio:fin]
        ref_m = re.match(r'<c\b[^>]*\br="([A-Z]+\d+)"', raw)
        if not ref_m:
            continue
        celda = worksheet_xml.parse_cell_raw(ref_m.group(1), raw)
        texto = shared_strings.resolve_cell_text(celda.t, celda.value, celda.inline_text, shared)
        reemplazos.append((
            inicio, fin,
            # `force_text` solo cuando la celda ya era textual: así un resultado
            # numérico no se convierte en texto ni al revés.
            worksheet_xml.build_value_cell_xml(ref_m.group(1), celda.s, texto, force_text=celda.t is not None),
        ))
    for inicio, fin, nueva in reversed(reemplazos):
        sheet_xml = sheet_xml[:inicio] + nueva + sheet_xml[fin:]
    return sheet_xml, len(reemplazos)


def find_orphan_shared_groups(sheet_xml: str) -> dict[str, int]:
    """`si` -> nº de celdas seguidoras, para los grupos cuya celda MAESTRA ya
    no existe. Solo lectura: sirve tanto de diagnóstico como de entrada de
    `heal_orphan_shared_formulas`."""
    con_maestra = {
        m.group(1)
        for m in re.finditer(r'<f\b(?=[^>]*\bref=)[^>]*\bsi="(\d+)"', sheet_xml)
    }
    huerfanos: dict[str, int] = {}
    for m in re.finditer(r'<f\b(?![^>]*\bref=)[^>]*\bsi="(\d+)"', sheet_xml):
        si = m.group(1)
        if si not in con_maestra:
            huerfanos[si] = huerfanos.get(si, 0) + 1
    return huerfanos


def heal_orphan_shared_formulas(sheet_xml: str, shared: list[str]) -> tuple[str, int]:
    """Sanea los grupos de fórmula compartida que ya quedaron sin maestra,
    materializando sus seguidoras con el valor cacheado que ya tenían.

    La corrección de `_set_cell_global` evita CREAR grupos rotos, pero no
    arregla los que un guardado anterior ya dejó en el archivo. Esta función
    es la contraparte curativa, y es deliberadamente una operación aparte:
    toca celdas que el usuario no pidió cambiar (aunque sin alterar ningún
    valor visible), así que quien la invoque debe hacerlo a propósito.
    """
    total = 0
    for si in find_orphan_shared_groups(sheet_xml):
        sheet_xml, n = _dissolve_shared_group(sheet_xml, si, shared)
        total += n
    return sheet_xml, total


def _set_cell_global(sheet_xml: str, row_number: int, ref: str, new_cell_xml: str,
                       shared: Optional[list[str]] = None) -> str:
    span = worksheet_xml.find_cell_span(sheet_xml, ref)
    if span is not None:
        start, end, raw = span
        atributos = worksheet_xml.parse_cell_raw(ref, raw).formula_attrs
        es_maestra = atributos.get("t") == "shared" and "ref" in atributos and "si" in atributos
        if es_maestra and shared is not None:
            sheet_xml, _ = _dissolve_shared_group(sheet_xml, atributos["si"], shared)
            # Disolver el grupo mueve el resto del texto: hay que relocalizar.
            start, end, _ = worksheet_xml.find_cell_span(sheet_xml, ref)
        return sheet_xml[:start] + new_cell_xml + sheet_xml[end:]
    row_start, row_end, row_raw = worksheet_xml.find_row_span(sheet_xml, row_number)
    new_row_raw = worksheet_xml.replace_or_insert_cell_in_row(row_raw, ref, new_cell_xml)
    return sheet_xml[:row_start] + new_row_raw + sheet_xml[row_end:]


def _build_product_from_row_cells(sheet_xml: str, row_number: int, column_map: ColumnMap, shared: list[str]):
    """Reconstruye un `Product` EN MEMORIA a partir del estado ACTUAL de la
    fila en el XML (después de aplicar los cambios de usuario), para poder
    reutilizar avance_service/ft_web_service/validation_service sin
    duplicar su lógica. Reutiliza el mismo shape que
    `audit_service._build_synthetic_product`."""
    from openpyxl.utils import get_column_letter

    def cell_text(col_idx: int) -> Optional[str]:
        ref = f"{get_column_letter(col_idx)}{row_number}"
        cell = worksheet_xml.get_cell(sheet_xml, ref)
        if cell is None:
            return None
        return shared_strings.resolve_cell_text(cell.t, cell.value, cell.inline_text, shared)

    row_dict: dict[str, Optional[str]] = {}
    for logical, col in column_map.single.items():
        row_dict[logical] = cell_text(col)
    for pair in column_map.campo_valor_pairs:
        row_dict[f"campo{pair.numero}"] = cell_text(pair.campo_col)
        row_dict[f"valor{pair.numero}"] = cell_text(pair.valor_col)
    for cp in column_map.carac_pairs:
        row_dict[f"carac{cp.numero}"] = cell_text(cp.carac_col)
        if cp.valor_col:
            row_dict[f"valorpunto{cp.numero}"] = cell_text(cp.valor_col)

    return audit_service._build_synthetic_product(row_dict)  # reutiliza, no duplica


def _column_style(sheet_xml: str, col_letter: str) -> Optional[str]:
    """Estilo PREDOMINANTE de una columna en sus filas de datos.

    Sirve para crear una celda calculada ausente con el formato de su columna
    en vez de dejarla con el formato por defecto.

    Se usa el más frecuente, no el primero, y se excluye la fila 1: medido
    sobre el libro productivo, estas columnas NO son uniformes -- CJ tiene
    s="10" en 7.473 celdas pero también 29 (21), 24 (11), 22 (4) y 27 (2), y
    la PRIMERA celda en orden de documento es la del encabezado, con un
    estilo (s="5") que no representa a la columna. Tomar la primera producía
    una celda con formato de encabezado.

    Si ninguna celda declara estilo devuelve None: una celda sin `s` es
    válida y es justo lo que la aplicación ya escribe cuando el valor queda
    vacío."""
    from collections import Counter

    estilos: Counter[str] = Counter()
    for m in re.finditer(rf'<c r="{col_letter}(\d+)"([^>]*)', sheet_xml):
        if m.group(1) == "1":  # fila de encabezado: nunca representa a la columna
            continue
        atributo = re.search(r'\bs="([^"]+)"', m.group(2))
        if atributo:
            estilos[atributo.group(1)] += 1
    return estilos.most_common(1)[0][0] if estilos else None


def _recompute_calculated_cells_for_row(sheet_xml: str, row_number: int, column_map: ColumnMap,
                                          shared: list[str], zk_path: Path, excel_cache_ttl: int) -> str:
    """Decisión confirmada por el usuario (2026-08-04, tras el prototipo de
    Etapa 4): AVANCE/VIGENTE/FT.WEB migran a ser columnas CALCULADAS POR LA
    APLICACIÓN y almacenadas como VALOR DE TEXTO -- ya no dependen de
    fórmula ni de caché de fórmula. Para cada fila tocada (editada o
    agregada), CJ/CK/CL se REEMPLAZAN por completo (se elimina cualquier
    <f> que tuvieran) por una celda de valor puro. Las filas NO tocadas
    conservan sus fórmulas actuales sin cambios (transición controlada,
    la migración global de CJ:CL para las ~7,571 filas restantes es una
    etapa futura independiente, auditable y reversible -- no se ejecuta
    aquí)."""
    product = _build_product_from_row_cells(sheet_xml, row_number, column_map, shared)

    avance_preview = calcular_avance_propuesto(product)
    ft_web_preview = calcular_ft_web_propuesto(product, avance_preview.avance_propuesto)

    vigente_result = _consultar_vigente_aislado(zk_path, product.modelo, excel_cache_ttl)
    if vigente_result.estado in ("NO_ENCONTRADO", "ERROR_FUENTE", "AMBIGUO"):
        raise XmlWriterError(
            f"No se pudo determinar VIGENTE para el Modelo '{product.modelo}' (fila {row_number}, "
            f"estado: {vigente_result.estado}) -- la operación se bloquea, según regla confirmada."
        )

    valores_por_columna = {
        "CJ": avance_preview.avance_propuesto,
        "CK": vigente_result.estado_original,
        "CL": ft_web_preview.ft_web_propuesto,
    }
    for col_letter, new_value in valores_por_columna.items():
        ref = f"{col_letter}{row_number}"
        cell = worksheet_xml.get_cell(sheet_xml, ref)
        if cell is None:
            # Una celda calculada AUSENTE no es motivo para abortar: se crea.
            #
            # Antes esto lanzaba XmlWriterError ("inesperado en una fila real
            # de BD_PRODUCTOS"). Defecto real encontrado el 2026-08-13: el
            # XLSM PRODUCTIVO tiene 47 filas sin celda CJ (filas 3-33, 53, 60,
            # 62-65, 3400, 5908-5909, 6122 y 7573-7578), así que guardar esos
            # 47 productos fallaba siempre. El XLSM local, nunca escrito por
            # la aplicación, tiene 0 -- es decir, las perdió la propia app.
            #
            # Origen: en el libro original esas celdas eran SEGUIDORAS de
            # fórmula compartida SIN valor cacheado (AVANCE vacío), de la
            # forma `<c r="CJ5" s="10" t="str"><f t="shared" si="0"/>`. El
            # saneo de grupos huérfanos las materializó "con su valor cacheado
            # actual" y, al no haber ninguno, la celda desapareció entera.
            #
            # Omitir la celda es válido en OOXML (equivale a celda vacía), así
            # que el archivo nunca estuvo corrupto: el defecto era suponer que
            # siempre existiría. `_set_cell_global` ya sabe insertarla en su
            # posición correcta dentro de la fila (replace_or_insert_cell_in_row).
            estilo = _column_style(sheet_xml, col_letter)
        else:
            estilo = cell.s
        new_cell_xml = worksheet_xml.build_value_cell_xml(ref, estilo, new_value)
        # `shared` es obligatorio aquí: CJ/CL son justamente las columnas donde
        # viven las fórmulas compartidas del libro, así que este es el camino
        # que rompía los grupos antes de la corrección del 2026-08-07.
        sheet_xml = _set_cell_global(sheet_xml, row_number, ref, new_cell_xml, shared)
    return sheet_xml


def _prepare_row_for_append(row_append: RowAppend, column_map: ColumnMap, zk_path: Path,
                              excel_cache_ttl: int, row_number: int,
                              index_modelo: dict[str, int], index_sku: dict[str, int],
                              seen_in_batch: dict[tuple[str, str], int]):
    import types

    from app.services import hybrid_service
    from app.utils.normalization import normalize_modelo, normalize_sku

    for calc_name in CALCULATED_LOGICAL_NAMES:
        row_append.values.pop(calc_name, None)  # nunca se aceptan del usuario (regla ya confirmada, Etapa 3)

    product = audit_service._build_synthetic_product(row_append.values)  # reutiliza, no duplica
    modelo = None if product.modelo is None else str(product.modelo)
    sku = None if product.sku is None else str(product.sku)

    # Reutiliza hybrid_service.classify_entry sin duplicar su lógica --
    # solo lee cache.index_modelo/cache.index_sku (duck typing, no requiere
    # un BDProductosCache completo del backend en vivo).
    fake_cache = types.SimpleNamespace(index_modelo=index_modelo, index_sku=index_sku)
    clasificacion, _pos = hybrid_service.classify_entry(fake_cache, product.modelo, product.sku, seen_in_batch)
    if clasificacion != "NUEVO":
        mensajes = {
            "INVALIDO": "Modelo y SKU son obligatorios.",
            "EXISTENTE": f"El Modelo '{modelo}' y SKU '{sku}' ya existen como un producto EXISTENTE; usa modo EDIT, no ADD.",
            "CONFLICTIVO": f"El Modelo '{modelo}' y el SKU '{sku}' no corresponden al mismo producto existente (conflicto).",
            "DUPLICADO_EN_CARGA": f"El Modelo '{modelo}' + SKU '{sku}' ya aparecieron antes en este mismo lote.",
        }
        return RowOutcome(None, modelo, sku, "BLOQUEADO", [mensajes[clasificacion]]), None, None
    if modelo and sku:
        seen_in_batch[(normalize_modelo(modelo).normalized, normalize_sku(sku).normalized)] = row_number

    validation = validar_producto(product)
    errores = [i.mensaje for i in validation.issues if i.bloqueante]
    if errores:
        return RowOutcome(None, modelo, sku, "BLOQUEADO", errores), None, None

    vigente_result = _consultar_vigente_aislado(zk_path, product.modelo, excel_cache_ttl)
    if vigente_result.estado in ("NO_ENCONTRADO", "ERROR_FUENTE", "AMBIGUO"):
        return RowOutcome(
            None, modelo, sku, "BLOQUEADO",
            [f"No se pudo determinar VIGENTE para el Modelo '{modelo}' (estado: {vigente_result.estado})."],
        ), None, None

    return RowOutcome(row_number, modelo, sku, "APLICADO", []), row_append.values, (product, vigente_result)


def _finalize_row_xml(values: dict, row_number: int, norden: int, column_map: ColumnMap, product_and_vigente) -> str:
    from openpyxl.utils import get_column_letter

    from app.utils.editable_columns import SINGLE_EDITABLE_LOGICAL_NAMES

    product, vigente_result = product_and_vigente
    avance_preview = calcular_avance_propuesto(product)
    ft_web_preview = calcular_ft_web_propuesto(product, avance_preview.avance_propuesto)

    cells: list[tuple[int, str]] = []

    # Solo las columnas SIMPLES EDITABLES (excluye Nº ORDEN/AVANCE/VIGENTE/FT.WEB,
    # que se calculan y se agregan explícitamente más abajo -- iterar
    # column_map.single completo duplicaría esas 4 columnas en la fila).
    for logical in SINGLE_EDITABLE_LOGICAL_NAMES:
        col = column_map.col(logical)
        force_text = logical in _IDENTIFIER_LOGICAL_NAMES
        ref = f"{get_column_letter(col)}{row_number}"
        cells.append((col, worksheet_xml.build_value_cell_xml(ref, "10", values.get(logical), force_text=force_text)))
    for pair in column_map.campo_valor_pairs:
        cells.append((pair.campo_col, worksheet_xml.build_value_cell_xml(
            f"{get_column_letter(pair.campo_col)}{row_number}", "10", values.get(f"campo{pair.numero}"))))
        cells.append((pair.valor_col, worksheet_xml.build_value_cell_xml(
            f"{get_column_letter(pair.valor_col)}{row_number}", "10", values.get(f"valor{pair.numero}"))))
    for cp in column_map.carac_pairs:
        cells.append((cp.carac_col, worksheet_xml.build_value_cell_xml(
            f"{get_column_letter(cp.carac_col)}{row_number}", "10", values.get(f"carac{cp.numero}"))))
        if cp.valor_col:
            cells.append((cp.valor_col, worksheet_xml.build_value_cell_xml(
                f"{get_column_letter(cp.valor_col)}{row_number}", "10", values.get(f"valorpunto{cp.numero}"))))

    norden_col = column_map.col("norden")
    cells.append((norden_col, worksheet_xml.build_value_cell_xml(
        f"{get_column_letter(norden_col)}{row_number}", "10", str(norden))))

    # AVANCE/VIGENTE/FT.WEB: valor de texto puro calculado por la
    # aplicación, SIN fórmula (decisión confirmada por el usuario tras el
    # prototipo de Etapa 4 -- ver docs/XML_WRITER_PROTOTYPE.md sección 13).
    avance_col = column_map.col("avance")
    cells.append((avance_col, worksheet_xml.build_value_cell_xml(
        f"{get_column_letter(avance_col)}{row_number}", "10", avance_preview.avance_propuesto)))

    vigente_col = column_map.col("vigente")
    cells.append((vigente_col, worksheet_xml.build_value_cell_xml(
        f"{get_column_letter(vigente_col)}{row_number}", "10", vigente_result.estado_original)))

    ftweb_col = column_map.col("ftweb")
    cells.append((ftweb_col, worksheet_xml.build_value_cell_xml(
        f"{get_column_letter(ftweb_col)}{row_number}", "10", ft_web_preview.ft_web_propuesto)))

    cells.sort(key=lambda item: item[0])
    # Filtra celdas vacías autocontenidas (sin valor) para que la fila nueva
    # siga la misma convención observada en el archivo real: una columna sin
    # contenido para este producto no tiene nodo <c> (ver investigación de
    # Fase 1, docs/XML_WRITER_PROTOTYPE.md sección 5). Las celdas CALCULADAS
    # (CI/CJ/CK/CL) siempre se conservan aunque su valor sea vacío -- AVANCE
    # vacío ("sin pendientes") es un resultado válido y frecuente (4,785/7,571
    # filas reales), no debe perderse como si nunca se hubiera calculado.
    calculated_cols = {norden_col, avance_col, vigente_col, ftweb_col}
    final_cells_xml = []
    for col_idx, cell_xml in cells:
        is_empty_selfclosing = re.match(r'^<c r="[A-Z]+\d+" s="10"/>$', cell_xml) is not None
        if is_empty_selfclosing and col_idx not in calculated_cols:
            continue
        final_cells_xml.append(cell_xml)

    return worksheet_xml.build_row_xml(row_number, final_cells_xml, row_style="10", height="25.5")
