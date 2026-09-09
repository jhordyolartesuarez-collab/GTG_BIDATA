from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class NotificationPublic(BaseModel):
    id: str
    tipo: str
    mensaje: str
    enlace: Optional[str] = None
    creado_at: str
    leido_at: Optional[str] = None


class NotificationListResponse(BaseModel):
    notificaciones: list[NotificationPublic] = Field(default_factory=list)
    no_leidas: int = 0


class PushSubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(min_length=1)
    keys: PushSubscriptionKeys


class PushUnsubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=1)


class VapidPublicKeyResponse(BaseModel):
    public_key: str
