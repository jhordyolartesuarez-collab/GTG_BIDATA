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
]


class SavePrepareRequest(BaseModel):
    preview_id: str
    usuario: str = "sistema"


class SaveDryRunRequest(BaseModel):
    preview_id: str
    usuario: str = "sistema"


class SaveReconcileRequest(BaseModel):
    """Reconciliación administrativa de una operación que quedó incierta.
    La nota es obligatoria: debe registrar qué se verificó a mano antes de
    desbloquear (nunca se reintenta una operación incierta a ciegas)."""
    usuario: str = Field(min_length=1, max_length=120)
    nota: str = Field(min_length=10, max_length=2000)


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
