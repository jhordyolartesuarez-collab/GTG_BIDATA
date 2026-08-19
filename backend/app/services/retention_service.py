"""Política de retención (Etapa 5, sección 24 del encargo). SOLO calcula y
lista candidatos -- ninguna función de este módulo borra nada. Distingue
evidencia PROTEGIDA (respaldos/temporales de operaciones que terminaron en
FAILED/ROLLED_BACK/TEMP_VERIFICATION_FAILED/CONCURRENT_SOURCE_CHANGE, que se
excluyen siempre) de candidatos normales sujetos a `keep_count`/`keep_days`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from app.services import backup_service, history_db

# Estados cuya evidencia (backup_path/temp_path) nunca se propone para
# limpieza automática -- son justo los casos que alguien podría necesitar
# investigar manualmente (sección 22: "conservar temporal si ayuda a
# investigar").
_PROTECTED_OPERATION_STATES = {
    "FAILED", "ROLLED_BACK", "TEMP_VERIFICATION_FAILED", "CONCURRENT_SOURCE_CHANGE",
}


@dataclass
class RetentionReport:
    backup_candidates: list[Path]
    temp_candidates: list[Path]
    protected_paths: set[Path]


def _protected_paths(meta_db_path: Path) -> set[Path]:
    protected: set[Path] = set()
    with history_db.session(meta_db_path) as conn:
        placeholders = ", ".join("?" for _ in _PROTECTED_OPERATION_STATES)
        rows = conn.execute(
            f"SELECT backup_path, temp_path FROM operations WHERE estado IN ({placeholders})",
            tuple(_PROTECTED_OPERATION_STATES),
        ).fetchall()
    for row in rows:
        if row["backup_path"]:
            protected.add(Path(row["backup_path"]))
        if row["temp_path"]:
            protected.add(Path(row["temp_path"]))
    return protected


def list_backup_candidates(backup_dir: Path, *, keep_count: int, keep_days: int, protected: set[Path]) -> list[Path]:
    """Un respaldo es candidato si NO está entre los `keep_count` más
    recientes Y su antigüedad supera `keep_days` Y no está protegido -- las
    tres condiciones deben cumplirse (unión conservadora: cualquiera de las
    dos primeras que lo salve, lo salva)."""
    backups = backup_service.list_backups(backup_dir)
    if not backups:
        return []
    backups_sorted = sorted(backups, key=lambda p: p.stat().st_mtime, reverse=True)
    recientes = set(backups_sorted[:keep_count])
    limite = datetime.now() - timedelta(days=keep_days)
    return [
        p for p in backups_sorted
        if p not in recientes and datetime.fromtimestamp(p.stat().st_mtime) < limite and p.resolve() not in protected
    ]


def list_temp_candidates(temp_dir: Path, *, older_than_hours: int, protected: set[Path]) -> list[Path]:
    if not temp_dir.exists():
        return []
    limite = datetime.now() - timedelta(hours=older_than_hours)
    candidatos = []
    for p in temp_dir.glob("*_tmp_*.xlsm"):
        if p.resolve() in protected:
            continue
        if datetime.fromtimestamp(p.stat().st_mtime) < limite:
            candidatos.append(p)
    return sorted(candidatos)


def build_report(
    *, backup_dir: Path, temp_dir: Path, meta_db_path: Path,
    keep_count: int, keep_days: int, temp_older_than_hours: int,
) -> RetentionReport:
    protected = _protected_paths(meta_db_path)
    return RetentionReport(
        backup_candidates=list_backup_candidates(backup_dir, keep_count=keep_count, keep_days=keep_days, protected=protected),
        temp_candidates=list_temp_candidates(temp_dir, older_than_hours=temp_older_than_hours, protected=protected),
        protected_paths=protected,
    )
