"""Consulta del historial externo (Etapa 6, sucesor de LOG_GESTION). Solo
lectura -- ningún endpoint de este router escribe en la base auxiliar."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import history_query_service

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/operations", dependencies=[Depends(rate_limit("history", limit=60, window_seconds=60))])
def list_operations(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    usuario: Optional[str] = None,
    estado: Optional[str] = None,
    modelo: Optional[str] = None,
    sku: Optional[str] = None,
    desde: Optional[str] = None,
    hasta: Optional[str] = None,
    settings: Settings = Depends(get_settings),
):
    return success_response(history_query_service.list_operations(
        settings, page=page, page_size=page_size, usuario=usuario, estado=estado,
        modelo=modelo, sku=sku, desde=desde, hasta=hasta,
    ))


@router.get("/operations/{operation_id}", dependencies=[Depends(rate_limit("history", limit=60, window_seconds=60))])
def operation_detail(operation_id: str, settings: Settings = Depends(get_settings)):
    return success_response(history_query_service.get_operation_detail(settings, operation_id))
