"""Notificaciones in-app + push real (fase 2026-09-04).

Desde la Fase 4 (2026-10-06) el router exige sesión (desde 2026-10-22
`require_usuario`, que suma el rol SOLICITANTE del almacén de repuestos) y cada persona ve y toca SOLO lo suyo
(`notification_service._filtro_destinatario`): un administrador, las globales
de administración + las suyas; el equipo de calidad, solo las suyas
(menciones y avisos de casos). Las rutas de push de ESTE router siguen siendo
de administrador (`require_admin`): el equipo de calidad se suscribe por
`/api/fotos-fuentes/push/suscripcion`.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_admin, require_usuario
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.notification import (
    NotificationListResponse,
    NotificationPublic,
    PushSubscriptionRequest,
    PushUnsubscribeRequest,
    VapidPublicKeyResponse,
)
from app.services import history_db, notification_service

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

_rate = Depends(rate_limit("notifications", limit=60, window_seconds=60))


@router.get("", dependencies=[_rate])
def listar(user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = notification_service.listar(conn, usuario=user["username"], rol=user["role"])
    return success_response(NotificationListResponse(
        notificaciones=[
            NotificationPublic(
                id=f["id"], tipo=f["tipo"], mensaje=f["mensaje"], enlace=f["enlace"],
                creado_at=f["creado_at"], leido_at=f["leido_at"],
            )
            for f in filas
        ],
        no_leidas=sum(1 for f in filas if f["leido_at"] is None),
    ))


@router.post("/{id}/leer", dependencies=[_rate])
def marcar_leida(id: str, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.marcar_leida(conn, id, usuario=user["username"], rol=user["role"])
    return success_response({"ok": True})


@router.post("/{id}/descartar", dependencies=[_rate])
def descartar(id: str, user=Depends(require_usuario), settings: Settings = Depends(get_settings)):
    # POST, no DELETE: mismo criterio que /push-unsubscribe (ver comentario
    # abajo) -- `allow_methods` de CORS queda acotado a GET/POST/PATCH.
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.descartar(conn, id, usuario=user["username"], rol=user["role"])
    return success_response({"ok": True})


@router.get("/vapid-public-key", dependencies=[_rate, Depends(require_admin)])
def vapid_public_key(settings: Settings = Depends(get_settings)):
    return success_response(VapidPublicKeyResponse(public_key=settings.VAPID_PUBLIC_KEY))


@router.post("/push-subscription", dependencies=[_rate])
def guardar_suscripcion(body: PushSubscriptionRequest, user=Depends(require_admin),
                        settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.guardar_suscripcion(
            conn, body.endpoint, body.keys.p256dh, body.keys.auth, user["username"], user["role"],
        )
    return success_response({"ok": True})


@router.post("/push-unsubscribe", dependencies=[_rate, Depends(require_admin)])
def borrar_suscripcion(body: PushUnsubscribeRequest, settings: Settings = Depends(get_settings)):
    # POST, no DELETE: el proyecto mantiene `allow_methods` en CORS deliberadamente
    # acotado a GET/POST/PATCH (ver comentario en main.py) -- agregar DELETE solo
    # para esta acción, poco frecuente, no está justificado.
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.borrar_suscripcion(conn, body.endpoint)
    return success_response({"ok": True})
