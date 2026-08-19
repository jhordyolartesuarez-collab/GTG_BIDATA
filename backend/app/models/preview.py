"""Modelos de respuesta para /api/products/{modelo}/preview-calculations."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.models.validation import ValidationIssue


class AvancePreview(BaseModel):
    avance_actual: Optional[str]
    avance_propuesto: str
    mensajes_propuestos: list[str]
    errores_bloqueantes: list[ValidationIssue] = Field(default_factory=list)
    advertencias: list[ValidationIssue] = Field(default_factory=list)
    coincide_con_actual: bool


class VigentePreview(BaseModel):
    vigente_actual: Optional[str]
    vigente_calculado: str
    estado_original_zk: Optional[str]
    coincide: str  # COINCIDEN / NO_COINCIDEN / NO_SE_PUDO_DETERMINAR


class FtWebPreview(BaseModel):
    ft_web_actual: Optional[str]
    ft_web_propuesto: str
    coincide: bool
    l_negocio: Optional[str]
    regla_aplicada: str
    advertencias: list[str] = Field(default_factory=list)


class ProductPreviewCalculations(BaseModel):
    modelo: str
    sku: str
    excel_row: int
    avance: AvancePreview
    vigente: VigentePreview
    ft_web: FtWebPreview
