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

import functools
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import openpyxl

from app.core import cache_renovacion
from app.core.config import Settings
from app.core.exceptions import ExcelFileNotFoundError, ExcelReadError, SheetNotFoundError
from app.core.logging import get_logger
from app.utils.normalization import normalize_modelo, normalize_sku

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
#: Columna de SKU en cada hoja -- existe en las DOS (confirmado por
#: inspección de ZK_ORDENAMIENTO.xlsx real), lo que permite resolver la fila
#: EXACTA por SKU en ambas, no solo en TOTAL_ZK.
_TOTAL_ZK_SKU_HEADER = "SKU"
_SISTEMAS_SKU_HEADER = "sku"
_TOTAL_ZK_DESCRIPCION_HEADER = "NOMBRE"

#: Alias públicos de SKU/Descripción de TOTAL_ZK, para consumidores fuera de
#: este módulo (ACTUALIZAR DATA quiere mostrar «Solo en ZK» sin reconstruir
#: la lógica de `_read_sheet`).
TOTAL_ZK_SKU_HEADER = _TOTAL_ZK_SKU_HEADER
TOTAL_ZK_DESCRIPCION_HEADER = _TOTAL_ZK_DESCRIPCION_HEADER


@dataclass(frozen=True)
class ZKFila:
    """Una fila FÍSICA de una hoja, con su propia identidad completa -- a
    diferencia de la entrada deduplicada de `total_zk`/`sistemas` (que solo
    guarda la PRIMERA fila por CODIGO, para reproducir VLOOKUP). Un CODIGO
    duplicado no vuelve ambiguas las OTRAS columnas de cada fila física; en
    particular, cada una conserva su propio SKU real."""
    codigo_normalizado: str
    excel_row: int
    valores: dict[str, Any]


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
    #: CODIGO normalizado -> TODAS las filas físicas con ese CODIGO en cada
    #: hoja (normalmente 1; más de 1 = Modelo ambiguo -- ver `duplicados_*`).
    #: A diferencia de `total_zk`/`sistemas`, no se deduplica: es lo que
    #: permite ofrecer un selector con SKU+Descripción por cada coincidencia
    #: cuando el Modelo es ambiguo, y resolver una fila EXACTA por SKU aunque
    #: su CODIGO esté duplicado.
    filas_por_codigo_total_zk: dict[str, list[ZKFila]]
    filas_por_codigo_sistemas: dict[str, list[ZKFila]]
    #: SKU normalizado -> filas físicas con ese SKU en cada hoja (normalmente
    #: 1; más de 1 = SKU ambiguo -- filas físicas DISTINTAS que declaran el
    #: mismo SKU, algo aparte de que su CODIGO esté o no duplicado).
    filas_por_sku_total_zk: dict[str, list[ZKFila]]
    filas_por_sku_sistemas: dict[str, list[ZKFila]]


_cache_by_path: dict[str, ZKConsultaCache] = {}
_cache_lock = threading.Lock()


@functools.lru_cache(maxsize=32)
def _cache_key(path: Path) -> str:
    # Memorizada (Fase 2 de rendimiento): en Windows, resolve() de una ruta
    # UNC abre el archivo por SMB en CADA consulta; la ruta configurada no
    # cambia durante la vida del proceso.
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
) -> tuple[dict[str, tuple[int, dict[str, Any]]], dict[str, int], dict[str, list[str]], int, list[ZKFila]]:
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
    # TODAS las filas, sin deduplicar por clave -- a diferencia de `index`
    # (que solo guarda la PRIMERA fila por clave, para el lookup por
    # CODIGO/Modelo tipo VLOOKUP, donde una clave duplicada ya se bloquea
    # aparte). Un CODIGO duplicado no vuelve ambiguas las OTRAS columnas de
    # cada fila física; en particular, cada una conserva su propio SKU real.
    # Sin esta lista, la búsqueda por SKU solo vería la fila que "ganó" el
    # índice y el SKU de cualquier fila duplicada quedaría invisible, aunque
    # existiera de verdad en ZK_ORDENAMIENTO.xlsx (bug real, 2026-08-31).
    todas: list[ZKFila] = []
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
        values = {h: (row[i] if i < len(row) else None) for h, i in header_index.items()}
        todas.append(ZKFila(codigo_normalizado=key, excel_row=excel_row, valores=values))
        if key not in index:
            index[key] = (excel_row, values)

    duplicados = {k: n for k, n in counts.items() if n > 1}
    colisiones = {k: sorted(v) for k, v in originales.items() if len(v) > 1}
    return index, duplicados, colisiones, total, todas


def _agrupar_filas(filas: list[ZKFila], sku_header: str) -> tuple[dict[str, list[ZKFila]], dict[str, list[ZKFila]]]:
    """(filas_por_codigo, filas_por_sku) para UNA hoja, sobre TODAS sus filas
    físicas (sin deduplicar). `sku_header` es el encabezado de SKU real de
    esa hoja -- TOTAL_ZK y SISTEMAS lo llaman distinto ("SKU" / "sku")."""
    por_codigo: dict[str, list[ZKFila]] = {}
    por_sku: dict[str, list[ZKFila]] = {}
    for fila in filas:
        por_codigo.setdefault(fila.codigo_normalizado, []).append(fila)
        sku_valor = _cell_to_text(fila.valores.get(sku_header))
        if sku_valor is None:
            continue
        key = normalize_sku(sku_valor).normalized
        if not key:
            continue
        por_sku.setdefault(key, []).append(fila)
    return por_codigo, por_sku


def _load(path: Path) -> tuple[dict, dict, dict, dict, dict, int, int, list[ZKFila], list[ZKFila]]:
    if not path.exists():
        raise ExcelFileNotFoundError(f"ZK_ORDENAMIENTO.xlsx no existe en '{path}'.")
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ExcelReadError(f"No se pudo abrir ZK_ORDENAMIENTO.xlsx ('{path}'): {exc}") from exc
    try:
        need_total = tuple(h for _n, s, h in CONSULTA_FIELD_SOURCES if s == SHEET_TOTAL_ZK)
        need_sist = tuple(h for _n, s, h in CONSULTA_FIELD_SOURCES if s == SHEET_SISTEMAS)
        total_zk, dup_t, col_t, n_t, filas_total_zk = _read_sheet(wb, SHEET_TOTAL_ZK, _TOTAL_ZK_KEY_HEADER, need_total)
        sistemas, dup_s, col_s, n_s, filas_sistemas = _read_sheet(wb, SHEET_SISTEMAS, _SISTEMAS_KEY_HEADER, need_sist)
    finally:
        wb.close()
    colisiones = {**col_t, **col_s}
    return total_zk, sistemas, dup_t, dup_s, colisiones, n_t, n_s, filas_total_zk, filas_sistemas


def get_consulta_cache(
    settings: Settings, force_reload: bool = False, *, copia_local: bool = False,
) -> ZKConsultaCache:
    """Caché por RUTA resuelta (nunca un slot global) + double-checked locking:
    solo la primera hebra que detecta la caché vencida recarga; las demás
    esperan y reciben la caché ya fresca. Mismo patrón exacto que
    `excel_reader.get_bd_productos_cache` y `vigente_service.get_zk_cache`."""
    key = _cache_key(settings.ZK_PATH)
    existing = _cache_by_path.get(key)
    if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
        # Fase 2 de rendimiento: renovar ANTES de que venza (ver cache_renovacion).
        if cache_renovacion.conviene_renovar(existing.loaded_at, settings.EXCEL_CACHE_TTL_SECONDS):
            cache_renovacion.renovar_en_segundo_plano(
                f"zk_consulta:{key}", lambda: get_consulta_cache(settings, force_reload=True, copia_local=True),
            )
        return existing

    with _cache_lock:
        existing = _cache_by_path.get(key)
        if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
            return existing

        t0 = time.perf_counter()
        mtime, size = _file_signature(settings.ZK_PATH)
        with cache_renovacion.copia_local(settings.ZK_PATH, (mtime, size), activa=copia_local) as ruta:
            total_zk, sistemas, dup_t, dup_s, colisiones, n_t, n_s, filas_total_zk_todas, filas_sistemas_todas = _load(
                ruta
            )
        por_codigo_t, por_sku_t = _agrupar_filas(filas_total_zk_todas, _TOTAL_ZK_SKU_HEADER)
        por_codigo_s, por_sku_s = _agrupar_filas(filas_sistemas_todas, _SISTEMAS_SKU_HEADER)
        elapsed = (time.perf_counter() - t0) * 1000

        cache = ZKConsultaCache(
            path=settings.ZK_PATH, mtime=mtime, size=size, loaded_at=time.monotonic(),
            total_zk=total_zk, sistemas=sistemas,
            duplicados_total_zk=dup_t, duplicados_sistemas=dup_s, colisiones=colisiones,
            filas_total_zk=n_t, filas_sistemas=n_s, tiempo_carga_ms=elapsed,
            filas_por_codigo_total_zk=por_codigo_t, filas_por_codigo_sistemas=por_codigo_s,
            filas_por_sku_total_zk=por_sku_t, filas_por_sku_sistemas=por_sku_s,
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


def _resolver_fila_en_hoja(
    por_codigo: dict[str, list[ZKFila]], por_sku: dict[str, list[ZKFila]],
    *, codigo: str, sku: Optional[str],
) -> Optional[ZKFila]:
    """La fila EXACTA de una hoja para un CODIGO, o `None` si no se puede
    decidir con certeza (ausente, o ambigua sin un SKU que la resuelva).

    Si `sku` identifica una única fila EN ESTA HOJA, es la fila exacta -- una
    fila física no deja de ser una sola cosa solo porque otra fila comparta
    su CODIGO tras normalizar (ALTA DESDE ZK, ajuste 2026-08-31). Sin `sku`
    (o si esta hoja no lo tiene, o no aparece en ella), se cae al CODIGO: una
    sola fila -> esa; ninguna -> ausente; más de una -> no se puede decidir
    (nunca se elige "la primera")."""
    if sku:
        filas_sku = por_sku.get(sku, [])
        if len(filas_sku) == 1:
            return filas_sku[0]
    filas_codigo = por_codigo.get(codigo, [])
    return filas_codigo[0] if len(filas_codigo) == 1 else None


def lookup_fila_exacta(cache: ZKConsultaCache, *, codigo: str, sku: Optional[str] = None) -> ZKConsultaResult:
    """Como `lookup()`, pero para ALTA DESDE ZK: resuelve la fila EXACTA de
    CADA hoja por SKU cuando se lo dan, en vez de la primera fila tipo
    VLOOKUP. Un campo cuya hoja no se puede resolver con certeza (ausente, o
    ambigua sin SKU que la desempate) llega como `clave_ausente=True` -- se
    omite, nunca se inventa ni se elige a ciegas entre las filas duplicadas.

    `codigo` y `sku` deben llegar YA NORMALIZADOS (mismo contrato que
    `normalize_modelo`/`normalize_sku`); es responsabilidad del llamador
    haber decidido antes que esa combinación identifica una fila sin
    ambigüedad real (ver `add_from_zk_service`).
    """
    fila_total = _resolver_fila_en_hoja(
        cache.filas_por_codigo_total_zk, cache.filas_por_sku_total_zk, codigo=codigo, sku=sku,
    )
    fila_sist = _resolver_fila_en_hoja(
        cache.filas_por_codigo_sistemas, cache.filas_por_sku_sistemas, codigo=codigo, sku=sku,
    )

    campos: dict[str, ZKLookupField] = {}
    for nombre, hoja, encabezado in CONSULTA_FIELD_SOURCES:
        fila = fila_total if hoja == SHEET_TOTAL_ZK else fila_sist
        if fila is None:
            valor, excel_row, ausente = None, None, True
        else:
            valor, excel_row, ausente = _cell_to_text(fila.valores.get(encabezado)), fila.excel_row, False

        if nombre == "orden" and valor is None:
            valor = ORDEN_EMPTY_SENTINEL

        campos[nombre] = ZKLookupField(
            campo=nombre, valor=valor, hoja_origen=hoja, encabezado_origen=encabezado,
            fila_origen=excel_row, clave_ausente=ausente,
        )

    return ZKConsultaResult(
        clave=codigo,
        encontrado_en_total_zk=fila_total is not None,
        encontrado_en_sistemas=fila_sist is not None,
        fila_total_zk=None if fila_total is None else fila_total.excel_row,
        fila_sistemas=None if fila_sist is None else fila_sist.excel_row,
        campos=campos,
    )


def sku_de_fila(fila: ZKFila) -> Optional[str]:
    """El SKU normalizado propio de una fila de TOTAL_ZK -- para que, al
    resolver un Modelo con una sola fila en TOTAL_ZK, esa fila pueda usar su
    propio SKU y así intentar desambiguar también SISTEMAS si hiciera
    falta (ver `lookup_fila_exacta`)."""
    valor = _cell_to_text(fila.valores.get(_TOTAL_ZK_SKU_HEADER))
    return normalize_sku(valor).normalized if valor else None


def candidatos_por_codigo(cache: ZKConsultaCache, codigo: str) -> list[dict[str, Optional[str]]]:
    """Todas las filas físicas de TOTAL_ZK para un CODIGO normalizado, cada
    una con su SKU y Descripción -- para que ALTA DESDE ZK pueda ofrecer un
    selector cuando el Modelo es ambiguo, en vez de bloquear sin más. Nunca
    elige una: solo enumera lo que hay para que el usuario decida."""
    return [
        {
            "sku": _cell_to_text(fila.valores.get(_TOTAL_ZK_SKU_HEADER)),
            "descripcion": _cell_to_text(fila.valores.get(_TOTAL_ZK_DESCRIPCION_HEADER)),
        }
        for fila in cache.filas_por_codigo_total_zk.get(codigo, [])
    ]
