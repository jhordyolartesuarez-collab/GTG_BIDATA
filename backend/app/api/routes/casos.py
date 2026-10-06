"""Casos de Fotos de fuentes (Fase 4, 2026-10-06; docs/CASOS_FOTOS_FUENTES.md).

Todo el router exige sesión con rol ADMINISTRADOR o CONTROL_CALIDAD
(`require_calidad_o_admin`, registrado en main.py) y, además, cada acción la
vuelve a validar `casos_service` (permisos funcionales AUTORIDAD_CASOS /
INFORMES_OT, estado del caso, versión). Prefijo propio `/api/casos` -- no
bajo `/api/fotos-fuentes`, donde la ruta genérica `/{modo}/{modelo}` lo
taparía. Nunca devuelve rutas del servidor.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import require_calidad_o_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import casos_service, casos_tiempo_real, history_db
from app.services import foto_fuentes_service as ff

router = APIRouter(prefix="/api/casos", tags=["casos"])

_rate = Depends(rate_limit("casos", limit=240, window_seconds=60))
_rate_stream = Depends(rate_limit("casos-stream", limit=40, window_seconds=60))
_MAX_BYTES = 25 * 1024 * 1024
_CACHE_INMUTABLE = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}


class CrearCasoRequest(BaseModel):
    prefijo: str = Field(min_length=1, max_length=20)
    numero: int = Field(ge=1)
    modelo: str = Field(min_length=1, max_length=80)
    cliente_id: Optional[str] = None


class EditarDatosRequest(BaseModel):
    version: int
    cambios: dict[str, Any]
    cliente_id: Optional[str] = None


class AccionRequest(BaseModel):
    version: int
    comentario: Optional[str] = None
    datos: dict[str, Any] = Field(default_factory=dict)
    cliente_id: Optional[str] = None


class ComentarioRequest(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)
    cliente_id: Optional[str] = None


class PresenciaRequest(BaseModel):
    escribiendo: bool


@router.get("", dependencies=[_rate])
def listar(estado: Optional[str] = None, packing: Optional[str] = None, mios: bool = False,
           cerrados: bool = False, user=Depends(require_calidad_o_admin), settings: Settings = Depends(get_settings)):
    return success_response({"casos": casos_service.listar(
        settings, user, estado=estado, packing=packing, solo_mios=mios, incluir_cerrados=cerrados,
    ), "estados": casos_service.ESTADOS})


@router.get("/participantes", dependencies=[_rate])
def participantes(settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response({"participantes": casos_service.participantes(conn)})


@router.get("/por-observacion", dependencies=[_rate])
def por_observacion(prefijo: str, numero: int, modelo: str, settings: Settings = Depends(get_settings)):
    return success_response({"caso": casos_service.caso_abierto_de(settings, prefijo, numero, modelo)})


@router.get("/stream", dependencies=[_rate_stream])
async def stream(
    request: Request, caso: Optional[int] = None, desde: Optional[int] = None,
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
    settings: Settings = Depends(get_settings),
):
    """Server-Sent Events. Al reconectar, el navegador manda `Last-Event-ID`
    solo y el stream sigue desde ahí (ver casos_tiempo_real)."""
    inicio = desde
    if last_event_id and last_event_id.isdigit():
        inicio = int(last_event_id)
    return StreamingResponse(
        casos_tiempo_real.stream(settings.META_DB_PATH, caso_id=caso, desde=inicio,
                                 duracion_maxima=casos_tiempo_real.DURACION_MAXIMA),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("", dependencies=[_rate])
def crear(body: CrearCasoRequest, background: BackgroundTasks, user=Depends(require_calidad_o_admin),
          settings: Settings = Depends(get_settings)):
    caso, creado, avisos = casos_service.crear_desde_observacion(
        settings, user, body.prefijo, body.numero, body.modelo, cliente_id=body.cliente_id,
    )
    background.add_task(avisos.enviar_push, settings)
    return success_response({"caso": caso, "creado": creado})


@router.get("/{caso_id}", dependencies=[_rate])
def detalle(caso_id: int, user=Depends(require_calidad_o_admin), settings: Settings = Depends(get_settings)):
    return success_response(casos_service.detalle(settings, user, caso_id))


@router.post("/{caso_id}/datos", dependencies=[_rate])  # POST, no PATCH: convención del proyecto (test_api.py)
def editar(caso_id: int, body: EditarDatosRequest, user=Depends(require_calidad_o_admin),
           settings: Settings = Depends(get_settings)):
    return success_response(casos_service.editar_datos(
        settings, user, caso_id, version=body.version, cambios=body.cambios, cliente_id=body.cliente_id,
    ))


@router.post("/{caso_id}/acciones/{accion}", dependencies=[_rate])
def accion(caso_id: int, accion: str, body: AccionRequest, background: BackgroundTasks,
           user=Depends(require_calidad_o_admin), settings: Settings = Depends(get_settings)):
    caso, avisos = casos_service.ejecutar_accion(
        settings, user, caso_id, accion, version=body.version, comentario=body.comentario,
        datos=body.datos, cliente_id=body.cliente_id,
    )
    background.add_task(avisos.enviar_push, settings)
    return success_response(caso)


@router.post("/{caso_id}/comentarios", dependencies=[_rate])
def comentar(caso_id: int, body: ComentarioRequest, background: BackgroundTasks,
             user=Depends(require_calidad_o_admin), settings: Settings = Depends(get_settings)):
    evento, avisos = casos_service.comentar(settings, user, caso_id, body.texto, cliente_id=body.cliente_id)
    background.add_task(avisos.enviar_push, settings)
    return success_response(evento)


@router.post("/{caso_id}/presencia", dependencies=[Depends(rate_limit("casos-presencia", limit=60, window_seconds=60))])
def presencia(caso_id: int, body: PresenciaRequest, user=Depends(require_calidad_o_admin)):
    casos_tiempo_real.marcar_presencia(caso_id, user["username"], body.escribiendo)
    return success_response({"ok": True})


@router.post("/{caso_id}/evidencias", dependencies=[_rate])
async def subir_evidencia(caso_id: int, request: Request, cliente_id: Optional[str] = None,
                          x_cliente_id: Optional[str] = Header(None),
                          user=Depends(require_calidad_o_admin), settings: Settings = Depends(get_settings)):
    """Imagen cruda en el cuerpo (como las fotos de fuentes: el backend no
    tiene python-multipart). Tope 25 MB; se valida que sea una imagen."""
    tipo = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if tipo not in ("image/jpeg", "image/png", "image/webp"):
        raise casos_service.CasoError("Solo se aceptan fotos JPEG, PNG o WebP.")
    datos = bytearray()
    async for parte in request.stream():
        datos.extend(parte)
        if len(datos) > _MAX_BYTES:
            raise casos_service.CasoError("La foto pasa de 25 MB.")
    resultado = await run_in_threadpool(
        casos_service.agregar_evidencia, settings, user, caso_id, bytes(datos), cliente_id=cliente_id or x_cliente_id,
    )
    return success_response(resultado)


@router.get("/{caso_id}/evidencias/{evidencia_id}/miniatura", dependencies=[_rate])
def miniatura(caso_id: int, evidencia_id: int, settings: Settings = Depends(get_settings)):
    ruta = casos_service.ruta_evidencia(settings, caso_id, evidencia_id)
    return Response(content=ff._miniatura_desde(ruta, 400), media_type="image/jpeg", headers=_CACHE_INMUTABLE)


@router.get("/{caso_id}/evidencias/{evidencia_id}/original", dependencies=[_rate])
def original(caso_id: int, evidencia_id: int, settings: Settings = Depends(get_settings)):
    # Una evidencia nunca cambia (se agrega, no se edita): URL inmutable.
    ruta = casos_service.ruta_evidencia(settings, caso_id, evidencia_id)
    return FileResponse(ruta, media_type="image/jpeg", headers=_CACHE_INMUTABLE)


@router.get("/estados/catalogo", dependencies=[_rate])
def catalogo_estados(user=Depends(require_calidad_o_admin)):
    return success_response({
        "estados": casos_service.ESTADOS, "sedes": casos_service.SEDES, "prioridades": casos_service.PRIORIDADES,
    })
