"""«Mis avisos» (2026-12-02): cada persona ve y cambia SOLO lo suyo (`user` es siempre el de la sesión)."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import require_usuario
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import chat_adjuntos_service as adj, chat_mensajes_service as cm, chat_tarjetas_service as tarjetas
from app.services import chats_service, history_db, mis_avisos_service as avisos
from app.services import notification_service

router = APIRouter(prefix="/api/mis-avisos", tags=["mis-avisos"])

_rate = Depends(rate_limit("mis-avisos", limit=120, window_seconds=60))
_rate_foto = Depends(rate_limit("mis-avisos-foto", limit=300, window_seconds=60))
#: Una conversación con muchas fotos las pide de golpe.
_rate_adjuntos = Depends(rate_limit("mis-avisos-adjuntos", limit=1500, window_seconds=60))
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


class ReaccionRequest(BaseModel):
    emoji: Optional[Literal[cm.EMOJIS]] = None


class DestacarRequest(BaseModel):
    destacado: bool


class EditarRequest(BaseModel):
    texto: str = Field(max_length=1000)


class EliminarRequest(BaseModel):
    para_todos: bool


class LeidoRequest(BaseModel):
    """El celular que lo leyó: a ese no hace falta quitarle el aviso."""
    endpoint: Optional[str] = Field(default=None, max_length=2000)


class ReenviarRequest(BaseModel):
    origen: str = Field(min_length=1, max_length=80)
    mensaje_id: int = Field(gt=0, lt=2**53)
    cliente_id: str = Field(min_length=1, max_length=64)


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
def leido(chat: str, background: BackgroundTasks, body: Optional[LeidoRequest] = None, hasta: int = Path(ge=0, le=2**53),
          user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        ajustes = avisos.marcar_leido(conn, user["username"], chat, hasta)
    # Como WhatsApp: leído en un equipo, el aviso de ese chat se va de los demás (después de responder).
    background.add_task(notification_service.cerrar_avisos, settings, user["username"], chat, hasta,
                        body.endpoint if body else None)
    return success_response(ajustes)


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
    datos = await _cuerpo(request, avisos.MAX_FOTO_BYTES)
    return success_response({"foto": await run_in_threadpool(_guardar_foto, settings, user["username"], datos)})


async def _cuerpo(request: Request, maximo: int) -> bytes:
    """Corta al pasarse (devuelve algo más del máximo): nunca junta en memoria un archivo enorme."""
    datos = bytearray()
    async for trozo in request.stream():
        datos += trozo
        if len(datos) > maximo:
            break
    return bytes(datos)


def _guardar_foto(settings: Settings, usuario: str, datos: bytes) -> str:
    imagen = avisos.preparar_foto(datos)
    with history_db.session(settings.META_DB_PATH) as conn:
        return avisos.guardar_foto(conn, usuario, imagen)


@router.post("/foto/quitar", dependencies=[_rate])
def quitar_foto(user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        avisos.quitar_foto(conn, user["username"])
    return success_response({"ok": True})


# --- fotos y archivos de los chats (docs/CHATS.md) ----------------------------------------

Clase = Literal["FOTO", "FONDO"]


def _con_acceso(settings: Settings, user: dict, chat: str) -> str:
    with history_db.session(settings.META_DB_PATH) as conn:
        return chats_service.exigir_acceso(conn, user, chat)


@router.post("/chats/{chat}/adjuntos", dependencies=[_rate])
async def subir_adjunto(chat: str, request: Request, nombre: str = Query(max_length=300), foto: bool = False,
                        user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    """Se sube antes de mandar el mensaje, que después lo nombra por su id."""
    chat = await run_in_threadpool(_con_acceso, settings, user, chat)
    datos = await _cuerpo(request, adj.MAX_BYTES)
    return success_response(
        await run_in_threadpool(adj.guardar, settings, user["username"], chat, nombre, datos, foto=foto))


@router.get("/adjuntos/{adjunto_id}", dependencies=[_rate_adjuntos])
def ver_adjunto(adjunto_id: str, mini: bool = False, user=Depends(require_usuario),
                settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = adj.buscar(conn, adjunto_id)
        chats_service.exigir_acceso(conn, user, fila["chat"])
        # Sin mandar todavía: solo lo ve quien lo subió.
        if fila["mensaje_id"] is None and fila["usuario"] != user["username"]:
            raise adj.AdjuntoNoEncontradoError("Ese archivo no existe.")
    ruta, tipo = adj.archivo(settings, fila, mini=mini)
    # El mismo id es siempre el mismo archivo.
    return FileResponse(ruta, media_type=tipo or "application/octet-stream", filename=fila["nombre"],
                        content_disposition_type="inline" if tipo else "attachment",
                        headers={"Cache-Control": "private, max-age=31536000, immutable",
                                 "X-Content-Type-Options": "nosniff"})


@router.post("/chats/{chat}/imagen/{clase}", dependencies=[_rate])
async def subir_imagen(chat: str, clase: Clase, request: Request, user=Depends(require_usuario),
                       settings: Settings = Depends(get_settings)):
    """La foto o el fondo que esta persona le pone a un chat; solo los ve ella."""
    await run_in_threadpool(_con_acceso, settings, user, chat)
    datos = await _cuerpo(request, avisos.MAX_FOTO_BYTES)
    return success_response(await run_in_threadpool(_guardar_imagen, settings, user["username"], chat, clase, datos))


def _guardar_imagen(settings: Settings, usuario: str, chat: str, clase: str, datos: bytes) -> dict:
    imagen = avisos.preparar_foto(datos, clase)
    with history_db.session(settings.META_DB_PATH) as conn:
        avisos.guardar_imagen(conn, usuario, chat, clase, imagen)
        return avisos.ajustes_chat(conn, usuario, chat)


@router.post("/chats/{chat}/imagen/{clase}/quitar", dependencies=[_rate])
def quitar_imagen(chat: str, clase: Clase, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        avisos.quitar_imagen(conn, user["username"], chat, clase)
        return success_response(avisos.ajustes_chat(conn, user["username"], chat))


@router.get("/chats/{chat}/imagen/{clase}", dependencies=[_rate_foto])
def ver_imagen(chat: str, clase: Clase, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        imagen = avisos.imagen(conn, user["username"], chat, clase)
    return Response(imagen, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=31536000, immutable"})


# --- un mensaje: reaccionar, destacar, reenviar y tarjetas (docs/CHATS.md, parte 3) --------

IdMensaje = Path(gt=0, lt=2**53)


@router.post("/chats/{chat}/mensajes/{mensaje_id}/reaccion", dependencies=[_rate])
def reaccionar(chat: str, body: ReaccionRequest, mensaje_id: int = IdMensaje, user=Depends(require_usuario),
               settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        chat = chats_service.exigir_acceso(conn, user, chat)
        return success_response({"reacciones": cm.reaccionar(conn, user["username"], chat, mensaje_id, body.emoji)})


@router.post("/chats/{chat}/mensajes/{mensaje_id}/destacar", dependencies=[_rate])
def destacar(chat: str, body: DestacarRequest, mensaje_id: int = IdMensaje, user=Depends(require_usuario),
             settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        chat = chats_service.exigir_acceso(conn, user, chat)
        cm.destacar(conn, user["username"], chat, mensaje_id, body.destacado)
    return success_response({"ok": True})


@router.post("/chats/{chat}/mensajes/{mensaje_id}/editar", dependencies=[_rate])
def editar(chat: str, body: EditarRequest, mensaje_id: int = IdMensaje, user=Depends(require_usuario),
           settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        chat = chats_service.exigir_acceso(conn, user, chat)
        cm.editar(conn, user["username"], chat, mensaje_id, body.texto)
    return success_response({"ok": True})


@router.post("/chats/{chat}/mensajes/{mensaje_id}/eliminar", dependencies=[_rate])
def eliminar(chat: str, body: EliminarRequest, mensaje_id: int = IdMensaje, user=Depends(require_usuario),
             settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        chat = chats_service.exigir_acceso(conn, user, chat)
        cm.eliminar(conn, user["username"], chat, mensaje_id, body.para_todos)
    return success_response({"ok": True})


@router.get("/destacados", dependencies=[_rate])
def destacados(user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    return success_response({"destacados": chats_service.destacados(settings, user)})


@router.post("/chats/{chat}/reenviar", dependencies=[_rate])
def reenviar(chat: str, body: ReenviarRequest, background: BackgroundTasks, user=Depends(require_usuario),
             settings: Settings = Depends(get_settings)):
    """`chat` es el destino."""
    aviso = chats_service.reenviar(settings, user, body.origen, body.mensaje_id, chat, body.cliente_id)
    if aviso:
        background.add_task(aviso)
    return success_response({"ok": True})


@router.get("/tarjetas", dependencies=[_rate])
def buscar_tarjetas(tipo: Literal[tarjetas.TIPOS], q: str = Query(max_length=80), user=Depends(require_usuario),
                    settings: Settings = Depends(get_settings)):
    return success_response({"tarjetas": tarjetas.buscar(settings, user, tipo, q)})
