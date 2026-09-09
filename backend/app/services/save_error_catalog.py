"""Taxonomía centralizada de errores de guardado (secciones 15, 16 y 28).

Una sola tabla determinista: código estable -> qué pasó, qué NO pasó, qué debe
hacer el usuario y qué puede hacer la aplicación. La interfaz nunca vuelve a
mostrar el texto de una excepción de Python ni una ruta del servidor: muestra
la entrada de esta tabla y, si hace falta, un identificador corto de soporte
con el que encontrar el detalle completo en los logs.

El "motor de recomendaciones" de la sección 16 vive AQUÍ, en la columna
`recommended_action`/`next_steps`, y no en un módulo aparte: las
recomendaciones pedidas son una función pura del código de error, así que un
segundo módulo solo añadiría una tabla que mantener sincronizada con esta.
Ninguna recomendación ejecuta nada por su cuenta -- son texto para el usuario;
las acciones administrativas siguen exigiendo confirmación explícita.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

Severity = Literal["INFO", "WARNING", "ERROR", "CRITICAL"]

#: Acciones que la interfaz sabe ofrecer. Deliberadamente NO existen
#: "FORZAR", "IGNORAR" ni "MARCAR_COMPLETADA" (sección 30).
RecommendedAction = Literal[
    "COMPROBAR_NUEVAMENTE",
    "CERRAR_EXCEL_Y_COMPROBAR",
    "NUEVA_AUDITORIA",
    "REVISION_ADMINISTRATIVA",
    "IR_A_CONCILIACION",
    "REINTENTAR",
    "CANCELAR",
]


@dataclass(frozen=True)
class SaveErrorInfo:
    code: str
    title: str
    user_message: str
    #: Qué NO ocurrió. Es la mitad que más tranquiliza y la que casi nunca se
    #: dice: un usuario que ve un error rojo asume lo peor sobre su archivo.
    what_did_not_happen: str
    severity: Severity
    recoverable: bool
    retry_allowed: bool
    reconciliation_required: bool
    recommended_action: RecommendedAction
    #: Si el Excel productivo PUDO quedar modificado. Solo es True donde de
    #: verdad no puede descartarse sin verificar (sección 28).
    source_may_have_changed: bool
    preserve_artifacts: bool
    next_steps: tuple[str, ...] = ()


def _e(**kw) -> SaveErrorInfo:
    return SaveErrorInfo(**kw)


CATALOG: dict[str, SaveErrorInfo] = {
    "SOURCE_FILE_IN_USE": _e(
        code="SOURCE_FILE_IN_USE",
        title="El archivo está abierto",
        user_message=(
            "No se puede guardar porque el archivo productivo está abierto en Microsoft Excel "
            "o bloqueado por otro proceso. Cierra el archivo y pulsa Comprobar nuevamente."
        ),
        what_did_not_happen=(
            "No se modificó nada: no se creó respaldo, no se creó archivo temporal y la "
            "auditoría que preparaste sigue vigente."
        ),
        severity="WARNING", recoverable=True, retry_allowed=True, reconciliation_required=False,
        recommended_action="CERRAR_EXCEL_Y_COMPROBAR", source_may_have_changed=False,
        preserve_artifacts=False,
        next_steps=(
            "Cierra Microsoft Excel en TODAS las computadoras que tengan abierto el archivo.",
            "Pulsa Comprobar nuevamente.",
            "Si queda disponible y nadie lo modificó, podrás continuar desde la auditoría.",
        ),
    ),
    "SOURCE_PERMISSION_DENIED": _e(
        code="SOURCE_PERMISSION_DENIED",
        title="Sin permiso para reemplazar el archivo",
        user_message=(
            "El servidor no tiene permiso para reemplazar el archivo productivo. "
            "Se requiere revisión administrativa."
        ),
        what_did_not_happen="No se modificó el archivo productivo ni se aplicó ningún cambio.",
        severity="ERROR", recoverable=False, retry_allowed=False, reconciliation_required=False,
        recommended_action="REVISION_ADMINISTRATIVA", source_may_have_changed=False,
        preserve_artifacts=True,
        next_steps=(
            "Un administrador debe revisar los permisos de la carpeta de red.",
            "Reintentar sin corregir el permiso volverá a fallar igual.",
        ),
    ),
    "SOURCE_CHANGED": _e(
        code="SOURCE_CHANGED",
        title="El archivo cambió mientras preparabas el guardado",
        user_message=(
            "Alguien modificó el archivo productivo después de que preparaste esta auditoría. "
            "Los cambios que revisaste ya no corresponden al contenido actual."
        ),
        what_did_not_happen="No se aplicó ningún cambio: el guardado se detuvo antes de escribir.",
        severity="WARNING", recoverable=True, retry_allowed=False, reconciliation_required=False,
        recommended_action="NUEVA_AUDITORIA", source_may_have_changed=False, preserve_artifacts=True,
        next_steps=(
            "Vuelve al producto y genera una auditoría nueva sobre el contenido actual.",
            "No se puede reutilizar la auditoría anterior: se calculó sobre otra versión del archivo.",
        ),
    ),
    "SOURCE_UNAVAILABLE": _e(
        code="SOURCE_UNAVAILABLE",
        title="El archivo productivo no está disponible",
        user_message="El archivo productivo no se encuentra en la ubicación configurada del servidor.",
        what_did_not_happen="No se modificó nada.",
        severity="CRITICAL", recoverable=False, retry_allowed=True, reconciliation_required=False,
        recommended_action="REVISION_ADMINISTRATIVA", source_may_have_changed=False,
        preserve_artifacts=True,
        next_steps=("Se requiere revisión técnica de la configuración del servidor.",),
    ),
    "NETWORK_UNAVAILABLE": _e(
        code="NETWORK_UNAVAILABLE",
        title="La carpeta de red no responde",
        user_message="La carpeta de red no está accesible desde el servidor en este momento.",
        what_did_not_happen="No se modificó nada.",
        severity="ERROR", recoverable=True, retry_allowed=True, reconciliation_required=False,
        recommended_action="COMPROBAR_NUEVAMENTE", source_may_have_changed=False,
        preserve_artifacts=True,
        next_steps=(
            "Verifica que el servidor de archivos esté encendido y accesible.",
            "Pulsa Comprobar nuevamente cuando la red esté disponible.",
        ),
    ),
    "ZK_UNAVAILABLE": _e(
        code="ZK_UNAVAILABLE",
        title="El archivo de ordenamiento no está disponible",
        user_message="No se pudo leer el archivo de ordenamiento (ZK), necesario para calcular VIGENTE.",
        what_did_not_happen="No se modificó el archivo productivo.",
        severity="ERROR", recoverable=True, retry_allowed=True, reconciliation_required=False,
        recommended_action="COMPROBAR_NUEVAMENTE", source_may_have_changed=False,
        preserve_artifacts=False,
        next_steps=("Verifica que el archivo de ordenamiento esté accesible y vuelve a intentarlo.",),
    ),
    "ZK_CHANGED": _e(
        code="ZK_CHANGED",
        title="El archivo de ordenamiento cambió",
        user_message=(
            "El archivo de ordenamiento (ZK) cambió después de preparar la auditoría, "
            "así que los valores VIGENTE calculados podrían haber quedado desactualizados."
        ),
        what_did_not_happen="No se aplicó ningún cambio.",
        severity="WARNING", recoverable=True, retry_allowed=False, reconciliation_required=False,
        recommended_action="NUEVA_AUDITORIA", source_may_have_changed=False, preserve_artifacts=True,
        next_steps=(
            "Genera una auditoría nueva: VIGENTE se recalcula con el ordenamiento actual.",
        ),
    ),
    "BACKUP_FAILED": _e(
        code="BACKUP_FAILED",
        title="No se pudo crear el respaldo",
        user_message=(
            "No se pudo crear el respaldo previo, así que el guardado se detuvo. "
            "Nunca se escribe sin un respaldo verificado."
        ),
        what_did_not_happen="No se modificó el archivo productivo.",
        severity="ERROR", recoverable=False, retry_allowed=True, reconciliation_required=False,
        recommended_action="REVISION_ADMINISTRATIVA", source_may_have_changed=False,
        preserve_artifacts=True,
        next_steps=("Revisa el espacio en disco y los permisos de la carpeta de respaldos.",),
    ),
    "TEMP_WRITE_FAILED": _e(
        code="TEMP_WRITE_FAILED",
        title="No se pudo preparar el archivo temporal",
        user_message="No se pudo escribir el archivo temporal con los cambios; el guardado se detuvo.",
        what_did_not_happen="No se modificó el archivo productivo.",
        severity="ERROR", recoverable=False, retry_allowed=True, reconciliation_required=False,
        recommended_action="REVISION_ADMINISTRATIVA", source_may_have_changed=False,
        preserve_artifacts=True,
        next_steps=("Revisa espacio y permisos de la carpeta temporal del servidor.",),
    ),
    "TEMP_VERIFICATION_FAILED": _e(
        code="TEMP_VERIFICATION_FAILED",
        title="La verificación previa no pasó",
        user_message=(
            "El archivo preparado no superó la verificación exhaustiva, así que NO se reemplazó "
            "el archivo productivo. Se conservó todo para poder analizarlo."
        ),
        what_did_not_happen="No se reemplazó nada: el archivo productivo quedó intacto.",
        severity="ERROR", recoverable=False, retry_allowed=False, reconciliation_required=False,
        recommended_action="REVISION_ADMINISTRATIVA", source_may_have_changed=False,
        preserve_artifacts=True,
        next_steps=(
            "Se conservaron el respaldo y el temporal como evidencia.",
            "Se requiere revisión técnica antes de reintentar.",
        ),
    ),
    "ATOMIC_REPLACE_FAILED": _e(
        code="ATOMIC_REPLACE_FAILED",
        title="El reemplazo final no se pudo confirmar",
        user_message=(
            "El sistema operativo rechazó el reemplazo final del archivo productivo. "
            "El resultado real no puede darse por sabido sin verificarlo."
        ),
        what_did_not_happen=(
            "No se puede afirmar todavía si el archivo quedó modificado o intacto: "
            "eso es exactamente lo que resuelve la conciliación."
        ),
        severity="CRITICAL", recoverable=True, retry_allowed=False, reconciliation_required=True,
        recommended_action="IR_A_CONCILIACION", source_may_have_changed=True, preserve_artifacts=True,
        next_steps=(
            "Se conservaron el respaldo, el temporal y la evidencia.",
            "Abre el Centro de conciliación para verificar el estado real y cerrar la operación.",
        ),
    ),
    "ROLLBACK_FAILED": _e(
        code="ROLLBACK_FAILED",
        title="La restauración tampoco se pudo confirmar",
        user_message=(
            "Tras un reemplazo incierto, la restauración desde el respaldo tampoco pudo "
            "confirmarse. La operación queda bloqueada hasta revisarla."
        ),
        what_did_not_happen="No se descarta ni se confirma nada sin verificar el archivo real.",
        severity="CRITICAL", recoverable=True, retry_allowed=False, reconciliation_required=True,
        recommended_action="IR_A_CONCILIACION", source_may_have_changed=True, preserve_artifacts=True,
        next_steps=(
            "Se conservaron respaldo, temporal y evidencia; nada se eliminó.",
            "Abre el Centro de conciliación: el diagnóstico compara hashes y celdas reales.",
        ),
    ),
    "POST_VALIDATION_FAILED": _e(
        code="POST_VALIDATION_FAILED",
        title="La verificación posterior al guardado no coincidió",
        user_message=(
            "El archivo se reemplazó pero la verificación posterior no coincidió con lo esperado. "
            "Se intentó restaurar el estado anterior."
        ),
        what_did_not_happen="No se dio por bueno el resultado: nunca se reporta éxito sin verificar.",
        severity="CRITICAL", recoverable=True, retry_allowed=False, reconciliation_required=True,
        recommended_action="IR_A_CONCILIACION", source_may_have_changed=True, preserve_artifacts=True,
        next_steps=("Abre el Centro de conciliación para determinar el estado real.",),
    ),
    "HISTORY_WRITE_FAILED": _e(
        code="HISTORY_WRITE_FAILED",
        title="El cambio se aplicó pero el historial no se pudo completar",
        user_message=(
            "Los cambios se aplicaron al archivo productivo, pero no se pudo terminar de "
            "registrar la operación en el historial."
        ),
        what_did_not_happen="No se perdió ningún cambio del archivo: el contenido está escrito.",
        severity="ERROR", recoverable=True, retry_allowed=False, reconciliation_required=True,
        recommended_action="IR_A_CONCILIACION", source_may_have_changed=True, preserve_artifacts=True,
        next_steps=(
            "El Centro de conciliación verifica las celdas reales y cierra la operación como aplicada.",
        ),
    ),
    "LOCK_CONFLICT": _e(
        code="LOCK_CONFLICT",
        title="Hay otro guardado en curso",
        user_message="Otro guardado está en curso sobre el mismo archivo. Espera a que termine.",
        what_did_not_happen="No se modificó nada.",
        severity="WARNING", recoverable=True, retry_allowed=True, reconciliation_required=False,
        recommended_action="COMPROBAR_NUEVAMENTE", source_may_have_changed=False,
        preserve_artifacts=False,
        next_steps=("Espera unos segundos y vuelve a intentarlo.",),
    ),
    "PREVIEW_EXPIRED": _e(
        code="PREVIEW_EXPIRED",
        title="La auditoría caducó",
        user_message="La auditoría que preparaste caducó por seguridad. Debes generar una nueva.",
        what_did_not_happen="No se modificó nada.",
        severity="INFO", recoverable=True, retry_allowed=False, reconciliation_required=False,
        recommended_action="NUEVA_AUDITORIA", source_may_have_changed=False, preserve_artifacts=False,
        next_steps=("Vuelve al producto y genera una auditoría nueva.",),
    ),
    "PREVIEW_CONSUMED": _e(
        code="PREVIEW_CONSUMED",
        title="La auditoría ya se usó",
        user_message="Esta auditoría ya se aplicó una vez y no puede reutilizarse.",
        what_did_not_happen="No se aplicó nada dos veces: por eso una auditoría se consume una sola vez.",
        severity="INFO", recoverable=True, retry_allowed=False, reconciliation_required=False,
        recommended_action="NUEVA_AUDITORIA", source_may_have_changed=False, preserve_artifacts=False,
        next_steps=("Genera una auditoría nueva si necesitas volver a aplicar cambios.",),
    ),
    "PENDING_RECONCILIATION": _e(
        code="PENDING_RECONCILIATION",
        title="Hay una operación pendiente de revisión",
        user_message=(
            "Hay una operación anterior pendiente de revisión sobre este archivo. "
            "Los nuevos guardados están bloqueados hasta resolverla."
        ),
        what_did_not_happen="No se creó ninguna operación nueva ni se modificó el archivo.",
        severity="WARNING", recoverable=True, retry_allowed=False, reconciliation_required=True,
        recommended_action="IR_A_CONCILIACION", source_may_have_changed=False, preserve_artifacts=True,
        next_steps=(
            "Abre el Centro de conciliación y resuelve la operación pendiente.",
            "Después de resolverla podrás guardar de nuevo con una auditoría nueva.",
        ),
    ),
    "MAINTENANCE_IN_PROGRESS": _e(
        code="MAINTENANCE_IN_PROGRESS",
        title="Mantenimiento de integridad en curso",
        user_message=(
            "Mantenimiento de integridad en curso. Los guardados reales están temporalmente "
            "bloqueados."
        ),
        what_did_not_happen=(
            "No se modificó nada y no se perdió ningún dato. La consulta, la búsqueda, el "
            "dashboard, la ficha técnica y el historial siguen disponibles."
        ),
        severity="INFO", recoverable=True, retry_allowed=False, reconciliation_required=False,
        recommended_action="COMPROBAR_NUEVAMENTE", source_may_have_changed=False,
        preserve_artifacts=True,
        next_steps=(
            "El bloqueo lo levanta un administrador cuando termina el mantenimiento.",
            "Tus cambios no se pierden: vuelve a generar la auditoría cuando se habilite.",
        ),
    ),
    "UNEXPECTED_ERROR": _e(
        code="UNEXPECTED_ERROR",
        title="Ocurrió un error inesperado",
        user_message=(
            "Ocurrió un error inesperado durante el guardado. El detalle técnico quedó "
            "registrado en el servidor."
        ),
        what_did_not_happen="No se puede afirmar el estado del archivo sin verificarlo.",
        severity="CRITICAL", recoverable=False, retry_allowed=False, reconciliation_required=True,
        recommended_action="REVISION_ADMINISTRATIVA", source_may_have_changed=True,
        preserve_artifacts=True,
        next_steps=("Se requiere revisión técnica con el identificador de soporte indicado.",),
    ),
}

#: Estado del precheck -> código de error. Un solo lugar donde se decide, para
#: que la API y el pipeline no puedan divergir.
_AVAILABILITY_TO_CODE = {
    "OPEN_IN_EXCEL": "SOURCE_FILE_IN_USE",
    "LOCKED_BY_OTHER_PROCESS": "SOURCE_FILE_IN_USE",
    "PERMISSION_DENIED": "SOURCE_PERMISSION_DENIED",
    "SOURCE_UNAVAILABLE": "SOURCE_UNAVAILABLE",
    "NETWORK_PATH_UNAVAILABLE": "NETWORK_UNAVAILABLE",
    "INDETERMINATE": "UNEXPECTED_ERROR",
}

#: Estado final de la operación -> código de error, para traducir el historial
#: ya existente (operaciones anteriores a esta fase) sin reprocesarlo.
_STATUS_TO_CODE = {
    "PREVIEW_EXPIRED": "PREVIEW_EXPIRED",
    "VALIDATION_FAILED": "SOURCE_CHANGED",
    "CONCURRENT_SOURCE_CHANGE": "SOURCE_CHANGED",
    "SOURCE_CHANGED": "SOURCE_CHANGED",
    "TEMP_VERIFICATION_FAILED": "TEMP_VERIFICATION_FAILED",
    "UNCERTAIN_REQUIRES_RECONCILIATION": "ATOMIC_REPLACE_FAILED",
    "BLOCKED_PENDING_RECONCILIATION": "PENDING_RECONCILIATION",
    "BLOCKED_FOR_MAINTENANCE": "MAINTENANCE_IN_PROGRESS",
    "FILE_IN_USE": "SOURCE_FILE_IN_USE",
    "FAILED": "UNEXPECTED_ERROR",
}


def get(code: str) -> SaveErrorInfo:
    """Nunca lanza: un código desconocido cae a UNEXPECTED_ERROR, que es
    conservador (exige revisión) en vez de optimista."""
    return CATALOG.get(code, CATALOG["UNEXPECTED_ERROR"])


def for_availability(status: str) -> SaveErrorInfo:
    return get(_AVAILABILITY_TO_CODE.get(status, "UNEXPECTED_ERROR"))


def for_operation_status(status: str) -> Optional[SaveErrorInfo]:
    """`None` si el estado no representa un fallo (COMPLETED, RECONCILED...)."""
    code = _STATUS_TO_CODE.get(status)
    return get(code) if code else None


def support_reference(operation_id: str) -> str:
    """Identificador corto que el usuario puede dictar por teléfono y que un
    técnico puede buscar en los logs. Nunca es la ruta ni un hash."""
    return operation_id[:8].upper()
