"""Normalización EXCLUSIVA para comparar/buscar. Nunca se usa para mostrar
al usuario ni para sobrescribir el valor original de una celda.

No se eliminan: guiones, puntos, barras, espacios interiores, ceros iniciales.
Solo se recorta espacio al inicio/fin y se compara sin distinguir mayúsculas.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NormalizedValue:
    original: Any       # valor tal cual viene de Excel (str, int, float o None)
    original_str: str    # representación de texto del valor original, sin alterar
    normalized: str       # clave usada exclusivamente para comparar/buscar


def _to_text(value: Any) -> str:
    """Representación de texto de una celda preservando su forma visible.

    Un entero guardado como float sin parte decimal (241208.0) se muestra como
    "241208", igual que Excel y que la propia fórmula VIGENTE (`TEXT(A2,"0")`).
    """
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    return str(value)


def normalize_identifier(value: Any) -> NormalizedValue:
    original_str = _to_text(value)
    normalized = original_str.strip().upper()
    return NormalizedValue(original=value, original_str=original_str, normalized=normalized)


def normalize_modelo(value: Any) -> NormalizedValue:
    return normalize_identifier(value)


def normalize_sku(value: Any) -> NormalizedValue:
    return normalize_identifier(value)


def is_blank(value: Any) -> bool:
    """Celda vacía = None o cadena que tras trim queda vacía (regla Campo/Valor)."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return False
