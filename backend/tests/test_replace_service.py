"""Categoría G (Etapa 5): reemplazo atómico y rollback -- SIEMPRE sobre
fixtures en `tmp_path`, nunca sobre el XLSM real (`replace_service` no sabe
ni le importa si el destino es "el original"; esa decisión es de
`safe_save_service`/configuración)."""
from __future__ import annotations

from app.services import integrity_service, replace_service
import pytest


def _write(path, content: bytes):
    path.write_bytes(content)
    return path


def test_reemplazo_atomico_exitoso(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"contenido viejo")
    temporal = _write(tmp_path / "temporal.xlsm", b"contenido nuevo")
    hash_destino = integrity_service.compute_sha256(destino)

    result = replace_service.atomic_replace(temp_path=temporal, destination=destino, expected_destination_hash=hash_destino)

    assert destino.read_bytes() == b"contenido nuevo"
    assert not temporal.exists()  # os.replace movió el archivo
    assert result.new_hash == integrity_service.compute_sha256(destino)


def test_reemplazo_falla_si_el_hash_del_destino_cambio(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"contenido viejo")
    temporal = _write(tmp_path / "temporal.xlsm", b"contenido nuevo")

    with pytest.raises(replace_service.ReplaceError, match="cambió"):
        replace_service.atomic_replace(temp_path=temporal, destination=destino, expected_destination_hash="HASH_INCORRECTO")

    assert destino.read_bytes() == b"contenido viejo"  # nunca se tocó
    assert temporal.exists()  # el temporal se conserva como evidencia


def test_reemplazo_falla_si_el_hash_del_temporal_no_coincide(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"contenido viejo")
    temporal = _write(tmp_path / "temporal.xlsm", b"contenido nuevo")
    hash_destino = integrity_service.compute_sha256(destino)

    with pytest.raises(replace_service.ReplaceError):
        replace_service.atomic_replace(
            temp_path=temporal, destination=destino, expected_destination_hash=hash_destino,
            expected_temp_hash="HASH_INCORRECTO",
        )
    assert destino.read_bytes() == b"contenido viejo"


def test_reemplazo_rechaza_temporal_inexistente(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"x")
    with pytest.raises(replace_service.ReplaceError, match="no existe"):
        replace_service.atomic_replace(
            temp_path=tmp_path / "no_existe.xlsm", destination=destino,
            expected_destination_hash=integrity_service.compute_sha256(destino),
        )


def test_reemplazo_rechaza_misma_ruta(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"x")
    with pytest.raises(replace_service.ReplaceError, match="misma ruta"):
        replace_service.atomic_replace(
            temp_path=destino, destination=destino, expected_destination_hash=integrity_service.compute_sha256(destino),
        )


def test_rollback_restaura_desde_respaldo(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"contenido danado")
    respaldo = _write(tmp_path / "respaldo.xlsm", b"contenido bueno")
    hash_respaldo = integrity_service.compute_sha256(respaldo)

    result = replace_service.rollback_from_backup(destination=destino, backup_path=respaldo, expected_backup_hash=hash_respaldo)

    assert destino.read_bytes() == b"contenido bueno"
    assert result.evidence_path is not None
    assert result.evidence_path.read_bytes() == b"contenido danado"  # el defectuoso queda como evidencia
    assert respaldo.read_bytes() == b"contenido bueno"  # el respaldo NUNCA se mueve/borra


def test_rollback_rechaza_respaldo_con_hash_incorrecto(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"contenido danado")
    respaldo = _write(tmp_path / "respaldo.xlsm", b"contenido bueno")

    with pytest.raises(replace_service.ReplaceError, match="hash esperado"):
        replace_service.rollback_from_backup(destination=destino, backup_path=respaldo, expected_backup_hash="HASH_INCORRECTO")
    assert destino.read_bytes() == b"contenido danado"  # nunca se tocó sin verificar


def test_rollback_rechaza_respaldo_inexistente(tmp_path):
    destino = _write(tmp_path / "destino.xlsm", b"x")
    with pytest.raises(replace_service.ReplaceError, match="no existe"):
        replace_service.rollback_from_backup(destination=destino, backup_path=tmp_path / "no_existe.xlsm", expected_backup_hash="H")


def test_os_replace_fallido_lanza_replace_uncertain_error(tmp_path, monkeypatch):
    """Fase de endurecimiento SMB (2026-08-06, sección 5 del encargo): el
    fallo justo en la llamada a os.replace() (a diferencia de las
    verificaciones previas, que siempre ocurren ANTES de tocar el destino)
    debe distinguirse con `ReplaceUncertainError` -- el estado real del
    destino no puede darse por sabido solo por haber recibido la excepción."""
    destino = _write(tmp_path / "destino.xlsm", b"contenido viejo")
    temporal = _write(tmp_path / "temporal.xlsm", b"contenido nuevo")
    hash_destino = integrity_service.compute_sha256(destino)

    def _boom(*_a, **_kw):
        raise OSError("simulado: desconexión de red durante el reemplazo")

    monkeypatch.setattr(replace_service.os, "replace", _boom)

    with pytest.raises(replace_service.ReplaceUncertainError):
        replace_service.atomic_replace(temp_path=temporal, destination=destino, expected_destination_hash=hash_destino)


def test_fallo_de_verificacion_previa_no_es_uncertain(tmp_path):
    """Las verificaciones ANTES de os.replace() (hash del destino/temporal)
    SIGUEN siendo `ReplaceError` normal, no `ReplaceUncertainError` -- ahí sí
    se sabe con certeza que el destino nunca se tocó."""
    destino = _write(tmp_path / "destino.xlsm", b"contenido viejo")
    temporal = _write(tmp_path / "temporal.xlsm", b"contenido nuevo")

    with pytest.raises(replace_service.ReplaceError) as exc_info:
        replace_service.atomic_replace(temp_path=temporal, destination=destino, expected_destination_hash="HASH_INCORRECTO")
    assert not isinstance(exc_info.value, replace_service.ReplaceUncertainError)


def test_rollback_con_hash_inconsistente_tras_copiar_es_uncertain(tmp_path, monkeypatch):
    """Si tras copiar el respaldo el hash resultante NO coincide (corrupción
    a mitad de la copia sobre un recurso poco fiable), es exactamente el
    escenario "resultado incierto" -- debe ser `ReplaceUncertainError`."""
    destino = _write(tmp_path / "destino.xlsm", b"contenido danado")
    respaldo = _write(tmp_path / "respaldo.xlsm", b"contenido bueno")
    hash_respaldo = integrity_service.compute_sha256(respaldo)

    original_compute = replace_service.integrity_service.compute_sha256
    calls = {"n": 0}

    def _flaky_hash(path):
        calls["n"] += 1
        if calls["n"] == 2:  # la segunda llamada es la verificación POSTERIOR a copiar
            return "HASH_CORROMPIDO_SIMULADO"
        return original_compute(path)

    monkeypatch.setattr(replace_service.integrity_service, "compute_sha256", _flaky_hash)

    with pytest.raises(replace_service.ReplaceUncertainError):
        replace_service.rollback_from_backup(destination=destino, backup_path=respaldo, expected_backup_hash=hash_respaldo)


def test_rollback_sin_destino_previo_no_genera_evidencia(tmp_path):
    respaldo = _write(tmp_path / "respaldo.xlsm", b"contenido bueno")
    destino = tmp_path / "destino_nuevo.xlsm"  # no existe todavía
    result = replace_service.rollback_from_backup(
        destination=destino, backup_path=respaldo, expected_backup_hash=integrity_service.compute_sha256(respaldo),
    )
    assert result.evidence_path is None
    assert destino.read_bytes() == b"contenido bueno"
