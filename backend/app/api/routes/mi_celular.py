"""«Es mi celular»: cada persona, sobre su propio celular (ver `mi_celular_service`)."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Request

from app.api.deps import require_authenticated_user
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import device_service, history_db, mi_celular_service

router = APIRouter(prefix="/api/mi-celular", tags=["mi-celular"], dependencies=[Depends(rate_limit("mi-celular", 60, 60))])


def _con_dispositivo(request: Request, settings: Settings, username: str, accion=None):
    with history_db.session(settings.META_DB_PATH) as conn:
        dispositivo = device_service.get_by_token(
            conn, request.cookies.get(settings.DEVICE_COOKIE_NAME), pepper=settings.SESSION_SECRET)
        if accion is not None:
            accion(conn, dispositivo)
        return success_response(mi_celular_service.resumen(conn, username, dispositivo))


@router.get("")
def ver(request: Request, user=Depends(require_authenticated_user), settings: Settings = Depends(get_settings)):
    return _con_dispositivo(request, settings, user["username"])


@router.post("/marcar")
def marcar(request: Request, user=Depends(require_authenticated_user), settings: Settings = Depends(get_settings)):
    return _con_dispositivo(request, settings, user["username"],
                            lambda c, d: mi_celular_service.marcar(c, user["username"], d))


@router.post("/quitar")
def quitar(request: Request, user=Depends(require_authenticated_user), settings: Settings = Depends(get_settings)):
    return _con_dispositivo(request, settings, user["username"],
                            lambda c, d: mi_celular_service.quitar_desde_el_celular(c, user["username"], d))


@router.post("/ingresos/{ingreso_id}")
def responder(ingreso_id: int, request: Request, aceptar: bool = Body(...), numero: str = Body("", max_length=4),
              user=Depends(require_authenticated_user), settings: Settings = Depends(get_settings)):
    return _con_dispositivo(request, settings, user["username"], lambda c, d: mi_celular_service.responder(
        c, user["username"], d, ingreso_id, aceptar=aceptar, numero=numero))
