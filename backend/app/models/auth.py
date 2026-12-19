"""Modelos de autenticación (Etapa 6). El campo `password` nunca se refleja
en ninguna respuesta -- solo aparece en `LoginRequest` (entrada)."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class UserPublic(BaseModel):
    username: str
    role: str
    #: Contraseña temporal: el frontend lleva a /cuenta/contrasena y el backend
    #: rechaza todo lo demás hasta cambiarla (Fase 3, 2026-10-06).
    debe_cambiar_password: bool = False
    #: Permisos funcionales (permisos_service.PERMISOS), p. ej. AUTORIDAD_CASOS.
    permisos: list[str] = Field(default_factory=list)
    #: «Ver como»: el administrador está mirando con este rol, sin guardar (`deps._ver_como`).
    viendo_como: Optional[str] = None


class LoginResponse(BaseModel):
    user: UserPublic
    expires_minutes: int


class AuthStatus(BaseModel):
    """Público -- nunca incluye nombre de usuario ni ningún dato de sesión."""
    auth_enabled: bool
    authenticated: bool


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)
