"""Pantalla «Usuarios» (2026-12-02). El router entero exige ADMINISTRADOR
(main.py); las reglas están en `usuarios_service`. Ninguna ruta devuelve ni
fija contraseñas: `password` es siempre la de quien hace el cambio, para
confirmar que es esa persona, y nunca se guarda.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.services import auth_service, history_db, supabase_lectura, usuarios_service

router = APIRouter(prefix="/api/admin/usuarios", tags=["usuarios"])

_rate = Depends(rate_limit("usuarios", limit=60, window_seconds=60))
_rate_clave = Depends(rate_limit("usuarios-clave", limit=10, window_seconds=60))


class CambiarRolRequest(BaseModel):
    rol: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


class CambiarActivoRequest(BaseModel):
    activo: bool
    password: str = Field(min_length=1, max_length=200)


class CambiarPermisoRequest(BaseModel):
    permiso: str = Field(min_length=1, max_length=40)
    otorgado: bool


def _reautenticar(settings: Settings, request: Request, username: str, password: str) -> None:
    auth_service.reautenticar(
        settings, username=username, password=password, ip=request.client.host if request.client else None,
    )


@router.get("", dependencies=[_rate])
def listar(user=Depends(require_admin), settings: Settings = Depends(get_settings)):
    """Usuarios, catálogo de roles y permisos, y los últimos cambios."""
    with history_db.session(settings.META_DB_PATH) as conn:
        return success_response(usuarios_service.listar(conn, user["username"]))


@router.post("/{username}/rol", dependencies=[_rate_clave])
def cambiar_rol(username: str, body: CambiarRolRequest, request: Request, user=Depends(require_admin),
                settings: Settings = Depends(get_settings)):
    """Vale desde la próxima petición de esa persona: el rol se lee en cada una."""
    _reautenticar(settings, request, user["username"], body.password)
    return success_response({"usuario": usuarios_service.cambiar_rol(
        settings, actor=user["username"], username=username, rol=body.rol,
    )})


@router.post("/{username}/activo", dependencies=[_rate_clave])
def cambiar_activo(username: str, body: CambiarActivoRequest, request: Request, user=Depends(require_admin),
                   settings: Settings = Depends(get_settings)):
    """Desactivar cierra sus sesiones al instante y le quita la lectura de la copia en Supabase."""
    _reautenticar(settings, request, user["username"], body.password)
    usuario = usuarios_service.cambiar_activo(
        settings, actor=user["username"], username=username, activo=body.activo,
    )
    # Red, después de confirmar la base: nunca alarga una escritura.
    quitada = body.activo or supabase_lectura.revocar_si_activo(settings, usuario["username"])
    return success_response({
        "usuario": usuario,
        "aviso": None if quitada else (
            "Quedó desactivado, pero no se pudo quitar su lectura de la copia en Supabase. "
            f"Reintenta en la PC servidora: CREAR_ADMINISTRADOR.cmd deactivate --username {usuario['username']}"
        ),
    })


@router.post("/{username}/permisos", dependencies=[_rate])
def cambiar_permiso(username: str, body: CambiarPermisoRequest, user=Depends(require_admin),
                    settings: Settings = Depends(get_settings)):
    return success_response({"usuario": usuarios_service.cambiar_permiso(
        settings, actor=user["username"], username=username, permiso=body.permiso, otorgado=body.otorgado,
    )})
