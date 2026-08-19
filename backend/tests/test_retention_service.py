"""Sección 24 (Etapa 5): política de retención -- solo cálculo/listado de
candidatos, NINGUNA prueba de este archivo borra un archivo real."""
from __future__ import annotations

import os
import time

from app.services import history_db, retention_service


def _make_backup(backup_dir, name, age_days=0):
    backup_dir.mkdir(parents=True, exist_ok=True)
    path = backup_dir / name
    path.write_bytes(b"x")
    if age_days:
        old_time = time.time() - age_days * 86400
        os.utime(path, (old_time, old_time))
    return path


def test_backups_dentro_de_keep_count_nunca_son_candidatos(tmp_path):
    backup_dir = tmp_path / "backups"
    for i in range(5):
        _make_backup(backup_dir, f"b{i}_backup_x.xlsm", age_days=200)  # todos viejos
    candidatos = retention_service.list_backup_candidates(backup_dir, keep_count=3, keep_days=1, protected=set())
    assert len(candidatos) == 2  # se conservan los 3 más recientes


def test_backups_recientes_no_son_candidatos_aunque_esten_fuera_de_keep_count(tmp_path):
    backup_dir = tmp_path / "backups"
    for i in range(5):
        _make_backup(backup_dir, f"b{i}_backup_x.xlsm", age_days=0)  # todos recientes
    candidatos = retention_service.list_backup_candidates(backup_dir, keep_count=1, keep_days=90, protected=set())
    assert candidatos == []  # ninguno supera keep_days todavía


def test_backup_protegido_nunca_es_candidato(tmp_path):
    backup_dir = tmp_path / "backups"
    protegido = _make_backup(backup_dir, "protegido_backup_x.xlsm", age_days=200)
    for i in range(5):
        _make_backup(backup_dir, f"b{i}_backup_x.xlsm", age_days=200)
    candidatos = retention_service.list_backup_candidates(
        backup_dir, keep_count=1, keep_days=1, protected={protegido.resolve()},
    )
    assert protegido not in candidatos


def test_temp_candidatos_por_antiguedad(tmp_path):
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir()
    viejo = temp_dir / "x_tmp_viejo.xlsm"
    viejo.write_bytes(b"x")
    old_time = time.time() - 100 * 3600
    os.utime(viejo, (old_time, old_time))
    nuevo = temp_dir / "x_tmp_nuevo.xlsm"
    nuevo.write_bytes(b"x")

    candidatos = retention_service.list_temp_candidates(temp_dir, older_than_hours=48, protected=set())
    assert viejo in candidatos
    assert nuevo not in candidatos


def test_temp_protegido_nunca_es_candidato(tmp_path):
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir()
    viejo = temp_dir / "x_tmp_viejo.xlsm"
    viejo.write_bytes(b"x")
    old_time = time.time() - 100 * 3600
    os.utime(viejo, (old_time, old_time))

    candidatos = retention_service.list_temp_candidates(temp_dir, older_than_hours=48, protected={viejo.resolve()})
    assert candidatos == []


def test_build_report_marca_evidencia_de_operaciones_fallidas_como_protegida(tmp_path):
    backup_dir = tmp_path / "backups"
    temp_dir = tmp_path / "temp"
    meta_db = tmp_path / "meta.sqlite3"

    # Edades DISTINTAS a propósito (el "más reciente" debe ser inequívoco).
    #
    # Este es el origen real del fallo que se venía documentando como "flake
    # histórico" desde varias fases: con `age_days` idéntico para los cuatro,
    # `time.time()` en Windows (granularidad ~15.6 ms) les daba con frecuencia
    # EXACTAMENTE el mismo mtime. `cleanup_policy_preview` ordena por mtime
    # descendente con un sort estable, así que ante el empate se conservaba el
    # orden alfabético previo de `glob` y "fallido_..." quedaba primero, es
    # decir tratado como el más reciente y consumido por `keep_count=1` --
    # dejando los tres "otro" como candidatos (3) en vez de dos. Solo pasaba
    # cuando el reloj alcanzaba a avanzar entre dos llamadas, que es por qué
    # se comportaba como intermitente y aprobaba más a menudo bajo carga.
    #
    # No era un defecto de `retention_service` (ante un empate real conservar
    # cualquiera es correcto): era la prueba dependiendo de la resolución del
    # reloj. Con edades distintas, el más reciente es siempre "otro2".
    backup_fallido = _make_backup(backup_dir, "fallido_backup_x.xlsm", age_days=200)
    for i in range(3):
        _make_backup(backup_dir, f"otro{i}_backup_x.xlsm", age_days=190 - i * 10)

    with history_db.session(meta_db) as conn:
        history_db.create_operation(
            conn, operation_id="op_fallida", batch_id="op_fallida", preview_id=None, usuario="t", modo="EDIT",
            inicio="x", fin="x", estado="ROLLED_BACK", source_path="x", source_hash_before=None,
            source_hash_after=None, zk_hash=None, backup_path=str(backup_fallido.resolve()), temp_path=None,
            cantidad_recibida=0, altas=0, actualizaciones=0, sin_cambios=0, bloqueados=0,
            celdas_modificadas=0, celdas_borradas=0, dry_run=0, write_enabled=1, replacement_performed=1,
            rollback_performed=1, error="simulado",
        )

    report = retention_service.build_report(
        backup_dir=backup_dir, temp_dir=temp_dir, meta_db_path=meta_db,
        keep_count=1, keep_days=1, temp_older_than_hours=1,
    )
    assert backup_fallido.resolve() in report.protected_paths
    assert backup_fallido not in report.backup_candidates
    assert len(report.backup_candidates) == 2  # los "otro0/1" menos el más reciente conservado por keep_count
