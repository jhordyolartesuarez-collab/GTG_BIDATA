"""Categoría B (Etapa 5): bloqueo de aplicación entre procesos. Todo sobre
`tmp_path` -- nunca toca `settings.LOCK_DIR` real."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.services import lock_service


def test_adquisicion_y_liberacion(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    info = lock_service.acquire(tmp_path, source, operation_id="op1", user="tester")
    assert info.operation_id == "op1"
    assert lock_service.release(tmp_path, source, "op1") is True
    assert lock_service.read_lock(tmp_path, source) is None


def test_segunda_adquisicion_mientras_activo_falla(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    lock_service.acquire(tmp_path, source, operation_id="op1", user="a")
    with pytest.raises(lock_service.LockHeldError) as exc:
        lock_service.acquire(tmp_path, source, operation_id="op2", user="b")
    assert exc.value.existing.operation_id == "op1"


def test_dos_solicitudes_simultaneas_una_falla(tmp_path):
    """Simula 'varias solicitudes simultáneas' -- dos intentos consecutivos
    de adquirir el MISMO recurso; solo el primero puede tener éxito."""
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    ok = []
    for op_id in ("opA", "opB"):
        try:
            lock_service.acquire(tmp_path, source, operation_id=op_id, user="u")
            ok.append(op_id)
        except lock_service.LockHeldError:
            pass
    assert ok == ["opA"]


def test_recursos_distintos_no_se_bloquean_entre_si(tmp_path):
    source_a = tmp_path / "a.xlsm"
    source_b = tmp_path / "b.xlsm"
    source_a.write_bytes(b"a")
    source_b.write_bytes(b"b")
    lock_service.acquire(tmp_path, source_a, operation_id="opA", user="u")
    info_b = lock_service.acquire(tmp_path, source_b, operation_id="opB", user="u")  # no debe lanzar
    assert info_b.operation_id == "opB"


def test_lock_obsoleto_se_reclama_y_conserva_evidencia(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    lock_service.acquire(tmp_path, source, operation_id="viejo", user="u", ttl_seconds=-1)  # ya expirado al crear
    info = lock_service.acquire(tmp_path, source, operation_id="nuevo", user="u", ttl_seconds=300)
    assert info.operation_id == "nuevo"
    evidencia = list(tmp_path.glob("*.stale.*.json"))
    assert len(evidencia) == 1
    assert '"operation_id": "viejo"' in evidencia[0].read_text(encoding="utf-8")


def test_no_se_elimina_lock_ajeno_activo(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    lock_service.acquire(tmp_path, source, operation_id="dueno", user="u")
    assert lock_service.release(tmp_path, source, "impostor") is False
    assert lock_service.read_lock(tmp_path, source).operation_id == "dueno"


def test_heartbeat_renueva_expiracion(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    info = lock_service.acquire(tmp_path, source, operation_id="op1", user="u", ttl_seconds=60)
    renewed = lock_service.heartbeat(tmp_path, source, "op1", ttl_seconds=600)
    assert datetime.fromisoformat(renewed.expiration) > datetime.fromisoformat(info.expiration)


def test_heartbeat_de_lock_ajeno_falla(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    lock_service.acquire(tmp_path, source, operation_id="dueno", user="u")
    with pytest.raises(lock_service.LockError):
        lock_service.heartbeat(tmp_path, source, "impostor")


def test_read_lock_sin_lock_devuelve_none(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"x")
    assert lock_service.read_lock(tmp_path, source) is None


def test_new_operation_id_es_unico():
    ids = {lock_service.new_operation_id() for _ in range(50)}
    assert len(ids) == 50
