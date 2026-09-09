"""Migración GLOBAL de CJ/CK/CL (AVANCE / VIGENTE / FT. WEB) de fórmula
heredada a valor calculado por GTG.BIDATA.

Alcance y límites (fase 2026-08-24):

- Es una operación ADMINISTRATIVA global, no un lote de 7.622 ediciones: una
  sola pasada, una sola auditoría, un solo temporal, una sola verificación.
  Reutilizar el pipeline de `safe_save_service` fila a fila habría producido
  7.622 previews, 7.622 respaldos y 7.622 estados parciales posibles.
- NO reimplementa ninguna regla de negocio. CJ sale de `avance_service`, CK de
  `vigente_service` (consulta a ZK) y CL de `ft_web_service`, exactamente los
  mismos módulos que ya usa el escritor de una fila
  (`xlsm_xml_writer._recompute_calculated_cells_for_row`). Si esas reglas
  cambian, esta migración cambia con ellas sin tocar este archivo.
- NO replica la fórmula legacy. La fórmula de CJ del libro solo revisaba
  Campo1/Valor1; `avance_service` revisa las 31 parejas. Las diferencias que
  eso produce son MEJORAS INTENCIONALES de regla y la auditoría las reporta
  como tales, no como errores (ver `docs/GLOBAL_CJ_CK_CL_AUDIT.md`).
- NUNCA escribe sobre el origen. `create_candidate()` produce una copia
  candidata en una carpeta de evidencias LOCAL del proyecto y se detiene en
  READY_FOR_MANUAL_VALIDATION. El reemplazo productivo no vive en este módulo.

Estrategia de lectura/escritura: una sola pasada lineal sobre el texto de
`xl/worksheets/sheetN.xml` (14 MB, una sola línea). Buscar cada celda con
`worksheet_xml.find_cell_span` sobre el documento completo -- lo que hace el
escritor de UNA fila -- costaría aquí ~686.000 barridos de 14 MB. En su lugar
se recorren los bloques `<row>` una vez con `finditer` y las celdas se buscan
solo dentro del bloque de su propia fila.

Fórmulas compartidas: se comprueba explícitamente que ningún grupo `si` cruce
la frontera de CJ:CL antes de escribir. Medido sobre el productivo del
2026-08-24: 262 grupos, todos contenidos en una sola columna (CJ o CL), y cero
`<f>` fuera de CJ/CK/CL en toda la hoja -- migrar el rango elimina todas las
fórmulas del libro sin poder dejar seguidoras huérfanas. La comprobación se
mantiene igual porque el día que eso deje de ser cierto debe fallar, no
adivinar.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.services import audit_service, file_availability_service, integrity_service, vigente_service
from app.services.avance_service import calcular_avance_propuesto
from app.services.ft_web_service import calcular_ft_web_propuesto
from app.services.xlsm_xml_writer import (
    _column_style,
    resolve_bd_productos_sheet_path,
    resolve_table_path_for_sheet,
)
from app.utils import calc_chain, shared_strings, worksheet_xml, xlsx_package
from app.utils.column_mapping import ColumnMap, build_column_map
from app.utils.editable_columns import build_header_index

#: Las tres columnas que esta migración convierte a valor. CI (Nº ORDEN) NO
#: está aquí a propósito: se verifica que no cambie, nunca se escribe.
MIGRATED_LOGICAL = ("avance", "vigente", "ftweb")
PROTECTED_LOGICAL = ("norden",)

#: Subcarpeta LOCAL del proyecto donde vive la copia candidata. No es TEMP_DIR
#: (que vive en el recurso de red junto a los dos archivos oficiales, por el
#: requisito de rename intra-volumen del guardado real): una candidata que
#: todavía no está aprobada no debe compartir carpeta con producción.
CANDIDATE_SUBDIR = "migracion_cjckcl"
REPORT_SUBDIR = "global_calculated_columns_migration"

OPERATION_MODE = "GLOBAL_CALCULATED_COLUMNS_MIGRATION"

#: Versión de las reglas aplicadas. Se registra en el historial para que una
#: auditoría futura sepa con qué criterio se calculó cada valor.
RULES_VERSION = "2026-08-24.cjckcl.v1"

_ROW_RE = re.compile(r"<row\b[^>]*?(?:/>|>.*?</row>)", re.DOTALL)
_CELL_RE = re.compile(r"<c\b[^>]*?(?:/>|>.*?</c>)", re.DOTALL)
_REF_RE = re.compile(r'<c\b[^>]*?\br="([A-Z]+)(\d+)"')
_ROW_NUM_RE = re.compile(r'<row\b[^>]*?\br="(\d+)"')
_ROW_BODY_RE = re.compile(r"<row\b[^>]*?(?:/>|>(.*?)</row>)", re.DOTALL)
_ATTR_RE = re.compile(r'([\w:.\-]+)="([^"]*)"')


class GlobalMigrationError(DomainError):
    """Error de dominio de la migración global. Mensaje siempre en español.

    Hereda de `DomainError` para que `main.py` lo traduzca a una respuesta
    consistente: la API nunca debe devolver un traceback de Python (sección 31).
    """

    codigo = "MIGRACION_GLOBAL_RECHAZADA"
    status_code = 400


# --------------------------------------------------------------------------
# Layout: resolución dinámica de hoja, tabla, columnas y rango real
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class SheetLayout:
    sheet_path: str
    table_path: str
    table_ref: str
    table_name: str
    dimension: str
    column_map: ColumnMap
    first_data_row: int
    last_data_row: int
    #: nombre lógico -> letra de columna, resuelto por ENCABEZADO, nunca fijo.
    letters: dict[str, str]
    sheet_names: list[str]
    zip_entries: int

    @property
    def migrated_range(self) -> str:
        cols = [self.letters[n] for n in MIGRATED_LOGICAL]
        return f"{cols[0]}{self.first_data_row}:{cols[-1]}{self.last_data_row}"

    @property
    def total_products(self) -> int:
        return self.last_data_row - self.first_data_row + 1


def _column_letter(column_map: ColumnMap, logical: str) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(column_map.col(logical))


def resolve_layout(source_path: Path) -> SheetLayout:
    """Resuelve TODO por relaciones y encabezados: nunca 'sheet1.xml' por
    nombre, nunca 7623 codificado, nunca 'CJ' por letra fija."""
    with zipfile.ZipFile(source_path) as zf:
        names = zf.namelist()
        sheet_path = resolve_bd_productos_sheet_path(zf)
        table_path = resolve_table_path_for_sheet(zf, sheet_path)
        sheet_xml = zf.read(sheet_path).decode("utf-8")
        table_xml_text = zf.read(table_path).decode("utf-8")
        workbook_xml = zf.read("xl/workbook.xml").decode("utf-8")

    table_ref_m = re.search(r'ref="([^"]+)"', table_xml_text)
    table_name_m = re.search(r'<table[^>]*\bname="([^"]+)"', table_xml_text)
    if not table_ref_m or not table_name_m:
        raise GlobalMigrationError(
            "No se pudo leer el rango o el nombre de la tabla de productos en el paquete."
        )

    row_numbers = [int(m.group(1)) for m in _ROW_NUM_RE.finditer(sheet_xml)]
    if len(row_numbers) < 2:
        raise GlobalMigrationError("La hoja de productos no tiene filas de datos.")

    header_row = min(row_numbers)
    headers = _read_header_row(sheet_xml, header_row, source_path)
    column_map = build_column_map(headers)
    letters = {
        name: _column_letter(column_map, name)
        for name in (*MIGRATED_LOGICAL, *PROTECTED_LOGICAL, "modelo", "sku", "lnegocio")
    }

    return SheetLayout(
        sheet_path=sheet_path,
        table_path=table_path,
        table_ref=table_ref_m.group(1),
        table_name=table_name_m.group(1),
        dimension=worksheet_xml.get_dimension(sheet_xml),
        column_map=column_map,
        first_data_row=header_row + 1,
        last_data_row=max(row_numbers),
        letters=letters,
        sheet_names=re.findall(r'<sheet name="([^"]+)"', workbook_xml),
        zip_entries=len(names),
    )


def _read_header_row(sheet_xml: str, header_row: int, source_path: Path) -> list:
    """Encabezados reales de la fila 1, con sharedStrings resueltos."""
    shared = shared_strings.parse_shared_strings(source_path)
    span = worksheet_xml.find_row_span(sheet_xml, header_row)
    if span is None:
        raise GlobalMigrationError(f"No se encontró la fila de encabezados {header_row}.")
    from openpyxl.utils import column_index_from_string

    by_index: dict[int, Optional[str]] = {}
    for raw in _CELL_RE.findall(span[2]):
        m = _REF_RE.match(raw)
        if not m:
            continue
        cell = worksheet_xml.parse_cell_raw(m.group(1) + m.group(2), raw)
        by_index[column_index_from_string(m.group(1))] = shared_strings.resolve_cell_text(
            cell.t, cell.value, cell.inline_text, shared
        )
    if not by_index:
        raise GlobalMigrationError("La fila de encabezados no tiene celdas.")
    return [by_index.get(i) for i in range(1, max(by_index) + 1)]


def validate_layout(layout: SheetLayout) -> list[str]:
    """Comprobaciones estructurales previas (sección 7 del encargo). Devuelve
    la lista de problemas; vacía == estructura apta."""
    problemas: list[str] = []
    esperado = {"avance": "AVANCE", "vigente": "VIGENTE", "ftweb": "FT. WEB", "norden": "Nº ORDEN"}
    for logical, descripcion in esperado.items():
        col = layout.column_map.col(logical)
        real = str(layout.column_map.headers[col - 1]).strip()
        if logical == "norden":
            continue  # varias grafías aceptadas (Nº/N°/N), ya validadas por column_mapping
        if real != descripcion:
            problemas.append(f"La columna {logical} tiene el encabezado '{real}', se esperaba '{descripcion}'.")

    textos = [str(h).strip() for h in layout.column_map.headers if h is not None and str(h).strip()]
    duplicados = [t for t, n in Counter(textos).items() if n > 1]
    if duplicados:
        problemas.append(f"Hay encabezados duplicados en la tabla de productos: {sorted(duplicados)}.")

    ultima_col_tabla = re.split(r"[:$]", layout.table_ref)[-1]
    ultima_letra = re.match(r"[A-Z]+", ultima_col_tabla)
    ultima_letra = ultima_letra.group(0) if ultima_letra else ""
    if ultima_letra != layout.letters["ftweb"]:
        problemas.append(
            f"La tabla de productos llega hasta la columna {ultima_letra}, "
            f"no hasta {layout.letters['ftweb']} (FT. WEB)."
        )

    fin_tabla = re.search(r"(\d+)$", layout.table_ref)
    if fin_tabla and int(fin_tabla.group(1)) != layout.last_data_row:
        problemas.append(
            f"La tabla llega a la fila {fin_tabla.group(1)} pero la hoja tiene datos hasta "
            f"la fila {layout.last_data_row}."
        )

    orden = [layout.column_map.col(n) for n in MIGRATED_LOGICAL]
    if orden != sorted(orden) or orden != list(range(orden[0], orden[0] + 3)):
        problemas.append(
            "AVANCE/VIGENTE/FT. WEB no son tres columnas contiguas en ese orden; "
            "la migración global asume un bloque contiguo."
        )
    if layout.column_map.col("norden") != orden[0] - 1:
        problemas.append("Nº ORDEN no precede inmediatamente a AVANCE.")
    return problemas


# --------------------------------------------------------------------------
# Lectura en una sola pasada
# --------------------------------------------------------------------------

@dataclass
class RawRow:
    number: int
    row_start: int
    row_end: int
    raw: str
    #: letra de columna -> ParsedCell (solo columnas presentes en el XML)
    cells: dict[str, worksheet_xml.ParsedCell]


def iter_raw_rows(sheet_xml: str) -> Iterator[RawRow]:
    """Una sola pasada lineal por los bloques `<row>`."""
    for m in _ROW_RE.finditer(sheet_xml):
        raw = m.group(0)
        num_m = _ROW_NUM_RE.match(raw)
        if not num_m:
            continue
        cells: dict[str, worksheet_xml.ParsedCell] = {}
        for cell_raw in _CELL_RE.findall(raw):
            ref_m = _REF_RE.match(cell_raw)
            if not ref_m:
                continue
            cells[ref_m.group(1)] = worksheet_xml.parse_cell_raw(
                ref_m.group(1) + ref_m.group(2), cell_raw
            )
        yield RawRow(int(num_m.group(1)), m.start(), m.end(), raw, cells)


def _cell_kind(cell: Optional[worksheet_xml.ParsedCell]) -> str:
    if cell is None:
        return "SIN_CELDA"
    attrs = cell.formula_attrs
    if cell.formula is not None or attrs:
        if attrs.get("t") == "shared":
            return "FORMULA_COMPARTIDA_MAESTRA" if "ref" in attrs else "FORMULA_COMPARTIDA_SEGUIDORA"
        return "FORMULA_COMPLETA"
    if cell.value is not None or cell.inline_text is not None:
        return "VALOR"
    return "CELDA_VACIA"


def _has_formula(kind: str) -> bool:
    return kind.startswith("FORMULA")


def formula_inventory(sheet_xml: str) -> dict:
    """Inventario de fórmulas de TODA la hoja, por columna, más los grupos de
    fórmula compartida y cómo se reparten dentro/fuera del rango migrado.

    Se recorre CELDA por celda (`_CELL_RE`, que distingue `<c .../>` de
    `<c ...>…</c>`) y se busca `<f` DENTRO de cada celda. Un patrón que salte
    de `<c …>` al siguiente `<f` atraviesa las celdas autocontenidas -- no
    tienen `</c>` que lo detenga -- y atribuye la fórmula a la columna
    equivocada: una celda vacía `<c r="CJ9" s="10"/>` seguida de una fórmula en
    CK9 contaba como fórmula de CJ. Defecto real cometido y detectado por
    `test_inventario_de_formulas_antes_de_migrar`; es el mismo tropiezo que
    documenta `calc_chain.iter_cells`.
    """
    por_columna: Counter[str] = Counter()
    grupos: dict[str, Counter] = defaultdict(Counter)
    maestras: dict[str, str] = {}

    for raw in _CELL_RE.finditer(sheet_xml):
        texto = raw.group(0)
        f_m = re.search(r"<f\b([^>]*?)(?:/>|>)", texto)
        if f_m is None:
            continue
        ref_m = _REF_RE.match(texto)
        if ref_m is None:
            continue
        columna = ref_m.group(1)
        por_columna[columna] += 1
        fa = dict(_ATTR_RE.findall(f_m.group(1)))
        if fa.get("t") != "shared":
            continue
        si = fa.get("si", "")
        grupos[si][columna] += 1
        if "ref" in fa:
            maestras[si] = f"{columna}{ref_m.group(2)}"

    return {
        "formulas_por_columna": dict(sorted(por_columna.items())),
        "formulas_totales": sum(por_columna.values()),
        "grupos_compartidos": len(grupos),
        "grupos_sin_maestra": sorted(si for si in grupos if si not in maestras),
        "grupos_por_columnas": {si: dict(c) for si, c in sorted(grupos.items(), key=lambda kv: kv[0])},
    }


def shared_groups_crossing(sheet_xml: str, migrated_letters: set[str]) -> list[str]:
    """Grupos `si` con celdas DENTRO y FUERA del rango migrado. Convertir el
    rango a valores rompería la mitad de fuera; si aparece alguno, se bloquea.
    """
    inv = formula_inventory(sheet_xml)
    cruzados = []
    for si, cols in inv["grupos_por_columnas"].items():
        dentro = set(cols) & migrated_letters
        fuera = set(cols) - migrated_letters
        if dentro and fuera:
            cruzados.append(f"si={si}: dentro={sorted(dentro)} fuera={sorted(fuera)}")
    return cruzados


# --------------------------------------------------------------------------
# Auditoría fila a fila
# --------------------------------------------------------------------------

#: Naturaleza de una diferencia (sección 10). Una diferencia NO es un error por
#: defecto: la mayoría son la mejora de regla ya aprobada. Se distingue.
NATURALEZA_SIN_DIFERENCIA = "SIN_DIFERENCIA"
NATURALEZA_REDACCION = "MEJORA_REDACCION"           # misma sustancia, texto normalizado
NATURALEZA_REGLA_MAS_ESTRICTA = "MEJORA_REGLA_MAS_ESTRICTA"   # legacy decía completo, mejorada no
NATURALEZA_REGLA_MAS_LAXA = "MEJORA_REGLA_MAS_LAXA"           # legacy decía pendiente, mejorada no
NATURALEZA_CACHE_DESACTUALIZADA = "DATO_DESACTUALIZADO_VS_FUENTE"  # caché de fórmula vs ZK actual
NATURALEZA_CONSECUENCIA_AVANCE = "CONSECUENCIA_DEL_NUEVO_AVANCE"
NATURALEZA_INDETERMINADA = "INDETERMINADA"


@dataclass
class CellAudit:
    columna: str
    tipo_actual: str
    tiene_formula: bool
    formula: Optional[str]
    valor_cacheado: Optional[str]
    valor_propuesto: Optional[str]
    clasificacion: str
    estilo: Optional[str]
    naturaleza: str = NATURALEZA_SIN_DIFERENCIA


@dataclass
class RowAudit:
    fila: int
    modelo: Optional[str]
    sku: Optional[str]
    n_orden: Optional[str]
    l_negocio: Optional[str]
    clasificacion: str
    zk_estado: str
    celdas: dict[str, CellAudit]
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    motivos_avance: list[str] = field(default_factory=list)
    #: True si la fórmula legacy de CJ consideraba el producto completo pero la
    #: regla mejorada no (o al revés). Es una MEJORA de regla, no un error.
    diferencia_por_regla_mejorada: bool = False

    @property
    def bloqueada(self) -> bool:
        return self.clasificacion.startswith("BLOCKED") or self.clasificacion == "INDETERMINATE"

    @property
    def cambia(self) -> bool:
        return any(
            c.tiene_formula or c.clasificacion.endswith("DIFFERS_FROM_PROPOSED")
            for c in self.celdas.values()
        )


@dataclass
class AuditResult:
    layout: SheetLayout
    source_hash: str
    zk_hash: str
    started_at: str
    finished_at: str
    rows: list[RowAudit]
    inventory_before: dict
    structural_problems: list[str]
    crossing_shared_groups: list[str]
    zk_summary: dict
    timings_ms: dict[str, float]

    @property
    def blocked(self) -> list[RowAudit]:
        return [r for r in self.rows if r.bloqueada]

    @property
    def has_blockers(self) -> bool:
        return bool(self.blocked or self.structural_problems or self.crossing_shared_groups)


def _norm(value: Optional[str]) -> str:
    return (value or "").strip()


def _classify_cell(kind: str, cacheado: Optional[str], propuesto: Optional[str],
                    determinable: bool) -> str:
    if not determinable:
        return "UNDETERMINED"
    iguales = _norm(cacheado) == _norm(propuesto)
    if _has_formula(kind):
        return "FORMULA_MATCHES_PROPOSED" if iguales else "FORMULA_DIFFERS_FROM_PROPOSED"
    if kind == "VALOR":
        return "VALUE_MATCHES_PROPOSED" if iguales else "VALUE_DIFFERS_FROM_PROPOSED"
    return "EMPTY_MATCHES_PROPOSED" if iguales else "EMPTY_DIFFERS_FROM_PROPOSED"


def _naturaleza(logical: str, cacheado: Optional[str], propuesto: Optional[str],
                 determinable: bool, cj_cambia_vacio: bool) -> str:
    """Explica POR QUÉ difiere una celda (sección 10). Nunca clasifica una
    diferencia como error solo por ser diferencia."""
    if not determinable:
        return NATURALEZA_INDETERMINADA
    a, p = _norm(cacheado), _norm(propuesto)
    if a == p:
        return NATURALEZA_SIN_DIFERENCIA
    if logical == "avance":
        if a == "" and p != "":
            return NATURALEZA_REGLA_MAS_ESTRICTA
        if a != "" and p == "":
            return NATURALEZA_REGLA_MAS_LAXA
        return NATURALEZA_REDACCION
    if logical == "vigente":
        # CK solo puede diferir de ZK porque el valor almacenado (caché de la
        # fórmula o valor escrito antes) quedó atrás respecto de la fuente.
        return NATURALEZA_CACHE_DESACTUALIZADA
    if logical == "ftweb":
        return NATURALEZA_CONSECUENCIA_AVANCE if cj_cambia_vacio else NATURALEZA_CACHE_DESACTUALIZADA
    return NATURALEZA_INDETERMINADA


def _legacy_says_complete(product) -> bool:
    """Reproduce SOLO la condición de completitud de la fórmula heredada
    (Campo1/Valor1 = N/O, más K/L/M y BY/CA/CC/CE) para poder EXPLICAR las
    diferencias con la regla mejorada. No se usa para calcular nada que se
    escriba: es material de auditoría."""
    from app.utils.normalization import is_blank

    primera = product.especificaciones[0] if product.especificaciones else None
    caracs = {c.numero: c for c in product.caracteristicas}
    condiciones = [
        is_blank(product.aplicacion),
        is_blank(product.recomendaciones),
        is_blank(product.observaciones),
        primera is None or is_blank(primera.campo) or is_blank(primera.valor),
        is_blank(caracs[1].valor) if 1 in caracs else True,
        is_blank(caracs[2].valor) if 2 in caracs else True,
        is_blank(caracs[3].valor) if 3 in caracs else True,
        is_blank(caracs[4].valor) if 4 in caracs else True,
    ]
    return not any(condiciones)


def audit(settings: Settings, *, source_path: Optional[Path] = None,
           progress: Optional[callable] = None) -> AuditResult:
    """Auditoría GLOBAL de solo lectura. No escribe nada, ni siquiera un
    temporal. Es idempotente: dos corridas sobre el mismo par de archivos
    producen exactamente el mismo resultado."""
    import time

    source_path = source_path or settings.EXCEL_PATH
    t0 = time.perf_counter()
    started = datetime.now().isoformat()

    layout = resolve_layout(source_path)
    t_layout = time.perf_counter()

    source_hash = integrity_service.compute_sha256(source_path)
    zk_hash = integrity_service.compute_sha256(settings.ZK_PATH)
    t_hash = time.perf_counter()

    with zipfile.ZipFile(source_path) as zf:
        sheet_xml = zf.read(layout.sheet_path).decode("utf-8")
    shared = shared_strings.parse_shared_strings(source_path)
    t_read = time.perf_counter()

    zk_cache = vigente_service.get_zk_cache(settings)
    t_zk = time.perf_counter()

    structural = validate_layout(layout)
    migrated_letters = {layout.letters[n] for n in MIGRATED_LOGICAL}
    crossing = shared_groups_crossing(sheet_xml, migrated_letters)
    inventory_before = formula_inventory(sheet_xml)
    t_inv = time.perf_counter()

    header_index = build_header_index(layout.column_map)
    headers = layout.column_map.headers
    from openpyxl.utils import get_column_letter

    #: letra de columna -> nombre lógico interno (el que espera
    #: `audit_service._build_synthetic_product`).
    letter_to_logical: dict[str, str] = {}
    for idx, header in enumerate(headers, start=1):
        if header is None:
            continue
        logical = header_index.get(str(header).strip())
        if logical:
            letter_to_logical[get_column_letter(idx)] = logical

    cols = {name: layout.letters[name] for name in (*MIGRATED_LOGICAL, *PROTECTED_LOGICAL)}
    rows: list[RowAudit] = []
    zk_estados: Counter[str] = Counter()

    for raw_row in iter_raw_rows(sheet_xml):
        if raw_row.number < layout.first_data_row:
            continue

        texts: dict[str, Optional[str]] = {}
        for letra, cell in raw_row.cells.items():
            logical = letter_to_logical.get(letra)
            if logical is None:
                continue
            texts[logical] = shared_strings.resolve_cell_text(
                cell.t, cell.value, cell.inline_text, shared
            )

        errores: list[str] = []
        advertencias: list[str] = []
        try:
            product = audit_service._build_synthetic_product(texts)  # reutiliza, no duplica
        except Exception as exc:  # noqa: BLE001 -- una fila ilegible se clasifica, no rompe el lote
            rows.append(RowAudit(
                fila=raw_row.number, modelo=texts.get("modelo"), sku=texts.get("sku"),
                n_orden=texts.get("norden"), l_negocio=texts.get("lnegocio"),
                clasificacion="BLOCKED_BY_DATA_ERROR", zk_estado="NO_CONSULTADO", celdas={},
                errores=[f"No se pudo interpretar la fila: {exc}"],
            ))
            continue

        avance = calcular_avance_propuesto(product)
        ft_web = calcular_ft_web_propuesto(product, avance.avance_propuesto)
        vigente = vigente_service.consultar_vigente(settings, product.modelo, cache=zk_cache)
        zk_estados[vigente.estado] += 1

        ck_determinable = vigente.estado in ("VIGENTE", "DESCONTINUADO")
        if not ck_determinable:
            errores.append(
                f"VIGENTE no determinable desde ZK (estado: {vigente.estado})."
            )
        advertencias.extend(ft_web.advertencias)

        propuestos = {
            "avance": avance.avance_propuesto,
            "vigente": vigente.estado_original if ck_determinable else None,
            "ftweb": ft_web.ft_web_propuesto,
        }
        determinables = {"avance": True, "vigente": ck_determinable, "ftweb": True}

        cj_cell = raw_row.cells.get(cols["avance"])
        cj_cacheado = (
            shared_strings.resolve_cell_text(cj_cell.t, cj_cell.value, cj_cell.inline_text, shared)
            if cj_cell is not None else None
        )
        #: ¿el AVANCE pasa de "sin pendientes" a "con pendientes" (o al revés)?
        #: Es lo único que puede mover FT. WEB para AUTOPARTES/MAQUINARIA.
        cj_cambia_vacio = (_norm(cj_cacheado) == "") != (_norm(avance.avance_propuesto) == "")

        celdas: dict[str, CellAudit] = {}
        for logical in MIGRATED_LOGICAL:
            letra = cols[logical]
            cell = raw_row.cells.get(letra)
            kind = _cell_kind(cell)
            cacheado = (
                shared_strings.resolve_cell_text(cell.t, cell.value, cell.inline_text, shared)
                if cell is not None else None
            )
            celdas[letra] = CellAudit(
                columna=letra,
                tipo_actual=kind,
                tiene_formula=_has_formula(kind),
                formula=cell.formula if cell is not None else None,
                valor_cacheado=cacheado,
                valor_propuesto=propuestos[logical],
                clasificacion=_classify_cell(kind, cacheado, propuestos[logical], determinables[logical]),
                estilo=cell.s if cell is not None else None,
                naturaleza=_naturaleza(
                    logical, cacheado, propuestos[logical], determinables[logical], cj_cambia_vacio
                ),
            )

        # Nº ORDEN: solo se registra para poder verificar que NO cambió.
        norden_cell = raw_row.cells.get(cols["norden"])
        n_orden = (
            shared_strings.resolve_cell_text(
                norden_cell.t, norden_cell.value, norden_cell.inline_text, shared)
            if norden_cell is not None else None
        )

        legacy_completo = _legacy_says_complete(product)
        mejorada_completa = _norm(avance.avance_propuesto) == ""
        diferencia_regla = legacy_completo != mejorada_completa

        if not ck_determinable:
            clasificacion = "BLOCKED_BY_ZK"
        elif any(c.tiene_formula for c in celdas.values()) or any(
            c.clasificacion.endswith("DIFFERS_FROM_PROPOSED") for c in celdas.values()
        ):
            clasificacion = "WILL_CHANGE"
        elif advertencias:
            clasificacion = "WARNING_ONLY"
        else:
            clasificacion = "ALREADY_MIGRATED"

        rows.append(RowAudit(
            fila=raw_row.number,
            modelo=None if product.modelo is None else str(product.modelo),
            sku=None if product.sku is None else str(product.sku),
            n_orden=n_orden,
            l_negocio=product.l_negocio,
            clasificacion=clasificacion,
            zk_estado=vigente.estado,
            celdas=celdas,
            errores=errores,
            advertencias=advertencias,
            motivos_avance=avance.mensajes_propuestos,
            diferencia_por_regla_mejorada=diferencia_regla,
        ))
        if progress and raw_row.number % 1000 == 0:
            progress(raw_row.number, layout.last_data_row)

    t_rows = time.perf_counter()

    return AuditResult(
        layout=layout,
        source_hash=source_hash,
        zk_hash=zk_hash,
        started_at=started,
        finished_at=datetime.now().isoformat(),
        rows=rows,
        inventory_before=inventory_before,
        structural_problems=structural,
        crossing_shared_groups=crossing,
        zk_summary={
            "estados": dict(zk_estados),
            "filas_zk": zk_cache.total_filas,
            "codigos_indexados": len(zk_cache.index_codigo),
            "codigos_duplicados": len(zk_cache.duplicados),
            "carga_ms": round(zk_cache.tiempo_carga_ms, 1),
        },
        timings_ms={
            "layout": round((t_layout - t0) * 1000, 1),
            "hashes": round((t_hash - t_layout) * 1000, 1),
            "lectura_hoja": round((t_read - t_hash) * 1000, 1),
            "carga_zk": round((t_zk - t_read) * 1000, 1),
            "inventario_formulas": round((t_inv - t_zk) * 1000, 1),
            "calculo_filas": round((t_rows - t_inv) * 1000, 1),
            "total": round((t_rows - t0) * 1000, 1),
        },
    )


# --------------------------------------------------------------------------
# Métricas
# --------------------------------------------------------------------------

def summarize(result: AuditResult) -> dict:
    layout = result.layout
    cols = {n: layout.letters[n] for n in MIGRATED_LOGICAL}
    tipos = {n: Counter() for n in MIGRATED_LOGICAL}
    clases = {n: Counter() for n in MIGRATED_LOGICAL}
    sin_cache = {n: 0 for n in MIGRATED_LOGICAL}

    for row in result.rows:
        for logical in MIGRATED_LOGICAL:
            cell = row.celdas.get(cols[logical])
            if cell is None:
                tipos[logical]["FILA_SIN_AUDITAR"] += 1
                continue
            tipos[logical][cell.tipo_actual] += 1
            clases[logical][cell.clasificacion] += 1
            if cell.tiene_formula and cell.valor_cacheado is None:
                sin_cache[logical] += 1

    filas = Counter(r.clasificacion for r in result.rows)
    lineas = Counter(_norm(r.l_negocio).upper() or "(vacía)" for r in result.rows)
    conocidas = {"AUTOPARTES", "MAQUINARIA", "MERCHANDISING", "OTROS", "REPUESTOS"}
    naturalezas = {
        n: dict(Counter(
            row.celdas[cols[n]].naturaleza for row in result.rows
            if cols[n] in row.celdas and row.celdas[cols[n]].naturaleza != NATURALEZA_SIN_DIFERENCIA
        ))
        for n in MIGRATED_LOGICAL
    }
    propuestos = {
        n: dict(Counter(
            _norm(row.celdas[cols[n]].valor_propuesto) or "(vacío)"
            for row in result.rows if cols[n] in row.celdas
        ).most_common(8))
        for n in ("vigente", "ftweb")
    }
    inventario = dict(result.inventory_before)
    grupos_detalle = inventario.pop("grupos_por_columnas", {})

    return {
        "total_filas_hoja": layout.last_data_row,
        "total_productos": len(result.rows),
        "productos_esperados_por_tabla": layout.total_products,
        "rango_migrado": layout.migrated_range,
        "tabla": {"nombre": layout.table_name, "ref": layout.table_ref},
        "dimension": layout.dimension,
        "hojas": layout.sheet_names,
        "columnas_totales": layout.column_map.total_columns,
        "columnas": {n: cols[n] for n in MIGRATED_LOGICAL} | {"norden": layout.letters["norden"]},
        "tipos_actuales": {n: dict(tipos[n]) for n in MIGRATED_LOGICAL},
        "clasificacion_celdas": {n: dict(clases[n]) for n in MIGRATED_LOGICAL},
        "naturaleza_diferencias": naturalezas,
        "valores_propuestos": propuestos,
        "avance_propuesto_vacio": sum(
            1 for r in result.rows if _norm(r.celdas.get(cols["avance"], CellAudit(
                "", "", False, None, None, None, "", None)).valor_propuesto) == ""
        ),
        "formulas_sin_cache": sin_cache,
        "inventario_formulas_antes": inventario,
        "grupos_compartidos_detalle_muestra": dict(list(grupos_detalle.items())[:5]),
        "clasificacion_filas": dict(filas),
        "filas_aptas": sum(v for k, v in filas.items() if not k.startswith("BLOCKED") and k != "INDETERMINATE"),
        "filas_bloqueadas": sum(v for k, v in filas.items() if k.startswith("BLOCKED") or k == "INDETERMINATE"),
        "filas_ya_migradas": filas.get("ALREADY_MIGRATED", 0) + filas.get("WARNING_ONLY", 0),
        "filas_que_cambiaran": filas.get("WILL_CHANGE", 0),
        "zk": result.zk_summary,
        "modelos_no_encontrados_en_zk": result.zk_summary["estados"].get("NO_ENCONTRADO", 0),
        "modelos_ambiguos_en_zk": result.zk_summary["estados"].get("AMBIGUO", 0),
        "zk_error_fuente": result.zk_summary["estados"].get("ERROR_FUENTE", 0),
        "lineas_de_negocio": dict(lineas.most_common()),
        "lineas_de_negocio_inesperadas": {
            k: v for k, v in lineas.items() if k not in conocidas
        },
        "productos_sin_especificaciones": sum(
            1 for r in result.rows if "Faltan especificaciones técnicas." in r.motivos_avance
        ),
        "errores_campo_valor": sum(
            1 for r in result.rows
            if any("está vacío" in m for m in r.motivos_avance)
        ),
        "diferencias_por_regla_mejorada": sum(
            1 for r in result.rows if r.diferencia_por_regla_mejorada
        ),
        "filas_con_advertencias": sum(1 for r in result.rows if r.advertencias),
        "estructura_problemas": result.structural_problems,
        "grupos_compartidos_cruzados": result.crossing_shared_groups,
        "hash_origen": result.source_hash,
        "hash_zk": result.zk_hash,
        "version_reglas": RULES_VERSION,
        "rendimiento_ms": result.timings_ms,
    }


# --------------------------------------------------------------------------
# Escritura quirúrgica global
# --------------------------------------------------------------------------

@dataclass
class WriteOutcome:
    cells_written: int
    cells_cleared: int
    rows_touched: int
    formulas_removed: int
    calcchain_removed: bool
    components_modified: list[str]


def build_migrated_sheet(sheet_xml: str, result: AuditResult) -> tuple[str, WriteOutcome]:
    """Reescribe SOLO las celdas del rango migrado, en una única pasada lineal.

    Cada celda queda como celda de valor puro: sin `<f>`, sin atributos de
    fórmula compartida, conservando su estilo actual (o el predominante de su
    columna si la celda no existía) y su referencia. No se toca ninguna otra
    celda, ni el encabezado, ni ninguna fila fuera del rango de datos.
    """
    layout = result.layout
    cols = {n: layout.letters[n] for n in MIGRATED_LOGICAL}
    por_fila = {r.fila: r for r in result.rows}

    #: estilo predominante por columna, calculado UNA vez (barrido completo).
    estilo_columna = {letra: _column_style(sheet_xml, letra) for letra in cols.values()}

    piezas: list[str] = []
    ultimo = 0
    escritas = 0
    vaciadas = 0
    tocadas = 0
    formulas_eliminadas = 0

    for raw_row in iter_raw_rows(sheet_xml):
        if raw_row.number < layout.first_data_row:
            continue
        auditoria = por_fila.get(raw_row.number)
        if auditoria is None or auditoria.bloqueada:
            continue

        nuevo_raw = raw_row.raw
        cambio = False
        for logical in MIGRATED_LOGICAL:
            letra = cols[logical]
            ref = f"{letra}{raw_row.number}"
            celda_audit = auditoria.celdas[letra]
            actual = raw_row.cells.get(letra)
            estilo = actual.s if actual is not None else estilo_columna[letra]
            nueva = worksheet_xml.build_value_cell_xml(ref, estilo, celda_audit.valor_propuesto)
            if actual is not None and actual.raw == nueva:
                continue
            nuevo_raw = worksheet_xml.replace_or_insert_cell_in_row(nuevo_raw, ref, nueva)
            cambio = True
            if celda_audit.tiene_formula:
                formulas_eliminadas += 1
            if _norm(celda_audit.valor_propuesto) == "":
                vaciadas += 1
            else:
                escritas += 1

        if cambio:
            piezas.append(sheet_xml[ultimo:raw_row.row_start])
            piezas.append(nuevo_raw)
            ultimo = raw_row.row_end
            tocadas += 1

    piezas.append(sheet_xml[ultimo:])
    nuevo_sheet = "".join(piezas)

    return nuevo_sheet, WriteOutcome(
        cells_written=escritas,
        cells_cleared=vaciadas,
        rows_touched=tocadas,
        formulas_removed=formulas_eliminadas,
        calcchain_removed=False,
        components_modified=[layout.sheet_path],
    )


# --------------------------------------------------------------------------
# Copia candidata
# --------------------------------------------------------------------------

@dataclass
class CandidateResult:
    estado: str
    candidate_path: Optional[Path]
    candidate_hash: Optional[str]
    outcome: Optional[WriteOutcome]
    inventory_after: Optional[dict]
    verification: dict
    messages: list[str]


def candidate_dir(settings: Settings) -> Path:
    return settings.PROJECT_ROOT / "temp" / CANDIDATE_SUBDIR


def report_dir(settings: Settings) -> Path:
    return settings.REPORT_DIR / REPORT_SUBDIR


def create_candidate(settings: Settings, result: AuditResult, *,
                      source_path: Optional[Path] = None,
                      output_dir: Optional[Path] = None,
                      timestamp: Optional[str] = None) -> CandidateResult:
    """Genera la copia candidata migrada. NUNCA toca el origen.

    Secuencia de concurrencia (sección 24 del encargo): precheck ->
    re-comprobación de hash ANTES de copiar -> copia binaria -> verificación
    del hash de la copia -> re-comprobación del origen DESPUÉS. Si el origen
    cambió en cualquier punto, se aborta con SOURCE_CHANGED y se exige una
    auditoría nueva; no se intenta reparar ni continuar.
    """
    source_path = source_path or settings.EXCEL_PATH
    messages: list[str] = []

    if result.has_blockers:
        return CandidateResult(
            "BLOCKED", None, None, None, None, {},
            ["La auditoría tiene bloqueantes; no se genera una copia candidata."],
        )

    disponibilidad = file_availability_service.check_availability(source_path)
    if not disponibilidad.can_proceed:
        return CandidateResult(
            disponibilidad.status, None, None, None, None, {},
            [f"El archivo de origen no está disponible ({disponibilidad.status})."],
        )

    hash_antes = integrity_service.compute_sha256(source_path)
    if hash_antes != result.source_hash:
        return CandidateResult(
            "SOURCE_CHANGED", None, None, None, None, {},
            ["El archivo de origen cambió desde la auditoría; genera una auditoría nueva."],
        )
    zk_ahora = integrity_service.compute_sha256(settings.ZK_PATH)
    if zk_ahora != result.zk_hash:
        return CandidateResult(
            "ZK_CHANGED", None, None, None, None, {},
            ["ZK_ORDENAMIENTO cambió desde la auditoría; genera una auditoría nueva."],
        )

    destino_dir = output_dir or candidate_dir(settings)
    destino_dir.mkdir(parents=True, exist_ok=True)
    marca = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    base = destino_dir / f"GTG_BIDATA_BASE_{marca}.xlsm"
    candidata = destino_dir / f"GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_{marca}.xlsm"
    if candidata.exists():
        raise GlobalMigrationError(f"Ya existe una candidata en '{candidata.name}'. No se sobrescribe.")

    # Copia binaria verificada del origen: todo lo que no sea CJ:CL saldrá de aquí.
    shutil.copy2(source_path, base)
    if integrity_service.compute_sha256(base) != hash_antes:
        base.unlink(missing_ok=True)
        return CandidateResult(
            "COPY_MISMATCH", None, None, None, None, {},
            ["La copia binaria del origen no coincide con el hash del origen."],
        )

    try:
        with zipfile.ZipFile(base) as zf:
            sheet_xml = zf.read(result.layout.sheet_path).decode("utf-8")
            tiene_calcchain = calc_chain.CALCCHAIN_PART in zf.namelist()

        nuevo_sheet, outcome = build_migrated_sheet(sheet_xml, result)
        inventory_after = formula_inventory(nuevo_sheet)

        # Barrera dura: si quedara UNA sola fórmula en el rango migrado, el
        # objetivo de la migración no se cumplió y la candidata no se publica.
        migradas = {result.layout.letters[n] for n in MIGRATED_LOGICAL}
        residuales = {
            col: n for col, n in inventory_after["formulas_por_columna"].items() if col in migradas
        }
        if residuales:
            raise GlobalMigrationError(
                f"Quedaron fórmulas en el rango migrado tras la escritura: {residuales}."
            )
        if inventory_after["grupos_sin_maestra"]:
            raise GlobalMigrationError(
                "La escritura dejó grupos de fórmula compartida sin maestra: "
                f"{inventory_after['grupos_sin_maestra']}."
            )

        removals = {calc_chain.CALCCHAIN_PART} if tiene_calcchain else set()
        ajustadas = xlsx_package.build_package_with_replacements(
            base, candidata, {result.layout.sheet_path: nuevo_sheet.encode("utf-8")}, removals,
        )
        outcome.calcchain_removed = tiene_calcchain
        outcome.components_modified = sorted(set(outcome.components_modified) | ajustadas | removals)
    finally:
        base.unlink(missing_ok=True)

    hash_despues = integrity_service.compute_sha256(source_path)
    if hash_despues != hash_antes:
        candidata.unlink(missing_ok=True)
        return CandidateResult(
            "SOURCE_CHANGED", None, None, None, None, {},
            ["El origen cambió mientras se generaba la copia; la candidata se descartó."],
        )

    candidate_hash = integrity_service.compute_sha256(candidata)
    messages.append(f"Copia candidata generada: {candidata.name}")
    return CandidateResult(
        "TEMP_CREATED", candidata, candidate_hash, outcome, inventory_after, {}, messages,
    )


# --------------------------------------------------------------------------
# Verificación exhaustiva de la copia (secciones 17 y 18)
# --------------------------------------------------------------------------

def compare_components(original: Path, candidate: Path) -> dict:
    """Compara el paquete entrada por entrada por CRC32+tamaño. Una diferencia
    de bytes COMPRIMIDOS no es un cambio funcional: se compara el contenido
    descomprimido, y se informa aparte si solo cambió la compresión."""
    with zipfile.ZipFile(original) as zo, zipfile.ZipFile(candidate) as zc:
        io_ = {i.filename: i for i in zo.infolist()}
        ic = {i.filename: i for i in zc.infolist()}
        iguales, distintas, solo_compresion = [], [], []
        for nombre, info in io_.items():
            otra = ic.get(nombre)
            if otra is None:
                continue
            if info.CRC == otra.CRC and info.file_size == otra.file_size:
                iguales.append(nombre)
                if info.compress_size != otra.compress_size:
                    solo_compresion.append(nombre)
            else:
                distintas.append(nombre)
        return {
            "entradas_origen": len(io_),
            "entradas_candidata": len(ic),
            "eliminadas": sorted(set(io_) - set(ic)),
            "agregadas": sorted(set(ic) - set(io_)),
            "identicas": len(iguales),
            "modificadas": sorted(distintas),
            "solo_cambio_de_compresion": sorted(solo_compresion),
        }


def compare_cells(original: Path, candidate: Path, layout: SheetLayout) -> dict:
    """Comparación celda a celda de TODA la hoja entre origen y candidata.

    Es la comprobación que demuestra el requisito central: las únicas celdas
    distintas deben estar en el rango migrado y en filas de datos.
    """
    with zipfile.ZipFile(original) as zo, zipfile.ZipFile(candidate) as zc:
        xml_o = zo.read(layout.sheet_path).decode("utf-8")
        xml_c = zc.read(layout.sheet_path).decode("utf-8")

    def por_fila(xml: str) -> dict[int, dict[str, str]]:
        salida: dict[int, dict[str, str]] = {}
        for row in iter_raw_rows(xml):
            salida[row.number] = {letra: c.raw for letra, c in row.cells.items()}
        return salida

    o, c = por_fila(xml_o), por_fila(xml_c)
    migradas = {layout.letters[n] for n in MIGRATED_LOGICAL}
    dentro, fuera = 0, []
    filas_afectadas: set[int] = set()
    for fila in set(o) | set(c):
        celdas_o, celdas_c = o.get(fila, {}), c.get(fila, {})
        for letra in set(celdas_o) | set(celdas_c):
            if celdas_o.get(letra) == celdas_c.get(letra):
                continue
            if letra in migradas and fila >= layout.first_data_row:
                dentro += 1
                filas_afectadas.add(fila)
            else:
                fuera.append(f"{letra}{fila}")
    return {
        "filas_origen": len(o),
        "filas_candidata": len(c),
        "celdas_distintas_en_rango_migrado": dentro,
        "filas_afectadas": len(filas_afectadas),
        "celdas_distintas_fuera_del_rango": fuera[:200],
        "total_celdas_distintas_fuera_del_rango": len(fuera),
    }


def verify_candidate(settings: Settings, result: AuditResult, candidate: Path, *,
                      original: Optional[Path] = None) -> dict:
    """Verificación automática exhaustiva de la copia candidata (sección 17).

    Reutiliza `temp_verification_service.verify_temp` (paquete, componentes
    protegidos, hojas, tabla, data_only True/False, calcChain) y añade lo
    específico de esta migración: cero fórmulas en el rango, CJ/CK/CL iguales a
    lo que calculan los servicios de reglas, y CI byte a byte intacta.
    """
    from app.services import temp_verification_service

    original = original or settings.EXCEL_PATH
    layout = result.layout
    checks: dict[str, bool] = {}
    fallos: list[str] = []
    advertencias: list[str] = []

    def _check(nombre: str, ok: bool, mensaje: Optional[str] = None, critico: bool = True) -> None:
        checks[nombre] = ok
        if not ok and mensaje:
            (fallos if critico else advertencias).append(mensaje)

    base = temp_verification_service.verify_temp(original_path=original, temp_path=candidate)
    checks.update({f"temp_{k}": v for k, v in base.checks.items()})
    fallos.extend(base.critical_differences)
    advertencias.extend(base.warnings)

    with zipfile.ZipFile(candidate) as zf:
        nombres = set(zf.namelist())
        sheet_xml = zf.read(layout.sheet_path).decode("utf-8")
        rels = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        content_types = zf.read("[Content_Types].xml").decode("utf-8")
        table_xml_text = zf.read(layout.table_path).decode("utf-8")

    _check("calcchain_ausente", calc_chain.CALCCHAIN_PART not in nombres,
           "La candidata contiene xl/calcChain.xml.")
    _check("calcchain_sin_relacion", "calcChain" not in rels,
           "Quedó una relación a calcChain en workbook.xml.rels.")
    _check("calcchain_sin_content_type", "calcChain" not in content_types,
           "Quedó un Override de calcChain en [Content_Types].xml.")
    auditoria_cadena = calc_chain.audit(candidate)
    _check("calcchain_coherente", auditoria_cadena.consistent,
           "; ".join(auditoria_cadena.describe()) if not auditoria_cadena.consistent else None)

    colgantes = xlsx_package.referencias_colgantes(candidate)
    _check("sin_referencias_colgantes", not colgantes, f"Referencias colgantes: {colgantes}")
    forma = xlsx_package.incompatibilidades_de_forma(candidate)
    _check("forma_opc_valida", not forma, f"Forma OPC incompatible: {forma}")
    inseguras = [n for n in nombres if n.startswith("/") or ".." in n.split("/")]
    _check("sin_rutas_inseguras", not inseguras, f"Entradas con ruta insegura: {inseguras}")

    inventario = formula_inventory(sheet_xml)
    migradas = {layout.letters[n] for n in MIGRATED_LOGICAL}
    residuales = {c: n for c, n in inventario["formulas_por_columna"].items() if c in migradas}
    _check("cero_formulas_en_rango", not residuales,
           f"Quedaron fórmulas en el rango migrado: {residuales}")
    grupos_sobre_rango = [
        si for si, c in inventario["grupos_por_columnas"].items() if set(c) & migradas
    ]
    _check("cero_grupos_compartidos_en_rango", not grupos_sobre_rango,
           f"Quedaron grupos de fórmula compartida sobre el rango migrado: {grupos_sobre_rango}")
    _check("sin_grupos_sin_maestra", not inventario["grupos_sin_maestra"],
           f"Grupos compartidos sin maestra: {inventario['grupos_sin_maestra']}")

    tabla_ref = re.search(r'ref="([^"]+)"', table_xml_text)
    _check("tabla_ref_intacta", bool(tabla_ref) and tabla_ref.group(1) == layout.table_ref,
           f"El rango de la tabla cambió: {tabla_ref.group(1) if tabla_ref else None} "
           f"(se esperaba {layout.table_ref}).")
    _check("dimension_intacta", worksheet_xml.get_dimension(sheet_xml) == layout.dimension,
           f"La dimensión de la hoja cambió: {worksheet_xml.get_dimension(sheet_xml)} "
           f"(se esperaba {layout.dimension}).")

    # Valores CJ/CK/CL y CI leídos DE LA CANDIDATA, comparados contra el plan.
    esperados = {r.fila: r for r in result.rows}
    cols = {n: layout.letters[n] for n in MIGRATED_LOGICAL}
    shared_c = shared_strings.parse_shared_strings(candidate)
    malos_valores: list[str] = []
    ci_distinta: list[str] = []
    formulas_en_fila = 0
    filas_vistas = 0
    for raw_row in iter_raw_rows(sheet_xml):
        fila = esperados.get(raw_row.number)
        if fila is None:
            continue
        filas_vistas += 1
        for logical in MIGRATED_LOGICAL:
            letra = cols[logical]
            cell = raw_row.cells.get(letra)
            if cell is not None and (cell.formula is not None or cell.formula_attrs):
                formulas_en_fila += 1
            leido = (
                shared_strings.resolve_cell_text(cell.t, cell.value, cell.inline_text, shared_c)
                if cell is not None else None
            )
            esperado = fila.celdas[letra].valor_propuesto
            if _norm(leido) != _norm(esperado) and len(malos_valores) < 50:
                malos_valores.append(f"{letra}{raw_row.number}: '{_norm(leido)}' != '{_norm(esperado)}'")
        ci = raw_row.cells.get(layout.letters["norden"])
        ci_leida = (
            shared_strings.resolve_cell_text(ci.t, ci.value, ci.inline_text, shared_c)
            if ci is not None else None
        )
        if _norm(ci_leida) != _norm(fila.n_orden) and len(ci_distinta) < 50:
            ci_distinta.append(f"{layout.letters['norden']}{raw_row.number}: "
                                f"'{_norm(ci_leida)}' != '{_norm(fila.n_orden)}'")

    _check("todas_las_filas_presentes", filas_vistas == len(result.rows),
           f"La candidata tiene {filas_vistas} filas de datos, se esperaban {len(result.rows)}.")
    _check("valores_coinciden_con_el_plan", not malos_valores,
           f"Valores que no coinciden con el plan: {malos_valores[:10]}")
    _check("cero_formulas_por_fila", formulas_en_fila == 0,
           f"{formulas_en_fila} celdas del rango migrado conservan fórmula.")
    _check("n_orden_intacta", not ci_distinta, f"Nº ORDEN cambió en: {ci_distinta[:10]}")

    # data_only True/False deben coincidir en CJ/CK/CL.
    diffs_data_only = _compare_data_only(candidate, layout)
    _check("data_only_true_igual_a_false", not diffs_data_only,
           f"data_only=True y data_only=False difieren en: {diffs_data_only[:10]}")

    componentes = compare_components(original, candidate)
    celdas = compare_cells(original, candidate, layout)
    _check("sin_diferencias_fuera_del_rango", celdas["total_celdas_distintas_fuera_del_rango"] == 0,
           f"Hay {celdas['total_celdas_distintas_fuera_del_rango']} celdas distintas fuera de "
           f"{layout.migrated_range}: {celdas['celdas_distintas_fuera_del_rango'][:10]}")

    # La hoja siempre cambia. Si además se eliminó la cadena de cálculo, sus
    # DOS referencias tienen que desaparecer con ella o el paquete quedaría
    # incoherente -- por eso son cambios esperados, y solo cuando hubo
    # eliminación: si el origen ya venía saneado, tocarlas sería un defecto.
    componentes_esperados = {layout.sheet_path}
    if calc_chain.CALCCHAIN_PART in componentes["eliminadas"]:
        componentes_esperados |= {
            calc_chain.CALCCHAIN_PART, xlsx_package.CONTENT_TYPES, "xl/_rels/workbook.xml.rels",
        }
    inesperados = [
        c for c in componentes["modificadas"] + componentes["eliminadas"] + componentes["agregadas"]
        if c not in componentes_esperados
    ]
    _check("solo_componentes_esperados", not inesperados,
           f"Componentes cambiados fuera de lo previsto: {inesperados}")

    return {
        "passed": not fallos,
        "checks": checks,
        "fallos": fallos,
        "advertencias": advertencias,
        "hojas": base.sheet_count,
        "productos": base.product_row_count,
        "tabla_ref": base.table_ref,
        "inventario_formulas_despues": {
            k: v for k, v in inventario.items() if k != "grupos_por_columnas"
        },
        "comparacion_componentes": componentes,
        "comparacion_celdas": celdas,
    }


def _compare_data_only(path: Path, layout: SheetLayout) -> list[str]:
    """Lee la candidata dos veces con openpyxl (data_only True y False) y
    compara CJ/CK/CL. Con celdas de valor puro AMBAS lecturas deben devolver lo
    mismo; una fórmula superviviente haría divergir la segunda."""
    import openpyxl

    lecturas = {}
    for data_only in (True, False):
        wb = openpyxl.load_workbook(path, read_only=True, data_only=data_only)
        try:
            ws = wb[layout.sheet_names[0] if len(layout.sheet_names) == 1 else "BD_PRODUCTOS"]
            valores: dict[int, tuple] = {}
            for idx, fila in enumerate(ws.iter_rows(values_only=True), start=1):
                if idx < layout.first_data_row:
                    continue
                valores[idx] = tuple(
                    fila[layout.column_map.col(n) - 1] if layout.column_map.col(n) - 1 < len(fila) else None
                    for n in MIGRATED_LOGICAL
                )
            lecturas[data_only] = valores
        finally:
            wb.close()

    diffs: list[str] = []
    for fila, valores in lecturas[True].items():
        otros = lecturas[False].get(fila)
        if valores != otros:
            diffs.append(f"fila {fila}: data_only=True {valores} != data_only=False {otros}")
    return diffs


# --------------------------------------------------------------------------
# Reportes (sección 19)
# --------------------------------------------------------------------------

#: Nombres de reporte que la interfaz puede pedir. Lista blanca: nunca se
#: resuelve un nombre de archivo enviado por el cliente contra el disco.
REPORTES_PUBLICOS = (
    "audit_summary.json", "blocked_rows.json", "value_differences.json",
    "formula_inventory_before.json", "formula_inventory_after.json",
    "zk_resolution_summary.json", "performance_metrics.json", "migration_plan.json",
    "package_manifest.json", "temp_verification.json", "component_comparison.json",
    "cell_comparison.json", "audit_rows.json",
)


def _row_payload(row: RowAudit) -> dict:
    """Fila de auditoría en formato compacto. No repite las 90 columnas ni la
    fórmula completa: solo identificadores, estado y las tres celdas."""
    return {
        "fila": row.fila,
        "modelo": row.modelo,
        "sku": row.sku,
        "n_orden": row.n_orden,
        "l_negocio": row.l_negocio,
        "clasificacion": row.clasificacion,
        "zk": row.zk_estado,
        "celdas": {
            letra: {
                "tipo": c.tipo_actual,
                "clase": c.clasificacion,
                "naturaleza": c.naturaleza,
                "actual": c.valor_cacheado,
                "propuesto": c.valor_propuesto,
            }
            for letra, c in row.celdas.items()
        },
        "errores": row.errores,
        "advertencias": row.advertencias,
    }


def write_reports(settings: Settings, result: AuditResult, *,
                   operation_id: str,
                   candidate: Optional[CandidateResult] = None,
                   verification: Optional[dict] = None,
                   directory: Optional[Path] = None) -> list[Path]:
    """Escribe los reportes de la operación. Formato agregado + muestras
    representativas; el detalle por fila va completo en `audit_rows.json`
    porque es el único sitio donde cada una de las 7.622 filas es auditable."""
    import json

    destino = (directory or report_dir(settings)) / operation_id
    destino.mkdir(parents=True, exist_ok=True)
    escritos: list[Path] = []

    def _dump(nombre: str, payload) -> None:
        ruta = destino / nombre
        ruta.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        escritos.append(ruta)

    resumen = summarize(result)
    _dump("audit_summary.json", resumen | {"operation_id": operation_id})
    _dump("audit_rows.json", [_row_payload(r) for r in result.rows])
    _dump("blocked_rows.json", [_row_payload(r) for r in result.blocked])

    diferencias = [
        _row_payload(r) for r in result.rows
        if any(c.naturaleza != NATURALEZA_SIN_DIFERENCIA for c in r.celdas.values())
    ]
    # Solo conteos + muestra: el detalle completo de las 7.622 filas ya vive,
    # sin duplicarse, en `audit_rows.json`.
    _dump("value_differences.json", {
        "total": len(diferencias),
        "por_naturaleza": resumen["naturaleza_diferencias"],
        "muestra": diferencias[:200],
        "detalle_completo_en": "audit_rows.json",
    })
    _dump("formula_inventory_before.json", result.inventory_before)
    _dump("zk_resolution_summary.json", result.zk_summary)
    _dump("performance_metrics.json", result.timings_ms)
    _dump("migration_plan.json", {
        "operation_id": operation_id,
        "modo": OPERATION_MODE,
        "version_reglas": RULES_VERSION,
        "rango": result.layout.migrated_range,
        "hoja": result.layout.sheet_path,
        "tabla": result.layout.table_ref,
        "source_hash": result.source_hash,
        "zk_hash": result.zk_hash,
        "filas_a_escribir": resumen["filas_que_cambiaran"],
        "filas_sin_cambio": resumen["filas_ya_migradas"],
        "filas_bloqueadas": resumen["filas_bloqueadas"],
    })

    with zipfile.ZipFile(settings.EXCEL_PATH if candidate is None or candidate.candidate_path is None
                          else candidate.candidate_path) as zf:
        _dump("package_manifest.json", {
            "archivo": "candidata" if candidate and candidate.candidate_path else "origen",
            "entradas": sorted(zf.namelist()),
        })

    if candidate is not None:
        _dump("temp_verification.json", {
            "estado": candidate.estado,
            "archivo": candidate.candidate_path.name if candidate.candidate_path else None,
            "hash": candidate.candidate_hash,
            "escritura": vars(candidate.outcome) if candidate.outcome else None,
            "verificacion": verification or candidate.verification,
        })
        if candidate.inventory_after is not None:
            _dump("formula_inventory_after.json", candidate.inventory_after)
    if verification is not None:
        _dump("component_comparison.json", verification.get("comparacion_componentes", {}))
        _dump("cell_comparison.json", verification.get("comparacion_celdas", {}))

    return escritos


# --------------------------------------------------------------------------
# Orquestación: operación administrativa, historial y bloqueos (sección 20)
# --------------------------------------------------------------------------

def code_version() -> str:
    """Identifica el CÓDIGO que produjo un resultado sin depender de git ni de
    un subproceso: es el hash del propio módulo de reglas de migración."""
    import hashlib

    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12].upper()


def check_blockers(settings: Settings, source_path: Optional[Path] = None) -> list[str]:
    """Candados del proyecto que impiden ACTUAR sobre el archivo productivo.

    Se consultan antes de generar una candidata, nunca antes de auditar: la
    auditoría es de solo lectura y es justamente lo que conviene poder correr
    durante un incidente. Reutiliza los dos mecanismos ya existentes en vez de
    abrir un tercer camino de bloqueo que pudiera divergir de ellos.
    """
    from app.services import safe_save_service

    source_path = source_path or settings.EXCEL_PATH
    bloqueos: list[str] = []
    pendiente = safe_save_service.check_pending_reconciliation(settings, source_path)
    if pendiente:
        bloqueos.append(
            f"Hay una conciliación administrativa pendiente (operación {pendiente[:8]}…). "
            "Resuélvela antes de generar una copia."
        )
    mantenimiento = safe_save_service.check_maintenance_lock(settings, source_path)
    if mantenimiento:
        bloqueos.append(f"Bloqueo de mantenimiento vigente: {mantenimiento}")
    return bloqueos


def _short(value: Optional[str], n: int = 12) -> Optional[str]:
    return f"{value[:n]}…" if value else None


def _operation_dir(settings: Settings, operation_id: str) -> Path:
    return report_dir(settings) / operation_id


def run_audit_operation(settings: Settings, *, usuario: str, motivo: Optional[str] = None,
                         source_path: Optional[Path] = None) -> str:
    """Registra y ejecuta una operación de AUDITORÍA global. Solo lectura.

    Devuelve el `operation_id`. El estado final es PLAN_CREATED o BLOCKED;
    nunca COMPLETED -- esta operación no migra nada.
    """
    from app.services import history_db, lock_service

    source_path = source_path or settings.EXCEL_PATH
    operation_id = lock_service.new_operation_id()
    inicio = datetime.now().isoformat()

    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_operation(
            conn, operation_id=operation_id, usuario=usuario, modo=OPERATION_MODE,
            inicio=inicio, estado="AUDIT_STARTED", source_path=str(source_path),
            dry_run=1, write_enabled=0, replacement_performed=0,
        )
        history_db.record_event(conn, operation_id, inicio, "AUDIT_STARTED", {
            "motivo": motivo, "version_reglas": RULES_VERSION, "version_codigo": code_version(),
        })

    try:
        result = audit(settings, source_path=source_path)
    except Exception as exc:  # noqa: BLE001 -- se registra y se propaga traducido
        ahora = datetime.now().isoformat()
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado="FAILED", fin=ahora,
                                         error=str(exc)[:2000])
            history_db.record_event(conn, operation_id, ahora, "FAILED", {"detalle": str(exc)[:500]})
        raise GlobalMigrationError(f"La auditoría global no pudo completarse: {exc}") from exc

    resumen = summarize(result)
    write_reports(settings, result, operation_id=operation_id)
    estado = "BLOCKED" if result.has_blockers else "PLAN_CREATED"
    ahora = datetime.now().isoformat()

    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_operation(
            conn, operation_id, estado=estado,
            source_hash_before=result.source_hash, zk_hash=result.zk_hash,
            cantidad_recibida=len(result.rows),
            actualizaciones=resumen["filas_que_cambiaran"],
            sin_cambios=resumen["filas_ya_migradas"],
            bloqueados=resumen["filas_bloqueadas"],
        )
        history_db.record_event(conn, operation_id, ahora, "AUDIT_COMPLETED", {
            "productos": len(result.rows),
            "cambian": resumen["filas_que_cambiaran"],
            "sin_cambio": resumen["filas_ya_migradas"],
            "bloqueadas": resumen["filas_bloqueadas"],
            "naturaleza": resumen["naturaleza_diferencias"],
        })
        if estado == "BLOCKED":
            history_db.record_event(conn, operation_id, ahora, "BLOCKED", {
                "estructura": result.structural_problems,
                "grupos_cruzados": result.crossing_shared_groups,
                "filas_bloqueadas": resumen["filas_bloqueadas"],
            })
        else:
            history_db.record_event(conn, operation_id, ahora, "PLAN_CREATED", {
                "rango": result.layout.migrated_range,
                "celdas_a_escribir": resumen["filas_que_cambiaran"] * len(MIGRATED_LOGICAL),
            })
    return operation_id


def run_candidate_operation(settings: Settings, operation_id: str, *, usuario: str,
                             source_path: Optional[Path] = None,
                             output_dir: Optional[Path] = None) -> dict:
    """Genera y verifica la copia candidata de una operación ya auditada.

    Vuelve a AUDITAR en vez de reutilizar un resultado guardado en memoria: es
    más barato (~9 s en el libro real) que cualquier caché entre peticiones, y
    convierte el "¿el archivo sigue igual?" en una comprobación real en vez de
    una suposición. El hash resultante se compara contra el registrado por la
    auditoría original; si no coincide se marca SOURCE_CHANGED.

    ponytail: el endpoint es SÍNCRONO (~50 s sobre el libro real). No hay
    registro de trabajos en segundo plano porque una ruta `def` de FastAPI
    corre en el threadpool y NO se cancela si el cliente se desconecta: el
    trabajo termina y queda en el historial igual, así que el celular puede
    volver a consultar el estado. Si alguna vez hace falta ver el avance en
    vivo, el upgrade path es publicar por SSE los eventos que ya se registran,
    no montar una cola.
    """
    from app.services import history_db

    source_path = source_path or settings.EXCEL_PATH
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_operation(conn, operation_id)
    if fila is None or fila["modo"] != OPERATION_MODE:
        raise GlobalMigrationError(f"No existe una migración global con id '{operation_id}'.")
    if fila["estado"] not in ("AUDIT_COMPLETED", "PLAN_CREATED"):
        raise GlobalMigrationError(
            f"La operación está en estado {fila['estado']}; solo se puede generar una copia "
            "desde una auditoría completada sin bloqueantes."
        )

    bloqueos = check_blockers(settings, source_path)
    if bloqueos:
        ahora = datetime.now().isoformat()
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.record_event(conn, operation_id, ahora, "RECONCILIATION_REQUIRED",
                                     {"bloqueos": bloqueos})
        raise GlobalMigrationError(" ".join(bloqueos))

    result = audit(settings, source_path=source_path)
    if result.source_hash != fila["source_hash_before"] or result.zk_hash != fila["zk_hash"]:
        ahora = datetime.now().isoformat()
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado="SOURCE_CHANGED", fin=ahora)
            history_db.record_event(conn, operation_id, ahora, "SOURCE_CHANGED", {
                "hash_origen_auditoria": _short(fila["source_hash_before"]),
                "hash_origen_actual": _short(result.source_hash),
                "hash_zk_auditoria": _short(fila["zk_hash"]),
                "hash_zk_actual": _short(result.zk_hash),
            })
        raise GlobalMigrationError(
            "El archivo de origen o ZK cambiaron desde la auditoría. "
            "Ejecuta una auditoría nueva antes de generar la copia."
        )

    candidata = create_candidate(settings, result, source_path=source_path, output_dir=output_dir)
    ahora = datetime.now().isoformat()
    if candidata.candidate_path is None:
        with history_db.session(settings.META_DB_PATH) as conn:
            history_db.update_operation(conn, operation_id, estado=candidata.estado, fin=ahora)
            history_db.record_event(conn, operation_id, ahora, candidata.estado,
                                     {"mensajes": candidata.messages})
        raise GlobalMigrationError(" ".join(candidata.messages) or candidata.estado)

    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_operation(
            conn, operation_id, estado="TEMP_CREATED", temp_path=str(candidata.candidate_path),
            celdas_modificadas=candidata.outcome.cells_written,
            celdas_borradas=candidata.outcome.cells_cleared,
        )
        history_db.record_event(conn, operation_id, ahora, "TEMP_CREATED", {
            "archivo": candidata.candidate_path.name, "hash": _short(candidata.candidate_hash),
        })
        history_db.record_event(conn, operation_id, ahora, "VALUES_WRITTEN", {
            "celdas_escritas": candidata.outcome.cells_written,
            "celdas_vaciadas": candidata.outcome.cells_cleared,
            "filas_tocadas": candidata.outcome.rows_touched,
            "formulas_eliminadas": candidata.outcome.formulas_removed,
        })

    verificacion = verify_candidate(settings, result, candidata.candidate_path, original=source_path)
    candidata.verification = verificacion
    write_reports(settings, result, operation_id=operation_id,
                   candidate=candidata, verification=verificacion)

    ahora = datetime.now().isoformat()
    aprobada = verificacion["passed"]
    estado_final = "READY_FOR_MANUAL_VALIDATION" if aprobada else "FAILED"
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.record_event(conn, operation_id, ahora,
                                 "TEMP_VERIFIED" if aprobada else "FAILED",
                                 {"fallos": verificacion["fallos"][:10]})
        history_db.update_operation(
            conn, operation_id, estado=estado_final, fin=ahora,
            error=None if aprobada else "; ".join(verificacion["fallos"])[:2000],
        )
        if aprobada:
            history_db.record_event(conn, operation_id, ahora, "READY_FOR_MANUAL_VALIDATION", {
                "archivo": candidata.candidate_path.name, "produccion_modificada": False,
            })
    if not aprobada:
        raise GlobalMigrationError(
            "La copia candidata no superó la verificación automática; no se entrega para validación."
        )
    return {
        "operation_id": operation_id,
        "estado": estado_final,
        "archivo": candidata.candidate_path.name,
        "hash_corto": _short(candidata.candidate_hash),
        "verificacion": verificacion,
    }


def load_state(settings: Settings, operation_id: str) -> dict:
    """Estado publicable de una operación. Nunca devuelve rutas del servidor,
    hashes completos ni texto de excepciones de Python."""
    import json

    from app.services import history_db

    with history_db.session(settings.META_DB_PATH) as conn:
        fila = history_db.get_operation(conn, operation_id)
        if fila is None or fila["modo"] != OPERATION_MODE:
            raise GlobalMigrationError(f"No existe una migración global con id '{operation_id}'.")
        eventos = conn.execute(
            "SELECT timestamp, estado, detalle FROM operation_events "
            "WHERE operation_id = ? ORDER BY id",
            (operation_id,),
        ).fetchall()

    destino = _operation_dir(settings, operation_id)
    resumen: dict = {}
    verificacion: dict = {}
    hash_candidato = None
    resumen_path = destino / "audit_summary.json"
    if resumen_path.exists():
        resumen = json.loads(resumen_path.read_text(encoding="utf-8"))
        resumen.pop("hash_origen", None)
        resumen.pop("hash_zk", None)
    verif_path = destino / "temp_verification.json"
    if verif_path.exists():
        bruto = json.loads(verif_path.read_text(encoding="utf-8"))
        verificacion = bruto.get("verificacion") or {}
        hash_candidato = _short(bruto.get("hash"))

    return {
        "operation_id": operation_id,
        "estado": fila["estado"],
        "modo": fila["modo"],
        "usuario": fila["usuario"],
        "inicio": fila["inicio"],
        "fin": fila["fin"],
        "archivo_origen": Path(fila["source_path"]).name,
        "archivo_candidato": Path(fila["temp_path"]).name if fila["temp_path"] else None,
        "hash_origen_corto": _short(fila["source_hash_before"]),
        "hash_zk_corto": _short(fila["zk_hash"]),
        "hash_candidato_corto": hash_candidato,
        # Invariantes de esta fase: calculadas, nunca escritas a mano.
        "produccion_modificada": bool(fila["replacement_performed"]),
        "commit_productivo_disponible": False,
        "listo_para_validacion_manual": fila["estado"] == "READY_FOR_MANUAL_VALIDATION",
        "resumen": resumen,
        "verificacion": {
            "passed": verificacion.get("passed"),
            "fallos": verificacion.get("fallos", []),
            "advertencias": verificacion.get("advertencias", []),
            "comparacion_celdas": verificacion.get("comparacion_celdas", {}),
            "comparacion_componentes": verificacion.get("comparacion_componentes", {}),
        },
        "eventos": [
            {"timestamp": e["timestamp"], "estado": e["estado"],
             "detalle": json.loads(e["detalle"]) if e["detalle"] else None}
            for e in eventos
        ],
        "bloqueos": check_blockers(settings, Path(fila["source_path"])),
        "reportes": sorted(p.name for p in destino.glob("*.json")) if destino.exists() else [],
    }


def _tiene_error_campo_valor(row: dict) -> bool:
    celdas = row.get("celdas", {})
    for celda in celdas.values():
        texto = celda.get("propuesto") or ""
        if "está vacío" in texto:
            return True
    return False


_FILTROS = {
    "todos": lambda r: True,
    "coinciden": lambda r: r["clasificacion"] in ("ALREADY_MIGRATED", "WARNING_ONLY"),
    "ya_migrados": lambda r: r["clasificacion"] in ("ALREADY_MIGRATED", "WARNING_ONLY"),
    "cambiaran": lambda r: r["clasificacion"] == "WILL_CHANGE",
    "bloqueados": lambda r: r["clasificacion"].startswith("BLOCKED")
    or r["clasificacion"] == "INDETERMINATE",
    "no_encontrados_zk": lambda r: r["zk"] in ("NO_ENCONTRADO", "AMBIGUO", "ERROR_FUENTE"),
    "errores_campo_valor": _tiene_error_campo_valor,
    "advertencias": lambda r: bool(r["advertencias"]),
}


def load_rows(settings: Settings, operation_id: str, *, filtro: str = "todos",
               pagina: int = 1, por_pagina: int = 50, busqueda: Optional[str] = None) -> dict:
    """Filas de la auditoría, filtradas y paginadas. Se leen del reporte ya
    escrito: no se vuelve a auditar el libro para pintar una tabla."""
    import json

    if filtro not in _FILTROS:
        raise GlobalMigrationError(f"Filtro no reconocido: '{filtro}'.")
    ruta = _operation_dir(settings, operation_id) / "audit_rows.json"
    if not ruta.exists():
        raise GlobalMigrationError(
            f"La operación '{operation_id}' todavía no tiene un reporte de filas."
        )
    filas = json.loads(ruta.read_text(encoding="utf-8"))
    filas = [f for f in filas if _FILTROS[filtro](f)]
    if busqueda:
        aguja = busqueda.strip().upper()
        filas = [
            f for f in filas
            if aguja in str(f.get("modelo") or "").upper()
            or aguja in str(f.get("sku") or "").upper()
            or aguja == str(f.get("fila"))
        ]
    total = len(filas)
    por_pagina = max(1, min(por_pagina, 200))
    pagina = max(1, pagina)
    inicio = (pagina - 1) * por_pagina
    return {
        "operation_id": operation_id,
        "filtro": filtro,
        "total": total,
        "pagina": pagina,
        "por_pagina": por_pagina,
        "filas": filas[inicio:inicio + por_pagina],
    }


def read_report(settings: Settings, operation_id: str, nombre: str) -> dict:
    """Lee un reporte de la lista blanca. Nunca resuelve contra el disco un
    nombre de archivo enviado por el cliente."""
    import json

    if nombre not in REPORTES_PUBLICOS:
        raise GlobalMigrationError(f"Reporte no disponible: '{nombre}'.")
    ruta = _operation_dir(settings, operation_id) / nombre
    if not ruta.exists():
        raise GlobalMigrationError(f"El reporte '{nombre}' no existe para esta operación.")
    return json.loads(ruta.read_text(encoding="utf-8"))


def list_operations(settings: Settings, limite: int = 20) -> list[dict]:
    from app.services import history_db

    with history_db.session(settings.META_DB_PATH) as conn:
        filas = conn.execute(
            "SELECT operation_id, usuario, inicio, fin, estado, cantidad_recibida, "
            "actualizaciones, sin_cambios, bloqueados, temp_path "
            "FROM operations WHERE modo = ? ORDER BY inicio DESC LIMIT ?",
            (OPERATION_MODE, limite),
        ).fetchall()
    return [
        {
            "operation_id": f["operation_id"], "usuario": f["usuario"], "inicio": f["inicio"],
            "fin": f["fin"], "estado": f["estado"], "productos": f["cantidad_recibida"],
            "cambian": f["actualizaciones"], "sin_cambio": f["sin_cambios"],
            "bloqueadas": f["bloqueados"],
            "archivo_candidato": Path(f["temp_path"]).name if f["temp_path"] else None,
        }
        for f in filas
    ]
