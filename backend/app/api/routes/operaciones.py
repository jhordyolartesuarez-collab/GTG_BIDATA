"""Operaciones (2026-12-18; docs/OPERACIONES.md): descargas de contenedores. Solo GET y POST (convención de
test_api.py). main.py le pone `require_operaciones`: OPERACIONES y ADMINISTRADOR."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import require_operaciones
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import operaciones_service as svc

router = APIRouter(prefix="/api/operaciones", tags=["operaciones"])
_rate = Depends(rate_limit("operaciones", limit=240, window_seconds=60))


class RegistroRequest(BaseModel):
    fecha_programada: Optional[str] = Field(default=None, max_length=10)
    fecha_real: Optional[str] = Field(default=None, max_length=10)
    hora_inicio: Optional[str] = Field(default=None, max_length=5)
    hora_fin: Optional[str] = Field(default=None, max_length=5)
    pausa_min: Optional[int] = None
    personas: Optional[int] = None
    cuadrilla: Optional[str] = Field(default=None, max_length=10)
    cajas_contadas: Optional[int] = None
    cajas_danadas: Optional[int] = None
    precinto: Optional[str] = Field(default=None, max_length=60)
    equipo: Optional[str] = Field(default=None, max_length=60)
    observaciones: Optional[str] = Field(default=None, max_length=1500)
    #: El `actualizado_at` que vio quien edita; si otro guardó antes, 409 y nada se pisa.
    base: Optional[str] = Field(default=None, max_length=40)


class RelojRequest(BaseModel):
    accion: Literal["iniciar", "pausar", "reanudar", "terminar"]


@router.get("", dependencies=[_rate])
def tablero(anio: Optional[int] = None, settings: Settings = Depends(get_settings)):
    return success_response(svc.tablero(settings, anio))


@router.get("/packing/{packing_id}", dependencies=[_rate])
def detalle(packing_id: str, settings: Settings = Depends(get_settings)):
    return success_response(svc.detalle(settings, packing_id))


@router.post("/packing/{packing_id}", dependencies=[_rate])
def guardar(packing_id: str, body: RegistroRequest, user=Depends(require_operaciones),
            settings: Settings = Depends(get_settings)):
    datos = body.model_dump(exclude={"base"})
    return success_response(svc.guardar(settings, packing_id, datos, user["username"], body.base))


@router.post("/packing/{packing_id}/reloj", dependencies=[_rate])
def reloj(packing_id: str, body: RelojRequest, user=Depends(require_operaciones),
          settings: Settings = Depends(get_settings)):
    return success_response(svc.reloj(settings, packing_id, body.accion, user["username"]))
