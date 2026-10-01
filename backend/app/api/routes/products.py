"""Rutas de consulta de productos. Todas de solo lectura -- ninguna escribe
sobre BD_PRODUCTOS. El único POST (search-bulk) es búsqueda en memoria,
sin persistencia (sección 5 del encargo).
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    DomainError,
    ProductImageNotFoundError,
    ProductNotFoundError,
    UnknownPendingFilterError,
)
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.listing import OrdenListado
from app.models.preview import ProductPreviewCalculations, VigentePreview
from app.models.product_image import (
    ImageBackgroundDecisionRequest,
    ImageBackgroundState,
    ProductImageStatus,
)
from app.models.add_from_zk import ZKIdentidadResultado
from app.models.search import BulkSearchRequest
from app.services import (
    add_from_zk_service,
    avance_service,
    ft_web_service,
    history_db,
    image_background_service,
    image_service,
    listing_service,
    pending_flags,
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
    pendiente: Optional[list[str]] = Query(
        None,
        description="Filtro de pendientes, repetible. Ids de GET /api/dashboard/filtros. "
                    "Varios valores = OR entre ellos; combinado con marca/familia/etc. = AND.",
    ),
    q: Optional[str] = None,
    q_campo: Optional[Literal["modelo", "sku", "auto"]] = Query(
        None, description="Acota `q` a un campo: `modelo`, `sku` o `auto` (Modelo o SKU, la coincidencia exacta "
                          "primero). Sin él busca en Modelo+SKU+Descripción."
    ),
    orden: OrdenListado = "excel_row",
    settings: Settings = Depends(get_settings),
):
    desconocidos = pending_flags.validar_ids(pendiente or [])
    if desconocidos:
        # `DomainError` y no `HTTPException`: así la respuesta sale con el
        # mismo envoltorio success/errors/request_id que todo lo demás.
        raise UnknownPendingFilterError(
            f"Filtro de pendientes desconocido: {', '.join(desconocidos)}. "
            "Consulta los disponibles en /api/dashboard/filtros."
        )
    return success_response(listing_service.listar_productos(
        settings, page=page, page_size=page_size, marca=marca, familia=familia, subfamilia=subfamilia,
        l_negocio=l_negocio, ft_web_actual=ft_web_actual, vigente_actual=vigente_actual,
        con_errores=con_errores, pendiente=pendiente, q=q, q_campo=q_campo, orden=orden,
    ))


@router.get("/facets")
def facets(_=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(listing_service.opciones_filtro(settings))


def _obtener_producto_o_404(settings: Settings, modelo: str):
    found = product_service.get_by_modelo(settings, modelo)
    if found is None:
        raise ProductNotFoundError(f"No se encontró ningún producto con Modelo '{modelo}'.")
    return found


@router.get("/by-model")
def by_model_query(
    modelo: str = Query(..., min_length=1),
    settings: Settings = Depends(get_settings),
):
    """Búsqueda por Modelo vía query parameter -- a diferencia de la ruta con
    segmento de path de abajo, esta funciona también cuando Modelo contiene
    '/' u otros caracteres reservados: en una query string el valor completo
    llega decodificado de una sola vez, sin la ambigüedad de segmentos que
    tiene un path (ver docs/FRONTEND_ARCHITECTURE.md, sección de rutas de
    producto). Es la que usa el frontend -- incluida la ficha de solo lectura
    de CONTROL_CALIDAD (única búsqueda de producto que ese rol necesita)."""
    return success_response(search_service.buscar_por_modelo(settings, modelo))


@router.get("/by-model/{modelo}")
def by_model(modelo: str, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
    """Legado: se mantiene para compatibilidad (enlaces/scripts existentes),
    pero no funciona si Modelo contiene '/' -- Starlette decodifica '%2F' antes
    de resolver la ruta, así que ese caso nunca llega a este handler (produce
    404 genérico de ASGI). Usar `by_model_query` para cualquier caso nuevo."""
    return success_response(search_service.buscar_por_modelo(settings, modelo))


@router.get("/by-sku/{sku}")
def by_sku(sku: str, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(search_service.buscar_por_sku(settings, sku))


@router.get("/zk-identidad")
def zk_identidad(
    modelo: Optional[str] = Query(None, min_length=1),
    sku: Optional[str] = Query(None, min_length=1),
    _=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """ALTA DESDE ZK: reconstruye la identidad SIEMPRE en el servidor (nunca se
    acepta un dato de ZK que venga del navegador como autoridad). Se llama al
    abrir el borrador y otra vez justo antes de auditarlo, con el Modelo y el
    SKU vigentes en ese momento -- así se detectan tanto una creación
    concurrente en BD_PRODUCTOS como un cambio de ZK entre medias."""
    resultado: ZKIdentidadResultado = add_from_zk_service.resolver_identidad_zk(settings, modelo=modelo, sku=sku)
    return success_response(resultado)


@router.post("/search-bulk", dependencies=[Depends(rate_limit("search-bulk", limit=30, window_seconds=60))])
def search_bulk(request: BulkSearchRequest, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(search_service.buscar_masivo(settings, request))


@router.get("/{modelo}/vigente")
def vigente(modelo: str, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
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
def preview_calculations(modelo: str, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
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
    variant: Literal["original", "derived", "derived_preview"] = Query(
        "original",
        description="original (por defecto) | derived (derivado APROBADO -- 404 si no hay ninguno) | "
        "derived_preview (último derivado exista o no aprobación; solo para el comparador de revisión).",
    ),
    settings: Settings = Depends(get_settings),
):
    """Sirve el binario de la imagen del producto -- extiende el endpoint
    existente con `variant` (sección 8 del encargo) en vez de crear uno
    nuevo. Nunca revela la ruta local, la estructura de carpetas, el nombre
    de usuario Windows ni OneDrive -- responde únicamente bytes +
    Content-Type/Cache-Control(/ETag para `original`), o 404 estructurado si
    no hay imagen servible en la variante pedida."""
    resolved_l_negocio = _resolver_l_negocio(settings, sku, l_negocio)

    if variant == "original":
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
        return Response(content=result.path.read_bytes(), media_type=result.content_type, headers=headers)

    with history_db.session(settings.META_DB_PATH) as conn:
        contenido, content_type = image_background_service.leer_variante(
            settings, conn, sku, resolved_l_negocio, variant
        )
    # Los derivados nunca cambian de contenido bajo el mismo SKU sin que
    # cambie su hash (nombre de archivo), así que sí se puede cachear con
    # normalidad -- pero un candidato pendiente/rechazado (derived_preview)
    # se revisa activamente, así que se evita cachearlo en el navegador.
    cache = f"private, max-age={settings.PRODUCT_IMAGE_CACHE_SECONDS}" if variant == "derived" else "no-store"
    return Response(content=contenido, media_type=content_type, headers={"Cache-Control": cache})


@router.get("/{sku}/image/background", dependencies=[Depends(rate_limit("image", limit=120, window_seconds=60))])
def image_background_status(sku: str, settings: Settings = Depends(get_settings)):
    """Estado del último análisis/derivado de fondo para este SKU, sin
    disparar ningún procesamiento -- equivalente de solo lectura de
    `POST .../background/analyze`."""
    sku = image_service.validar_sku(sku)
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = image_background_service.estado_actual(conn, sku)
    if fila is None:
        return success_response(
            ImageBackgroundState(sku=sku, clasificacion="INDETERMINATE", metodo="NINGUNO", tiene_derivado=False)
        )
    return success_response(_fila_a_estado(fila))


@router.post(
    "/{sku}/image/background/analyze",
    dependencies=[Depends(rate_limit("image-background", limit=30, window_seconds=60))],
)
def image_background_analyze(
    sku: str,
    l_negocio: Optional[str] = Query(None),
    force: bool = Query(False, description="Reprocesa aunque el original no haya cambiado (\"Regenerar\")."),
    user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """Clasifica el fondo del original vigente y, si hay un algoritmo local
    confiable para esa clasificación, genera un derivado -- SIN aprobarlo
    todavía (queda PENDIENTE_REVISION, ver POST .../background/decision).
    Nunca escribe sobre el original; el derivado va a
    `PRODUCT_IMAGE_DERIVED_DIR`, nunca a las carpetas de origen. Si el
    original no cambió desde el último análisis, reutiliza el registro
    existente en vez de reprocesar -- salvo `force=true`."""
    resolved_l_negocio = _resolver_l_negocio(settings, sku, l_negocio)
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = image_background_service.analizar_y_procesar(
            settings, conn, sku, resolved_l_negocio, user["username"], force=force
        )
    return success_response(_fila_a_estado(fila))


@router.post(
    "/{sku}/image/background/decision",
    dependencies=[Depends(rate_limit("image-background", limit=30, window_seconds=60))],
)
def image_background_decision(
    sku: str,
    body: ImageBackgroundDecisionRequest,
    user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """Aprobar / rechazar / usar el original -- sobre el último análisis de
    este SKU (sección 7 del encargo: comparador de imagen). Nunca convierte
    automáticamente una variante imperfecta en la oficial: solo esta
    decisión explícita puede dejar un derivado en estado APROBADA, que es lo
    único que `GET .../image?variant=derived` llega a servir."""
    sku = image_service.validar_sku(sku)
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = image_background_service.registrar_decision(conn, sku, body.decision, user["username"])
    return success_response(_fila_a_estado(fila))


def _fila_a_estado(fila) -> ImageBackgroundState:
    def _corta(h: Optional[str]) -> Optional[str]:
        return h[:12].upper() if h else None

    return ImageBackgroundState(
        sku=fila["sku"],
        carpeta=fila["carpeta"],
        clasificacion=fila["clasificacion"],
        metodo=fila["metodo"],
        tiene_derivado=fila["derivado_rel_path"] is not None,
        hash_original_corto=_corta(fila["hash_original"]),
        hash_derivado_corto=_corta(fila["hash_derivado"]),
        estado_revision=fila["estado_revision"],
        creado_at=fila["creado_at"],
        usuario=fila["usuario"],
        revisado_por=fila["revisado_por"],
        revisado_at=fila["revisado_at"],
    )
