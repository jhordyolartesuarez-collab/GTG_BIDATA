"""Orquestador de guardado seguro (Etapa 5, secciones 5-8 del encargo).

Conecta: preview inmutable -> integridad -> lock -> respaldo -> temporal ->
escritor XML quirúrgico -> verificación exhaustiva -> [reemplazo atómico
solo si la configuración lo permite] -> historial externo.

El reemplazo del XLSM ORIGINAL permanece deshabilitado por un DOBLE candado
de configuración (`WRITE_ENABLED` + `ALLOW_ORIGINAL_REPLACEMENT`), y además
por diseño: ningún llamador de este módulo en esta etapa pasa
`allow_replace=True` -- `save.py` (Etapa 5) solo expone `prepare()` (nunca
llega a bloquear/respaldar/escribir) y `execute(..., dry_run=True,
allow_replace=False)` sobre una copia AISLADA, nunca sobre
`settings.EXCEL_PATH`. El contrato de un futuro `commit()` real está
documentado pero no implementado (ver `docs/SAFE_SAVE_PIPELINE.md`).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import openpyxl
from openpyxl.utils import get_column_letter

from app.core.config import Settings
from app.models.safe_save import OperationStatus, SafeSaveResult, StateTransition
from app.models.xml_write_plan import CellChange, RowAppend, XmlWritePlan
from app.services import backup_service, file_availability_service, history_db, integrity_service
from app.services import lock_service, notification_service, preview_service, replace_service, save_error_catalog
from app.services import temp_file_service, temp_verification_service
from app.services.production_path_guard import validate_write_target
from app.services.xlsm_xml_writer import XmlWriterError, write_plan_batch
from app.utils.column_mapping import ColumnMap, build_column_map

SHEET_NAME = "BD_PRODUCTOS"


class SafeSaveError(RuntimeError):
    """Error de dominio del orquestador de guardado seguro. Mensaje en español."""


class _Abort(Exception):
    """Señal interna de control de flujo: aborta la operación en el estado
    y con el mensaje indicados. Nunca se propaga fuera de `execute`/`prepare`."""

    def __init__(self, status: OperationStatus, message: str):
        self.status = status
        self.message = message
        super().__init__(message)


class _Recorder:
    def __init__(self, conn, operation_id: str):
        self.conn = conn
        self.operation_id = operation_id
        self.transitions: list[StateTransition] = []

    def transition(self, estado: OperationStatus, detalle: Optional[str] = None) -> None:
        ts = datetime.now().isoformat()
        self.transitions.append(StateTransition(estado=estado, timestamp=ts, detalle=detalle))
        history_db.record_event(self.conn, self.operation_id, ts, estado, {"detalle": detalle} if detalle else None)
        # Cada paso se confirma en el acto (2026-10-31): una sola transacción para todo el guardado dejaba
        # la base auxiliar bloqueada para todo el equipo mientras duraba (un ACTUALIZAR DATA de 7.589 filas,
        # horas). Los pasos lentos (hash, respaldo, escritor, verificación) corren sin transacción abierta.
        self.conn.commit()


# --------------------------------------------------------------------------
# Construcción del plan a partir de un preview persistido
# --------------------------------------------------------------------------

def _read_column_map(source_path: Path) -> ColumnMap:
    wb = openpyxl.load_workbook(source_path, read_only=True, data_only=True)
    try:
        ws = wb[SHEET_NAME]
        headers = list(next(ws.iter_rows(values_only=True), ()) or ())
    finally:
        wb.close()
    return build_column_map(headers)


def _build_header_letter_map(column_map: ColumnMap) -> dict[str, str]:
    result: dict[str, str] = {}
    for _logical, col in column_map.single.items():
        result[str(column_map.headers[col - 1]).strip()] = get_column_letter(col)
    for pair in column_map.campo_valor_pairs:
        result[pair.campo_header] = get_column_letter(pair.campo_col)
        result[pair.valor_header] = get_column_letter(pair.valor_col)
    for cp in column_map.carac_pairs:
        result[cp.carac_header] = get_column_letter(cp.carac_col)
        if cp.valor_header:
            result[cp.valor_header] = get_column_letter(cp.valor_col)
    return result


def build_plan_from_payload(
    payload: dict[str, Any], *, source_path: Path, source_hash: str, operation_id: str,
    output_path: Path, column_map: ColumnMap, user: str, incluir_revisados: bool = False,
) -> tuple[XmlWritePlan, dict[int, tuple[Optional[str], Optional[str]]]]:
    """Reconstruye el `XmlWritePlan` determinista que corresponde al preview
    INMUTABLE ya aprobado -- nunca acepta datos nuevos del usuario en este
    punto. Filas/columnas BLOQUEADAS (`puede_guardarse=False`) o SIN_CAMBIOS
    se excluyen; los productos no incluidos en el lote no se tocan (regla
    confirmada, sección 6 del encargo). Devuelve además un mapeo
    fila->(Modelo, Sku) para que el historial (sección 16) pueda identificar
    cada cambio, sin tener que volver a leer el Excel.

    `incluir_revisados` (el usuario escribió REVISADO): incluye además los
    productos EXISTENTES bloqueados solo por Campo/Valor
    (`bloqueado_solo_por_campo_valor`, lo decide la auditoría). Ningún otro
    bloqueante se puede saltar."""
    header_letter = _build_header_letter_map(column_map)
    filas = payload.get("filas") or []
    changes: list[CellChange] = []
    rows_to_append: list[RowAppend] = []
    row_identity: dict[int, tuple[Optional[str], Optional[str]]] = {}

    for detail in payload.get("detalle", []):
        if not detail.get("puede_guardarse") and not (
            incluir_revisados and detail.get("bloqueado_solo_por_campo_valor")
            and detail.get("clasificacion") == "EXISTENTE"
        ):
            continue
        clasificacion = detail.get("clasificacion")
        if clasificacion == "NUEVO":
            idx = detail.get("indice_original", 0) - 1
            if 0 <= idx < len(filas):
                rows_to_append.append(RowAppend(index_in_batch=detail["indice_original"], values=dict(filas[idx])))
        elif clasificacion == "EXISTENTE" and detail.get("excel_row") and detail.get("cambios"):
            row_identity[detail["excel_row"]] = (detail.get("modelo"), detail.get("sku"))
            for c in detail["cambios"]:
                if c.get("calculado") or c.get("tipo_cambio") == "SIN_CAMBIO":
                    continue
                letter = header_letter.get(c["encabezado"])
                if letter is None:
                    continue  # columna calculada u obsoleta -- ya excluida por 'calculado', defensivo
                changes.append(CellChange(
                    row_number=detail["excel_row"],
                    column_header=c["encabezado"],
                    column_letter=letter,
                    expected_old_value=c.get("valor_anterior"),
                    new_value=c.get("valor_propuesto"),
                    change_type="CLEAR" if c["tipo_cambio"] == "BORRADO" else "UPDATE",
                    editable=c.get("editable", True),
                    calculated=False,
                    source="USER",
                ))
        # CONFLICTIVO / DUPLICADO_EN_CARGA / INVALIDO / SIN_CAMBIOS: nunca
        # tienen puede_guardarse=True, así que no llegan aquí.

    if changes and rows_to_append:
        mode = "MIXED"
    elif rows_to_append:
        mode = "APPEND_ROWS"
    elif changes:
        mode = "UPDATE_CELLS"
    else:
        raise SafeSaveError("El preview no contiene ningún cambio aplicable (todo SIN_CAMBIOS o bloqueado).")

    plan = XmlWritePlan(
        operation_id=operation_id, source_path=source_path, source_hash_expected=source_hash,
        output_path=output_path, mode=mode, changes=changes, rows_to_append=rows_to_append,
        user=user, reason=f"safe_save_service, operación {operation_id}, preview modo {payload.get('modo')}",
    )
    return plan, row_identity


def _record_product_changes(
    conn, operation_id: str, plan: XmlWritePlan, row_identity: dict[int, tuple[Optional[str], Optional[str]]],
    write_result, max_text_length: int,
) -> None:
    ts = datetime.now().isoformat()
    for ch in plan.changes:
        modelo, sku = row_identity.get(ch.row_number, (None, None))
        history_db.record_change(
            conn, operation_id=operation_id, modelo=modelo, sku=sku, n_orden=None,
            fila=ch.row_number, columna=ch.column_letter, encabezado=ch.column_header,
            valor_anterior=ch.expected_old_value, valor_nuevo=ch.new_value,
            tipo_cambio=ch.change_type, calculado=False, timestamp=ts, max_text_length=max_text_length,
        )
    for outcome in write_result.rows_blocked_detail:
        for err in outcome.errores:
            history_db.record_error(
                conn, operation_id=operation_id, preview_id=None,
                mensaje=f"Bloqueado Modelo='{outcome.modelo}' Sku='{outcome.sku}': {err}", timestamp=ts,
            )


# --------------------------------------------------------------------------
# Reconciliación administrativa (fase de endurecimiento SMB, 2026-08-06,
# sección 5 del encargo): bloquea nuevos commits sobre un EXCEL_PATH que
# quedó en UNCERTAIN_REQUIRES_RECONCILIATION hasta que alguien lo revise
# explícitamente. Comparación por texto exacto de `source_path` tal como se
# guardó en `operations.source_path` (str(Path), sin normalizar) -- mismo
# valor que ya usa el resto del pipeline; no introduce un nuevo esquema de
# normalización que no coincidiría con datos históricos.
# --------------------------------------------------------------------------

def check_pending_reconciliation(settings: Settings, source_path: Path) -> Optional[str]:
    """Devuelve el `operation_id` que bloquea nuevos commits sobre
    `source_path` si la operación más reciente registrada para esa ruta
    exacta terminó en `UNCERTAIN_REQUIRES_RECONCILIATION` y ninguna
    operación posterior la reconcilió (`RECONCILED`). `None` si no hay
    ningún bloqueo pendiente -- caso normal, incluida la primera vez que se
    usa una ruta."""
    with history_db.session(settings.META_DB_PATH) as conn:
        row = history_db.get_latest_reconciliation_marker(conn, str(source_path))
    if row is None or row["estado"] != "UNCERTAIN_REQUIRES_RECONCILIATION":
        return None
    return row["operation_id"]


# --------------------------------------------------------------------------
# Bloqueo de MANTENIMIENTO (fase 2026-08-24, saneamiento de calcChain).
#
# Segundo candado, independiente de la reconciliación: se usa cuando se sabe
# perfectamente qué le pasa al archivo y se está corrigiendo, en vez de
# cuando su estado es incierto. Reutiliza el mismo mecanismo probado (una
# operación-marcador sobre la misma `source_path` + una consulta que mira solo
# los dos estados de su par) para no abrir un segundo camino de bloqueo que
# pudiera divergir del que ya funciona.
#
# NO se toca ninguna variable de configuración productiva para bloquear:
# `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` siguen exactamente como estaban.
# --------------------------------------------------------------------------

def check_maintenance_lock(settings: Settings, source_path: Path) -> Optional[str]:
    """Motivo del bloqueo de mantenimiento vigente sobre `source_path`, o
    `None` si no hay ninguno."""
    with history_db.session(settings.META_DB_PATH) as conn:
        row = history_db.get_latest_maintenance_marker(conn, str(source_path))
    if row is None or row["estado"] != "MAINTENANCE_LOCK":
        return None
    return row["error"] or "Mantenimiento de integridad en curso."


def lock_for_maintenance(settings: Settings, source_path: Path, *, reason: str, actor: str) -> str:
    """Bloquea commits nuevos sobre `source_path` por mantenimiento. No
    modifica ningún Excel ni ninguna variable de configuración."""
    operation_id = lock_service.new_operation_id()
    now = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id=None,
            usuario=actor, modo="MANTENIMIENTO", inicio=now, fin=now, estado="MAINTENANCE_LOCK",
            source_path=str(source_path), source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=0, altas=0, actualizaciones=0,
            sin_cambios=0, bloqueados=0, celdas_modificadas=0, celdas_borradas=0, dry_run=0,
            write_enabled=int(settings.WRITE_ENABLED), replacement_performed=0, rollback_performed=0,
            error=reason,
        )
        history_db.record_event(conn, operation_id, now, "MAINTENANCE_LOCK", {"detalle": reason})
    return operation_id


def release_maintenance(settings: Settings, source_path: Path, *, actor: str, note: str) -> str:
    """Levanta el bloqueo de mantenimiento. Simétrico a `lock_for_maintenance`."""
    operation_id = lock_service.new_operation_id()
    now = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id=None,
            usuario=actor, modo="MANTENIMIENTO", inicio=now, fin=now, estado="MAINTENANCE_RELEASED",
            source_path=str(source_path), source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=0, altas=0, actualizaciones=0,
            sin_cambios=0, bloqueados=0, celdas_modificadas=0, celdas_borradas=0, dry_run=0,
            write_enabled=int(settings.WRITE_ENABLED), replacement_performed=0, rollback_performed=0,
            error=note,
        )
        history_db.record_event(conn, operation_id, now, "MAINTENANCE_RELEASED", {"detalle": note})
    return operation_id


def mark_reconciled(settings: Settings, source_path: Path, *, resolved_by: str, note: str) -> str:
    """Registra una reconciliación administrativa explícita para
    `source_path` -- una vez llamada, `check_pending_reconciliation` deja de
    bloquear nuevos commits sobre esa ruta (hasta la siguiente vez que algo
    quede incierto). No modifica ningún Excel; solo agrega una entrada de
    historial. Devuelve el `operation_id` sintético creado."""
    operation_id = lock_service.new_operation_id()
    now = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id=None,
            usuario=resolved_by, modo="RECONCILIACION", inicio=now, fin=now, estado="RECONCILED",
            source_path=str(source_path), source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=0, altas=0, actualizaciones=0, sin_cambios=0,
            bloqueados=0, celdas_modificadas=0, celdas_borradas=0, dry_run=0,
            write_enabled=int(settings.WRITE_ENABLED), replacement_performed=0, rollback_performed=0, error=None,
        )
        history_db.record_event(conn, operation_id, now, "RECONCILED", {"detalle": note})
    return operation_id


# --------------------------------------------------------------------------
# prepare(): valida + construye el plan, se detiene ANTES de cualquier
# escritura real mientras WRITE_ENABLED sea false (sección 19).
# --------------------------------------------------------------------------

def prepare(settings: Settings, preview_id: str, *, source_path: Path, user: str) -> SafeSaveResult:
    validate_write_target(source_path, settings, operation="prepare")
    operation_id = lock_service.new_operation_id()
    started_at = datetime.now()
    errors: list[str] = []
    warnings: list[str] = []
    data: dict[str, Any] = {}

    with history_db.session(settings.META_DB_PATH) as conn:
        recorder = _Recorder(conn, operation_id)
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id=preview_id,
            usuario=user, modo="PENDIENTE", inicio=started_at.isoformat(), fin=None, estado="PREVIEW_CREATED",
            source_path=str(source_path), source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=0, altas=0, actualizaciones=0, sin_cambios=0,
            bloqueados=0, celdas_modificadas=0, celdas_borradas=0, dry_run=1,
            write_enabled=int(settings.WRITE_ENABLED), replacement_performed=0, rollback_performed=0, error=None,
        )
        recorder.transition("PREVIEW_CREATED")

        motivo_mantenimiento = check_maintenance_lock(settings, source_path)
        if motivo_mantenimiento is not None:
            status = "BLOCKED_FOR_MAINTENANCE"
            errors.append(motivo_mantenimiento)
            recorder.transition(status, motivo_mantenimiento)
            history_db.update_operation(
                conn, operation_id, estado=status, fin=datetime.now().isoformat(), error=motivo_mantenimiento,
            )
            return _build_result(operation_id, preview_id, status, False, True, settings.WRITE_ENABLED,
                                  data, errors, warnings, recorder.transitions, started_at)

        blocking_op = check_pending_reconciliation(settings, source_path)
        if blocking_op is not None:
            status = "BLOCKED_PENDING_RECONCILIATION"
            reason = (
                f"'{source_path}' tiene una operación pendiente de reconciliación administrativa "
                f"(operation_id='{blocking_op}') -- no se acepta ningún commit nuevo hasta resolverla "
                "explícitamente (ver safe_save_service.mark_reconciled)."
            )
            errors.append(reason)
            recorder.transition(status, reason)
            history_db.update_operation(conn, operation_id, estado=status, fin=datetime.now().isoformat(), error=reason)
            return _build_result(operation_id, preview_id, status, False, True, settings.WRITE_ENABLED,
                                  data, errors, warnings, recorder.transitions, started_at)

        validation = preview_service.validate_preview(settings, preview_id, source_path=source_path, zk_path=settings.ZK_PATH)
        status: OperationStatus
        if not validation.is_valid:
            # "NOT_FOUND" no es un estado de OperationStatus (sección 8) --
            # un preview inexistente se reporta como VALIDATION_FAILED, con
            # el motivo detallado en 'errors'.
            status = "PREVIEW_EXPIRED" if validation.status == "PREVIEW_EXPIRED" else "VALIDATION_FAILED"
            errors.append(validation.reason or "Preview inválido.")
            recorder.transition(status, validation.reason)
            history_db.update_operation(conn, operation_id, estado=status, fin=datetime.now().isoformat(), error=validation.reason)
            return _build_result(operation_id, preview_id, status, False, True, settings.WRITE_ENABLED,
                                  data, errors, warnings, recorder.transitions, started_at)

        recorder.transition("PREVIEW_VALID")
        try:
            column_map = _read_column_map(source_path)
            plan, _row_identity = build_plan_from_payload(
                validation.payload, source_path=source_path, source_hash=validation.row["source_hash"],
                operation_id=operation_id, output_path=settings.TEMP_DIR / f"prepare_{operation_id}.xlsm",
                column_map=column_map, user=user,
            )
            data = {"mode": plan.mode, "changes": len(plan.changes), "rows_to_append": len(plan.rows_to_append)}
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
            recorder.transition("VALIDATION_FAILED", str(exc))
            history_db.update_operation(conn, operation_id, estado="VALIDATION_FAILED", fin=datetime.now().isoformat(), error=str(exc))
            return _build_result(operation_id, preview_id, "VALIDATION_FAILED", False, True, settings.WRITE_ENABLED,
                                  data, errors, warnings, recorder.transitions, started_at)

        if settings.WRITE_ENABLED:
            status = "READY_TO_REPLACE"
        else:
            status = "REPLACE_DISABLED"
            warnings.append("WRITE_ENABLED=false -- prepare() se detiene antes de bloquear/respaldar/escribir.")
        recorder.transition(status)
        history_db.update_operation(conn, operation_id, estado=status, fin=datetime.now().isoformat())

        return _build_result(operation_id, preview_id, status, True, True, settings.WRITE_ENABLED,
                              data, errors, warnings, recorder.transitions, started_at)


# --------------------------------------------------------------------------
# execute(): pipeline completo (lock -> backup -> temporal -> escritor ->
# verificación -> [reemplazo si allow_replace]).
# --------------------------------------------------------------------------

def execute(
    settings: Settings, preview_id: str, *, source_path: Path, user: str,
    dry_run: bool = True, allow_replace: bool = False, revisado: bool = False,
) -> SafeSaveResult:
    validate_write_target(source_path, settings, operation="dry-run" if dry_run else "commit")
    operation_id = lock_service.new_operation_id()
    started_at = datetime.now()
    write_enabled = settings.WRITE_ENABLED
    errors: list[str] = []
    warnings: list[str] = []
    state = dict(backup_created=False, temporary_created=False, temporary_verified=False,
                 replacement_performed=False, rollback_performed=False, original_modified=False)
    backup_result = None
    temp_path_obj: Optional[Path] = None
    lock_acquired = False
    final_status: OperationStatus = "FAILED"

    with history_db.session(settings.META_DB_PATH) as conn:
        recorder = _Recorder(conn, operation_id)
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id=preview_id,
            usuario=user, modo="PENDIENTE", inicio=started_at.isoformat(), fin=None, estado="PREVIEW_CREATED",
            source_path=str(source_path), source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=0, altas=0, actualizaciones=0, sin_cambios=0,
            bloqueados=0, celdas_modificadas=0, celdas_borradas=0, dry_run=int(dry_run),
            write_enabled=int(write_enabled), replacement_performed=0, rollback_performed=0, error=None,
        )
        recorder.transition("PREVIEW_CREATED")

        snap0_hash: Optional[str] = None

        def _assert_unchanged(step: str) -> None:
            current = integrity_service.compute_sha256(source_path)
            if current != snap0_hash:
                raise _Abort(
                    "CONCURRENT_SOURCE_CHANGE",
                    f"El origen '{source_path}' cambió {step} (antes={snap0_hash[:16]}..., ahora={current[:16]}...). "
                    "Se aborta sin reemplazar; se conservan respaldo/temporal/manifiesto como evidencia.",
                )

        def _assert_available(step: str) -> None:
            """Precheck de disponibilidad (sección 11 del encargo).

            Existe por el incidente real del 2026-08-24: leer el archivo
            funcionaba (Excel comparte lectura), así que el pipeline avanzó
            entero -- respaldo, temporal, escritor, verificación -- y solo
            falló `os.replace()`, dejando la operación incierta y bloqueando
            los guardados siguientes. Comprobar la ESCRITURA antes convierte
            ese desenlace en un aviso limpio: nada creado, nada que reconciliar.

            Solo se aplica a un reemplazo real: en dry-run el destino es una
            copia aislada del servidor que nadie tiene abierta, y exigirle el
            precheck rompería el ensayo sin protegerlo de nada.
            """
            if dry_run or not allow_replace:
                return
            estado = file_availability_service.check_availability(source_path)
            if estado.can_proceed:
                return
            info = save_error_catalog.for_availability(estado.status)
            raise _Abort(
                "FILE_IN_USE",
                f"{info.user_message} (comprobación {step}; estado={estado.status}"
                f"{', ' + estado.technical_detail if estado.technical_detail else ''})",
            )

        try:
            # El bloqueo de mantenimiento se comprueba ANTES que el de
            # reconciliación: es el candado más externo y el que un
            # administrador acaba de echar a propósito.
            motivo_mantenimiento = check_maintenance_lock(settings, source_path)
            if motivo_mantenimiento is not None:
                raise _Abort("BLOCKED_FOR_MAINTENANCE", motivo_mantenimiento)

            blocking_op = check_pending_reconciliation(settings, source_path)
            if blocking_op is not None:
                raise _Abort(
                    "BLOCKED_PENDING_RECONCILIATION",
                    f"'{source_path}' tiene una operación pendiente de reconciliación administrativa "
                    f"(operation_id='{blocking_op}') -- no se acepta ningún commit nuevo hasta resolverla "
                    "explícitamente (ver safe_save_service.mark_reconciled).",
                )

            validation = preview_service.validate_preview(settings, preview_id, source_path=source_path, zk_path=settings.ZK_PATH)
            if not validation.is_valid:
                # "NOT_FOUND" no es un estado de OperationStatus (sección 8) --
                # un preview inexistente se reporta como VALIDATION_FAILED, con
                # el motivo detallado en 'errors'.
                status = "PREVIEW_EXPIRED" if validation.status == "PREVIEW_EXPIRED" else "VALIDATION_FAILED"
                raise _Abort(status, validation.reason or "Preview inválido.")
            recorder.transition("PREVIEW_VALID")
            # 1/3: antes de consumir definitivamente el preview y antes de
            # cualquier E/S -- si el archivo no está disponible, este es el
            # punto donde detenerse cuesta cero.
            _assert_available("antes de iniciar el guardado")
            payload = validation.payload
            history_db.update_operation(conn, operation_id, modo=payload["modo"], usuario=payload["usuario"])
            conn.commit()  # antes de un paso lento: ver `_Recorder.transition`

            snap0_hash = integrity_service.compute_sha256(source_path)
            history_db.update_operation(conn, operation_id, source_hash_before=snap0_hash, zk_hash=validation.row["zk_hash"])

            recorder.transition("WAITING_FOR_LOCK")
            try:
                lock_service.acquire(
                    settings.LOCK_DIR, source_path, operation_id=operation_id, user=user,
                    source_hash=snap0_hash, ttl_seconds=settings.LOCK_EXPIRE_SECONDS,
                )
                lock_acquired = True
            except lock_service.LockHeldError as exc:
                raise _Abort("FAILED", str(exc)) from exc
            recorder.transition("LOCK_ACQUIRED")

            _assert_unchanged("antes del respaldo")
            # 2/3: el archivo pudo abrirse en Excel entre el precheck anterior
            # y ahora (basta que alguien haga doble clic).
            _assert_available("antes del respaldo")

            backup_result = backup_service.create_backup(source_path, settings.BACKUP_DIR)
            state["backup_created"] = True
            recorder.transition("BACKUP_CREATED", str(backup_result.backup_path))
            history_db.update_operation(conn, operation_id, backup_path=str(backup_result.backup_path))
            conn.commit()

            _assert_unchanged("antes de crear el temporal")

            column_map = _read_column_map(source_path)
            temp_name = temp_file_service.build_temp_name(source_path.stem, source_path.suffix)
            temp_path_obj = temp_file_service.resolve_within_allowed_dir(settings.TEMP_DIR, temp_name)
            temp_file_service.ensure_no_overwrite(temp_path_obj)
            try:
                plan, row_identity = build_plan_from_payload(
                    payload, source_path=source_path, source_hash=snap0_hash, operation_id=operation_id,
                    output_path=temp_path_obj, column_map=column_map, user=user, incluir_revisados=revisado,
                )
            except SafeSaveError as exc:
                # Un preview sin ningún cambio aplicable (todo bloqueado/SIN_CAMBIOS)
                # es un problema de VALIDACIÓN, no una falla del sistema -- se
                # reserva FAILED para fallos inesperados (ver estado más abajo).
                raise _Abort("VALIDATION_FAILED", str(exc)) from exc
            if revisado:
                revisados = sum(1 for d in payload.get("detalle", []) if d.get("bloqueado_solo_por_campo_valor"))
                if revisados:
                    warnings.append(
                        f"{revisados} producto(s) con Campo/Valor incompleto se guardaron con REVISADO de {user}."
                    )
            state["temporary_created"] = True
            recorder.transition("TEMP_CREATED", str(temp_path_obj))
            history_db.update_operation(conn, operation_id, temp_path=str(temp_path_obj))
            conn.commit()

            try:
                # Escritor por lote (2026-10-31, autorizado por Jhordy): mismo resultado byte a byte que
                # `write_plan` (test_xlsm_xml_writer_batch.py), ~11x más rápido en planes grandes.
                write_result = write_plan_batch(
                    plan, allowed_output_dir=settings.TEMP_DIR, zk_path=settings.ZK_PATH,
                    excel_cache_ttl=settings.EXCEL_CACHE_TTL_SECONDS, test_id=operation_id,
                )
            except XmlWriterError as exc:
                raise _Abort("FAILED", f"El escritor XML rechazó el plan: {exc}") from exc

            recorder.transition(
                "XML_WRITTEN",
                f"filas_actualizadas={write_result.manifest.rows_updated} "
                f"filas_agregadas={write_result.manifest.rows_added} "
                f"filas_bloqueadas={write_result.manifest.rows_blocked} "
                f"celdas_actualizadas={write_result.manifest.cells_updated} "
                f"celdas_borradas={write_result.manifest.cells_cleared}",
            )
            history_db.update_operation(
                conn, operation_id,
                cantidad_recibida=len(payload.get("detalle", [])),
                altas=write_result.manifest.rows_added,
                actualizaciones=write_result.manifest.rows_updated,
                bloqueados=len(write_result.rows_blocked_detail),
                celdas_modificadas=write_result.manifest.cells_updated,
                celdas_borradas=write_result.manifest.cells_cleared,
            )
            _record_product_changes(conn, operation_id, plan, row_identity, write_result, settings.HISTORY_TEXT_MAX_LENGTH)
            conn.commit()

            verification = temp_verification_service.verify_temp(original_path=source_path, temp_path=temp_path_obj)
            warnings.extend(verification.warnings)
            if not verification.passed:
                raise _Abort("TEMP_VERIFICATION_FAILED", "; ".join(verification.critical_differences) or "Verificación del temporal falló sin detalle.")
            recorder.transition("TEMP_VERIFIED")
            state["temporary_verified"] = True

            can_replace = write_enabled and allow_replace and settings.ALLOW_ORIGINAL_REPLACEMENT and not dry_run
            if not can_replace:
                final_status = "REPLACE_DISABLED"
                recorder.transition(
                    final_status,
                    f"write_enabled={write_enabled} allow_replace={allow_replace} "
                    f"ALLOW_ORIGINAL_REPLACEMENT={settings.ALLOW_ORIGINAL_REPLACEMENT} dry_run={dry_run}",
                )
                history_db.update_operation(conn, operation_id, estado=final_status, fin=datetime.now().isoformat())
            else:
                recorder.transition("READY_TO_REPLACE")
                _assert_unchanged("antes del reemplazo")
                # 3/3: el último instante en que detenerse sigue siendo
                # gratis. Después de esta línea, un fallo ya obliga a
                # reconciliar -- que es precisamente lo que ocurrió el
                # 2026-08-24 por no existir esta comprobación.
                _assert_available("antes del reemplazo")
                temp_hash = integrity_service.compute_sha256(temp_path_obj)
                replace_result = replace_service.atomic_replace(
                    temp_path=temp_path_obj, destination=source_path,
                    expected_destination_hash=snap0_hash, expected_temp_hash=temp_hash,
                )
                state["replacement_performed"] = True
                state["original_modified"] = True
                recorder.transition("REPLACED")

                post_hash = integrity_service.compute_sha256(source_path)
                if post_hash != replace_result.new_hash or not temp_file_service.verify_can_open(source_path):
                    raise _Abort("FAILED", "La verificación posterior al reemplazo no coincide con lo esperado.")
                recorder.transition("POST_VALIDATION_PASSED")
                final_status = "COMPLETED"
                recorder.transition(final_status)
                history_db.update_operation(
                    conn, operation_id, estado=final_status, source_hash_after=post_hash,
                    replacement_performed=1, fin=datetime.now().isoformat(),
                )

            if not dry_run:
                # Se usa la MISMA conexión `conn` (no `preview_service.consume`,
                # que abre su propia sesión) -- SQLite no permite una segunda
                # conexión de escritura mientras esta transacción sigue
                # abierta; anidar sesiones aquí producía "database is locked",
                # que el manejador genérico de abajo interpretaba como fallo
                # real y disparaba un rollback innecesario.
                history_db.consume_preview(conn, preview_id, operation_id, datetime.now().isoformat())

        except Exception as exc:  # noqa: BLE001 -- nunca debe perderse un fallo no anticipado en silencio
            # `_Abort` y cualquier excepción no anticipada se manejan juntas
            # a propósito: lo que decide si hace falta ROLLBACK no es el TIPO
            # de excepción, sino si el reemplazo YA OCURRIÓ
            # (`state["replacement_performed"]`) -- eso puede fallar tanto
            # por un `_Abort` deliberado (verificación posterior al
            # reemplazo) como por un error inesperado; en ambos casos el
            # destino ya fue tocado y debe restaurarse desde el respaldo.
            #
            # Fase de endurecimiento SMB (2026-08-06, sección 5): si la
            # excepción es `ReplaceUncertainError` (o envuelve una), el
            # resultado real de `os.replace()`/rollback no puede darse por
            # sabido -- se intenta el rollback de todas formas como medida
            # defensiva (siempre es seguro: restaura desde un respaldo ya
            # verificado por hash) incluso si `state["replacement_performed"]`
            # nunca llegó a marcarse True, pero el desenlace SIEMPRE se
            # etiqueta `UNCERTAIN_REQUIRES_RECONCILIATION`, nunca
            # `ROLLED_BACK`/`FAILED` normal -- exige reconciliación
            # administrativa antes de aceptar un nuevo commit sobre este
            # mismo `EXCEL_PATH` (ver `check_pending_reconciliation`).
            message = exc.message if isinstance(exc, _Abort) else str(exc)
            errors.append(message)

            replace_uncertain = isinstance(exc, replace_service.ReplaceUncertainError)
            should_attempt_rollback = backup_result is not None and (state["replacement_performed"] or replace_uncertain)

            if should_attempt_rollback:
                try:
                    rb = replace_service.rollback_from_backup(
                        destination=source_path, backup_path=backup_result.backup_path,
                        expected_backup_hash=backup_result.backup_hash,
                    )
                    state["rollback_performed"] = True
                    if replace_uncertain:
                        final_status = "UNCERTAIN_REQUIRES_RECONCILIATION"
                        recorder.transition(
                            final_status,
                            f"Rollback ejecutado como precaución tras un resultado incierto ({message}); "
                            f"requiere reconciliación administrativa antes de un nuevo commit. "
                            f"Evidencia: {rb.evidence_path}",
                        )
                    else:
                        final_status = "ROLLED_BACK"
                        recorder.transition(final_status, str(rb.evidence_path) if rb.evidence_path else None)
                except Exception as rb_exc:  # noqa: BLE001
                    errors.append(f"El rollback también falló: {rb_exc}")
                    final_status = "UNCERTAIN_REQUIRES_RECONCILIATION"
                    recorder.transition(final_status, f"Rollback fallido tras un resultado incierto: {rb_exc}")
            elif replace_uncertain:
                # Resultado incierto pero sin respaldo disponible para
                # intentar la restauración defensiva -- el caso más grave,
                # requiere reconciliación manual inmediata.
                final_status = "UNCERTAIN_REQUIRES_RECONCILIATION"
                recorder.transition(final_status, message)
            else:
                final_status = exc.status if isinstance(exc, _Abort) else "FAILED"
                recorder.transition(final_status, message)

            history_db.update_operation(
                conn, operation_id, estado=final_status, fin=datetime.now().isoformat(),
                error=message, rollback_performed=int(state["rollback_performed"]),
            )
            if final_status == "UNCERTAIN_REQUIRES_RECONCILIATION":
                notification_service.enviar(
                    settings, conn, "RECONCILIACION_PENDIENTE",
                    f"Guardado incierto: operación {operation_id} requiere reconciliación administrativa.",
                    "/administracion/conciliacion", referencia=operation_id,
                )
        finally:
            if lock_acquired:
                lock_service.release(settings.LOCK_DIR, source_path, operation_id)

        ts_now = datetime.now().isoformat()
        for err in errors:
            history_db.record_error(conn, operation_id=operation_id, preview_id=preview_id, mensaje=err, timestamp=ts_now)
        for warn in warnings:
            history_db.record_warning(conn, operation_id=operation_id, preview_id=preview_id, mensaje=warn, timestamp=ts_now)

        transitions = list(recorder.transitions)

    if final_status == "COMPLETED" and not dry_run:
        from app.services import supabase_sync  # mejor esfuerzo; nunca afecta el guardado

        supabase_sync.reflejar_en_segundo_plano(
            settings, [d.get("modelo") for d in payload.get("detalle", []) if d.get("modelo")], user,
        )
        from app.services import copia_diseno  # mejor esfuerzo; nunca afecta el guardado

        copia_diseno.copiar_en_segundo_plano(settings)

    data = {
        "backup_path": str(backup_result.backup_path) if backup_result else None,
        "temp_path": str(temp_path_obj) if temp_path_obj else None,
    }
    success = final_status in ("COMPLETED", "REPLACE_DISABLED")
    return _build_result(operation_id, preview_id, final_status, success, dry_run, write_enabled,
                          data, errors, warnings, transitions, started_at, state=state)


def _build_result(
    operation_id: str, preview_id: str, status: OperationStatus, success: bool, dry_run: bool, write_enabled: bool,
    data: dict[str, Any], errors: list[str], warnings: list[str], transitions: list[StateTransition],
    started_at: datetime, state: Optional[dict[str, bool]] = None,
) -> SafeSaveResult:
    state = state or {}
    return SafeSaveResult(
        success=success, operation_id=operation_id, preview_id=preview_id, status=status,
        dry_run=dry_run, write_enabled=write_enabled,
        original_modified=state.get("original_modified", False),
        backup_created=state.get("backup_created", False),
        temporary_created=state.get("temporary_created", False),
        temporary_verified=state.get("temporary_verified", False),
        replacement_performed=state.get("replacement_performed", False),
        rollback_performed=state.get("rollback_performed", False),
        data=data, errors=errors, warnings=warnings, transitions=transitions,
        started_at=started_at.isoformat(), finished_at=datetime.now().isoformat(),
    )
