from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query

from app.core.config import Settings, get_settings
from app.core.response import success_response
from app.services import dashboard_service

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/complete")
def complete(
    refresh: bool = Query(False, description="Ignora la caché en memoria y recalcula desde el origen."),
    settings: Settings = Depends(get_settings),
):
    """Resumen + agrupaciones por marca/familia/subfamilia/línea de negocio
    en una sola respuesta -- reemplaza las 4-5 llamadas paralelas que antes
    disparaba el dashboard (ver docs/DASHBOARD_REMOTE_OPTIMIZATION.md).
    Los endpoints individuales de abajo se conservan por compatibilidad.

    Desde 2026-08-13 usa stale-while-revalidate: si existe un dashboard
    válido anterior se devuelve al instante (marcado `stale`/`actualizando`)
    y el recálculo ocurre en segundo plano. `refresh=true` fuerza el cálculo
    síncrono, para el botón Reintentar."""
    return success_response(dashboard_service.calcular_completo_swr(settings, force_reload=refresh))


@router.get("/filtros")
def filtros():
    """Catálogo de filtros de pendientes: id, etiqueta, definición y severidad.

    El backend es la fuente de verdad de la regla; la interfaz pinta los chips
    y los tooltips desde aquí en vez de escribir su propia lista, que es lo que
    permitiría que una etiqueta describiera algo distinto de lo que el filtro
    hace de verdad."""
    return success_response(dashboard_service.catalogo_filtros())


@router.get("/pendientes")
def pendientes(
    agrupacion: Literal["marca", "familia", "subfamilia", "linea"] = Query(
        "marca", description="Cómo agrupar los pendientes."
    ),
    settings: Settings = Depends(get_settings),
):
    """Todos los pendientes (no solo Campo/Valor) agrupados por marca,
    familia, subfamilia o línea de negocio.

    Deriva de la misma pasada canónica cacheada que `/complete`: no recorre
    productos ni abre el Excel, y sus conteos son los mismos números que las
    tarjetas del dashboard y que el total del listado al aplicar ese filtro."""
    return success_response(dashboard_service.pendientes_por_agrupacion(settings, agrupacion))


@router.get("/campo-valor-detalle")
def campo_valor_detalle(
    tipo: Optional[str] = Query(
        None, description="Filtra por tipo normalizado (FIELD_WITHOUT_VALUE, INTERMEDIATE_PAIR_GAP, ...)."
    ),
    limite: int = Query(500, ge=1, le=2000),
    settings: Settings = Depends(get_settings),
):
    """Desglose de la tarjeta "Errores Campo/Valor": productos afectados,
    tipos, parejas y columnas. `total_productos_afectados` cuenta productos
    únicos (igual que la tarjeta); `total_incidencias` cuenta incidencias."""
    return success_response(dashboard_service.detalle_campo_valor(settings, tipo=tipo, limite=limite))


# --------------------------------------------------------------------------
# Rutas legacy. Se conservan por compatibilidad, marcadas `deprecated=True`
# (aparece en el esquema OpenAPI; no cambia el comportamiento ni rompe a nadie).
# Desde 2026-08-20 no calculan nada: derivan del mismo resultado canónico
# cacheado que sirve `/complete`. Ver la nota de la sección correspondiente en
# `dashboard_service.py`.
#
# Consumidores reales hoy: ninguno. La interfaz usa `/complete` y
# `/campo-valor-detalle`.
# --------------------------------------------------------------------------


@router.get("/summary", deprecated=True)
def summary(settings: Settings = Depends(get_settings)):
    """Legacy: equivale a `summary` de `/complete`."""
    return success_response(dashboard_service.calcular_resumen(settings))


@router.get("/by-brand", deprecated=True)
def by_brand(settings: Settings = Depends(get_settings)):
    """Legacy: equivale a `por_marca` de `/complete`."""
    return success_response(dashboard_service.resumen_por_marca(settings))


@router.get("/by-family", deprecated=True)
def by_family(settings: Settings = Depends(get_settings)):
    """Legacy: equivale a `por_familia` de `/complete`."""
    return success_response(dashboard_service.resumen_por_familia(settings))


@router.get("/by-subfamily", deprecated=True)
def by_subfamily(settings: Settings = Depends(get_settings)):
    """Legacy: equivale a `por_subfamilia` de `/complete`."""
    return success_response(dashboard_service.resumen_por_subfamilia(settings))


@router.get("/by-business-line", deprecated=True)
def by_business_line(settings: Settings = Depends(get_settings)):
    """Legacy: equivale a `por_linea_negocio` de `/complete`."""
    return success_response(dashboard_service.resumen_por_linea_negocio(settings))
