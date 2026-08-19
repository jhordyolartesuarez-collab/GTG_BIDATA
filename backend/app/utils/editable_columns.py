"""Catálogo de columnas editables/calculadas de BD_PRODUCTOS, derivado del
mapeo real de encabezados (column_mapping.py) -- única fuente de verdad
reutilizada por el parser TSV, la detección de cambios y la simulación de alta."""
from __future__ import annotations

from app.utils.column_mapping import ColumnMap

CALCULATED_LOGICAL_NAMES = {"norden", "avance", "vigente", "ftweb"}

SINGLE_EDITABLE_LOGICAL_NAMES = (
    "modelo", "sku", "descripcion", "marca", "codigo_familia", "familia",
    "codigo_subfamilia", "subfamilia", "lnegocio", "orden",
    "aplicacion", "recomendaciones", "observaciones",
)


def build_header_index(column_map: ColumnMap) -> dict[str, str]:
    """encabezado real de Excel -> nombre lógico interno (para el parser TSV)."""
    index: dict[str, str] = {}
    for logical, col in column_map.single.items():
        index[str(column_map.headers[col - 1]).strip()] = logical
    for pair in column_map.campo_valor_pairs:
        index[pair.campo_header] = f"campo{pair.numero}"
        index[pair.valor_header] = f"valor{pair.numero}"
    for cp in column_map.carac_pairs:
        index[cp.carac_header] = f"carac{cp.numero}"
        if cp.valor_header:
            index[cp.valor_header] = f"valorpunto{cp.numero}"
    return index


def build_logical_to_header(column_map: ColumnMap) -> dict[str, str]:
    """nombre lógico interno -> encabezado real de Excel (para mostrar en la auditoría)."""
    result: dict[str, str] = {}
    for logical, col in column_map.single.items():
        result[logical] = str(column_map.headers[col - 1]).strip()
    for pair in column_map.campo_valor_pairs:
        result[f"campo{pair.numero}"] = pair.campo_header
        result[f"valor{pair.numero}"] = pair.valor_header
    for cp in column_map.carac_pairs:
        result[f"carac{cp.numero}"] = cp.carac_header
        if cp.valor_header:
            result[f"valorpunto{cp.numero}"] = cp.valor_header
    return result


def is_calculated(logical_name: str) -> bool:
    return logical_name in CALCULATED_LOGICAL_NAMES
