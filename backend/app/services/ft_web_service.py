"""Simulación en memoria de FT. WEB con la regla ACTUAL, sin cambios.

Decisión confirmada por el usuario (2026-08-04, ver docs/REGLAS_NEGOCIO.md):
se mantiene la fórmula tal cual está en el Excel, sin agregar una condición
basada en VIGENTE aunque el producto esté DESCONTINUADO.
"""
from __future__ import annotations

from app.models.preview import FtWebPreview
from app.models.product import Product
from app.utils.normalization import is_blank

_AUTOPARTES_MAQUINARIA = {"AUTOPARTES", "MAQUINARIA"}
_SIEMPRE_SI = {"MERCHANDISING", "OTROS", "REPUESTOS"}


def calcular_ft_web_propuesto(product: Product, avance_propuesto: str) -> FtWebPreview:
    advertencias: list[str] = []
    l_negocio = (product.l_negocio or "").strip().upper()

    if l_negocio in _AUTOPARTES_MAQUINARIA:
        propuesto = "SI" if is_blank(avance_propuesto) else "NO"
        regla = f"{l_negocio}: SI si AVANCE propuesto está vacío, NO si tiene pendientes."
    elif l_negocio in _SIEMPRE_SI:
        propuesto = "SI"
        regla = f"{l_negocio}: siempre SI."
    else:
        propuesto = ""
        regla = f"L.NEGOCIO '{product.l_negocio}' no está contemplado por la regla actual; devuelve vacío."
        advertencias.append(
            f"Línea de negocio inesperada: '{product.l_negocio}'. No estaba entre las 5 categorías observadas en la auditoría."
        )

    actual = (product.ft_web_actual or "").strip().upper()
    coincide = actual == propuesto

    return FtWebPreview(
        ft_web_actual=product.ft_web_actual,
        ft_web_propuesto=propuesto,
        coincide=coincide,
        l_negocio=product.l_negocio,
        regla_aplicada=regla,
        advertencias=advertencias,
    )
