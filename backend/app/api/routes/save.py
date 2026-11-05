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
from datetime import datetime

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.exceptions import DryRunNotAllowedError, SaveTargetRejectedError, WriteDisabledError
from app.core.rate_limit import rate_limit
from app.core.response import success_response
from app.models.reconciliation import AvailabilityResponse
from app.models.safe_save import SaveCheckAvailabilityRequest, SaveDryRunRequest, SavePrepareRequest
from app.services import dashboard_service, file_availability_service, history_db, integrity_service
from app.services import production_path_guard, safe_save_service, save_error_catalog

router = APIRouter(prefix="/api/save", tags=["save"])


@router.post(
    "/check-availability",
    dependencies=[Depends(rate_limit("check-availability", limit=30, window_seconds=60))],
)
def check_availability(request: SaveCheckAvailabilityRequest, settings: Settings = Depends(get_settings)):
    """Comprueba si el archivo productivo puede reemplazarse AHORA, sin tocarlo.

    Es el botón "Comprobar nuevamente": deliberadamente no crea ninguna
    operación, no toma el lock, no consume el preview y no reanuda nada por su
    cuenta. Pulsarlo veinte veces deja el sistema exactamente igual que
    pulsarlo cero (sección 13 del encargo).
    """
    estado = file_availability_service.check_availability(settings.EXCEL_PATH)
    disponible = estado.can_proceed
    info = None if disponible else save_error_catalog.for_availability(estado.status)

    fuente_sin_cambios = None
    preview_vigente = None
    if request.preview_id:
        with history_db.session(settings.META_DB_PATH) as conn:
            fila = history_db.get_preview(conn, request.preview_id)
        if fila is None:
            preview_vigente = False
        else:
            caducado = datetime.fromisoformat(fila["expires_at"]) < datetime.now()
            preview_vigente = not (caducado or fila["consumed"])
            if estado.readable:
                try:
                    actual = integrity_service.compute_sha256(settings.EXCEL_PATH)
                except OSError:
                    fuente_sin_cambios = None
                else:
                    fuente_sin_cambios = actual == (fila["source_hash"] or "").upper()
                    # Una auditoría calculada sobre otra versión del archivo no
                    # sirve aunque no haya caducado: se invalida aquí mismo para
                    # que la interfaz no ofrezca continuar con ella.
                    if not fuente_sin_cambios:
                        preview_vigente = False

    bloqueo = safe_save_service.check_pending_reconciliation(settings, settings.EXCEL_PATH)

    return success_response(AvailabilityResponse(
        disponible=disponible, estado=estado.status, archivo_alias=estado.alias,
        codigo_error=info.code if info else None, titulo=info.title if info else None,
        mensaje=info.user_message if info else "El archivo productivo está disponible.",
        que_no_ocurrio=info.what_did_not_happen if info else None,
        accion_recomendada=info.recommended_action if info else None,
        pasos=list(info.next_steps) if info else [],
        reconciliacion_requerida=bool(info and info.reconciliation_required) or bloqueo is not None,
        fuente_sin_cambios=fuente_sin_cambios, preview_vigente=preview_vigente,
        bloqueo_pendiente=bloqueo is not None,
    ))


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
        dry_run=True, allow_replace=False, revisado=request.revisado == "REVISADO",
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
        dry_run=False, allow_replace=True, revisado=request.revisado == "REVISADO",
    )

    # Tras un guardado real, el dashboard queda desactualizado. Se lanza el
    # recálculo YA, en segundo plano, en vez de esperar a que alguien abra el
    # dashboard: así los datos nuevos suelen estar listos antes de que el
    # usuario llegue a mirarlos. Nunca bloquea la respuesta del guardado, y si
    # falla se conserva el último dashboard válido (ver dashboard_service).
    if result.replacement_performed:
        dashboard_service.solicitar_refresco(settings)

    return success_response(result)


# `/api/save/reconciliar` fue RETIRADO en la fase 2026-08-24 y sustituido por
# `/api/admin/reconciliation/{operation_id}/resolve`.
#
# Motivo: aquel endpoint desbloqueaba los guardados con una sola llamada, sin
# diagnóstico, sin reautenticación, sin token de un solo uso, sin confirmación
# escrita, sin comprobar la clasificación y tomando el nombre del responsable
# del CUERPO de la petición (es decir, cualquiera podía firmar como cualquiera
# en el historial). Mientras existiera, todas las barreras nuevas eran
# opcionales: bastaba no usar la pantalla que las aplica.
#
# `safe_save_service.mark_reconciled` SIGUE existiendo como función de
# servicio: es la vía para los scripts locales de mantenimiento que corren en
# el servidor, donde el operador ya tiene acceso físico. Lo que se retira es
# su exposición por HTTP, que es lo que la volvía saltable desde fuera.
