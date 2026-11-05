"""Modelos del flujo de guardado seguro (Etapa 5, secciones 8 y 21 del
encargo): estados explícitos de la operación y forma de respuesta de la API.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

OperationStatus = Literal[
    "PREVIEW_CREATED",
    "PREVIEW_VALID",
    "PREVIEW_EXPIRED",
    "VALIDATION_FAILED",
    "WAITING_FOR_LOCK",
    "LOCK_ACQUIRED",
    # Precheck de disponibilidad (fase 2026-08-24): el destino está abierto en
    # Excel o bloqueado por otro proceso. Se detecta ANTES de consumir el
    # preview, crear el respaldo o escribir el temporal -- ninguna de esas
    # cosas llega a ocurrir, así que no hay nada que reconciliar después.
    "FILE_IN_USE",
    "SOURCE_CHANGED",
    "CONCURRENT_SOURCE_CHANGE",
    "BACKUP_CREATED",
    "TEMP_CREATED",
    "XML_WRITTEN",
    "TEMP_VERIFIED",
    "TEMP_VERIFICATION_FAILED",
    "READY_TO_REPLACE",
    "REPLACE_DISABLED",
    "REPLACED",
    "POST_VALIDATION_PASSED",
    "COMPLETED",
    "ROLLED_BACK",
    "FAILED",
    # Fase de endurecimiento SMB (2026-08-06, sección 5 del encargo): el
    # resultado real del reemplazo/rollback no puede darse por sabido (p.
    # ej. desconexión de red durante/después de os.replace()) -- nunca se
    # reintenta automáticamente; bloquea nuevos commits sobre el mismo
    # EXCEL_PATH hasta una reconciliación administrativa explícita.
    "UNCERTAIN_REQUIRES_RECONCILIATION",
    # Nuevos commits bloqueados por una operación UNCERTAIN_REQUIRES_RECONCILIATION
    # previa sobre el mismo EXCEL_PATH, todavía no reconciliada.
    "BLOCKED_PENDING_RECONCILIATION",
    # Marca administrativa: alguien revisó una operación UNCERTAIN_REQUIRES_RECONCILIATION
    # y confirmó el estado real del archivo -- desbloquea nuevos commits.
    "RECONCILED",
    # Bloqueo de MANTENIMIENTO (fase 2026-08-24). Deliberadamente distinto de
    # la reconciliación: ahí el estado del archivo es incierto y hay que
    # investigarlo; aquí se sabe perfectamente qué pasa y se está corrigiendo.
    # Usar el marcador de reconciliación para esto habría fabricado una
    # "operación incierta" falsa en el Centro de conciliación, afirmando una
    # duda sobre los datos que no existe.
    "MAINTENANCE_LOCK",
    "MAINTENANCE_RELEASED",
    "BLOCKED_FOR_MAINTENANCE",
]


class SavePrepareRequest(BaseModel):
    preview_id: str
    usuario: str = "sistema"


class SaveDryRunRequest(BaseModel):
    preview_id: str
    usuario: str = "sistema"
    #: Debe ser exactamente "REVISADO" para incluir los productos existentes
    #: bloqueados solo por Campo/Valor (`bloqueado_solo_por_campo_valor`).
    revisado: Optional[str] = None


class SaveCheckAvailabilityRequest(BaseModel):
    """Botón "Comprobar nuevamente" (sección 13). `preview_id` es opcional: sin
    él solo se responde si el archivo está disponible; con él se comprueba
    además si la auditoría preparada sigue sirviendo. NUNCA crea una operación
    nueva ni consume el preview, por muchas veces que se pulse."""

    preview_id: Optional[str] = None


# `SaveReconcileRequest` se eliminó junto con `POST /api/save/reconciliar`
# (fase 2026-08-24). La conciliación administrativa vive ahora en
# `app/models/reconciliation.py`: `ReauthRequest` + `ResolveRequest`, que
# exigen token de un solo uso, la palabra exacta CONCILIAR, un motivo y la
# clasificación que el administrador vio en pantalla.


class StateTransition(BaseModel):
    estado: OperationStatus
    timestamp: str
    detalle: Optional[str] = None


class SafeSaveResult(BaseModel):
    success: bool
    operation_id: str
    preview_id: str
    status: OperationStatus
    dry_run: bool
    write_enabled: bool
    original_modified: bool
    backup_created: bool
    temporary_created: bool
    temporary_verified: bool
    replacement_performed: bool
    rollback_performed: bool
    data: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    transitions: list[StateTransition] = Field(default_factory=list)
    started_at: str
    finished_at: Optional[str] = None
