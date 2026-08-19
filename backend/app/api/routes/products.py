"""Rutas de consulta de productos. Todas de solo lectura -- ninguna escribe
sobre BD_PRODUCTOS. El único POST (search-bulk) es búsqueda en memoria,
sin persistencia (sección 5 del encargo).
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, Response

from app.core.config import Settings, get_settings
from app.core.exceptions import DomainError, ProductImageNotFoundError, ProductNotFoundError
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.listing import OrdenListado
from app.models.preview import ProductPreviewCalculations, VigentePreview
from app.models.product_image import ProductImageStatus
from app.models.search import BulkSearchRequest
from app.services import (
    avance_service,
    ft_web_service,
    image_service,
    listing_service,
    product_service,
    search_service,
    vigente_service,
)

router = APIRouter(prefix="/api/products", tags=["products"])


@router.get("")
def listar(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    marca: Optional[str] = None,
    familia: Optional[str] = None,
    subfamilia: Optional[str] = None,
    l_negocio: Optional[str] = None,
    ft_web_actual: Optional[str] = None,
    vigente_actual: Optional[str] = None,
    con_errores: Optional[bool] = None,
    q: Optional[str] = None,
    q_campo: Optional[Literal["modelo", "sku"]] = Query(
        None, description="Acota `q` a un solo campo (selector Modelo/SKU). Sin él busca en Modelo+SKU+Descripción."
    ),
    orden: OrdenListado = "excel_row",
    settings: Settings = Depends(get_settings),
):
    return success_response(listing_service.listar_productos(
        settings, page=page, page_size=page_size, marca=marca, familia=familia, subfamilia=subfamilia,
        l_negocio=l_negocio, ft_web_actual=ft_web_actual, vigente_actual=vigente_actual,
        con_errores=con_errores, q=q, q_campo=q_campo, orden=orden,
    ))


@router.get("/facets")
def facets(settings: Settings = Depends(get_settings)):
    return success_response(listing_service.opciones_filtro(settings))


def _obtener_producto_o_404(settings: Settings, modelo: str):
    found = product_service.get_by_modelo(settings, modelo)
    if found is None:
        raise ProductNotFoundError(f"No se encontró ningún producto con Modelo '{modelo}'.")
    return found


@router.get("/by-model")
def by_model_query(modelo: str = Query(..., min_length=1), settings: Settings = Depends(get_settings)):
    """Búsqueda por Modelo vía query parameter -- a diferencia de la ruta con
    segmento de path de abajo, esta funciona también cuando Modelo contiene
    '/' u otros caracteres reservados: en una query string el valor completo
    llega decodificado de una sola vez, sin la ambigüedad de segmentos que
    tiene un path (ver docs/FRONTEND_ARCHITECTURE.md, sección de rutas de
    producto). Es la que usa el frontend."""
    return success_response(search_service.buscar_por_modelo(settings, modelo))


@router.get("/by-model/{modelo}")
def by_model(modelo: str, settings: Settings = Depends(get_settings)):
    """Legado: se mantiene para compatibilidad (enlaces/scripts existentes),
    pero no funciona si Modelo contiene '/' -- Starlette decodifica '%2F' antes
    de resolver la ruta, así que ese caso nunca llega a este handler (produce
    404 genérico de ASGI). Usar `by_model_query` para cualquier caso nuevo."""
    return success_response(search_service.buscar_por_modelo(settings, modelo))


@router.get("/by-sku/{sku}")
def by_sku(sku: str, settings: Settings = Depends(get_settings)):
    return success_response(search_service.buscar_por_sku(settings, sku))


@router.post("/search-bulk", dependencies=[Depends(rate_limit("search-bulk", limit=30, window_seconds=60))])
def search_bulk(request: BulkSearchRequest, settings: Settings = Depends(get_settings)):
    return success_response(search_service.buscar_masivo(settings, request))


@router.get("/{modelo}/vigente")
def vigente(modelo: str, settings: Settings = Depends(get_settings)):
    product, _row = _obtener_producto_o_404(settings, modelo)
    calculado = vigente_service.consultar_vigente(settings, product.modelo)
    coincide = vigente_service.comparar_con_ck(calculado, product.vigente_actual)
    payload = VigentePreview(
        vigente_actual=product.vigente_actual,
        vigente_calculado=calculado.estado,
        estado_original_zk=calculado.estado_original,
        coincide=coincide,
    )
    return success_response(payload)


@router.get("/{modelo}/preview-calculations")
def preview_calculations(modelo: str, settings: Settings = Depends(get_settings)):
    product, row = _obtener_producto_o_404(settings, modelo)

    avance = avance_service.calcular_avance_propuesto(product)
    ft_web = ft_web_service.calcular_ft_web_propuesto(product, avance.avance_propuesto)
    vigente_calc = vigente_service.consultar_vigente(settings, product.modelo)
    coincide_vigente = vigente_service.comparar_con_ck(vigente_calc, product.vigente_actual)

    payload = ProductPreviewCalculations(
        modelo=str(product.modelo),
        sku=str(product.sku),
        excel_row=row.excel_row,
        avance=avance,
        ft_web=ft_web,
        vigente=VigentePreview(
            vigente_actual=product.vigente_actual,
            vigente_calculado=vigente_calc.estado,
            estado_original_zk=vigente_calc.estado_original,
            coincide=coincide_vigente,
        ),
    )
    return success_response(payload)


def _resolver_l_negocio(settings: Settings, sku: str, l_negocio: Optional[str]) -> Optional[str]:
    """Si el cliente no envía L.NEGOCIO explícito, intenta resolverlo desde el
    producto ya existente en BD_PRODUCTOS -- sin esto, la vista previa de
    Agregar/Híbrido (donde el SKU puede no existir todavía) nunca podría abrir
    imagen alguna. Si el producto no existe, o si el Excel no está disponible
    en este momento por cualquier motivo (DomainError), se usa el orden por
    defecto (safari primero) -- la resolución de imagen es un complemento de
    la vista previa y nunca debe bloquearse por un problema ajeno a ella."""
    if l_negocio:
        return l_negocio
    try:
        found = product_service.get_by_sku(settings, sku)
    except DomainError:
        return None
    if found is None:
        return None
    product, _row = found
    return product.l_negocio


@router.get("/{sku}/image/status", dependencies=[Depends(rate_limit("image", limit=120, window_seconds=60))])
def image_status(
    sku: str,
    l_negocio: Optional[str] = Query(None),
    settings: Settings = Depends(get_settings),
):
    """Metadato ligero para que el frontend sepa qué mostrar (imagen real vs.
    "imagen no disponible") sin depender de interpretar un 404 de <img>.
    Siempre responde 200 -- la ausencia de imagen es un estado normal, no un
    error de la petición (sección 20 del encargo: es una advertencia, nunca
    bloquea nada)."""
    resolved_l_negocio = _resolver_l_negocio(settings, sku, l_negocio)
    result = image_service.resolve_image(settings, sku, resolved_l_negocio)
    return success_response(
        ProductImageStatus(
            sku=sku,
            status=result.status,
            content_type=result.content_type,
            size_bytes=result.size_bytes,
            advertencia=result.advertencia,
        )
    )


@router.get("/{sku}/image", dependencies=[Depends(rate_limit("image", limit=120, window_seconds=60))])
def image(
    sku: str,
    request: Request,
    l_negocio: Optional[str] = Query(None),
    settings: Settings = Depends(get_settings),
):
    """Sirve el binario de la imagen del producto. Nunca revela la ruta local,
    la estructura de carpetas, el nombre de usuario Windows ni OneDrive --
    responde únicamente bytes + Content-Type/Cache-Control/ETag, o 404
    estructurado si no hay imagen servible (NO_ENCONTRADA/VACIA/ILEGIBLE)."""
    resolved_l_negocio = _resolver_l_negocio(settings, sku, l_negocio)
    result = image_service.resolve_image(settings, sku, resolved_l_negocio)
    if result.path is None or result.content_type is None:
        raise ProductImageNotFoundError(
            f"No hay imagen disponible para el SKU '{sku}' (estado: {result.status})."
        )

    etag = result.etag
    if etag and request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": f"private, max-age={settings.PRODUCT_IMAGE_CACHE_SECONDS}"})

    headers = {"Cache-Control": f"private, max-age={settings.PRODUCT_IMAGE_CACHE_SECONDS}"}
    if etag:
        headers["ETag"] = etag
    return FileResponse(path=result.path, media_type=result.content_type, headers=headers)
