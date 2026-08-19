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
