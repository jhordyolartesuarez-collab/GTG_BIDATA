"""Búsqueda individual y masiva sobre BD_PRODUCTOS. No escribe nada.

Búsqueda masiva: acepta lista JSON o texto pegado (una entrada por línea,
\\r\\n o \\n, líneas vacías descartadas, tabulación accidental de una sola
columna tolerada tomando el primer valor). Clasifica cada entrada según la
sección 15/16 del encargo, incluida la detección automática Modelo/SKU.
"""
from __future__ import annotations

import re
import time

from app.core.config import Settings
from app.core.exceptions import BulkInputError, TooManyItemsError
from app.models.search import (
    BulkSearchItemResult,
    BulkSearchRequest,
    BulkSearchResponse,
    SingleSearchResult,
)
from app.services.add_from_zk_service import resolver_identidad_zk, resolver_identidad_zk_auto
from app.services.excel_reader import BDProductosCache, get_bd_productos_cache
from app.services.product_service import get_by_modelo, get_by_sku, row_to_product
from app.utils.normalization import NormalizedValue, normalize_modelo, normalize_sku

_LINE_SPLIT_RE = re.compile(r"\r\n|\r|\n")


def _advertencias(original_str: str) -> list[str]:
    advertencias = []
    if original_str != original_str.strip():
        advertencias.append("Se recortaron espacios al inicio/fin para la búsqueda.")
    if any(c.isalpha() for c in original_str) and original_str != original_str.upper():
        advertencias.append("La búsqueda no distingue mayúsculas de minúsculas.")
    return advertencias


def buscar_por_modelo(settings: Settings, modelo: str) -> SingleSearchResult:
    normalized: NormalizedValue = normalize_modelo(modelo)
    found = get_by_modelo(settings, modelo)
    if found is None:
        return SingleSearchResult(
            encontrado=False,
            valor_original=normalized.original_str,
            valor_normalizado=normalized.normalized,
            advertencias=_advertencias(normalized.original_str),
        )
    product, row = found
    return SingleSearchResult(
        encontrado=True,
        producto=product,
        excel_row=row.excel_row,
        valor_original=normalized.original_str,
        valor_normalizado=normalized.normalized,
        tipo_coincidencia="MODELO",
        advertencias=_advertencias(normalized.original_str),
    )


def buscar_por_sku(settings: Settings, sku: str) -> SingleSearchResult:
    normalized = normalize_sku(sku)
    found = get_by_sku(settings, sku)
    if found is None:
        return SingleSearchResult(
            encontrado=False,
            valor_original=normalized.original_str,
            valor_normalizado=normalized.normalized,
            advertencias=_advertencias(normalized.original_str),
        )
    product, row = found
    return SingleSearchResult(
        encontrado=True,
        producto=product,
        excel_row=row.excel_row,
        valor_original=normalized.original_str,
        valor_normalizado=normalized.normalized,
        tipo_coincidencia="SKU",
        advertencias=_advertencias(normalized.original_str),
    )


def parse_bulk_input(request: BulkSearchRequest) -> list[str]:
    """Lista JSON + texto pegado -> lista de strings, orden preservado, filas vacías fuera."""
    crudas: list[str] = list(request.entradas or [])
    if request.texto_pegado:
        crudas.extend(_LINE_SPLIT_RE.split(request.texto_pegado))

    limpio: list[str] = []
    for entrada in crudas:
        if entrada is None:
            continue
        valor = entrada.split("\t")[0] if "\t" in entrada else entrada
        valor = valor.strip()
        if valor:
            limpio.append(valor)
    return limpio


def _clasificar(cache: BDProductosCache, key: str, tipo: str):
    """Devuelve (estado, tipo_coincidencia, posicion_en_rows | None)."""
    pos_modelo = cache.index_modelo.get(key)
    pos_sku = cache.index_sku.get(key)

    if tipo == "modelo":
        return ("ENCONTRADO_POR_MODELO", "MODELO", pos_modelo) if pos_modelo is not None else ("NO_ENCONTRADO", None, None)
    if tipo == "sku":
        return ("ENCONTRADO_POR_SKU", "SKU", pos_sku) if pos_sku is not None else ("NO_ENCONTRADO", None, None)

    # tipo == "auto": no se asume que todo número es SKU ni que todo texto es Modelo,
    # se compara contra los dos índices reales (sección 16 del encargo).
    if pos_modelo is not None and pos_sku is not None:
        if pos_modelo == pos_sku:
            return "ENCONTRADO_POR_MODELO", "MODELO_Y_SKU", pos_modelo
        return "AMBIGUO", None, None  # Modelo y SKU coinciden, pero pertenecen a productos distintos
    if pos_modelo is not None:
        return "ENCONTRADO_POR_MODELO", "MODELO", pos_modelo
    if pos_sku is not None:
        return "ENCONTRADO_POR_SKU", "SKU", pos_sku
    return "NO_ENCONTRADO", None, None


def buscar_masivo(settings: Settings, request: BulkSearchRequest) -> BulkSearchResponse:
    t0 = time.perf_counter()
    entradas = parse_bulk_input(request)
    if not entradas:
        raise BulkInputError("La entrada masiva no contiene ningún valor válido después de limpiarla.")
    if len(entradas) > settings.MAX_BULK_SEARCH_ITEMS:
        raise TooManyItemsError(
            f"Se recibieron {len(entradas)} elementos; el máximo permitido es {settings.MAX_BULK_SEARCH_ITEMS}."
        )

    cache = get_bd_productos_cache(settings)
    vistos: dict[str, int] = {}
    resultados: list[BulkSearchItemResult] = []
    contadores = {"encontrado": 0, "no_encontrado": 0, "duplicado": 0, "ambiguo": 0, "invalida": 0}

    for posicion, entrada in enumerate(entradas, start=1):
        normalized = normalize_modelo(entrada)  # misma normalización de texto sirve para Modelo o SKU
        key = normalized.normalized
        if not key:
            resultados.append(BulkSearchItemResult(
                posicion=posicion, entrada_original=entrada, entrada_normalizada=key,
                estado="ENTRADA_INVALIDA", mensaje="La entrada quedó vacía tras normalizar.",
            ))
            contadores["invalida"] += 1
            continue

        dup_key = f"{request.tipo}:{key}"
        if dup_key in vistos:
            resultados.append(BulkSearchItemResult(
                posicion=posicion, entrada_original=entrada, entrada_normalizada=key,
                estado="DUPLICADO_EN_CONSULTA",
                mensaje=f"Ya apareció en la posición {vistos[dup_key]} de esta misma consulta.",
            ))
            contadores["duplicado"] += 1
            continue
        vistos[dup_key] = posicion

        estado, tipo_coincidencia, producto_pos = _clasificar(cache, key, request.tipo)
        producto = None
        if producto_pos is not None:
            producto = row_to_product(cache.rows[producto_pos], cache.column_map)

        zk = None
        if estado == "NO_ENCONTRADO":
            # ALTA DESDE ZK (sección 5 del encargo): una entrada no encontrada
            # en BD_PRODUCTOS puede existir en ZK_ORDENAMIENTO.xlsx. Nunca
            # cambia `estado` (evita romper los contadores/consumidores ya
            # existentes de este endpoint) -- se distingue leyendo `zk`.
            if request.tipo == "modelo":
                zk = resolver_identidad_zk(settings, modelo=entrada, sku=None)
            elif request.tipo == "sku":
                zk = resolver_identidad_zk(settings, modelo=None, sku=entrada)
            else:
                zk = resolver_identidad_zk_auto(settings, entrada)

        resultados.append(BulkSearchItemResult(
            posicion=posicion, entrada_original=entrada, entrada_normalizada=key,
            estado=estado, tipo_coincidencia=tipo_coincidencia, producto=producto, zk=zk,
        ))
        if estado in ("ENCONTRADO_POR_MODELO", "ENCONTRADO_POR_SKU"):
            contadores["encontrado"] += 1
        elif estado == "AMBIGUO":
            contadores["ambiguo"] += 1
        else:
            contadores["no_encontrado"] += 1

    t1 = time.perf_counter()
    return BulkSearchResponse(
        total_recibido=len(entradas),
        total_validas=len(entradas) - contadores["invalida"],
        total_encontrado=contadores["encontrado"],
        total_no_encontrado=contadores["no_encontrado"],
        total_duplicado=contadores["duplicado"],
        total_ambiguo=contadores["ambiguo"],
        total_invalida=contadores["invalida"],
        resultados=resultados,
        tiempo_procesamiento_ms=(t1 - t0) * 1000,
    )
