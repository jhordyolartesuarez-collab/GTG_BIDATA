"""Modelo de respuesta del endpoint de estado de imagen de producto (Etapa 9).

Nunca incluye ruta local, estructura de carpetas, nombre de usuario Windows,
ni OneDrive -- solo el estado lógico y metadatos no sensibles.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

ImageStatus = Literal["ENCONTRADA", "NO_ENCONTRADA", "VACIA", "ILEGIBLE", "AMBIGUA"]


class ProductImageStatus(BaseModel):
    sku: str
    status: ImageStatus
    content_type: Optional[str] = None
    size_bytes: Optional[int] = None
    advertencia: Optional[str] = None
