"""VIGENTE: consulta a ZK_ORDENAMIENTO.xlsx!TOTAL_ZK. Solo lectura, nunca escribe ZK.

Reproduce la clave real de la fórmula observada en auditoría:
    =IFERROR(VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0),VLOOKUP(TEXT(A2,"0"),...))
clave = TOTAL_ZK.CODIGO (columna A), resultado = TOTAL_ZK.ESTADO (columna I),
comparación insensible a mayúsculas y tolerante a Modelo numérico vs texto
(normalize_modelo ya resuelve ambos casos, igual que hace TEXT(A2,"0") en Excel).

Caché con el mismo criterio que excel_reader.py: invalidada por tamaño/fecha
de archivo + TTL de EXCEL_CACHE_TTL_SECONDS.

Etapa 5 -- corrección del riesgo de concurrencia documentado en
docs/XML_WRITER_PROTOTYPE.md sección 20 y docs/ROUNDTRIP... : la Etapa 4
tenía un ÚNICO slot de caché global (`_cache: Optional[ZKCache]`), por lo
que consultar un ZK distinto (p.ej. una fixture de prueba) pisaba
temporalmente la caché del ZK real para TODO el proceso, obligando a un
patrón de "aislar y luego invalidar" (`xlsm_xml_writer._consultar_vigente_aislado`)
que era inseguro bajo solicitudes concurrentes reales. Ahora la caché es un
DICCIONARIO indexado por la ruta RESUELTA del archivo ZK (`str(Path.resolve())`),
protegido por un `threading.Lock` (FastAPI con rutas `def` síncronas corre en
un threadpool, no en un único hilo) -- dos fuentes distintas (ZK real y una
fixture) conviven en caches separadas sin contaminarse, y dos hilos
consultando la MISMA fuente comparten la misma entrada sin condición de
carrera al leer/reemplazar el diccionario. Etapa 6: el lock también
serializa la RECARGA en sí (no solo la sustitución del diccionario) -- ver
el docstring de `get_zk_cache` para el detalle del problema real que esto
corrigió (contienda de E/S bajo solicitudes concurrentes con caché fría).
"""
from __future__ import annotations

import functools
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

import openpyxl

from app.core import cache_renovacion
from app.core.config import Settings
from app.core.exceptions import ExcelFileNotFoundError, ExcelReadError, SheetNotFoundError
from app.core.logging import get_logger
from app.utils.normalization import normalize_modelo

SHEET_NAME = "TOTAL_ZK"
CODIGO_HEADER = "CODIGO"
ESTADO_HEADER = "ESTADO"

logger = get_logger()

VigenteEstado = Literal["VIGENTE", "DESCONTINUADO", "NO_ENCONTRADO", "AMBIGUO", "ERROR_FUENTE"]


@dataclass
class ZKCache:
    path: Path
    mtime: float
    size: int
    loaded_at: float
    index_codigo: dict[str, str]   # CODIGO normalizado -> ESTADO original (tal cual en la celda)
    duplicados: dict[str, int]      # CODIGO normalizado -> cantidad de apariciones, solo si > 1
    total_filas: int
    tiempo_carga_ms: float


_cache_by_path: dict[str, ZKCache] = {}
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


def _cache_is_valid(cache: ZKCache, ttl_seconds: int) -> bool:
    mtime, size = _file_signature(cache.path)
    if mtime != cache.mtime or size != cache.size:
        return False
    return (time.monotonic() - cache.loaded_at) <= ttl_seconds


def _load_zk(path: Path) -> tuple[dict[str, str], dict[str, int], int]:
    if not path.exists():
        raise ExcelFileNotFoundError(f"ZK_ORDENAMIENTO.xlsx no existe en '{path}'.")
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ExcelReadError(f"No se pudo abrir ZK_ORDENAMIENTO.xlsx ('{path}'): {exc}") from exc

    try:
        if SHEET_NAME not in wb.sheetnames:
            raise SheetNotFoundError(
                f"La hoja '{SHEET_NAME}' no existe en ZK_ORDENAMIENTO.xlsx. Hojas: {wb.sheetnames}."
            )
        ws = wb[SHEET_NAME]
        rows_iter = ws.iter_rows(values_only=True)
        headers = list(next(rows_iter, ()) or ())
        header_index = {str(h).strip(): i for i, h in enumerate(headers) if h is not None}

        if CODIGO_HEADER not in header_index or ESTADO_HEADER not in header_index:
            raise SheetNotFoundError(
                f"La hoja '{SHEET_NAME}' no tiene las columnas esperadas '{CODIGO_HEADER}'/'{ESTADO_HEADER}'."
            )
        codigo_idx = header_index[CODIGO_HEADER]
        estado_idx = header_index[ESTADO_HEADER]

        index: dict[str, str] = {}
        counts: dict[str, int] = {}
        total = 0
        for row in rows_iter:
            if row is None:
                continue
            codigo = row[codigo_idx] if codigo_idx < len(row) else None
            estado = row[estado_idx] if estado_idx < len(row) else None
            if codigo is None:
                continue
            total += 1
            key = normalize_modelo(codigo).normalized
            if not key:
                continue
            counts[key] = counts.get(key, 0) + 1
            if key not in index:
                index[key] = str(estado).strip() if estado is not None else ""

        duplicados = {k: n for k, n in counts.items() if n > 1}
        return index, duplicados, total
    finally:
        wb.close()


def get_zk_cache(settings: Settings, force_reload: bool = False, *, copia_local: bool = False) -> ZKCache:
    """Etapa 6: corregido el "double-checked locking" para que la RECARGA
    también quede serializada, no solo la sustitución del diccionario.

    El diseño original de la Etapa 5 hacía la lectura del archivo (I/O)
    FUERA del lock, razonando que así "dos hilos con la misma caché vencida
    pueden leer en paralelo sin bloquearse". Esa lectura demostró ser
    costosa (~14-15s en frío para TOTAL_ZK, 18,013 filas) y, en la práctica,
    ese razonamiento permitía justo el problema que se quería evitar: N
    hilos que detectan la caché vencida al mismo tiempo terminan haciendo N
    parseos completos en paralelo, compitiendo por CPU/E-S en vez de
    ayudarse. Se comprobó en vivo ejercitando el dashboard desde el frontend
    (Etapa 6): 4 llamadas concurrentes dispararon 8 recargas simultáneas de
    ZK_ORDENAMIENTO.xlsx. Con el lock envolviendo también la recarga, solo
    la PRIMERA hebra que detecta la caché vencida la recarga; las demás
    esperan brevemente y reciben la misma caché ya fresca -- el costo de
    serializar ese único evento (una vez por TTL) es muchísimo menor que el
    de N parseos redundantes compitiendo entre sí. Mismo patrón ya aplicado
    a `excel_reader.get_bd_productos_cache`."""
    key = _cache_key(settings.ZK_PATH)
    existing = _cache_by_path.get(key)
    if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
        # Fase 2 de rendimiento: renovar ANTES de que venza (ver cache_renovacion).
        # Nunca devuelve una caché vencida: la regla de VIGENTE no cambia.
        if cache_renovacion.conviene_renovar(existing.loaded_at, settings.EXCEL_CACHE_TTL_SECONDS):
            cache_renovacion.renovar_en_segundo_plano(
                f"zk_vigente:{key}", lambda: get_zk_cache(settings, force_reload=True, copia_local=True),
            )
        return existing

    with _cache_lock:
        existing = _cache_by_path.get(key)
        if existing is not None and not force_reload and _cache_is_valid(existing, settings.EXCEL_CACHE_TTL_SECONDS):
            return existing

        t0 = time.perf_counter()
        mtime, size = _file_signature(settings.ZK_PATH)
        with cache_renovacion.copia_local(settings.ZK_PATH, (mtime, size), activa=copia_local) as ruta:
            index_codigo, duplicados, total = _load_zk(ruta)
        t1 = time.perf_counter()

        cache = ZKCache(
            path=settings.ZK_PATH,
            mtime=mtime,
            size=size,
            loaded_at=time.monotonic(),
            index_codigo=index_codigo,
            duplicados=duplicados,
            total_filas=total,
            tiempo_carga_ms=(t1 - t0) * 1000,
        )
        _cache_by_path[key] = cache
        logger.info(
            "ZK_ORDENAMIENTO recargado (%s): %s filas TOTAL_ZK, carga=%.1fms", key, total, cache.tiempo_carga_ms,
        )
        return cache


def invalidate_cache(path: Optional[Path] = None) -> None:
    """Sin argumento: limpia TODAS las entradas (uso en pruebas/aislamiento
    entre corridas). Con `path`: invalida únicamente la entrada de esa ruta,
    sin afectar la caché de ninguna otra fuente concurrente -- este es el
    modo que debe usarse en código de producción; invalidar TODO el
    diccionario ya no es necesario para aislar una fuente de otra (cada ruta
    tiene su propia entrada), y solo debe usarse para limpieza de pruebas."""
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


@dataclass
class VigenteResult:
    estado: VigenteEstado
    estado_original: Optional[str]
    modelo_original: str
    modelo_normalizado: str


def consultar_vigente(settings: Settings, modelo, *, cache: Optional[ZKCache] = None) -> VigenteResult:
    """`cache` permite pasar una `ZKCache` YA resuelta.

    Sin ella, cada llamada resuelve la caché por su cuenta, y eso cuesta dos
    accesos al sistema de archivos: `_cache_key` (`Path.resolve()`) y
    `_cache_is_valid` (`Path.stat()`). Es irrelevante en una consulta suelta,
    pero el dashboard llama a esta función una vez POR PRODUCTO: 7.577
    productos x 2 = 15.156 accesos por construcción, medidos. Sobre SMB cada
    uno es un viaje de red (~7,4 ms), lo que convertía una agregación de
    segundos en una de minutos.

    Quien recorre muchos productos resuelve la caché UNA vez y la pasa aquí;
    las consultas de un solo producto siguen sin pasar nada y conservan la
    comprobación de frescura por llamada, que es la correcta para ellas.
    """
    normalized = normalize_modelo(modelo)
    if cache is None:
        try:
            cache = get_zk_cache(settings)
        except (ExcelFileNotFoundError, ExcelReadError) as exc:
            logger.error("VIGENTE: fuente ZK no disponible: %s", exc.mensaje)
            return VigenteResult(
                estado="ERROR_FUENTE",
                estado_original=None,
                modelo_original=normalized.original_str,
                modelo_normalizado=normalized.normalized,
            )

    key = normalized.normalized
    if key in cache.duplicados:
        return VigenteResult(
            estado="AMBIGUO",
            estado_original=cache.index_codigo.get(key),
            modelo_original=normalized.original_str,
            modelo_normalizado=key,
        )
    estado_original = cache.index_codigo.get(key)
    if estado_original is None:
        return VigenteResult(
            estado="NO_ENCONTRADO",
            estado_original=None,
            modelo_original=normalized.original_str,
            modelo_normalizado=key,
        )
    estado_upper = estado_original.strip().upper()
    if estado_upper == "VIGENTE":
        estado: VigenteEstado = "VIGENTE"
    elif estado_upper == "DESCONTINUADO":
        estado = "DESCONTINUADO"
    else:
        estado = "AMBIGUO"  # valor distinto de los dos únicos conocidos hoy
    return VigenteResult(
        estado=estado,
        estado_original=estado_original,
        modelo_original=normalized.original_str,
        modelo_normalizado=key,
    )


def comparar_con_ck(vigente_calculado: VigenteResult, vigente_actual_ck) -> str:
    """COINCIDEN / NO_COINCIDEN / NO_SE_PUDO_DETERMINAR -- en esta etapa solo se reporta, no se corrige."""
    if vigente_calculado.estado in ("ERROR_FUENTE", "AMBIGUO", "NO_ENCONTRADO"):
        return "NO_SE_PUDO_DETERMINAR"
    actual = str(vigente_actual_ck).strip().upper() if vigente_actual_ck is not None else ""
    calculado = vigente_calculado.estado_original.strip().upper() if vigente_calculado.estado_original else ""
    return "COINCIDEN" if actual == calculado else "NO_COINCIDEN"
