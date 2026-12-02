"""«Mis avisos» (2026-12-02): cada persona ve y cambia SOLO lo suyo (`user` es siempre el de la sesión)."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.deps import require_usuario
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import chats_service, history_db, mis_avisos_service as avisos, notification_service

router = APIRouter(prefix="/api/mis-avisos", tags=["mis-avisos"])

_rate = Depends(rate_limit("mis-avisos", limit=120, window_seconds=60))
_rate_foto = Depends(rate_limit("mis-avisos-foto", limit=300, window_seconds=60))
_rate_prueba = Depends(rate_limit("mis-avisos-prueba", limit=5, window_seconds=60))


class PreferenciasRequest(BaseModel):
    packing: Optional[Literal["TODOS", "PARTICIPO", "NINGUNO"]] = None
    almacen: Optional[bool] = None
    administracion: Optional[bool] = None
    ocultar_texto: Optional[bool] = None


class SilenciarRequest(BaseModel):
    chat: str = Field(min_length=1, max_length=80)
    cuanto: Optional[Literal["8H", "1SEM", "SIEMPRE"]] = None


class PersonalizarRequest(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=40)
    color: Optional[Literal[avisos.COLORES]] = None
    fondo: Optional[Literal[avisos.FONDOS]] = None
    letra: Optional[Literal[avisos.LETRAS]] = None
    fijado: Optional[bool] = None


@router.get("", dependencies=[_rate])
def ver(user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response({
            "preferencias": avisos.preferencias(conn, user["username"]),
            "silenciados": avisos.silenciados(conn, user["username"]),
            "foto": avisos.url_foto(conn, user["username"]),
        })


@router.post("", dependencies=[_rate])
def guardar(body: PreferenciasRequest, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response({"preferencias": avisos.guardar_preferencias(
            conn, user["username"], body.model_dump(exclude_none=True))})


@router.post("/probar", dependencies=[_rate_prueba])
def probar(background: BackgroundTasks, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    """Aviso de prueba a los celulares de quien lo pide."""
    with history_db.session(settings.META_DB_PATH) as conn:
        dispositivos = conn.execute("SELECT COUNT(*) FROM web_push_subscriptions WHERE usuario = ?",
                                    (user["username"],)).fetchone()[0]
    background.add_task(notification_service.push_a_usuario, settings, user["username"], "Aviso de prueba",
                        "Así llegan tus avisos de GTG.BIDATA.", "/mis-avisos", categoria=None)
    return success_response({"dispositivos": dispositivos})


@router.get("/chats", dependencies=[_rate])
def listar_chats(user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    """Todos los chats que esta persona puede ver, con lo que le falta leer."""
    return success_response({"chats": chats_service.listar(settings, user)})


@router.post("/chats/{chat}/personalizar", dependencies=[_rate])
def personalizar(chat: str, body: PersonalizarRequest, user=Depends(require_usuario),
                 settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response(avisos.personalizar(conn, user["username"], chat, body.model_dump(exclude_unset=True)))


@router.get("/chats/{chat}", dependencies=[_rate])
def ver_chat(chat: str, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response(avisos.ajustes_chat(conn, user["username"], chat))


@router.post("/silenciar", dependencies=[_rate])
def silenciar(body: SilenciarRequest, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response(avisos.silenciar(conn, user["username"], body.chat, body.cuanto))


@router.post("/leido/{chat}/{hasta}", dependencies=[_rate])
def leido(chat: str, hasta: int = Path(ge=0, le=2**53), user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response(avisos.marcar_leido(conn, user["username"], chat, hasta))


@router.get("/fotos", dependencies=[_rate])
def fotos(_=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response({"fotos": avisos.fotos(conn)})


@router.get("/foto/{usuario}", dependencies=[_rate_foto])
def foto(usuario: str, _=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        imagen = avisos.foto(conn, usuario)
    # La dirección lleva la versión (`?v=`): una foto nueva es otra dirección.
    return Response(imagen, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.post("/foto", dependencies=[_rate])
async def subir_foto(request: Request, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    datos = bytearray()
    async for trozo in request.stream():  # corta al pasarse: nunca junta en memoria un archivo enorme
        datos += trozo
        if len(datos) > avisos.MAX_FOTO_BYTES:
            break
    return success_response({"foto": await run_in_threadpool(_guardar_foto, settings, user["username"], bytes(datos))})


def _guardar_foto(settings: Settings, usuario: str, datos: bytes) -> str:
    imagen = avisos.preparar_foto(datos)
    with history_db.session(settings.META_DB_PATH) as conn:
        return avisos.guardar_foto(conn, usuario, imagen)


@router.post("/foto/quitar", dependencies=[_rate])
def quitar_foto(user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        avisos.quitar_foto(conn, user["username"])
    return success_response({"ok": True})
