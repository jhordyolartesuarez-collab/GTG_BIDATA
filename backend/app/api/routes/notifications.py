"""Notificaciones in-app + push real (fase 2026-09-04).

Todo el router exige sesión de administrador vía `require_admin` (registrado
en `main.py`) -- a diferencia de `devices.router`, esto no es específico de
administración de dispositivos, así que no usa `require_device_admin`.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_admin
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
def listar(settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = notification_service.listar(conn)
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
def marcar_leida(id: str, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.marcar_leida(conn, id, usuario=user["username"])
    return success_response({"ok": True})


@router.post("/{id}/descartar", dependencies=[_rate])
def descartar(id: str, user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    # POST, no DELETE: mismo criterio que /push-unsubscribe (ver comentario
    # abajo) -- `allow_methods` de CORS queda acotado a GET/POST/PATCH.
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.descartar(conn, id)
    return success_response({"ok": True})


@router.get("/vapid-public-key", dependencies=[_rate])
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


@router.post("/push-unsubscribe", dependencies=[_rate])
def borrar_suscripcion(body: PushUnsubscribeRequest, settings: Settings = Depends(get_settings)):
    # POST, no DELETE: el proyecto mantiene `allow_methods` en CORS deliberadamente
    # acotado a GET/POST/PATCH (ver comentario en main.py) -- agregar DELETE solo
    # para esta acción, poco frecuente, no está justificado.
    with history_db.session(settings.META_DB_PATH) as conn:
        notification_service.borrar_suscripcion(conn, body.endpoint)
    return success_response({"ok": True})
