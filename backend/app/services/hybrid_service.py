"""Clasificación híbrida (sección 20 del encargo) y reserva PROVISIONAL de
Nº ORDEN (sección 19). Todo en memoria -- ninguna reserva se persiste aquí.
"""
from __future__ import annotations

from app.services.excel_reader import BDProductosCache
from app.utils.column_mapping import ColumnMap
from app.utils.normalization import normalize_modelo, normalize_sku


def classify_entry(cache: BDProductosCache, modelo, sku, seen_in_batch: dict) -> tuple[str, int | None]:
    """Devuelve (clasificacion, posicion_en_cache.rows | None).

    Reglas (orden de evaluación):
    1. Modelo o SKU vacío -> INVALIDO.
    2. Ya apareció antes en este mismo lote (mismo Modelo+SKU normalizado) -> DUPLICADO_EN_CARGA.
    3. Modelo y SKU coinciden con la MISMA fila -> EXISTENTE.
    4. Modelo y SKU no existen ninguno de los dos -> NUEVO.
    5. Cualquier otra combinación (uno existe y el otro no, o existen mas
       apuntan a filas distintas) -> CONFLICTIVO, siempre bloqueante.
    """
    modelo_blank = modelo is None or str(modelo).strip() == ""
    sku_blank = sku is None or str(sku).strip() == ""
    if modelo_blank or sku_blank:
        return "INVALIDO", None

    key_m = normalize_modelo(modelo).normalized
    key_s = normalize_sku(sku).normalized
    batch_key = (key_m, key_s)
    if batch_key in seen_in_batch:
        return "DUPLICADO_EN_CARGA", None

    pos_m = cache.index_modelo.get(key_m)
    pos_s = cache.index_sku.get(key_s)

    if pos_m is not None and pos_s is not None:
        if pos_m == pos_s:
            return "EXISTENTE", pos_m
        return "CONFLICTIVO", None  # Modelo y SKU existen pero pertenecen a productos distintos
    if pos_m is not None or pos_s is not None:
        return "CONFLICTIVO", None  # solo uno de los dos existe -> revision bloqueante
    return "NUEVO", None


def max_norden(cache: BDProductosCache, column_map: ColumnMap) -> int:
    header = str(column_map.headers[column_map.col("norden") - 1]).strip()
    maximo = 0
    for row in cache.rows:
        v = row.values.get(header)
        if isinstance(v, (int, float)):
            maximo = max(maximo, int(v))
    return maximo


def reserve_norden(cache: BDProductosCache, column_map: ColumnMap, cantidad: int) -> list[int]:
    """Números consecutivos, en el orden de entrada, sin reutilizar huecos.
    PROVISIONAL: no se guarda ni se reserva de forma permanente en esta etapa."""
    base = max_norden(cache, column_map)
    return [base + 1 + i for i in range(cantidad)]
