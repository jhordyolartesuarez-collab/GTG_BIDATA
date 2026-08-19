"""Modelo de producto. Combina campos principales tipados + lista estructurada
de especificaciones + diccionario ordenado con TODAS las columnas originales
(las ~90), para no perder nada sin volverse un esquema rígido imposible de mantener.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class CampoValorItem(BaseModel):
    numero: int
    campo_header: str
    valor_header: str
    campo: Optional[str] = None
    valor: Optional[str] = None


class CaracItem(BaseModel):
    numero: int
    carac_header: str
    valor_header: Optional[str] = None
    carac: Optional[str] = None
    valor: Optional[str] = None


class Product(BaseModel):
    excel_row: int = Field(..., description="Fila real en BD_PRODUCTOS (metadato interno, no editable en esta etapa)")

    modelo: Any
    sku: Any
    descripcion: Optional[str] = None
    marca: Optional[str] = None
    codigo_familia: Optional[str] = None
    familia: Optional[str] = None
    codigo_subfamilia: Optional[str] = None
    subfamilia: Optional[str] = None
    l_negocio: Optional[str] = None
    orden: Any = None
    aplicacion: Optional[str] = None
    recomendaciones: Optional[str] = None
    observaciones: Optional[str] = None

    especificaciones: list[CampoValorItem] = Field(default_factory=list)
    caracteristicas: list[CaracItem] = Field(default_factory=list)

    n_orden: Any = None
    avance_actual: Optional[str] = None
    vigente_actual: Optional[str] = None
    ft_web_actual: Optional[str] = None

    columnas_originales: dict[str, Any] = Field(
        default_factory=dict,
        description="Las ~90 columnas originales, encabezado -> valor, en el orden real del Excel. "
        "Ningún valor aquí está normalizado; es exactamente lo que hay en la celda.",
    )
