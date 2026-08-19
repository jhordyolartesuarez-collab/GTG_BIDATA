"""Categoría H (Etapa 5): historial externo SQLite. Siempre sobre bases
`:memory:` -- nunca toca `data/bd_mejorada_meta.sqlite3` real."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.services import history_db


@pytest.fixture
def conn():
    with history_db.session(Path(":memory:")) as c:
        yield c


def test_operacion_creada_y_recuperada(conn):
    history_db.create_operation(
        conn, operation_id="op1", batch_id="op1", preview_id="prev1", usuario="tester", modo="EDIT",
        inicio="2026-01-01T00:00:00", fin=None, estado="PREVIEW_CREATED", source_path="C:/x.xlsm",
        source_hash_before=None, source_hash_after=None, zk_hash=None, backup_path=None, temp_path=None,
        cantidad_recibida=0, altas=0, actualizaciones=0, sin_cambios=0, bloqueados=0,
        celdas_modificadas=0, celdas_borradas=0, dry_run=1, write_enabled=0, replacement_performed=0,
        rollback_performed=0, error=None,
    )
    row = history_db.get_operation(conn, "op1")
    assert row["usuario"] == "tester"
    assert row["estado"] == "PREVIEW_CREATED"


def test_eventos_se_registran_en_orden(conn):
    history_db.create_operation(
        conn, operation_id="op1", batch_id="op1", preview_id=None, usuario="t", modo="EDIT",
        inicio="2026-01-01T00:00:00", fin=None, estado="PREVIEW_CREATED", source_path="x",
        source_hash_before=None, source_hash_after=None, zk_hash=None, backup_path=None, temp_path=None,
        cantidad_recibida=0, altas=0, actualizaciones=0, sin_cambios=0, bloqueados=0,
        celdas_modificadas=0, celdas_borradas=0, dry_run=1, write_enabled=0, replacement_performed=0,
        rollback_performed=0, error=None,
    )
    for estado in ("PREVIEW_CREATED", "PREVIEW_VALID", "LOCK_ACQUIRED"):
        history_db.record_event(conn, "op1", f"2026-01-01T00:00:0{estado.count('_')}", estado)
    events = history_db.get_events(conn, "op1")
    assert [e["estado"] for e in events] == ["PREVIEW_CREATED", "PREVIEW_VALID", "LOCK_ACQUIRED"]


def test_update_operation_parcial(conn):
    history_db.create_operation(
        conn, operation_id="op1", batch_id="op1", preview_id=None, usuario="t", modo="EDIT",
        inicio="2026-01-01T00:00:00", fin=None, estado="PREVIEW_CREATED", source_path="x",
        source_hash_before=None, source_hash_after=None, zk_hash=None, backup_path=None, temp_path=None,
        cantidad_recibida=0, altas=0, actualizaciones=0, sin_cambios=0, bloqueados=0,
        celdas_modificadas=0, celdas_borradas=0, dry_run=1, write_enabled=0, replacement_performed=0,
        rollback_performed=0, error=None,
    )
    history_db.update_operation(conn, "op1", estado="COMPLETED", fin="2026-01-01T00:05:00")
    row = history_db.get_operation(conn, "op1")
    assert row["estado"] == "COMPLETED"
    assert row["fin"] == "2026-01-01T00:05:00"
    assert row["usuario"] == "t"  # no tocado por el update parcial


def test_cambios_de_producto_y_consulta_por_modelo(conn):
    history_db.create_operation(
        conn, operation_id="op1", batch_id="op1", preview_id=None, usuario="t", modo="EDIT",
        inicio="2026-01-01T00:00:00", fin=None, estado="COMPLETED", source_path="x",
        source_hash_before=None, source_hash_after=None, zk_hash=None, backup_path=None, temp_path=None,
        cantidad_recibida=1, altas=0, actualizaciones=1, sin_cambios=0, bloqueados=0,
        celdas_modificadas=1, celdas_borradas=0, dry_run=0, write_enabled=1, replacement_performed=1,
        rollback_performed=0, error=None,
    )
    history_db.record_change(
        conn, operation_id="op1", modelo="241208", sku="10006", n_orden="120", fila=2, columna="M",
        encabezado="Observaciones", valor_anterior="antes", valor_nuevo="despues", tipo_cambio="UPDATE",
        calculado=False, timestamp="2026-01-01T00:01:00",
    )
    changes_op = history_db.get_changes(conn, "op1")
    assert len(changes_op) == 1
    assert changes_op[0]["valor_anterior"] == "antes"

    changes_modelo = history_db.get_changes_by_modelo(conn, "241208")
    assert len(changes_modelo) == 1
    assert changes_modelo[0]["operation_id"] == "op1"

    assert history_db.get_changes_by_modelo(conn, "NO_EXISTE") == []


def test_truncamiento_solo_ocurre_muy_por_encima_del_limite(conn):
    history_db.create_operation(
        conn, operation_id="op1", batch_id="op1", preview_id=None, usuario="t", modo="EDIT",
        inicio="x", fin=None, estado="COMPLETED", source_path="x", source_hash_before=None,
        source_hash_after=None, zk_hash=None, backup_path=None, temp_path=None, cantidad_recibida=0,
        altas=0, actualizaciones=0, sin_cambios=0, bloqueados=0, celdas_modificadas=0, celdas_borradas=0,
        dry_run=0, write_enabled=0, replacement_performed=0, rollback_performed=0, error=None,
    )
    texto_normal = "a" * 3000
    texto_enorme = "b" * 50000  # 10x el límite por defecto (4000) -> SÍ se trunca
    history_db.record_change(
        conn, operation_id="op1", modelo="M", sku="S", n_orden=None, fila=2, columna="M", encabezado="Obs",
        valor_anterior=texto_normal, valor_nuevo=texto_enorme, tipo_cambio="UPDATE", calculado=False,
        timestamp="x", max_text_length=4000,
    )
    row = history_db.get_changes(conn, "op1")[0]
    assert row["valor_anterior"] == texto_normal
    assert row["valor_anterior_truncado"] == 0
    assert row["valor_nuevo"] != texto_enorme
    assert row["valor_nuevo_truncado"] == 1
    assert "truncado" in row["valor_nuevo"]


def test_errores_y_advertencias(conn):
    history_db.record_error(conn, operation_id="op1", preview_id=None, mensaje="algo falló", timestamp="x")
    history_db.record_warning(conn, operation_id="op1", preview_id=None, mensaje="cuidado", timestamp="x")
    errores = conn.execute("SELECT * FROM audit_errors").fetchall()
    advertencias = conn.execute("SELECT * FROM audit_warnings").fetchall()
    assert len(errores) == 1 and errores[0]["mensaje"] == "algo falló"
    assert len(advertencias) == 1 and advertencias[0]["mensaje"] == "cuidado"


def test_preview_insertado_y_consumido_una_sola_vez(conn):
    history_db.insert_preview(
        conn, preview_id="prev1", modo="EDIT", usuario="t", payload_json="{}", payload_hash="H",
        source_hash="S", zk_hash="Z", created_at="x", expires_at="y", consumed=0, consumed_at=None,
        consumed_by_operation_id=None,
    )
    row = history_db.get_preview(conn, "prev1")
    assert row["consumed"] == 0

    assert history_db.consume_preview(conn, "prev1", "op1", "ts1") is True
    assert history_db.consume_preview(conn, "prev1", "op2", "ts2") is False  # ya consumido

    row = history_db.get_preview(conn, "prev1")
    assert row["consumed"] == 1
    assert row["consumed_by_operation_id"] == "op1"  # el segundo intento no lo sobrescribió
