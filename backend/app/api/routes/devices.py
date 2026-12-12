"""Administración de dispositivos autorizados (fase 2026-08-13).

TODAS las rutas exigen `require_device_admin`: el administrador y únicamente
desde su dispositivo principal. Ninguna expone el token de ningún dispositivo,
ni siquiera su hash -- solo `device_id`, que sirve para actuar sobre él pero
nunca para autenticarse como él.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import require_device_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.device import (
    DeviceEventPublic,
    DeviceListResponse,
    DevicePublic,
    RenameDeviceRequest,
)
from app.services import device_service, history_db, mi_celular_service

router = APIRouter(prefix="/api/devices", tags=["devices"])

_rate = Depends(rate_limit("devices", limit=60, window_seconds=60))


def _celulares(conn) -> dict[str, str]:
    return {f["device_id"]: f["username"] for f in conn.execute("SELECT device_id, username FROM mi_celular")}


def _to_public(fila, device_id_actual: str | None, celulares: dict[str, str]) -> DevicePublic:
    return DevicePublic(
        device_id=fila["device_id"],
        nombre=fila["nombre"],
        estado=fila["estado"],
        es_principal=bool(fila["es_principal"]),
        tipo=fila["tipo"],
        navegador=fila["navegador"],
        sistema_operativo=fila["sistema_operativo"],
        ip=fila["ip"],
        solicitado_at=fila["solicitado_at"],
        resuelto_at=fila["resuelto_at"],
        resuelto_por=fila["resuelto_por"],
        expira_at=fila["expira_at"],
        ultimo_acceso_at=fila["ultimo_acceso_at"],
        es_este_dispositivo=fila["device_id"] == device_id_actual,
        celular_de=celulares.get(fila["device_id"]),
    )


def _device_id_actual(conn, request: Request, settings: Settings) -> str | None:
    fila = device_service.get_by_token(
        conn, request.cookies.get(settings.DEVICE_COOKIE_NAME), pepper=settings.SESSION_SECRET,
    )
    return fila["device_id"] if fila is not None else None


@router.get("", dependencies=[_rate])
def listar(request: Request, _user=Depends(require_device_admin), settings: Settings = Depends(get_settings)):
    """Lista completa. El frontend la consulta periódicamente para mostrar el
    indicador de solicitudes pendientes."""
    with history_db.session(settings.META_DB_PATH) as conn:
        actual = _device_id_actual(conn, request, settings)
        filas = device_service.listar(conn)
        celulares = _celulares(conn)
        payload = DeviceListResponse(
            dispositivos=[_to_public(f, actual, celulares) for f in filas],
            pendientes=sum(1 for f in filas if f["estado"] == device_service.ESTADO_PENDIENTE),
            hay_principal=device_service.hay_principal(conn),
        )
    return success_response(payload)


def _accion(request: Request, settings: Settings, usuario: str, device_id: str, operacion):
    with history_db.session(settings.META_DB_PATH) as conn:
        # device_service.DeviceError YA es un error de dominio del proyecto:
        # el manejador global lo convierte en 400 con código estable, sin
        # necesidad de capturarlo y reenvolverlo aquí.
        fila = operacion(conn, device_id, usuario)
        actual = _device_id_actual(conn, request, settings)
        return success_response(_to_public(fila, actual, _celulares(conn)))


@router.post("/{device_id}/aprobar", dependencies=[_rate])
def aprobar(device_id: str, request: Request, user=Depends(require_device_admin),
            settings: Settings = Depends(get_settings)):
    """La autorización dura exactamente `DEVICE_APPROVAL_DAYS` días desde este
    momento. La actividad posterior NO la renueva."""
    return _accion(request, settings, user["username"], device_id,
                   lambda c, d, u: device_service.aprobar(c, d, actor=u, dias=settings.DEVICE_APPROVAL_DAYS))


@router.post("/{device_id}/rechazar", dependencies=[_rate])
def rechazar(device_id: str, request: Request, user=Depends(require_device_admin),
             settings: Settings = Depends(get_settings)):
    return _accion(request, settings, user["username"], device_id,
                   lambda c, d, u: device_service.rechazar(c, d, actor=u))


@router.post("/{device_id}/revocar", dependencies=[_rate])
def revocar(device_id: str, request: Request, user=Depends(require_device_admin),
            settings: Settings = Depends(get_settings)):
    """Surte efecto INMEDIATO: `require_authenticated_user` comprueba el
    estado del dispositivo en cada petición."""
    return _accion(request, settings, user["username"], device_id,
                   lambda c, d, u: device_service.revocar(c, d, actor=u))


@router.post("/{device_id}/promover-principal", dependencies=[_rate])
def promover_principal(device_id: str, request: Request, user=Depends(require_device_admin),
                        settings: Settings = Depends(get_settings)):
    """Agrega otro dispositivo principal sin revocar los existentes. Solo
    puede invocarla quien ya es principal (`require_device_admin`)."""
    return _accion(request, settings, user["username"], device_id,
                   lambda c, d, u: device_service.promover_principal(c, d, actor=u))


@router.post("/{device_id}/quitar-celular", dependencies=[_rate])
def quitar_celular(device_id: str, request: Request, user=Depends(require_device_admin),
                   settings: Settings = Depends(get_settings)):
    """Celular perdido o cambiado: deja de ser «Es mi celular» de su dueño, que vuelve a entrar solo con su contraseña."""
    def operacion(conn, d, actor):
        dueno = _celulares(conn).get(d)
        if dueno is None:
            raise device_service.DeviceError("Ese dispositivo no está marcado como el celular de nadie.")
        mi_celular_service.quitar(conn, dueno, actor=actor)
        return device_service.get_by_id(conn, d)
    return _accion(request, settings, user["username"], device_id, operacion)


@router.patch("/{device_id}", dependencies=[_rate])
def renombrar(device_id: str, body: RenameDeviceRequest, request: Request,
              user=Depends(require_device_admin), settings: Settings = Depends(get_settings)):
    return _accion(request, settings, user["username"], device_id,
                   lambda c, d, u: device_service.renombrar(c, d, body.nombre, actor=u))


@router.get("/{device_id}/eventos", dependencies=[_rate])
def eventos(device_id: str, _user=Depends(require_device_admin),
            settings: Settings = Depends(get_settings)):
    """Auditoría del dispositivo: solicitud, aprobación, rechazo, vencimiento,
    revocación y cambios de nombre."""
    with history_db.session(settings.META_DB_PATH) as conn:
        filas = device_service.eventos(conn, device_id)
    return success_response([
        DeviceEventPublic(evento=f["evento"], actor=f["actor"], detalle=f["detalle"], timestamp=f["timestamp"])
        for f in filas
    ])
