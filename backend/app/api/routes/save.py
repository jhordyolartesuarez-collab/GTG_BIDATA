"""Endpoints del guardado seguro (Etapa 5, secciones 19-20 del encargo).

`/prepare`: valida el preview + construye el plan, pero se detiene ANTES de
cualquier E/S de escritura real mientras `WRITE_ENABLED=false` (siempre en
esta etapa) -- nunca modifica `Información de datos técnicos.xlsm`.

`/dry-run`: ejercita el pipeline COMPLETO (lock -> respaldo -> temporal ->
escritor XML -> verificación) sobre una copia AISLADA
(`DRY_RUN_TARGET_PATH`, de configuración, nunca del cuerpo de la petición) y
nunca sobre el original. Solo disponible en development/test.

Su seguridad NO depende de `WRITE_ENABLED`: depende de que el destino sea una
copia aislada verificada (obligatorio, distinto de `EXCEL_PATH`, distinto del
LEGACY y fuera de `PRODUCTION_ROOT`) y de que se invoque siempre con
`allow_replace=False`, así que jamás puede reemplazar el archivo productivo.
Exigir `WRITE_ENABLED=false` era un candado heredado de la Etapa 5, cuando la
escritura real no existía todavía; desde el primer despliegue productivo
(2026-08-07) `WRITE_ENABLED=true` es el estado normal y ese candado dejaba el
dry-run inutilizable justo cuando más se necesita: para ensayar un cambio
ANTES de confirmarlo. El dry-run debe funcionar con el interruptor en
cualquiera de sus dos posiciones.

`/commit`: guardado REAL sobre `settings.EXCEL_PATH`, conectado en el primer
despliegue productivo (2026-08-07). Sigue respondiendo 503 WRITE_DISABLED
mientras `WRITE_ENABLED` o `ALLOW_ORIGINAL_REPLACEMENT` estén en false, que
es el estado por defecto. Es la ÚNICA ruta capaz de reemplazar el XLSM
configurado, y el destino nunca viene del cuerpo de la petición.

`/reconciliar`: cierre administrativo de una operación que quedó en
`UNCERTAIN_REQUIRES_RECONCILIATION`. No modifica ningún Excel.
"""
from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.exceptions import DryRunNotAllowedError, SaveTargetRejectedError, WriteDisabledError
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.safe_save import SaveDryRunRequest, SavePrepareRequest, SaveReconcileRequest
from app.services import dashboard_service, integrity_service, production_path_guard, safe_save_service

router = APIRouter(prefix="/api/save", tags=["save"])


@router.post("/prepare")
def prepare(request: SavePrepareRequest, settings: Settings = Depends(get_settings)):
    result = safe_save_service.prepare(settings, request.preview_id, source_path=settings.EXCEL_PATH, user=request.usuario)
    return success_response(result)


def _refresh_dry_run_target(settings: Settings) -> None:
    """Renueva la copia AISLADA de dry-run como copia binaria exacta del
    XLSM real -- así el hash que `preview_service` validó (calculado sobre
    el original al crear el preview) sigue siendo válido para esta copia."""
    settings.DRY_RUN_TARGET_PATH.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(settings.EXCEL_PATH, settings.DRY_RUN_TARGET_PATH)
    original_hash = integrity_service.compute_sha256(settings.EXCEL_PATH)
    copy_hash = integrity_service.compute_sha256(settings.DRY_RUN_TARGET_PATH)
    if original_hash != copy_hash:
        raise SaveTargetRejectedError(
            "La copia aislada de dry-run no coincide con el XLSM original inmediatamente después de copiarla."
        )


@router.post("/dry-run", dependencies=[Depends(rate_limit("dry-run", limit=10, window_seconds=60))])
def dry_run(request: SaveDryRunRequest, settings: Settings = Depends(get_settings)):
    if settings.APP_ENV not in ("development", "test"):
        raise DryRunNotAllowedError(
            f"/api/save/dry-run solo está disponible con APP_ENV=development o test (actual: '{settings.APP_ENV}')."
        )
    if settings.DRY_RUN_TARGET_PATH is None:
        raise SaveTargetRejectedError(
            "DRY_RUN_TARGET_PATH no está configurado (ver .env.example) -- dry-run no tiene una copia aislada "
            "donde ejercitar el pipeline; no se acepta ninguna ruta del usuario para esto."
        )

    target = settings.DRY_RUN_TARGET_PATH.resolve()
    if production_path_guard.is_same_path(target, settings.EXCEL_PATH):
        raise SaveTargetRejectedError("DRY_RUN_TARGET_PATH no puede ser el XLSM original -- configuración rechazada.")
    if settings.LEGACY_EXCEL_PATH is not None and production_path_guard.is_same_path(
        target, settings.LEGACY_EXCEL_PATH
    ):
        raise SaveTargetRejectedError(
            "DRY_RUN_TARGET_PATH no puede ser el archivo LEGACY protegido -- configuración rechazada."
        )
    if settings.PRODUCTION_ROOT is not None:
        try:
            target.relative_to(settings.PRODUCTION_ROOT.resolve())
        except ValueError:
            pass  # no está bajo producción -- correcto
        else:
            raise SaveTargetRejectedError("DRY_RUN_TARGET_PATH no puede apuntar a la ruta de producción.")

    _refresh_dry_run_target(settings)

    result = safe_save_service.execute(
        settings, request.preview_id, source_path=settings.DRY_RUN_TARGET_PATH, user=request.usuario,
        dry_run=True, allow_replace=False,
    )
    return success_response(result)


@router.post("/commit", dependencies=[Depends(rate_limit("commit", limit=5, window_seconds=60))])
def commit(request: SaveDryRunRequest, settings: Settings = Depends(get_settings)):
    """Guardado REAL sobre `settings.EXCEL_PATH` (primer despliegue productivo,
    2026-08-07).

    Sigue protegido por el DOBLE candado de configuración: si `WRITE_ENABLED` o
    `ALLOW_ORIGINAL_REPLACEMENT` están en false, responde 503 sin tocar nada --
    exactamente el comportamiento que tuvo este endpoint desde la Etapa 5 hasta
    hoy. La diferencia es que ahora, cuando ambos están habilitados de forma
    deliberada, la operación se ejecuta en vez de rechazarse siempre.

    El destino NUNCA viene del cuerpo de la petición: siempre es
    `settings.EXCEL_PATH`, validado además por `production_path_guard` dentro de
    `safe_save_service.execute` (rechaza el legacy, exige que viva dentro de
    `PRODUCTION_ROOT` con el nombre exacto, etc.).

    Todo lo demás lo aporta el pipeline ya existente sin ninguna variante:
    revalidación del preview inmutable → integridad → lock → respaldo →
    temporal → escritor XML quirúrgico → verificación exhaustiva → reemplazo
    atómico → historial → rollback, y el bloqueo por reconciliación pendiente.
    """
    if not settings.WRITE_ENABLED or not settings.ALLOW_ORIGINAL_REPLACEMENT:
        raise WriteDisabledError(
            "El guardado real está deshabilitado: se requieren WRITE_ENABLED=true y "
            "ALLOW_ORIGINAL_REPLACEMENT=true de forma explícita en la configuración "
            f"(actual: WRITE_ENABLED={settings.WRITE_ENABLED}, "
            f"ALLOW_ORIGINAL_REPLACEMENT={settings.ALLOW_ORIGINAL_REPLACEMENT}). "
            "Ver docs/SAFE_SAVE_PIPELINE.md y docs/PRIMER_DESPLIEGUE_PRODUCCION.md."
        )

    result = safe_save_service.execute(
        settings, request.preview_id, source_path=settings.EXCEL_PATH, user=request.usuario,
        dry_run=False, allow_replace=True,
    )

    # Tras un guardado real, el dashboard queda desactualizado. Se lanza el
    # recálculo YA, en segundo plano, en vez de esperar a que alguien abra el
    # dashboard: así los datos nuevos suelen estar listos antes de que el
    # usuario llegue a mirarlos. Nunca bloquea la respuesta del guardado, y si
    # falla se conserva el último dashboard válido (ver dashboard_service).
    if result.replacement_performed:
        dashboard_service.solicitar_refresco(settings)

    return success_response(result)


@router.post("/reconciliar")
def reconciliar(request: SaveReconcileRequest, settings: Settings = Depends(get_settings)):
    """Marca administrativamente como reconciliada una operación que quedó en
    `UNCERTAIN_REQUIRES_RECONCILIATION` (p. ej. una desconexión de red justo en
    la llamada a `os.replace()`, donde el resultado real no puede darse por
    sabido). No modifica ningún Excel: solo agrega una entrada de historial que
    desbloquea nuevos commits sobre esa ruta.

    Nunca se reintenta automáticamente una operación incierta: quien reconcilia
    debe haber verificado antes, a mano, en qué estado quedó el archivo.
    """
    operation_id = safe_save_service.mark_reconciled(
        settings, settings.EXCEL_PATH, resolved_by=request.usuario, note=request.nota,
    )
    return success_response({
        "operation_id": operation_id,
        "source_path_redactada": settings.EXCEL_PATH.name,
        "resuelto_por": request.usuario,
        "nota": request.nota,
    })
