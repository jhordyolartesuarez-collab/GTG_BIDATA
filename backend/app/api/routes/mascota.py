"""Modo Claude de la mascota (fase 3A, docs/MASCOTA.md). El router entero exige
ADMINISTRADOR (main.py) y cada ruta además el permiso funcional MASCOTA_CLAUDE.
Nada aquí escribe en el XLSM, el ZK ni la base auxiliar: Claude lee y propone."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import require_permiso
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import mascota_claude_service as claude
from app.services import trabajos_en_segundo_plano as trabajos

router = APIRouter(prefix="/api/mascota/claude", tags=["mascota"])
_permiso = require_permiso("MASCOTA_CLAUDE")


class AbrirSesion(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


_Corto = Annotated[str, StringConstraints(max_length=300)]


class Pantalla(BaseModel):
    """Lo que el usuario ve: Claude lo recibe como datos, nunca como instrucciones."""
    ruta: str = Field("", max_length=500)
    titulo: str = Field("", max_length=200)
    avisos: list[_Corto] = Field(default_factory=list, max_length=20)
    botones: list[_Corto] = Field(default_factory=list, max_length=80)
    campos: list[_Corto] = Field(default_factory=list, max_length=40)


class Turno(BaseModel):
    sesion: str = Field(..., min_length=1, max_length=200)
    conversacion: str | None = Field(None, max_length=100)
    mensaje: str = Field(..., min_length=1, max_length=8000)
    pantalla: Pantalla | None = None


@router.get("/estado")
def estado(_user=Depends(_permiso), settings: Settings = Depends(get_settings)):
    return success_response(claude.estado(settings))


@router.post("/sesion", dependencies=[Depends(rate_limit("mascota-claude-sesion", limit=5, window_seconds=60))])
def abrir_sesion(body: AbrirSesion, user=Depends(_permiso), settings: Settings = Depends(get_settings)):
    """Pide la contraseña ACTUAL. No se guarda, no se registra y no vuelve en la respuesta."""
    claude.verificar_disponible(settings)
    token, segundos = claude.abrir_sesion(settings, user["username"], body.password)
    return success_response({"sesion": token, "expira_en_segundos": segundos})


@router.post("/turno", dependencies=[Depends(rate_limit("mascota-claude-turno", limit=20, window_seconds=60))])
async def turno(body: Turno, request: Request, user=Depends(_permiso), settings: Settings = Depends(get_settings)):
    """Con `X-En-Segundo-Plano: 1`: 202 y el trabajo para consultar (un turno con herramientas puede pasar
    los 26 s del proxy de Netlify); mientras tanto la consulta trae el paso en curso para la mascota."""
    claude.verificar_disponible(settings)
    claude.validar_sesion(settings, body.sesion, user["username"])

    def hacer(reportar=lambda _texto: None):
        pantalla = body.pantalla.model_dump() if body.pantalla else None
        return success_response(claude.turno(settings, user["username"], body.conversacion, body.mensaje, reportar,
                                             pantalla))

    if request.headers.get(trabajos.CABECERA) != "1":
        return await run_in_threadpool(hacer)
    tid = trabajos.iniciar(user["username"], hacer, con_avance=True)
    return JSONResponse(status_code=202, content=success_response(
        {"trabajo": tid, "consulta": f"/api/mascota/claude/trabajos/{tid}"}))


@router.get("/trabajos/{tid}", dependencies=[Depends(rate_limit("mascota-claude-trabajos", limit=120, window_seconds=60))])
def resultado_turno(tid: str, user=Depends(_permiso)):
    """202 con el paso en curso mientras sigue; al terminar, la respuesta del turno (o su error), una sola vez."""
    avance = trabajos.avance(tid, user["username"])
    try:
        listo, resultado = trabajos.retirar(tid, user["username"])
    except KeyError:
        raise claude.MascotaClaudeError("Esa respuesta ya no está disponible; vuelve a preguntar.") from None
    if not listo:
        return JSONResponse(status_code=202, content=success_response({"trabajo": tid, "listo": False, "avance": avance}))
    return resultado
