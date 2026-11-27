"""Cerebro Gemini de la mascota (fase 5, docs/MASCOTA.md). Todo exige el permiso MASCOTA; leer el código,
además MASCOTA_ARCHIVOS. Nada aquí escribe: piensa, y las herramientas de la app las corre el navegador."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.deps import require_permiso
from app.services import history_db
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import mascota_gemini_service as cerebro
from app.services import permisos_service

router = APIRouter(prefix="/api/mascota", tags=["mascota"])
_mascota = require_permiso("MASCOTA")
_archivos = require_permiso("MASCOTA_ARCHIVOS")


class PantallaMenu(BaseModel):
    ruta: str = Field(..., max_length=120)
    nombre: str = Field(..., max_length=120)


class Pensar(BaseModel):
    # La conversación en el formato de Gemini; el navegador la guarda y la reenvía tal cual.
    contents: list[dict[str, Any]] = Field(..., min_length=1, max_length=80)
    pantallas: list[PantallaMenu] = Field(default_factory=list, max_length=60)
    ruta_actual: str = Field("", max_length=500)
    ayuda: str = Field("", max_length=40_000)


class Leer(BaseModel):
    ruta: str = Field(..., min_length=1, max_length=300)


class Buscar(BaseModel):
    texto: str = Field(..., min_length=3, max_length=200)


def _con_archivos(settings: Settings, username: str) -> bool:
    if not settings.AUTH_ENABLED:
        return True
    with history_db.session(settings.META_DB_PATH) as conn:
        return permisos_service.tiene(conn, username, "MASCOTA_ARCHIVOS")


@router.post("/pensar", dependencies=[Depends(rate_limit("mascota-pensar", limit=60, window_seconds=60))])
async def pensar(body: Pensar, request: Request, user=Depends(_mascota), settings: Settings = Depends(get_settings)):
    con_archivos = _con_archivos(settings, user["username"])
    content = await run_in_threadpool(
        cerebro.pensar, settings, user["username"], user["role"], body.contents,
        [p.model_dump() for p in body.pantallas], body.ruta_actual, body.ayuda, con_archivos,
        cerebro.catalogo_lecturas(request.app.openapi()))
    return success_response({"content": content})


@router.post("/archivos/leer", dependencies=[Depends(rate_limit("mascota-archivos", limit=60, window_seconds=60))])
def leer(body: Leer, _user=Depends(_archivos), settings: Settings = Depends(get_settings)):
    return success_response({"texto": cerebro.leer_archivo(settings, body.ruta)})


@router.post("/archivos/buscar", dependencies=[Depends(rate_limit("mascota-archivos", limit=60, window_seconds=60))])
async def buscar(body: Buscar, _user=Depends(_archivos), settings: Settings = Depends(get_settings)):
    return success_response({"coincidencias": await run_in_threadpool(cerebro.buscar_en_codigo, settings, body.texto)})
