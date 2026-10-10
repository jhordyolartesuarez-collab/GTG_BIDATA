"""Lectura de solo lectura de BD_PRODUCTOS, con caché en memoria de proceso.

Nunca llama a Workbook.save(). Usa siempre read_only=True (modo streaming de
openpyxl: no carga el árbol completo del libro en memoria) y cierra el
workbook explícitamente tras leer.

Criterio de invalidación de caché (documentado explícitamente, sección 11 y 25
del encargo): se recarga si cambia el tamaño o la fecha de modificación del
archivo en disco (chequeo barato de `os.stat`, sin recalcular el hash SHA-256
en cada request), o si pasaron más de EXCEL_CACHE_TTL_SECONDS desde la última
carga -- así la caché nunca queda obsoleta indefinidamente aunque un cambio de
metadata no se detecte (p. ej. una copia por red que preserva mtime).
"""
from __future__ import annotations

import functools
import re
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import openpyxl

from app.core import cache_renovacion
from app.core.config import Settings
from app.core.exceptions import ExcelFileNotFoundError, ExcelReadError, SheetNotFoundError, TableNotFoundError
from app.core.logging import get_logger
from app.utils.column_mapping import ColumnMap, build_column_map
from app.utils.normalization import normalize_modelo, normalize_sku

SHEET_NAME = "BD_PRODUCTOS"
TABLE_NAME = "data"

logger = get_logger()


@dataclass
class ProductRow:
    excel_row: int
    values: dict  # encabezado real (str) -> valor de celda, sin normalizar


@dataclass
class BDProductosCache:
    path: Path
    mtime: float
    size: int
    loaded_at: float
    column_map: ColumnMap
    rows: list[ProductRow]
    index_modelo: dict[str, int]   # clave normalizada -> posición en `rows`
    index_sku: dict[str, int]
    tabla_detectada: Optional[str]
    tiempo_carga_ms: float
    tiempo_indexado_ms: float


_cache_by_path: dict[str, BDProductosCache] = {}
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
        raise ExcelFileNotFoundError(f"No se pudo acceder al Excel principal en '{path}': {exc}") from exc
    return st.st_mtime, st.st_size


def _cache_is_valid(cache: BDProductosCache, ttl_seconds: int) -> bool:
    mtime, size = _file_signature(cache.path)
    if mtime != cache.mtime or size != cache.size:
        return False
    return (time.monotonic() - cache.loaded_at) <= ttl_seconds


def _detect_table_name(path: Path) -> Optional[str]:
    """Busca en xl/tables/*.xml (vía zipfile, sin openpyxl) una tabla llamada 'data'.

    No es una comprobación de seguridad -- el mapeo de columnas por encabezado
    (column_mapping.build_column_map) es lo que realmente valida compatibilidad.
    Esto es solo metadato informativo para /api/metadata/workbook.
    """
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.startswith("xl/tables/") and name.endswith(".xml"):
                    xml = z.read(name).decode("utf-8", errors="replace")
                    m = re.search(r'<table[^>]*\bname="([^"]+)"', xml)
                    if m and m.group(1) == TABLE_NAME:
                        return m.group(1)
    except (OSError, zipfile.BadZipFile) as exc:
        logger.warning("No se pudo inspeccionar xl/tables/ para detectar la tabla: %s", exc)
        return None
    return None


def _load_workbook_rows(path: Path) -> tuple[ColumnMap, list[ProductRow]]:
    if not path.exists():
        raise ExcelFileNotFoundError(f"El Excel principal no existe en '{path}'.")
    try:
        # ponytail: openpyxl parsea aqui tambien el XML cacheado de los 2 vinculos
        # externos del libro (uno de ellos con ~18,000 filas de TOTAL_ZK cacheadas,
        # ver docs/AUDITORIA_EXCEL.md seccion 3.5), aunque nunca se usa ese cache.
        # Esto añade varios segundos SOLO en la carga en frio (una vez por TTL).
        # Upgrade path si se vuelve un problema real: leer BD_PRODUCTOS por bajo
        # nivel (zipfile + xml.etree) evitando el reader completo de openpyxl.
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # openpyxl puede lanzar distintos tipos según el fallo
        raise ExcelReadError(f"No se pudo abrir el Excel principal ('{path}'): {exc}") from exc

    try:
        if SHEET_NAME not in wb.sheetnames:
            raise SheetNotFoundError(
                f"La hoja '{SHEET_NAME}' no existe en el libro. Hojas encontradas: {wb.sheetnames}."
            )
        ws = wb[SHEET_NAME]
        rows_iter = ws.iter_rows(values_only=True)
        header_values = next(rows_iter, None)
        if header_values is None:
            raise TableNotFoundError(f"La hoja '{SHEET_NAME}' está vacía; no se encontraron encabezados.")

        headers = list(header_values)
        column_map = build_column_map(headers)

        rows: list[ProductRow] = []
        for excel_row_number, raw_row in enumerate(rows_iter, start=2):
            if raw_row is None or all(v is None for v in raw_row):
                continue  # fila totalmente vacía dentro del rango usado por Excel
            values: dict = {}
            for idx, header in enumerate(headers):
                if header is None:
                    continue
                values[str(header).strip()] = raw_row[idx] if idx < len(raw_row) else None
            rows.append(ProductRow(excel_row=excel_row_number, values=values))

        return column_map, rows
    finally:
        wb.close()


def _build_indices(column_map: ColumnMap, rows: list[ProductRow]) -> tuple[dict[str, int], dict[str, int]]:
    index_modelo: dict[str, int] = {}
    index_sku: dict[str, int] = {}
    modelo_header = str(column_map.headers[column_map.col("modelo") - 1]).strip()
    sku_header = str(column_map.headers[column_map.col("sku") - 1]).strip()
    for position, row in enumerate(rows):
        nm = normalize_modelo(row.values.get(modelo_header)).normalized
        ns = normalize_sku(row.values.get(sku_header)).normalized
        if nm:
            index_modelo.setdefault(nm, position)  # auditoría confirmó 0 duplicados de Modelo
        if ns:
            index_sku.setdefault(ns, position)  # auditoría confirmó 0 duplicados de SKU
    return index_modelo, index_sku


def get_bd_productos_cache(
    settings: Settings, force_reload: bool = False, *, copia_local: bool = False,
) -> BDProductosCache:
    """Bloqueo con "double-checked locking" (Etapa 6): sin `_cache_lock`, N
    requests concurrentes que llegan con la caché fría (o recién vencida)
    recargan el libro completo N veces en paralelo -- contienda de CPU/E-S
    real que se hizo evidente al ejercitar el dashboard desde el frontend (4
    llamadas simultáneas dispararon 8 recargas del mismo archivo). Mismo
    patrón que `vigente_service` (Etapa 5) para el mismo problema.

    Caché por RUTA (no un único slot global, corregido en la fase de prueba
    SMB 2026-08-06): un único slot global (como tenía este módulo hasta esa
    fecha) puede devolver silenciosamente datos de un `EXCEL_PATH` distinto
    al pedido -- o lanzar un error confuso, como ocurrió en la práctica al
    encadenar en un mismo proceso varias copias de prueba aisladas con rutas
    distintas -- si el archivo cacheado deja de existir entre llamadas. En
    producción `settings.EXCEL_PATH` es fijo durante toda la vida del
    proceso, así que este defecto era latente, nunca observado en vivo; se
    corrige igual, con el mismo patrón que `vigente_service.get_zk_cache` ya
    usa desde la Etapa 5, para que ambos módulos sean consistentes de
    verdad (el propio docstring de `vigente_service` ya afirmaba, de forma
    incorrecta, que este módulo tenía el mismo diseño)."""
    if settings.DATA_SOURCE == "supabase":
        return _get_supabase_cache(settings, force_reload)
    key = _cache_key(settings.EXCEL_PATH)
    existing = _cache_by_path.get(key)
    if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
        # Fase 2 de rendimiento: renovar ANTES de que venza (ver cache_renovacion).
        if cache_renovacion.conviene_renovar(existing.loaded_at, settings.EXCEL_CACHE_TTL_SECONDS):
            cache_renovacion.renovar_en_segundo_plano(
                f"bd_productos:{key}",
                lambda: get_bd_productos_cache(settings, force_reload=True, copia_local=True),
                # Nunca mientras un guardado tiene el candado de ese archivo.
                omitir_si=lambda: _guardado_en_curso(settings),
            )
        return existing

    with _cache_lock:
        # Otra hebra pudo haber recargado mientras esperábamos el lock.
        existing = _cache_by_path.get(key)
        if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
            return existing

        t0 = time.perf_counter()
        mtime, size = _file_signature(settings.EXCEL_PATH)
        # `copia_local` (solo la renovación en segundo plano): se lee una copia
        # para tener abierto el XLSM productivo lo mínimo (ver cache_renovacion).
        with cache_renovacion.copia_local(settings.EXCEL_PATH, (mtime, size), activa=copia_local) as ruta:
            column_map, rows = _load_workbook_rows(ruta)
            t1 = time.perf_counter()
            index_modelo, index_sku = _build_indices(column_map, rows)
            t2 = time.perf_counter()
            tabla_detectada = _detect_table_name(ruta)

        cache = BDProductosCache(
            path=settings.EXCEL_PATH,
            mtime=mtime,
            size=size,
            loaded_at=time.monotonic(),
            column_map=column_map,
            rows=rows,
            index_modelo=index_modelo,
            index_sku=index_sku,
            tabla_detectada=tabla_detectada,
            tiempo_carga_ms=(t1 - t0) * 1000,
            tiempo_indexado_ms=(t2 - t1) * 1000,
        )
        _cache_by_path[key] = cache
        logger.info(
            "BD_PRODUCTOS recargado (%s): %s productos, carga=%.1fms indexado=%.1fms",
            key, len(rows), cache.tiempo_carga_ms, cache.tiempo_indexado_ms,
        )
        return cache


def _get_supabase_cache(settings: Settings, force_reload: bool) -> BDProductosCache:
    """Misma cache, otra fuente (fase 3). Valida solo por TTL: no hay archivo cuya firma comparar."""
    from app.services import supabase_reader

    with _cache_lock:
        existing = _cache_by_path.get("supabase")
        if existing is not None and not force_reload and (
            time.monotonic() - existing.loaded_at <= settings.EXCEL_CACHE_TTL_SECONDS
        ):
            return existing
        t0 = time.perf_counter()
        column_map, rows = supabase_reader.cargar_filas(settings)
        t1 = time.perf_counter()
        index_modelo, index_sku = _build_indices(column_map, rows)
        cache = BDProductosCache(
            path=settings.EXCEL_PATH, mtime=0.0, size=0, loaded_at=time.monotonic(), column_map=column_map,
            rows=rows, index_modelo=index_modelo, index_sku=index_sku, tabla_detectada=None,
            tiempo_carga_ms=(t1 - t0) * 1000, tiempo_indexado_ms=(time.perf_counter() - t1) * 1000,
        )
        _cache_by_path["supabase"] = cache
        logger.info("BD_PRODUCTOS recargado desde Supabase: %s productos, carga=%.1fms", len(rows), cache.tiempo_carga_ms)
        return cache


def _guardado_en_curso(settings: Settings) -> bool:
    """¿Hay un candado de guardado vigente sobre el XLSM? (`lock_service`,
    el mismo que toma `safe_save_service`.) Solo lo LEE."""
    from app.services import lock_service  # import local: evita un ciclo de imports

    info = lock_service.read_lock(settings.LOCK_DIR, settings.EXCEL_PATH)
    return info is not None and not info.is_expired()


def invalidate_cache(path: Optional[Path] = None) -> None:
    """Sin argumento: limpia TODAS las entradas (uso en pruebas/aislamiento
    entre corridas). Con `path`: invalida únicamente la entrada de esa ruta,
    sin afectar la caché de ninguna otra fuente concurrente."""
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
