"""Consulta paginada del historial externo (Etapa 6). Envuelve `history_db`
(sqlite crudo) y lo traduce a los modelos Pydantic de `app.models.history`.
Solo lectura -- ninguna función de este módulo escribe en la base auxiliar.
"""
from __future__ import annotations

import json
from typing import Optional

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.models.history import (
    OperationDetail, OperationDiagnostic, OperationEvent, OperationSummary, PagedOperations,
    ProductChangeEntry,
)
from app.services import history_db, save_error_catalog


class OperationNotFoundError(DomainError):
    codigo = "OPERACION_NO_ENCONTRADA"
    status_code = 404


def _row_to_summary(row) -> OperationSummary:
    return OperationSummary(
        operation_id=row["operation_id"], batch_id=row["batch_id"], preview_id=row["preview_id"],
        usuario=row["usuario"], modo=row["modo"], inicio=row["inicio"], fin=row["fin"], estado=row["estado"],
        altas=row["altas"], actualizaciones=row["actualizaciones"], sin_cambios=row["sin_cambios"],
        bloqueados=row["bloqueados"], celdas_modificadas=row["celdas_modificadas"],
        celdas_borradas=row["celdas_borradas"], dry_run=bool(row["dry_run"]), write_enabled=bool(row["write_enabled"]),
        replacement_performed=bool(row["replacement_performed"]), rollback_performed=bool(row["rollback_performed"]),
        error=row["error"],
    )


def list_operations(
    settings: Settings, *, page: int = 1, page_size: int = 25,
    usuario: Optional[str] = None, estado: Optional[str] = None,
    modelo: Optional[str] = None, sku: Optional[str] = None,
    desde: Optional[str] = None, hasta: Optional[str] = None,
) -> PagedOperations:
    with history_db.session(settings.META_DB_PATH) as conn:
        rows, total = history_db.list_operations(
            conn, page=page, page_size=page_size, usuario=usuario, estado=estado,
            modelo=modelo, sku=sku, desde=desde, hasta=hasta,
        )
    page = max(1, page)
    page_size = max(1, min(page_size, 200))
    total_pages = max(1, (total + page_size - 1) // page_size)
    return PagedOperations(
        items=[_row_to_summary(r) for r in rows], page=page, page_size=page_size,
        total_items=total, total_pages=total_pages,
    )


def get_operation_detail(settings: Settings, operation_id: str) -> OperationDetail:
    with history_db.session(settings.META_DB_PATH) as conn:
        op = history_db.get_operation(conn, operation_id)
        if op is None:
            raise OperationNotFoundError(f"No existe ninguna operación con id '{operation_id}'.")
        events = history_db.get_events(conn, operation_id)
        changes = history_db.get_changes(conn, operation_id)
        errors = history_db.get_errors(conn, operation_id)
        warnings = history_db.get_warnings(conn, operation_id)

    return OperationDetail(
        operacion=_row_to_summary(op),
        eventos=[
            OperationEvent(estado=e["estado"], timestamp=e["timestamp"], detalle=json.loads(e["detalle"]) if e["detalle"] else None)
            for e in events
        ],
        cambios=[
            ProductChangeEntry(
                modelo=c["modelo"], sku=c["sku"], fila=c["fila"], columna=c["columna"], encabezado=c["encabezado"],
                valor_anterior=c["valor_anterior"], valor_nuevo=c["valor_nuevo"], tipo_cambio=c["tipo_cambio"],
                calculado=bool(c["calculado"]), timestamp=c["timestamp"],
            )
            for c in changes
        ],
        errores=[e["mensaje"] for e in errors],
        advertencias=[w["mensaje"] for w in warnings],
        diagnostico=_diagnostic_for(op["estado"], operation_id),
    )


def _diagnostic_for(estado: str, operation_id: str) -> Optional[OperationDiagnostic]:
    info = save_error_catalog.for_operation_status(estado)
    if info is None:
        return None
    return OperationDiagnostic(
        codigo=info.code, titulo=info.title, mensaje=info.user_message,
        que_no_ocurrio=info.what_did_not_happen, severidad=info.severity,
        recuperable=info.recoverable, reintento_permitido=info.retry_allowed,
        requiere_conciliacion=info.reconciliation_required,
        accion_recomendada=info.recommended_action,
        fuente_pudo_cambiar=info.source_may_have_changed, pasos=list(info.next_steps),
        referencia_soporte=save_error_catalog.support_reference(operation_id),
    )
