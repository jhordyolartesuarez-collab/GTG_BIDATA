"""OT de Garantías desde una observación de Control Packing (fase 2, 2026-12-01; docs/OT_GARANTIAS.md).

Solo GET y POST (convención de test_api.py). Crear devuelve al instante y manda la OT en segundo
plano: la pantalla consulta `/pedidos/{id}` hasta que termina (el proxy de Netlify corta a ~26 s).
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import require_calidad_o_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import ot_packing_service as svc

router = APIRouter(prefix="/api/ot-packing", tags=["ot-packing"])
#: Solo lectura, para todos los que ven los packings (main.py le pone `require_ver_packing`): un mencionado de
#: GARANTIAS o IMPORTACIONES tiene que poder ver la OT por la que le avisaron.
control = APIRouter(prefix="/api/ot-packing", tags=["ot-packing"])

_rate = Depends(rate_limit("ot-packing", limit=240, window_seconds=60))
_rate_usuario = Depends(rate_limit("ot-packing-usuario", limit=10, window_seconds=60))  # cada intento entra a Garantías


class MiUsuarioRequest(BaseModel):
    usuario: str = Field(min_length=1, max_length=60)
    clave: str = Field(min_length=1, max_length=200)


class CrearOTRequest(BaseModel):
    prefijo: str = Field(min_length=1, max_length=20)
    numero: int = Field(ge=1)
    modelo: str = Field(min_length=1, max_length=80)
    codigo: str = Field(min_length=1, max_length=30)
    cantidad: int = Field(ge=1, le=99999)
    problema: str = Field(min_length=1, max_length=1500)
    mencionados: list[str] = Field(default_factory=list, max_length=svc.MAX_MENCIONADOS)
    empresa: Optional[Literal["SF", "IE"]] = None  # solo si importaciones no la dice


@router.get("/mi-usuario", dependencies=[_rate])
def mi_usuario(user=Depends(require_calidad_o_admin), settings: Settings = Depends(get_settings)):
    return success_response(svc.mi_usuario(settings, user))


@router.post("/mi-usuario", dependencies=[_rate_usuario])
def guardar_mi_usuario(body: MiUsuarioRequest, user=Depends(require_calidad_o_admin),
                       settings: Settings = Depends(get_settings)):
    return success_response(svc.guardar_mi_usuario(settings, user, body.usuario, body.clave))


@router.post("/mi-usuario/quitar", dependencies=[_rate])
def quitar_mi_usuario(user=Depends(require_calidad_o_admin), settings: Settings = Depends(get_settings)):
    return success_response(svc.quitar_mi_usuario(settings, user))


@router.get("/preparar", dependencies=[_rate])
def preparar(prefijo: str, numero: int, modelo: str, user=Depends(require_calidad_o_admin),
             settings: Settings = Depends(get_settings)):
    return success_response(svc.preparar(settings, user, prefijo, numero, modelo))


@router.get("/collage", dependencies=[_rate])
def collage(prefijo: str, numero: int, modelo: str, settings: Settings = Depends(get_settings)):
    return Response(svc.collage(settings, prefijo, numero, modelo), media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("", dependencies=[_rate])
def crear(body: CrearOTRequest, background: BackgroundTasks, user=Depends(require_calidad_o_admin),
          settings: Settings = Depends(get_settings)):
    pedido, nuevo = svc.crear(settings, user, body.prefijo, body.numero, body.modelo,
                              codigo=body.codigo, cantidad=body.cantidad, problema=body.problema,
                              mencionados=body.mencionados, empresa=body.empresa)
    if nuevo:
        background.add_task(svc.ejecutar, settings, pedido["id"])
    return success_response({"pedido": pedido, "nuevo": nuevo})


@control.get("/pedidos", dependencies=[_rate])
def listar(background: BackgroundTasks, leer: bool = False, settings: Settings = Depends(get_settings)):
    """Control de las OT pedidas desde GTG: quién, cuándo, de qué packing, a quién mencionó y su estado en
    Garantías. `leer=1` («Leer ahora») lee el estado en segundo plano: la pantalla consulta hasta que termina.
    Es GET porque solo lee Garantías; lo único que guarda es lo leído, en la base auxiliar."""
    leyendo = leer and svc.pedir_lectura()
    if leyendo:
        background.add_task(svc.leer_estados, settings)
    return success_response(svc.listar(settings, leyendo=leyendo))


@router.get("/pedidos/{pedido_id}", dependencies=[_rate])
def pedido(pedido_id: int, settings: Settings = Depends(get_settings)):
    return success_response(svc.pedido(settings, pedido_id))
