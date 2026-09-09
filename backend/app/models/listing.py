"""Modelos de listado paginado de productos (Etapa 6) -- consumido por la
grilla del frontend. Deliberadamente NO recalcula AVANCE/VIGENTE/FT.WEB por
fila (eso ya cuesta ~1.5s para los 7,571 productos completos, ver
dashboard_service); expone los valores ACTUALES cacheados en el Excel, que
es lo que la sección 18 del encargo pide mostrar en la grilla de resultados.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

OrdenListado = Literal["modelo", "sku", "marca", "familia", "excel_row"]


class ProductListItem(BaseModel):
    excel_row: int
    modelo: str
    sku: str
    descripcion: Optional[str] = None
    marca: Optional[str] = None
    familia: Optional[str] = None
    subfamilia: Optional[str] = None
    l_negocio: Optional[str] = None
    n_orden: Optional[str] = None
    avance_actual: Optional[str] = None
    vigente_actual: Optional[str] = None
    ft_web_actual: Optional[str] = None
    tiene_errores_campo_valor: bool = False
    #: Ids del catálogo de `pending_flags` que cumple este producto. Es lo que
    #: permite a la interfaz explicar POR QUÉ una fila salió en un filtro de
    #: pendientes, sin volver a evaluar la regla en TypeScript.
    banderas: list[str] = []


class PagedProductList(BaseModel):
    items: list[ProductListItem]
    page: int
    page_size: int
    total_items: int
    total_pages: int


class FacetOptions(BaseModel):
    marcas: list[str]
    familias: list[str]
    subfamilias: list[str]
    lineas_negocio: list[str]
