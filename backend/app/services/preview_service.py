"""Preview INMUTABLE (Etapa 5, sección 18 del encargo).

Un preview de auditoría (`AuditPreviewResponse`, ya construido 100% en
memoria por `audit_service`) se persiste tal cual en `previews` (SQLite) en
el momento de crearse, identificado por un `preview_id` único y protegido
por el hash de su propio payload canónico -- una vez escrito, nada de este
módulo permite modificar la fila; solo `consume_preview` (una sola vez) y la
expiración por tiempo.

Este módulo NO recalcula ni vuelve a auditar nada: solo envuelve
`audit_service` para capturar la ENTRADA cruda (`filas`/`texto_pegado`, ya
mínima -- es justo lo que el usuario envió) junto con la SALIDA ya calculada,
de modo que `safe_save_service` pueda reconstruir un `XmlWritePlan`
determinista sin volver a aceptar datos nuevos del usuario en el momento de
guardar.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from app.core.config import Settings
from app.models.audit import AuditPreviewRequest, AuditPreviewResponse
from app.services import audit_service, history_db, integrity_service


class PreviewError(RuntimeError):
    """Error de dominio del servicio de preview. Mensaje siempre en español."""


PreviewStatus = str  # "PREVIEW_VALID" | "PREVIEW_EXPIRED" | "VALIDATION_FAILED" | "NOT_FOUND"


@dataclass
class PreviewValidation:
    status: PreviewStatus
    preview_id: str
    row: Optional[sqlite3.Row]
    reason: Optional[str]
    payload: Optional[dict[str, Any]] = None

    @property
    def is_valid(self) -> bool:
        return self.status == "PREVIEW_VALID"


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)


def create_preview(settings: Settings, request: AuditPreviewRequest, response: AuditPreviewResponse) -> str:
    """Persiste un preview ya calculado. `preview_id` es un UUID4 nuevo en
    cada llamada -- dos previews del mismo lote son operaciones distintas e
    independientes, nunca se reutiliza un id."""
    preview_id = uuid.uuid4().hex
    # Se persisten las filas YA RESUELTAS (TSV ya parseado a lista de dicts,
    # idéntico a lo que `audit_service._run_preview` usó para calcular
    # `detalle`) -- así `safe_save_service` puede reconstruir el
    # `XmlWritePlan` sin volver a parsear texto ni aceptar datos nuevos.
    filas_resueltas = audit_service.rows_from_request(settings, request)
    payload = {
        "modo": response.modo,
        "usuario": request.usuario,
        "filas": filas_resueltas,
        # Nunca se acepta CI:CL del usuario -- audit_service ya los ignora al
        # calcular `detalle`; lo que se persiste aquí es el resultado, que
        # nunca contiene un valor de columna calculada de origen USER.
        "detalle": [d.model_dump(mode="json") for d in response.detalle],
    }
    payload_json = _canonical_json(payload)
    payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest().upper()

    now = datetime.now()
    expires = now + timedelta(minutes=settings.PREVIEW_EXPIRE_MINUTES)
    source_hash = response.manifest.source_hash_before or ""
    zk_hash = response.manifest.zk_hash or ""
    if not source_hash or not zk_hash:
        raise PreviewError(
            "No se puede crear un preview inmutable sin el hash del origen y de ZK "
            "(el manifiesto de auditoría no los incluyó)."
        )

    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_preview(
            conn,
            preview_id=preview_id,
            modo=response.modo,
            usuario=request.usuario,
            payload_json=payload_json,
            payload_hash=payload_hash,
            source_hash=source_hash,
            zk_hash=zk_hash,
            created_at=now.isoformat(),
            expires_at=expires.isoformat(),
            consumed=0,
            consumed_at=None,
            consumed_by_operation_id=None,
        )
    return preview_id


def validate_preview(settings: Settings, preview_id: str, *, source_path: Path, zk_path: Path) -> PreviewValidation:
    """Revalida un preview contra el estado ACTUAL de `source_path`/`zk_path`
    (sección 18: debe invalidarse si Excel cambia, si ZK cambia, si expira, o
    si ya fue consumido -- nunca "si cambian los datos enviados" porque el
    payload es inmutable por construcción, no se puede reenviar distinto con
    el mismo preview_id)."""
    with history_db.session(settings.META_DB_PATH) as conn:
        row = history_db.get_preview(conn, preview_id)

    if row is None:
        return PreviewValidation("NOT_FOUND", preview_id, None, f"No existe un preview con id '{preview_id}'.")

    if row["consumed"]:
        return PreviewValidation(
            "VALIDATION_FAILED", preview_id, row,
            f"El preview '{preview_id}' ya fue consumido por la operación '{row['consumed_by_operation_id']}' "
            f"el {row['consumed_at']} -- un preview solo puede usarse una vez.",
        )

    now = datetime.now()
    if now >= datetime.fromisoformat(row["expires_at"]):
        return PreviewValidation(
            "PREVIEW_EXPIRED", preview_id, row,
            f"El preview '{preview_id}' expiró el {row['expires_at']} (ahora: {now.isoformat()}).",
        )

    current_source_hash = integrity_service.compute_sha256(source_path) if source_path.exists() else None
    if current_source_hash != row["source_hash"]:
        return PreviewValidation(
            "VALIDATION_FAILED", preview_id, row,
            f"El archivo de origen cambió desde que se creó el preview "
            f"(esperado={row['source_hash'][:16]}..., actual={(current_source_hash or 'NO_DISPONIBLE')[:16]}...). "
            "Genera una auditoría nueva.",
        )

    current_zk_hash = integrity_service.compute_sha256(zk_path) if zk_path.exists() else None
    if current_zk_hash != row["zk_hash"]:
        return PreviewValidation(
            "VALIDATION_FAILED", preview_id, row,
            f"ZK_ORDENAMIENTO.xlsx cambió desde que se creó el preview "
            f"(esperado={row['zk_hash'][:16]}..., actual={(current_zk_hash or 'NO_DISPONIBLE')[:16]}...). "
            "Genera una auditoría nueva.",
        )

    payload = json.loads(row["payload_json"])
    return PreviewValidation("PREVIEW_VALID", preview_id, row, None, payload=payload)


def consume(settings: Settings, preview_id: str, operation_id: str) -> bool:
    with history_db.session(settings.META_DB_PATH) as conn:
        return history_db.consume_preview(conn, preview_id, operation_id, datetime.now().isoformat())
