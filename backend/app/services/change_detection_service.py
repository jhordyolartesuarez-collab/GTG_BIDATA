"""Detección de cambios columna por columna (modo EDIT). Regla confirmada:
valor propuesto vacío + valor anterior con contenido => BORRADO, el valor
final propuesto queda vacío (NO se conserva automáticamente el anterior).

Interpretación aplicada para las 4 categorías pedidas (no completamente
explícita en el encargo, documentada aquí para que quede trazable):
  SIN_CAMBIO   : anterior y propuesto son iguales (incluye ambos vacíos).
  NUEVO_VALOR  : anterior vacío, propuesto con contenido (se llena un campo vacío).
  MODIFICADO   : anterior y propuesto con contenido, pero distintos.
  BORRADO      : anterior con contenido, propuesto vacío.
"""
from __future__ import annotations

from app.models.audit import ColumnChange
from app.models.product import Product
from app.utils.column_mapping import ColumnMap
from app.utils.editable_columns import CALCULATED_LOGICAL_NAMES, SINGLE_EDITABLE_LOGICAL_NAMES, build_logical_to_header


# El nombre lógico de columna ("lnegocio", ver column_mapping.py) no siempre
# coincide con el nombre del atributo Pydantic de Product ("l_negocio") --
# se resuelve explícitamente para no depender de que ambos coincidan por casualidad.
_LOGICAL_TO_PRODUCT_FIELD = {"lnegocio": "l_negocio"}


def _current_value_map(product: Product) -> dict[str, str | None]:
    values: dict[str, str | None] = {}
    for name in SINGLE_EDITABLE_LOGICAL_NAMES:
        field = _LOGICAL_TO_PRODUCT_FIELD.get(name, name)
        v = getattr(product, field, None)
        values[name] = None if v is None else str(v)
    for item in product.especificaciones:
        values[f"campo{item.numero}"] = item.campo
        values[f"valor{item.numero}"] = item.valor
    for item in product.caracteristicas:
        values[f"carac{item.numero}"] = item.carac
        if item.valor_header:
            values[f"valorpunto{item.numero}"] = item.valor
    return values


def detect_changes(product: Product, column_map: ColumnMap, proposed: dict) -> tuple[list[ColumnChange], list[str]]:
    current = _current_value_map(product)
    header_by_logical = build_logical_to_header(column_map)
    changes: list[ColumnChange] = []
    warnings: list[str] = []

    for calc_name in CALCULATED_LOGICAL_NAMES:
        if proposed.get(calc_name) not in (None, ""):
            warnings.append(
                f"Se recibió un valor para '{header_by_logical.get(calc_name, calc_name)}' "
                "pero es una columna calculada; se ignora y se recalcula."
            )

    for logical, current_value in current.items():
        proposed_value = proposed.get(logical)
        current_blank = current_value is None or str(current_value).strip() == ""
        proposed_blank = proposed_value is None or str(proposed_value).strip() == ""

        if current_blank and proposed_blank:
            continue
        if current_blank and not proposed_blank:
            tipo = "NUEVO_VALOR"
        elif not current_blank and proposed_blank:
            tipo = "BORRADO"
        elif str(current_value).strip() == str(proposed_value).strip():
            continue
        else:
            tipo = "MODIFICADO"

        changes.append(ColumnChange(
            columna=logical,
            encabezado=header_by_logical.get(logical, logical),
            valor_anterior=current_value,
            valor_propuesto=proposed_value,
            tipo_cambio=tipo,
            calculado=False,
            editable=True,
        ))

    return changes, warnings


def apply_changes(product: Product, changes: list[ColumnChange]) -> None:
    """Aplica los cambios detectados sobre una COPIA en memoria de `product`
    (el llamador es responsable de pasar una copia, ver audit_service)."""
    for ch in changes:
        logical = ch.columna
        new_value = ch.valor_propuesto
        if logical.startswith("valorpunto"):
            numero = int(logical[len("valorpunto"):])
            for item in product.caracteristicas:
                if item.numero == numero:
                    item.valor = new_value
        elif logical.startswith("campo"):
            numero = int(logical[len("campo"):])
            for item in product.especificaciones:
                if item.numero == numero:
                    item.campo = new_value
        elif logical.startswith("valor"):
            numero = int(logical[len("valor"):])
            for item in product.especificaciones:
                if item.numero == numero:
                    item.valor = new_value
        elif logical.startswith("carac"):
            numero = int(logical[len("carac"):])
            for item in product.caracteristicas:
                if item.numero == numero:
                    item.carac = new_value
        else:
            setattr(product, _LOGICAL_TO_PRODUCT_FIELD.get(logical, logical), new_value)
