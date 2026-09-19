"""Borradores de ficha sincronizados entre dispositivos (2026-09-19).

POST tambien para descartar: `allow_methods` de CORS queda acotado a
GET/POST/PATCH (mismo criterio que notificaciones)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import history_db, product_draft_service

router = APIRouter(prefix="/api/drafts", tags=["drafts"])

_rate = Depends(rate_limit("drafts", limit=240, window_seconds=60))


class DraftBody(BaseModel):
    form: dict[str, str] = Field(max_length=200)
    origen: str = Field(default="Ficha individual", max_length=80)


@router.get("", dependencies=[_rate])
def listar(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response({
            "borradores": product_draft_service.listar(conn, user["username"]),
            "version": product_draft_service.version_productiva(conn),
        })


@router.post("/{modelo}", dependencies=[_rate])
def guardar(modelo: str, body: DraftBody, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        product_draft_service.guardar(conn, user["username"], modelo, body.form, body.origen)
    return success_response({"ok": True})


@router.post("/{modelo}/descartar", dependencies=[_rate])
def descartar(modelo: str, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        product_draft_service.descartar(conn, user["username"], modelo)
    return success_response({"ok": True})
