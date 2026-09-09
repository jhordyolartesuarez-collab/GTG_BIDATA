"""Migración global de columnas calculadas CJ/CK/CL (fase 2026-08-24).

Reglas de todo este router, sin excepciones:

  - Solo ADMINISTRADOR (`require_admin`, aplicado al registrar el router).
  - Ningún endpoint acepta una RUTA: el archivo es siempre el configurado en el
    servidor. Tampoco acepta fórmulas ni valores calculados del usuario.
  - NO existe ningún endpoint que reemplace el archivo productivo. La fase
    termina en READY_FOR_MANUAL_VALIDATION y no hay camino de código para pasar
    de ahí -- no es una bandera apagada, es que el endpoint no existe.
  - Las respuestas nunca traen rutas del servidor, hashes completos, tokens ni
    trazas de Python. Los reportes se sirven desde una lista blanca.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import require_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.global_migration import AuditarRequest
from app.services import global_calculated_columns_migration_service as migration

router = APIRouter(prefix="/api/admin/global-migration", tags=["global-migration"])


@router.get("", dependencies=[Depends(rate_limit("gm-list", limit=60, window_seconds=60))])
def listar(settings: Settings = Depends(get_settings)):
    """Listado barato: solo la base auxiliar, no abre ningún Excel."""
    return success_response({
        "operaciones": migration.list_operations(settings),
        "bloqueos": migration.check_blockers(settings),
        "commit_productivo_disponible": False,
        "version_reglas": migration.RULES_VERSION,
        "version_codigo": migration.code_version(),
    })


@router.post("/audit", dependencies=[Depends(rate_limit("gm-audit", limit=5, window_seconds=300))])
def auditar(body: AuditarRequest, user=Depends(require_admin),
             settings: Settings = Depends(get_settings)):
    """Auditoría global de SOLO LECTURA de las 7.622 filas.

    No escribe en ningún Excel, ni siquiera un temporal. Se permite aunque haya
    una conciliación pendiente: diagnosticar durante un incidente es
    precisamente lo que hace falta.
    """
    operation_id = migration.run_audit_operation(
        settings, usuario=user["username"], motivo=body.motivo,
    )
    return success_response(migration.load_state(settings, operation_id))


@router.get("/{operation_id}", dependencies=[Depends(rate_limit("gm-state", limit=120, window_seconds=60))])
def estado(operation_id: str, settings: Settings = Depends(get_settings)):
    """Estado e historial de eventos. Idempotente y barato: si el celular
    pierde la conexión durante una generación larga, volver aquí muestra dónde
    quedó el trabajo (que siguió corriendo en el servidor)."""
    return success_response(migration.load_state(settings, operation_id))


@router.get("/{operation_id}/rows", dependencies=[Depends(rate_limit("gm-rows", limit=120, window_seconds=60))])
def filas(operation_id: str, filtro: str = Query("todos"), pagina: int = Query(1, ge=1),
           por_pagina: int = Query(50, ge=1, le=200), busqueda: str | None = Query(None, max_length=80),
           settings: Settings = Depends(get_settings)):
    return success_response(
        migration.load_rows(settings, operation_id, filtro=filtro, pagina=pagina,
                             por_pagina=por_pagina, busqueda=busqueda)
    )


@router.get("/{operation_id}/report/{nombre}",
             dependencies=[Depends(rate_limit("gm-report", limit=60, window_seconds=60))])
def reporte(operation_id: str, nombre: str, settings: Settings = Depends(get_settings)):
    """Lista blanca de nombres: nunca se resuelve contra el disco un nombre
    arbitrario del cliente."""
    return success_response(migration.read_report(settings, operation_id, nombre))


@router.post("/{operation_id}/candidate",
              dependencies=[Depends(rate_limit("gm-candidate", limit=3, window_seconds=600))])
def generar_candidata(operation_id: str, user=Depends(require_admin),
                       settings: Settings = Depends(get_settings)):
    """Genera la copia candidata migrada y la verifica. NUNCA toca producción.

    Tarda ~50 s sobre el libro real. La petición es síncrona a propósito: una
    ruta `def` de FastAPI corre en el threadpool y no se cancela si el cliente
    se desconecta, así que el trabajo termina y queda registrado igual.
    """
    migration.run_candidate_operation(settings, operation_id, usuario=user["username"])
    return success_response(migration.load_state(settings, operation_id))
