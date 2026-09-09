"""Saneamiento administrativo de `xl/calcChain.xml` (fase 2026-08-24, ver
docs/CALCCHAIN_INCIDENT_20260824.md y docs/CALCCHAIN_SANITIZATION.md).

Operación DELIBERADAMENTE separada de EDIT/ADD/HYBRID: no representa ningún
cambio de datos de producto, así que forzarla por `safe_save_service.execute`
obligaría a inventar un preview y un plan de cambios falsos solo para viajar
por el mismo camino. Su modo propio, `CALCCHAIN_SANITIZATION`, queda
registrado en el historial con esa etiqueta exacta -- nunca aparece como
EDIT/ADD/HYBRID en `docs/EXTERNAL_AUDIT_LOG.md` ni en la interfaz.

Reutiliza sin duplicar: `file_availability_service` (precheck), `backup_service`
(respaldo verificado), `temp_file_service` (nombre/ruta seguros dentro de
TEMP_DIR), `lock_service` (exclusión mutua), `xlsx_package` (la MISMA función
`build_package_with_replacements` que ya usa el escritor corregido -- nunca
`openpyxl.save()`), `replace_service` (reemplazo atómico + rollback),
`calc_chain` (auditoría de coherencia), `history_db` (registro).

Solo permite UN cambio: eliminar `xl/calcChain.xml` (y sus referencias
huérfanas en cascada). Nunca toca celdas, VBA, tabla `data`, estilos,
sharedStrings, externalLinks ni dibujos -- lo verifica antes de reemplazar.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.core.config import Settings
from app.services import backup_service, file_availability_service, history_db, integrity_service
from app.services import lock_service, replace_service, safe_save_service, temp_file_service
from app.utils import calc_chain, xlsx_package

MODE = "CALCCHAIN_SANITIZATION"

#: Únicas partes que esta operación tiene permitido tocar. Cualquier otra
#: diferencia entre origen y resultado es un FAIL, no una advertencia.
_ALLOWED_DIFFERENCES = frozenset({
    "xl/calcChain.xml", "xl/_rels/workbook.xml.rels", "[Content_Types].xml",
})


class SanitizationError(RuntimeError):
    """Error de dominio del saneamiento de calcChain. Mensaje en español."""


@dataclass
class SanitizationResult:
    success: bool
    operation_id: str
    status: str
    backup_path: Optional[Path] = None
    temp_path: Optional[Path] = None
    source_hash_before: Optional[str] = None
    source_hash_after: Optional[str] = None
    removed_entries: int = 0
    replacement_performed: bool = False
    rollback_performed: bool = False
    errors: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)
    transitions: list[str] = field(default_factory=list)


class _Abort(Exception):
    def __init__(self, status: str, message: str):
        self.status = status
        self.message = message
        super().__init__(message)


def _diff_parts(a: Path, b: Path) -> tuple[set[str], set[str], set[str]]:
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        crc_a = {i.filename: i.CRC for i in za.infolist()}
        crc_b = {i.filename: i.CRC for i in zb.infolist()}
    eliminadas = set(crc_a) - set(crc_b)
    nuevas = set(crc_b) - set(crc_a)
    modificadas = {n for n in set(crc_a) & set(crc_b) if crc_a[n] != crc_b[n]}
    return eliminadas, modificadas, nuevas


def _verify_sanitized_temp(source: Path, temp: Path) -> tuple[bool, list[str], dict[str, bool]]:
    """Verificación EXHAUSTIVA y propia de esta operación (no reutiliza
    `temp_verification_service.verify_temp`: aquella asume un plan de cambios
    de celdas y compara filas/columnas de negocio; aquí el único cambio
    permitido son las tres partes de la lista blanca, así que la comprobación
    correcta es "nada más puede diferir", no "los cambios esperados
    coinciden")."""
    checks: dict[str, bool] = {}
    errores: list[str] = []

    checks["zip_valido"] = xlsx_package.verify_is_zip(temp)
    if not checks["zip_valido"]:
        errores.append(f"El temporal '{temp}' no es un ZIP válido.")
        return False, errores, checks

    eliminadas, modificadas, nuevas = _diff_parts(source, temp)
    inesperadas = (eliminadas | modificadas | nuevas) - _ALLOWED_DIFFERENCES
    checks["solo_diferencias_permitidas"] = not inesperadas
    if inesperadas:
        errores.append(f"El saneamiento modificó partes fuera de lo permitido: {sorted(inesperadas)}.")

    checks["calcchain_eliminado"] = eliminadas == {"xl/calcChain.xml"} or "xl/calcChain.xml" in eliminadas
    if not checks["calcchain_eliminado"]:
        errores.append("El temporal debía eliminar exactamente 'xl/calcChain.xml'.")

    auditoria = calc_chain.audit(temp)
    checks["calc_chain_consistente"] = auditoria.present is False or auditoria.consistent
    if not checks["calc_chain_consistente"]:
        errores.append("La cadena de cálculo del temporal sigue siendo inconsistente: " + "; ".join(auditoria.describe()))

    for parte in (
        "xl/vbaProject.bin", "xl/tables/table1.xml", "xl/styles.xml", "xl/sharedStrings.xml",
        "xl/externalLinks/externalLink1.xml", "xl/externalLinks/externalLink2.xml", "xl/theme/theme1.xml",
    ):
        with zipfile.ZipFile(source) as za, zipfile.ZipFile(temp) as zb:
            ca = next((i.CRC for i in za.infolist() if i.filename == parte), None)
            cb = next((i.CRC for i in zb.infolist() if i.filename == parte), None)
        ok = ca == cb and ca is not None
        checks[f"parte_intacta::{parte}"] = ok
        if not ok:
            errores.append(f"'{parte}' debía quedar byte a byte idéntico y no lo está.")

    checks["worksheet_sin_cambios"] = "xl/worksheets/sheet1.xml" not in (eliminadas | modificadas | nuevas)
    if not checks["worksheet_sin_cambios"]:
        errores.append("La hoja de datos cambió; el saneamiento nunca debe tocar celdas.")

    for data_only in (True, False):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(temp, read_only=True, data_only=data_only)
            wb.close()
            checks[f"openpyxl_abre_data_only_{data_only}"] = True
        except Exception as exc:  # noqa: BLE001
            checks[f"openpyxl_abre_data_only_{data_only}"] = False
            errores.append(f"No se pudo abrir el temporal con data_only={data_only}: {exc}")

    return not errores, errores, checks


def run(settings: Settings, *, actor: str, note: str) -> SanitizationResult:
    """Ejecuta el saneamiento productivo COMPLETO: precheck -> respaldo ->
    saneamiento quirúrgico -> verificación exhaustiva -> reemplazo atómico ->
    verificación posterior -> historial, con rollback si cualquier paso falla
    después de crear el respaldo.

    Exige que un bloqueo de mantenimiento (`MAINTENANCE_LOCK`) esté vigente
    sobre `settings.EXCEL_PATH` -- una salvaguarda adicional para que esta
    operación, de alcance muy distinto a un guardado de producto, nunca se
    ejecute mientras la interfaz sigue ofreciendo guardados normales.
    """
    source_path = settings.EXCEL_PATH
    operation_id = lock_service.new_operation_id()
    started_at = datetime.now()
    result = SanitizationResult(success=False, operation_id=operation_id, status="FAILED")
    backup_result = None
    temp_path: Optional[Path] = None
    lock_acquired = False

    with history_db.session(settings.META_DB_PATH) as conn:
        def _transition(estado: str, detalle: Optional[str] = None) -> None:
            result.transitions.append(estado)
            history_db.record_event(conn, operation_id, datetime.now().isoformat(), estado, {"detalle": detalle} if detalle else None)

        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id=None,
            usuario=actor, modo=MODE, inicio=started_at.isoformat(), fin=None, estado="STARTED",
            source_path=str(source_path), source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=0, altas=0, actualizaciones=0,
            sin_cambios=0, bloqueados=0, celdas_modificadas=0, celdas_borradas=0, dry_run=0,
            write_enabled=int(settings.WRITE_ENABLED), replacement_performed=0, rollback_performed=0,
            error=None,
        )
        _transition("STARTED", note)

        try:
            if safe_save_service.check_maintenance_lock(settings, source_path) is None:
                raise _Abort(
                    "MAINTENANCE_LOCK_REQUIRED",
                    "No hay un bloqueo de mantenimiento vigente sobre el archivo productivo. "
                    "El saneamiento de calcChain solo se ejecuta con los guardados normales bloqueados.",
                )

            estado_disponibilidad = file_availability_service.check_availability(source_path)
            if not estado_disponibilidad.can_proceed:
                raise _Abort(
                    "FILE_IN_USE",
                    f"El archivo productivo no está disponible ahora mismo (estado={estado_disponibilidad.status}).",
                )
            _transition("PRECHECK_PASSED")

            source_hash_before = integrity_service.compute_sha256(source_path)
            result.source_hash_before = source_hash_before
            history_db.update_operation(conn, operation_id, source_hash_before=source_hash_before)

            lock_service.acquire(
                settings.LOCK_DIR, source_path, operation_id=operation_id, user=actor,
                source_hash=source_hash_before, ttl_seconds=settings.LOCK_EXPIRE_SECONDS,
            )
            lock_acquired = True
            _transition("LOCK_ACQUIRED")

            auditoria_antes = calc_chain.audit(source_path)
            if not auditoria_antes.present:
                raise _Abort(
                    "NOTHING_TO_SANITIZE",
                    "El archivo productivo ya no contiene 'xl/calcChain.xml'; no hay nada que sanear.",
                )
            result.removed_entries = len(auditoria_antes.invalid_entries)
            _transition("AUDIT_BEFORE", "; ".join(auditoria_antes.describe()))

            backup_result = backup_service.create_backup(source_path, settings.BACKUP_DIR)
            result.backup_path = backup_result.backup_path
            history_db.update_operation(conn, operation_id, backup_path=str(backup_result.backup_path))
            _transition("BACKUP_CREATED", str(backup_result.backup_path))

            # Segundo precheck: el archivo pudo abrirse en Excel entre el
            # primero y ahora (mismo criterio que safe_save_service).
            if not file_availability_service.check_availability(source_path).can_proceed:
                raise _Abort("FILE_IN_USE", "El archivo dejó de estar disponible antes de sanear.")
            hash_actual = integrity_service.compute_sha256(source_path)
            if hash_actual != source_hash_before:
                raise _Abort(
                    "SOURCE_CHANGED",
                    f"El origen cambió antes de sanear (antes={source_hash_before[:16]}..., "
                    f"ahora={hash_actual[:16]}...).",
                )

            temp_name = temp_file_service.build_temp_name(f"{source_path.stem}_saneado", source_path.suffix)
            temp_path = temp_file_service.resolve_within_allowed_dir(settings.TEMP_DIR, temp_name)
            temp_file_service.ensure_no_overwrite(temp_path)

            # Manipulación quirúrgica del paquete ZIP -- la MISMA función que
            # usa el escritor corregido. Nunca openpyxl.save().
            xlsx_package.build_package_with_replacements(
                source_path, temp_path, replacements={}, removals={"xl/calcChain.xml"},
            )
            result.temp_path = temp_path
            history_db.update_operation(conn, operation_id, temp_path=str(temp_path))
            _transition("TEMP_CREATED", str(temp_path))

            ok, errores_verificacion, checks = _verify_sanitized_temp(source_path, temp_path)
            result.checks = checks
            if not ok:
                raise _Abort("TEMP_VERIFICATION_FAILED", "; ".join(errores_verificacion))
            _transition("TEMP_VERIFIED")

            # Tercer precheck: justo antes del reemplazo, el último instante
            # en que detenerse sigue siendo gratis.
            if not file_availability_service.check_availability(source_path).can_proceed:
                raise _Abort("FILE_IN_USE", "El archivo dejó de estar disponible antes del reemplazo.")
            hash_actual = integrity_service.compute_sha256(source_path)
            if hash_actual != source_hash_before:
                raise _Abort(
                    "SOURCE_CHANGED",
                    f"El origen cambió antes del reemplazo (antes={source_hash_before[:16]}..., "
                    f"ahora={hash_actual[:16]}...).",
                )

            temp_hash = integrity_service.compute_sha256(temp_path)
            replace_result = replace_service.atomic_replace(
                temp_path=temp_path, destination=source_path,
                expected_destination_hash=source_hash_before, expected_temp_hash=temp_hash,
            )
            result.replacement_performed = True
            _transition("REPLACED")

            post_hash = integrity_service.compute_sha256(source_path)
            if post_hash != replace_result.new_hash or not temp_file_service.verify_can_open(source_path):
                raise _Abort("FAILED", "La verificación posterior al reemplazo no coincide con lo esperado.")
            auditoria_despues = calc_chain.audit(source_path)
            if auditoria_despues.present:
                raise _Abort(
                    "POST_VALIDATION_FAILED",
                    "El archivo productivo sigue conteniendo 'xl/calcChain.xml' después del reemplazo.",
                )
            _transition("POST_VALIDATION_PASSED")

            result.source_hash_after = post_hash
            result.success = True
            result.status = "COMPLETED"
            history_db.update_operation(
                conn, operation_id, estado="COMPLETED", source_hash_after=post_hash,
                replacement_performed=1, fin=datetime.now().isoformat(),
            )
            _transition("COMPLETED", note)

        except Exception as exc:  # noqa: BLE001
            message = exc.message if isinstance(exc, _Abort) else str(exc)
            result.errors.append(message)
            replace_uncertain = isinstance(exc, replace_service.ReplaceUncertainError)
            should_rollback = backup_result is not None and (result.replacement_performed or replace_uncertain)

            if should_rollback:
                try:
                    replace_service.rollback_from_backup(
                        destination=source_path, backup_path=backup_result.backup_path,
                        expected_backup_hash=backup_result.backup_hash,
                    )
                    result.rollback_performed = True
                    final_status = "UNCERTAIN_REQUIRES_RECONCILIATION" if replace_uncertain else "ROLLED_BACK"
                    _transition(final_status, message)
                except Exception as rb_exc:  # noqa: BLE001
                    result.errors.append(f"El rollback también falló: {rb_exc}")
                    final_status = "UNCERTAIN_REQUIRES_RECONCILIATION"
                    _transition(final_status, f"Rollback fallido: {rb_exc}")
            elif replace_uncertain:
                final_status = "UNCERTAIN_REQUIRES_RECONCILIATION"
                _transition(final_status, message)
            else:
                final_status = exc.status if isinstance(exc, _Abort) else "FAILED"
                _transition(final_status, message)

            result.status = final_status
            history_db.update_operation(
                conn, operation_id, estado=final_status, fin=datetime.now().isoformat(),
                error=message, rollback_performed=int(result.rollback_performed),
            )
            for err in result.errors:
                history_db.record_error(conn, operation_id=operation_id, preview_id=None, mensaje=err,
                                        timestamp=datetime.now().isoformat())
        finally:
            if lock_acquired:
                lock_service.release(settings.LOCK_DIR, source_path, operation_id)

    return result
