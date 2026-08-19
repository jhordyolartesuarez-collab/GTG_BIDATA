"""Reproducción en Python de la hoja CONSULTA de ZK_ORDENAMIENTO.xlsx.

CONSULTA no es una fuente de datos: es un bloc de consulta manual (7.546 filas
de tabla con las fórmulas extendidas, pero solo ~57 con un CODIGO pegado). Lo
que este módulo reproduce es su LÓGICA, verificada contra los valores cacheados
reales (0 discrepancias en los 9 campos sobre las 57 filas con datos, ver
`docs/ACTUALIZAR_DATA_AUDITORIA_FUENTES.md` sección 2).

Fórmulas reales, 100% homogéneas en las 7.546 filas (una sola variante por
columna, sin fórmulas no extendidas):

    SKU             =IFERROR(VLOOKUP(CODIGO,Tabla3[],2,FALSE),"")   TOTAL_ZK.SKU
    NOMBRE          =IFERROR(VLOOKUP(CODIGO,Tabla3[],3,FALSE),"")   TOTAL_ZK.NOMBRE
    MARCA           =IFERROR(VLOOKUP(CODIGO,Tabla3[],4,FALSE),"")   TOTAL_ZK.MARCA
    CODIGO FAMILIA  =IFERROR(VLOOKUP(CODIGO,Tabla2[],3,FALSE),"")   SISTEMAS.Cod_Familia
    FAMILIA         =IFERROR(VLOOKUP(CODIGO,Tabla3[],5,FALSE),"")   TOTAL_ZK.FAMILIA
    CODIGO SUB-FAM  =IFERROR(VLOOKUP(CODIGO,Tabla2[],5,FALSE),"")   SISTEMAS.CodSub
    SUB-FAMILIA     =IFERROR(VLOOKUP(CODIGO,Tabla3[],6,FALSE),"")   TOTAL_ZK.SUB-FAMILIA
    L.NEGOCIO       =IFERROR(VLOOKUP(CODIGO,Tabla3[],7,FALSE),"")   TOTAL_ZK.MAQUINARIA
    ORDEN           =IF(VLOOKUP(CODIGO,Tabla3[],8,FALSE)=""," ",VLOOKUP(...))  TOTAL_ZK.ORDEN

Tres particularidades confirmadas por inspección, que NO son suposiciones:

  1. CONSULTA usa DOS tablas fuente, no una. Siete campos vienen de TOTAL_ZK y
     dos (CODIGO FAMILIA, CODIGO SUB-FAM) vienen de SISTEMAS. Es determinista
     por campo; implica que un producto presente en TOTAL_ZK y ausente de
     SISTEMAS recibe vacío en esos dos.
  2. L.NEGOCIO se lee de la columna llamada `MAQUINARIA` en TOTAL_ZK (el nombre
     no coincide con el destino; la posición sí).
  3. ORDEN devuelve un ESPACIO literal `" "`, no vacío, cuando el origen está
     vacío. Es el único campo con esa semántica y se reproduce tal cual por
     decisión explícita del usuario (2026-08-07); 230 filas de BD_PRODUCTOS ya
     contienen ese espacio, huella del procedimiento manual real.

Nunca escribe en ZK. Nunca ejecuta Excel, macros ni COM. Nunca usa openpyxl
como motor de recálculo: los valores se leen de TOTAL_ZK/SISTEMAS y la
búsqueda se resuelve aquí.

Caché indexada por ruta resuelta + mtime + tamaño + TTL, con el mismo patrón de
"double-checked locking" que `excel_reader` y `vigente_service` (ver el
docstring de `vigente_service.get_zk_cache` para el problema real que resolvió).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import openpyxl

from app.core.config import Settings
from app.core.exceptions import ExcelFileNotFoundError, ExcelReadError, SheetNotFoundError
from app.core.logging import get_logger
from app.utils.normalization import normalize_modelo

logger = get_logger()

SHEET_TOTAL_ZK = "TOTAL_ZK"
SHEET_SISTEMAS = "SISTEMAS"

# Nombre lógico de BD_PRODUCTOS -> (hoja de ZK, encabezado real en esa hoja).
# El orden es el de las columnas B..J de CONSULTA y se conserva para presentación.
CONSULTA_FIELD_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("sku", SHEET_TOTAL_ZK, "SKU"),
    ("descripcion", SHEET_TOTAL_ZK, "NOMBRE"),
    ("marca", SHEET_TOTAL_ZK, "MARCA"),
    ("codigo_familia", SHEET_SISTEMAS, "Cod_Familia"),
    ("familia", SHEET_TOTAL_ZK, "FAMILIA"),
    ("codigo_subfamilia", SHEET_SISTEMAS, "CodSub"),
    ("subfamilia", SHEET_TOTAL_ZK, "SUB-FAMILIA"),
    ("lnegocio", SHEET_TOTAL_ZK, "MAQUINARIA"),
    ("orden", SHEET_TOTAL_ZK, "ORDEN"),
)

#: Los 9 campos que ACTUALIZAR DATA puede proponer. Cualquier otra columna es
#: rechazada explícitamente (sección 10 del encargo) -- ver
#: `actualizar_data_service.ensure_only_authorized_fields`.
AUTHORIZED_FIELDS: frozenset[str] = frozenset(name for name, _, _ in CONSULTA_FIELD_SOURCES)

#: Campo cuya fórmula convierte el vacío de origen en un espacio literal.
ORDEN_EMPTY_SENTINEL = " "

_TOTAL_ZK_KEY_HEADER = "CODIGO"
_SISTEMAS_KEY_HEADER = "modelo"


@dataclass(frozen=True)
class ZKLookupField:
    """Resultado de un campo individual, con su trazabilidad completa."""
    campo: str
    valor: Optional[str]
    hoja_origen: str
    encabezado_origen: str
    fila_origen: Optional[int]
    #: True si la hoja de origen no contenía la clave (IFERROR -> ""), lo que es
    #: distinto de "la clave existe pero su celda está vacía".
    clave_ausente: bool


@dataclass(frozen=True)
class ZKConsultaResult:
    clave: str
    encontrado_en_total_zk: bool
    encontrado_en_sistemas: bool
    fila_total_zk: Optional[int]
    fila_sistemas: Optional[int]
    campos: dict[str, ZKLookupField]


@dataclass
class ZKConsultaCache:
    path: Path
    mtime: float
    size: int
    loaded_at: float
    #: clave normalizada -> (número de fila de Excel, {encabezado: valor})
    total_zk: dict[str, tuple[int, dict[str, Any]]]
    sistemas: dict[str, tuple[int, dict[str, Any]]]
    #: claves con más de una aparición en cada hoja (bloquean la clave, nunca se
    #: elige "la primera" como haría VLOOKUP -- sección 9 del encargo).
    duplicados_total_zk: dict[str, int]
    duplicados_sistemas: dict[str, int]
    #: valores originales distintos que colapsan en la misma clave normalizada.
    colisiones: dict[str, list[str]]
    filas_total_zk: int
    filas_sistemas: int
    tiempo_carga_ms: float


_cache_by_path: dict[str, ZKConsultaCache] = {}
_cache_lock = threading.Lock()


def _cache_key(path: Path) -> str:
    return str(path.resolve())


def _file_signature(path: Path) -> tuple[float, int]:
    try:
        st = path.stat()
    except OSError as exc:
        raise ExcelFileNotFoundError(f"No se pudo acceder a ZK_ORDENAMIENTO.xlsx en '{path}': {exc}") from exc
    return st.st_mtime, st.st_size


def _cache_is_valid(cache: ZKConsultaCache, ttl_seconds: int) -> bool:
    mtime, size = _file_signature(cache.path)
    if mtime != cache.mtime or size != cache.size:
        return False
    return (time.monotonic() - cache.loaded_at) <= ttl_seconds


def _read_sheet(
    wb, sheet_name: str, key_header: str, required_headers: tuple[str, ...]
) -> tuple[dict[str, tuple[int, dict[str, Any]]], dict[str, int], dict[str, list[str]], int]:
    if sheet_name not in wb.sheetnames:
        raise SheetNotFoundError(
            f"La hoja '{sheet_name}' no existe en ZK_ORDENAMIENTO.xlsx. Hojas: {wb.sheetnames}."
        )
    ws = wb[sheet_name]
    rows_iter = ws.iter_rows(values_only=True)
    headers = list(next(rows_iter, ()) or ())
    header_index = {str(h).strip(): i for i, h in enumerate(headers) if h is not None}

    faltantes = [h for h in (key_header, *required_headers) if h not in header_index]
    if faltantes:
        raise SheetNotFoundError(
            f"La hoja '{sheet_name}' de ZK_ORDENAMIENTO.xlsx no tiene los encabezados esperados: "
            f"{', '.join(faltantes)}. Encontrados: {sorted(header_index)}."
        )

    key_idx = header_index[key_header]
    index: dict[str, tuple[int, dict[str, Any]]] = {}
    counts: dict[str, int] = {}
    originales: dict[str, set[str]] = {}
    total = 0

    for excel_row, row in enumerate(rows_iter, start=2):
        if row is None or all(v is None or (isinstance(v, str) and not v.strip()) for v in row):
            continue
        raw_key = row[key_idx] if key_idx < len(row) else None
        if raw_key is None:
            continue
        normalized = normalize_modelo(raw_key)
        key = normalized.normalized
        if not key:
            continue
        total += 1
        counts[key] = counts.get(key, 0) + 1
        originales.setdefault(key, set()).add(normalized.original_str)
        if key not in index:
            index[key] = (
                excel_row,
                {h: (row[i] if i < len(row) else None) for h, i in header_index.items()},
            )

    duplicados = {k: n for k, n in counts.items() if n > 1}
    colisiones = {k: sorted(v) for k, v in originales.items() if len(v) > 1}
    return index, duplicados, colisiones, total


def _load(path: Path) -> tuple[dict, dict, dict, dict, dict, int, int]:
    if not path.exists():
        raise ExcelFileNotFoundError(f"ZK_ORDENAMIENTO.xlsx no existe en '{path}'.")
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ExcelReadError(f"No se pudo abrir ZK_ORDENAMIENTO.xlsx ('{path}'): {exc}") from exc
    try:
        need_total = tuple(h for _n, s, h in CONSULTA_FIELD_SOURCES if s == SHEET_TOTAL_ZK)
        need_sist = tuple(h for _n, s, h in CONSULTA_FIELD_SOURCES if s == SHEET_SISTEMAS)
        total_zk, dup_t, col_t, n_t = _read_sheet(wb, SHEET_TOTAL_ZK, _TOTAL_ZK_KEY_HEADER, need_total)
        sistemas, dup_s, col_s, n_s = _read_sheet(wb, SHEET_SISTEMAS, _SISTEMAS_KEY_HEADER, need_sist)
    finally:
        wb.close()
    colisiones = {**col_t, **col_s}
    return total_zk, sistemas, dup_t, dup_s, colisiones, n_t, n_s


def get_consulta_cache(settings: Settings, force_reload: bool = False) -> ZKConsultaCache:
    """Caché por RUTA resuelta (nunca un slot global) + double-checked locking:
    solo la primera hebra que detecta la caché vencida recarga; las demás
    esperan y reciben la caché ya fresca. Mismo patrón exacto que
    `excel_reader.get_bd_productos_cache` y `vigente_service.get_zk_cache`."""
    key = _cache_key(settings.ZK_PATH)
    existing = _cache_by_path.get(key)
    if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
        return existing

    with _cache_lock:
        existing = _cache_by_path.get(key)
        if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
            return existing

        t0 = time.perf_counter()
        mtime, size = _file_signature(settings.ZK_PATH)
        total_zk, sistemas, dup_t, dup_s, colisiones, n_t, n_s = _load(settings.ZK_PATH)
        elapsed = (time.perf_counter() - t0) * 1000

        cache = ZKConsultaCache(
            path=settings.ZK_PATH, mtime=mtime, size=size, loaded_at=time.monotonic(),
            total_zk=total_zk, sistemas=sistemas,
            duplicados_total_zk=dup_t, duplicados_sistemas=dup_s, colisiones=colisiones,
            filas_total_zk=n_t, filas_sistemas=n_s, tiempo_carga_ms=elapsed,
        )
        _cache_by_path[key] = cache
        logger.info(
            "ZK CONSULTA recargado (%s): TOTAL_ZK=%s SISTEMAS=%s duplicados=%s+%s carga=%.1fms",
            key, n_t, n_s, len(dup_t), len(dup_s), elapsed,
        )
        return cache


def invalidate_cache(path: Optional[Path] = None) -> None:
    """Sin argumento: limpia TODAS las entradas (aislamiento entre pruebas).
    Con `path`: solo esa ruta -- es el modo que debe usarse en producción."""
    with _cache_lock:
        if path is None:
            _cache_by_path.clear()
        else:
            _cache_by_path.pop(_cache_key(path), None)


def is_cache_loaded(path: Optional[Path] = None) -> bool:
    with _cache_lock:
        if path is None:
            return bool(_cache_by_path)
        return _cache_key(path) in _cache_by_path


def _cell_to_text(value: Any) -> Optional[str]:
    """Texto de la celda tal como Excel lo mostraría. `None` y la cadena vacía
    se colapsan a `None` (ausencia de dato); nunca se recorta el interior."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    text = str(value)
    return text if text.strip() != "" else None


def lookup(cache: ZKConsultaCache, modelo: Any) -> ZKConsultaResult:
    """Resuelve los 9 campos de CONSULTA para un Modelo, con trazabilidad.

    No aplica `IFERROR -> ""` de forma ciega: distingue "la clave no está en la
    hoja" (`clave_ausente=True`) de "la clave está pero la celda está vacía".
    La fórmula de Excel no puede diferenciarlos; aquí sí, y esa distinción es
    la que permite clasificar DATOS_ZK_INCOMPLETOS sin borrar nada.
    """
    key = normalize_modelo(modelo).normalized
    hit_total = cache.total_zk.get(key)
    hit_sist = cache.sistemas.get(key)

    campos: dict[str, ZKLookupField] = {}
    for nombre, hoja, encabezado in CONSULTA_FIELD_SOURCES:
        hit = hit_total if hoja == SHEET_TOTAL_ZK else hit_sist
        if hit is None:
            valor, fila, ausente = None, None, True
        else:
            fila, values = hit
            valor, ausente = _cell_to_text(values.get(encabezado)), False

        # Única particularidad de fórmula: ORDEN vacío -> espacio literal.
        # Decisión explícita del usuario (2026-08-07): se reproduce fiel a
        # CONSULTA. 230 filas de BD_PRODUCTOS ya contienen ese espacio.
        if nombre == "orden" and valor is None:
            valor = ORDEN_EMPTY_SENTINEL

        campos[nombre] = ZKLookupField(
            campo=nombre, valor=valor, hoja_origen=hoja, encabezado_origen=encabezado,
            fila_origen=fila, clave_ausente=ausente,
        )

    return ZKConsultaResult(
        clave=key,
        encontrado_en_total_zk=hit_total is not None,
        encontrado_en_sistemas=hit_sist is not None,
        fila_total_zk=None if hit_total is None else hit_total[0],
        fila_sistemas=None if hit_sist is None else hit_sist[0],
        campos=campos,
    )
