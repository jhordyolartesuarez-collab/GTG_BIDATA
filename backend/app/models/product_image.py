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


# --- Procesamiento de fondo de imágenes (fase 2026-08-29) -----------------

#: Sección 6 del encargo: las 6 clasificaciones exactas, ninguna más.
ImageBackgroundClassification = Literal[
    "ALPHA_TRANSPARENCY_OK",
    "CHECKERBOARD_EMBEDDED",
    "UNIFORM_BACKGROUND",
    "COMPLEX_BACKGROUND",
    "ALREADY_PROCESSED",
    "INDETERMINATE",
]

ImageBackgroundMethod = Literal["NINGUNO", "FLOOD_FILL_UNIFORME", "CHECKERBOARD_TILE"]

ImageBackgroundReviewState = Literal["PENDIENTE_REVISION", "APROBADA", "RECHAZADA", "USAR_ORIGINAL"]


class ImageBackgroundState(BaseModel):
    """Estado del último análisis/derivado de fondo para un SKU. Nunca incluye
    ruta física ni hash completo por defecto (huella corta, sección 6.14 /
    principio general de la interfaz)."""

    sku: str
    carpeta: Optional[Literal["safari", "autopartes"]] = None
    clasificacion: ImageBackgroundClassification
    metodo: ImageBackgroundMethod
    tiene_derivado: bool
    hash_original_corto: Optional[str] = None
    hash_derivado_corto: Optional[str] = None
    estado_revision: Optional[ImageBackgroundReviewState] = None
    creado_at: Optional[str] = None
    usuario: Optional[str] = None
    revisado_por: Optional[str] = None
    revisado_at: Optional[str] = None


class ImageBackgroundDecisionRequest(BaseModel):
    decision: Literal["APROBADA", "RECHAZADA", "USAR_ORIGINAL"]
