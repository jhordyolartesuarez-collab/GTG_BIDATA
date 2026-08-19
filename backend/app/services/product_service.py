"""Construye objetos Product (Pydantic) a partir de una fila cruda de
BD_PRODUCTOS + el mapeo de columnas, y expone la consulta individual por
Modelo y por SKU sobre la caché de excel_reader. Solo lectura.
"""
from __future__ import annotations

from typing import Optional

from app.core.config import Settings
from app.models.product import CampoValorItem, CaracItem, Product
from app.services.excel_reader import ProductRow, get_bd_productos_cache
from app.utils.column_mapping import ColumnMap
from app.utils.normalization import normalize_modelo, normalize_sku


def _text_or_none(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str) and value.strip() == "":
        return None
    return value if isinstance(value, str) else str(value)


def row_to_product(row: ProductRow, column_map: ColumnMap) -> Product:
    headers = column_map.headers

    def h(logical_name: str) -> str:
        return str(headers[column_map.col(logical_name) - 1]).strip()

    especificaciones = [
        CampoValorItem(
            numero=pair.numero,
            campo_header=pair.campo_header,
            valor_header=pair.valor_header,
            campo=_text_or_none(row.values.get(pair.campo_header)),
            valor=_text_or_none(row.values.get(pair.valor_header)),
        )
        for pair in column_map.campo_valor_pairs
    ]

    caracteristicas = [
        CaracItem(
            numero=cp.numero,
            carac_header=cp.carac_header,
            valor_header=cp.valor_header,
            carac=_text_or_none(row.values.get(cp.carac_header)),
            valor=_text_or_none(row.values.get(cp.valor_header)) if cp.valor_header else None,
        )
        for cp in column_map.carac_pairs
    ]

    return Product(
        excel_row=row.excel_row,
        modelo=row.values.get(h("modelo")),
        sku=row.values.get(h("sku")),
        descripcion=_text_or_none(row.values.get(h("descripcion"))),
        marca=_text_or_none(row.values.get(h("marca"))),
        codigo_familia=_text_or_none(row.values.get(h("codigo_familia"))),
        familia=_text_or_none(row.values.get(h("familia"))),
        codigo_subfamilia=_text_or_none(row.values.get(h("codigo_subfamilia"))),
        subfamilia=_text_or_none(row.values.get(h("subfamilia"))),
        l_negocio=_text_or_none(row.values.get(h("lnegocio"))),
        orden=row.values.get(h("orden")),
        aplicacion=_text_or_none(row.values.get(h("aplicacion"))),
        recomendaciones=_text_or_none(row.values.get(h("recomendaciones"))),
        observaciones=_text_or_none(row.values.get(h("observaciones"))),
        especificaciones=especificaciones,
        caracteristicas=caracteristicas,
        n_orden=row.values.get(h("norden")),
        avance_actual=_text_or_none(row.values.get(h("avance"))),
        vigente_actual=_text_or_none(row.values.get(h("vigente"))),
        ft_web_actual=_text_or_none(row.values.get(h("ftweb"))),
        columnas_originales=dict(row.values),  # dict preserva el orden real del Excel
    )


def get_by_modelo(settings: Settings, modelo) -> Optional[tuple[Product, ProductRow]]:
    cache = get_bd_productos_cache(settings)
    pos = cache.index_modelo.get(normalize_modelo(modelo).normalized)
    if pos is None:
        return None
    row = cache.rows[pos]
    return row_to_product(row, cache.column_map), row


def get_by_sku(settings: Settings, sku) -> Optional[tuple[Product, ProductRow]]:
    cache = get_bd_productos_cache(settings)
    pos = cache.index_sku.get(normalize_sku(sku).normalized)
    if pos is None:
        return None
    row = cache.rows[pos]
    return row_to_product(row, cache.column_map), row
