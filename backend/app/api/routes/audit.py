"""Endpoints de auditoría previa (Etapa 3). Los tres son POST porque envían
criterios/datos a validar EN MEMORIA -- ninguno persiste, respalda ni
modifica el Excel (sección 5 y 22 del encargo). No existen POST /save,
POST /commit, PUT, PATCH ni DELETE en este backend.

Etapa 5: cada preview calculado se persiste además como PREVIEW INMUTABLE
(`preview_service.create_preview`, ver docs/SAFE_SAVE_PIPELINE.md sección 5)
para que `/api/save/prepare` y `/api/save/dry-run` puedan referenciarlo por
`preview_id` más adelante -- esto NO cambia el cuerpo `data` de la respuesta
(mismo `AuditPreviewResponse` de siempre), solo agrega `preview_id` y
`expires_at` a `metadata`. La persistencia en sí sigue sin modificar ningún
Excel -- solo escribe en `data/bd_mejorada_meta.sqlite3` (auxiliar).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.audit import AuditPreviewRequest, TsvParseRequest
from app.services import audit_service, preview_service, tsv_parser_service

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.post("/parse-tsv", dependencies=[Depends(rate_limit("parse-tsv", limit=30, window_seconds=60))])
def parse_tsv(request: TsvParseRequest, settings: Settings = Depends(get_settings)):
    """Solo diagnóstico de encabezados (Etapa 6) -- no persiste preview, no
    modifica nada. Reutiliza tsv_parser_service.parse_tsv (Etapa 3) tal cual,
    para que Agregar/Híbrido puedan mostrar encabezados reconocidos/
    desconocidos/duplicados/faltantes ANTES de correr la auditoría completa."""
    return success_response(tsv_parser_service.parse_tsv(settings, request.texto_pegado))


def _respond_with_preview(settings: Settings, request: AuditPreviewRequest, response):
    preview_id = preview_service.create_preview(settings, request, response)
    with preview_service.history_db.session(settings.META_DB_PATH) as conn:
        row = preview_service.history_db.get_preview(conn, preview_id)
    return success_response(response, metadata={"preview_id": preview_id, "expires_at": row["expires_at"]})


_preview_rate_limit = Depends(rate_limit("preview", limit=30, window_seconds=60))


@router.post("/preview-edit", dependencies=[_preview_rate_limit])
def preview_edit(request: AuditPreviewRequest, settings: Settings = Depends(get_settings)):
    return _respond_with_preview(settings, request, audit_service.preview_edit(settings, request))


@router.post("/preview-add", dependencies=[_preview_rate_limit])
def preview_add(request: AuditPreviewRequest, settings: Settings = Depends(get_settings)):
    return _respond_with_preview(settings, request, audit_service.preview_add(settings, request))


@router.post("/preview-hybrid", dependencies=[_preview_rate_limit])
def preview_hybrid(request: AuditPreviewRequest, settings: Settings = Depends(get_settings)):
    return _respond_with_preview(settings, request, audit_service.preview_hybrid(settings, request))
