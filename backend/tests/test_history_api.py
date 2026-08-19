"""Categoría C (Etapa 6): historial externo paginado -- sucesor de LOG_GESTION
(ver docs/EXTERNAL_AUDIT_LOG.md). Usa `history_client` (base auxiliar
AISLADA, ver conftest.py) con datos sintéticos insertados directamente por
`history_db`, para tener conteos deterministas sin depender de cuántas
operaciones haya acumuladas en la base real del proyecto."""
from __future__ import annotations

from datetime import datetime, timedelta

from app.services import history_db


def _crear_operacion(db_path, *, operation_id, usuario, estado, modelo=None, sku=None, inicio=None):
    with history_db.session(db_path) as conn:
        history_db.create_operation(
            conn, operation_id=operation_id, batch_id=operation_id, preview_id="prev-1",
            usuario=usuario, modo="EDIT", inicio=(inicio or datetime.now()).isoformat(), fin=None, estado=estado,
            source_path="C:/ficticio.xlsm", source_hash_before=None, source_hash_after=None, zk_hash=None,
            backup_path=None, temp_path=None, cantidad_recibida=1, altas=0, actualizaciones=1, sin_cambios=0,
            bloqueados=0, celdas_modificadas=2, celdas_borradas=0, dry_run=1, write_enabled=0,
            replacement_performed=0, rollback_performed=0, error=None,
        )
        history_db.record_event(conn, operation_id, datetime.now().isoformat(), estado, {"nota": "prueba"})
        if modelo or sku:
            history_db.record_change(
                conn, operation_id=operation_id, modelo=modelo, sku=sku, n_orden=None, fila=2,
                columna="C", encabezado="Descripción Corta", valor_anterior="antes", valor_nuevo="despues",
                tipo_cambio="MODIFICADO", calculado=False, timestamp=datetime.now().isoformat(),
            )
        history_db.record_warning(conn, operation_id=operation_id, preview_id="prev-1", mensaje="advertencia de prueba", timestamp=datetime.now().isoformat())


def test_listado_vacio_al_inicio(history_client):
    client, _settings = history_client
    r = client.get("/api/history/operations")
    assert r.status_code == 200
    assert r.json()["data"]["total_items"] == 0


def test_listado_paginado_y_orden_mas_reciente_primero(history_client):
    client, settings = history_client
    ahora = datetime.now()
    _crear_operacion(settings.META_DB_PATH, operation_id="op-1", usuario="alice", estado="COMPLETED", inicio=ahora - timedelta(minutes=10))
    _crear_operacion(settings.META_DB_PATH, operation_id="op-2", usuario="alice", estado="REPLACE_DISABLED", inicio=ahora)

    r = client.get("/api/history/operations?page=1&page_size=10")
    data = r.json()["data"]
    assert data["total_items"] == 2
    assert data["items"][0]["operation_id"] == "op-2"  # más reciente primero
    assert data["items"][1]["operation_id"] == "op-1"


def test_filtro_por_usuario(history_client):
    client, settings = history_client
    _crear_operacion(settings.META_DB_PATH, operation_id="op-a", usuario="alice", estado="COMPLETED")
    _crear_operacion(settings.META_DB_PATH, operation_id="op-b", usuario="bob", estado="COMPLETED")

    r = client.get("/api/history/operations?usuario=bob")
    data = r.json()["data"]
    assert data["total_items"] == 1
    assert data["items"][0]["usuario"] == "bob"


def test_filtro_por_estado(history_client):
    client, settings = history_client
    _crear_operacion(settings.META_DB_PATH, operation_id="op-a", usuario="alice", estado="COMPLETED")
    _crear_operacion(settings.META_DB_PATH, operation_id="op-b", usuario="alice", estado="ROLLED_BACK")

    r = client.get("/api/history/operations?estado=ROLLED_BACK")
    data = r.json()["data"]
    assert data["total_items"] == 1
    assert data["items"][0]["estado"] == "ROLLED_BACK"


def test_filtro_por_modelo_sucesor_de_log_gestion(history_client):
    """Sucesor del VLOOKUP de LOG_GESTION por Modelo (docs/EXTERNAL_AUDIT_LOG.md sección 5)."""
    client, settings = history_client
    _crear_operacion(settings.META_DB_PATH, operation_id="op-modelo-x", usuario="alice", estado="COMPLETED", modelo="241208", sku="1000")
    _crear_operacion(settings.META_DB_PATH, operation_id="op-otro-modelo", usuario="alice", estado="COMPLETED", modelo="OTRO-999", sku="2000")

    r = client.get("/api/history/operations?modelo=241208")
    data = r.json()["data"]
    assert data["total_items"] == 1
    assert data["items"][0]["operation_id"] == "op-modelo-x"

    r = client.get("/api/history/operations?sku=2000")
    assert r.json()["data"]["items"][0]["operation_id"] == "op-otro-modelo"


def test_detalle_de_operacion_incluye_eventos_cambios_y_advertencias(history_client):
    client, settings = history_client
    _crear_operacion(settings.META_DB_PATH, operation_id="op-detalle", usuario="alice", estado="COMPLETED", modelo="241208", sku="1000")

    r = client.get("/api/history/operations/op-detalle")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["operacion"]["operation_id"] == "op-detalle"
    assert len(data["eventos"]) == 1
    assert data["eventos"][0]["estado"] == "COMPLETED"
    assert len(data["cambios"]) == 1
    assert data["cambios"][0]["modelo"] == "241208"
    assert data["cambios"][0]["tipo_cambio"] == "MODIFICADO"
    assert len(data["advertencias"]) == 1
    assert data["advertencias"][0] == "advertencia de prueba"


def test_detalle_de_operacion_inexistente_es_404(history_client):
    client, _settings = history_client
    r = client.get("/api/history/operations/no-existe")
    assert r.status_code == 404
    assert r.json()["errors"][0]["codigo"] == "OPERACION_NO_ENCONTRADA"
