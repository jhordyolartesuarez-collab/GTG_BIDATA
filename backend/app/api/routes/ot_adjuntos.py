"""Bandeja de las OT de Garantías (2026-11-30, docs/OT_ADJUNTOS.md).

Todo el router exige sesión con cualquier rol (`require_usuario`, registrado en main.py):
el técnico adjunta y cualquiera del equipo mira. La ficha de la OT sale de la ruta del
almacén (`/api/almacen/garantias/OT/{numero}`), que ya lee Garantías en solo lectura.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response

from app.api.deps import require_usuario
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import foto_fuentes_service as ff
from app.services import ot_adjuntos_service as ot_adjuntos

router = APIRouter(prefix="/api/ot", tags=["ot"])

_rate = Depends(rate_limit("ot", limit=240, window_seconds=60))
_MAX_FOTO_BYTES = 25 * 1024 * 1024
# Un adjunto nunca cambia (se agrega, no se edita): URL inmutable, como las evidencias de los casos.
_CACHE_INMUTABLE = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}


@router.get("/{numero}/adjuntos", dependencies=[_rate])
def listar(numero: str, settings: Settings = Depends(get_settings)):
    ot = ot_adjuntos.numero_ot(numero)
    return success_response({"ot": ot, "adjuntos": ot_adjuntos.listar(settings, ot)})


@router.post("/{numero}/fotos", dependencies=[_rate])
async def subir_foto(numero: str, request: Request, cliente_id: Optional[str] = None,
                     user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    """Imagen cruda en el cuerpo (el backend no tiene python-multipart). Tope 25 MB."""
    tipo = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if tipo not in ("image/jpeg", "image/png", "image/webp"):
        raise ot_adjuntos.OtAdjuntoError("Solo se aceptan fotos JPEG, PNG o WebP.")
    datos = bytearray()
    async for parte in request.stream():
        datos.extend(parte)
        if len(datos) > _MAX_FOTO_BYTES:
            raise ot_adjuntos.OtAdjuntoError("La foto pasa de 25 MB.")
    return success_response(await run_in_threadpool(
        ot_adjuntos.agregar_foto, settings, user, numero, bytes(datos), cliente_id=cliente_id,
    ))


@router.post("/{numero}/videos", dependencies=[_rate])
async def subir_video(numero: str, request: Request, cliente_id: Optional[str] = None,
                      user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    """Video crudo (MP4/MOV/WebM), guardado sin recodificar."""
    if int(request.headers.get("content-length") or 0) > ot_adjuntos.MAX_VIDEO_BYTES:
        raise ot_adjuntos.OtAdjuntoError(f"Video demasiado grande (máximo {ot_adjuntos.MAX_VIDEO_BYTES // 2**20} MB).")
    return success_response(await ot_adjuntos.agregar_video(
        settings, user, numero, request.stream(), cliente_id=cliente_id,
    ))


@router.get("/{numero}/adjuntos/{adjunto_id}/miniatura", dependencies=[_rate])
def miniatura(numero: str, adjunto_id: int, settings: Settings = Depends(get_settings)):
    archivo, tipo, _ = ot_adjuntos.ruta(settings, numero, adjunto_id)
    if tipo != "FOTO":
        raise ot_adjuntos.OtAdjuntoNoEncontradoError("Los videos no tienen miniatura.")
    return Response(content=ff._miniatura_desde(archivo, 400), media_type="image/jpeg", headers=_CACHE_INMUTABLE)


@router.get("/{numero}/adjuntos/{adjunto_id}", dependencies=[_rate])
def original(numero: str, adjunto_id: int, settings: Settings = Depends(get_settings)):
    # FileResponse atiende Range: el celular adelanta un video sin bajarlo entero.
    archivo, _, media = ot_adjuntos.ruta(settings, numero, adjunto_id)
    return FileResponse(archivo, media_type=media, headers=_CACHE_INMUTABLE)
