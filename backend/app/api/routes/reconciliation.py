"""Centro de conciliación administrativa (sección 20 del encargo).

Reglas de todo este router, sin excepciones:

  - Solo ADMINISTRADOR (`require_admin`, aplicado al registrar el router).
  - Ningún endpoint acepta una RUTA en la petición. El archivo siempre es el
    configurado en el servidor; lo único que viaja es un `operation_id`.
  - No existe ningún endpoint "forzar", "ignorar" ni "marcar completada".
  - Diagnosticar es de solo lectura y repetible; resolver exige token de un
    solo uso, la palabra exacta CONCILIAR y un motivo.
  - Las respuestas nunca traen rutas del servidor, hashes completos, tokens ni
    trazas de Python.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.reconciliation import ReauthRequest, ResolveRequest
from app.services import reconciliation_service

router = APIRouter(prefix="/api/admin/reconciliation", tags=["reconciliation"])


@router.get("/pending", dependencies=[Depends(rate_limit("reconciliation", limit=60, window_seconds=60))])
def pending(settings: Settings = Depends(get_settings)):
    """Listado barato (solo base auxiliar): no lee los Excel, así que la
    pantalla del Centro abre al instante incluso con la red lenta."""
    return success_response(reconciliation_service.list_pending(settings))


@router.get("/{operation_id}", dependencies=[Depends(rate_limit("reconciliation-diagnose", limit=20, window_seconds=60))])
def diagnose_get(operation_id: str, settings: Settings = Depends(get_settings)):
    """Mismo diagnóstico que el POST. Existe como GET porque es de SOLO
    LECTURA e idempotente: si el celular pierde la conexión a mitad y el
    navegador reintenta, repetirlo no tiene ninguna consecuencia."""
    return success_response(reconciliation_service.diagnose(settings, operation_id))


@router.post("/{operation_id}/diagnose", dependencies=[Depends(rate_limit("reconciliation-diagnose", limit=20, window_seconds=60))])
def diagnose_post(operation_id: str, settings: Settings = Depends(get_settings)):
    return success_response(reconciliation_service.diagnose(settings, operation_id))


@router.post(
    "/{operation_id}/reauthenticate",
    dependencies=[Depends(rate_limit("reconciliation-reauth", limit=5, window_seconds=60))],
)
def reauthenticate(
    operation_id: str, body: ReauthRequest, user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """Verifica la contraseña ACTUAL y emite un token de un solo uso.

    La contraseña no se guarda, no se registra en ningún log y no vuelve en la
    respuesta. El límite de 5 por minuto es deliberadamente bajo: este es un
    punto de verificación de credenciales, no un endpoint de uso normal.
    """
    token, segundos = reconciliation_service.issue_token(
        settings, operation_id=operation_id, username=user["username"], password=body.password,
    )
    return success_response({
        "token": token, "expira_en_segundos": segundos, "operation_id": operation_id,
    })


@router.post(
    "/{operation_id}/resolve",
    dependencies=[Depends(rate_limit("reconciliation-resolve", limit=10, window_seconds=60))],
)
def resolve(
    operation_id: str, body: ResolveRequest, request: Request, user=Depends(require_admin),
    settings: Settings = Depends(get_settings),
):
    """Cierra la operación. No escribe en ningún Excel: solo registra la
    decisión, invalida el preview anterior y libera el bloqueo."""
    contexto = request.client.host if request.client else None
    return success_response(reconciliation_service.resolve(
        settings, operation_id, token=body.token, confirmacion=body.confirmacion,
        motivo=body.motivo, accion=body.accion, clasificacion_vista=body.clasificacion_vista,
        username=user["username"], contexto=contexto,
    ))
