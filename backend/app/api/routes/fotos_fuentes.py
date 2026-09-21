"""Fotos del equipo como fuentes TOGroup (MAN / ESPEC / ALLI).

Un JPEG por POST con el cuerpo crudo (el backend no tiene python-multipart)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import foto_fuentes_service as fotos
from app.services.foto_fuentes_service import FotoFuenteError

router = APIRouter(prefix="/api/fotos-fuentes", tags=["fotos-fuentes"])

_rate = Depends(rate_limit("fotos_fuentes", limit=240, window_seconds=60))
_MAX_BYTES = 25 * 1024 * 1024


@router.get("/{modelo}", dependencies=[_rate])
def ver(modelo: str, _=Depends(require_admin), settings: Settings = Depends(get_settings)):
    return success_response(fotos.estado(settings, modelo))


@router.post("/{modelo}/{tipo}", dependencies=[_rate])
async def agregar(modelo: str, tipo: str, request: Request, _=Depends(require_admin),
                  settings: Settings = Depends(get_settings)):
    if int(request.headers.get("content-length") or 0) > _MAX_BYTES:
        raise FotoFuenteError("Foto demasiado grande.")
    return success_response(fotos.agregar(settings, modelo, tipo, await request.body()))


@router.post("/{modelo}/{tipo}/eliminar/{indice}", dependencies=[_rate])
def eliminar(modelo: str, tipo: str, indice: int, _=Depends(require_admin),
             settings: Settings = Depends(get_settings)):
    return success_response(fotos.eliminar(settings, modelo, tipo, indice))
