"""Ruta de validación de las 31 parejas Campo/Valor de un producto puntual.
Separada de products.py por responsabilidad (sección 7 del encargo), montada
bajo el mismo prefijo /api/products.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.exceptions import ProductNotFoundError
from app.core.response import success_response
from app.services import product_service, validation_service

router = APIRouter(prefix="/api/products", tags=["validation"])


@router.get("/{modelo}/validation")
def product_validation(modelo: str, settings: Settings = Depends(get_settings)):
    found = product_service.get_by_modelo(settings, modelo)
    if found is None:
        raise ProductNotFoundError(f"No se encontró ningún producto con Modelo '{modelo}'.")
    product, _row = found
    return success_response(validation_service.validar_producto(product))
