"""Categoría H (Etapa 5): preview INMUTABLE. Usa respuestas de auditoría
SINTÉTICAS (no reales) para no pagar el costo de abrir los Excel reales en
cada prueba -- `preview_service` no le importa de dónde vino el
`AuditPreviewResponse`, solo lo persiste y lo revalida."""
from __future__ import annotations

import hashlib

import pytest

from app.core.config import Settings
from app.models.audit import (
    AuditPreviewRequest, AuditPreviewResponse, AuditPreviewSummary, OperationManifest, ProductAuditDetail,
)
from app.services import preview_service


def _hash_of(text: bytes) -> str:
    return hashlib.sha256(text).hexdigest().upper()


def _make_response(source_hash: str, zk_hash: str) -> AuditPreviewResponse:
    resumen = AuditPreviewSummary(
        total_recibidos=1, nuevos=0, existentes=1, modificados=1, sin_cambios=0, conflictivos=0,
        duplicados=0, invalidos=0, bloqueantes=0, advertencias=0, celdas_modificadas=1, celdas_borradas=0,
        celdas_nuevas=0, puede_guardarse=True,
    )
    manifest = OperationManifest(
        operation_id="op", batch_id="batch", timestamp="2026-01-01T00:00:00", user="tester", mode="EDIT",
        source_hash_before=source_hash, zk_hash=zk_hash, products_received=1, products_new=0,
        products_updated=1, products_invalid=0, cells_changed=1, cells_deleted=0, validation_result="OK",
        status="PREVIEW",
    )
    detalle = [ProductAuditDetail(
        indice_original=1, modelo="X", sku="1", clasificacion="EXISTENTE", excel_row=2,
        cambios=[], errores=[], advertencias=[], puede_guardarse=True,
    )]
    return AuditPreviewResponse(modo="EDIT", resumen=resumen, detalle=detalle, manifest=manifest)


@pytest.fixture
def fixture_files(tmp_path):
    source = tmp_path / "origen.xlsm"
    source.write_bytes(b"contenido xlsm de prueba")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"contenido zk de prueba")
    return source, zk


@pytest.fixture
def settings(tmp_path, fixture_files):
    source, zk = fixture_files
    return Settings(
        EXCEL_PATH=source, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3", PREVIEW_EXPIRE_MINUTES=30,
    )


def test_crear_y_validar_preview_valido(settings, fixture_files):
    source, zk = fixture_files
    response = _make_response(_hash_of(source.read_bytes()), _hash_of(zk.read_bytes()))
    request = AuditPreviewRequest(filas=[{"modelo": "X", "sku": "1"}], usuario="tester")

    preview_id = preview_service.create_preview(settings, request, response)
    validation = preview_service.validate_preview(settings, preview_id, source_path=source, zk_path=zk)
    assert validation.is_valid
    assert validation.payload["modo"] == "EDIT"


def test_preview_inexistente(settings, fixture_files):
    source, zk = fixture_files
    validation = preview_service.validate_preview(settings, "no-existe", source_path=source, zk_path=zk)
    assert validation.status == "NOT_FOUND"


def test_preview_expirado(settings, fixture_files):
    source, zk = fixture_files
    response = _make_response(_hash_of(source.read_bytes()), _hash_of(zk.read_bytes()))
    request = AuditPreviewRequest(filas=[{"modelo": "X", "sku": "1"}])
    settings_expira_ya = settings.model_copy(update={"PREVIEW_EXPIRE_MINUTES": -1})
    preview_id = preview_service.create_preview(settings_expira_ya, request, response)
    validation = preview_service.validate_preview(settings_expira_ya, preview_id, source_path=source, zk_path=zk)
    assert validation.status == "PREVIEW_EXPIRED"


def test_preview_se_invalida_si_el_origen_cambia(settings, fixture_files):
    source, zk = fixture_files
    response = _make_response(_hash_of(source.read_bytes()), _hash_of(zk.read_bytes()))
    request = AuditPreviewRequest(filas=[{"modelo": "X", "sku": "1"}])
    preview_id = preview_service.create_preview(settings, request, response)

    source.write_bytes(b"contenido MODIFICADO despues del preview")
    validation = preview_service.validate_preview(settings, preview_id, source_path=source, zk_path=zk)
    assert validation.status == "VALIDATION_FAILED"
    assert "origen" in validation.reason.lower()


def test_preview_se_invalida_si_zk_cambia(settings, fixture_files):
    source, zk = fixture_files
    response = _make_response(_hash_of(source.read_bytes()), _hash_of(zk.read_bytes()))
    request = AuditPreviewRequest(filas=[{"modelo": "X", "sku": "1"}])
    preview_id = preview_service.create_preview(settings, request, response)

    zk.write_bytes(b"zk MODIFICADO")
    validation = preview_service.validate_preview(settings, preview_id, source_path=source, zk_path=zk)
    assert validation.status == "VALIDATION_FAILED"
    assert "zk" in validation.reason.lower()


def test_preview_solo_se_consume_una_vez(settings, fixture_files):
    source, zk = fixture_files
    response = _make_response(_hash_of(source.read_bytes()), _hash_of(zk.read_bytes()))
    request = AuditPreviewRequest(filas=[{"modelo": "X", "sku": "1"}])
    preview_id = preview_service.create_preview(settings, request, response)

    assert preview_service.consume(settings, preview_id, "op1") is True
    assert preview_service.consume(settings, preview_id, "op2") is False

    validation = preview_service.validate_preview(settings, preview_id, source_path=source, zk_path=zk)
    assert validation.status == "VALIDATION_FAILED"
    assert "consumido" in validation.reason.lower()


def test_preview_es_inmutable_dos_creaciones_dan_ids_distintos(settings, fixture_files):
    source, zk = fixture_files
    response = _make_response(_hash_of(source.read_bytes()), _hash_of(zk.read_bytes()))
    request = AuditPreviewRequest(filas=[{"modelo": "X", "sku": "1"}])
    id1 = preview_service.create_preview(settings, request, response)
    id2 = preview_service.create_preview(settings, request, response)
    assert id1 != id2


def test_falta_hash_de_origen_o_zk_rechaza_creacion(settings):
    resumen = AuditPreviewSummary(
        total_recibidos=0, nuevos=0, existentes=0, modificados=0, sin_cambios=0, conflictivos=0,
        duplicados=0, invalidos=0, bloqueantes=0, advertencias=0, celdas_modificadas=0, celdas_borradas=0,
        celdas_nuevas=0, puede_guardarse=False,
    )
    manifest = OperationManifest(
        operation_id="op", batch_id="batch", timestamp="x", user="t", mode="EDIT", source_hash_before=None,
        zk_hash=None, products_received=0, products_new=0, products_updated=0, products_invalid=0,
        cells_changed=0, cells_deleted=0, validation_result="OK", status="PREVIEW",
    )
    response = AuditPreviewResponse(modo="EDIT", resumen=resumen, detalle=[], manifest=manifest)
    request = AuditPreviewRequest(filas=[{"modelo": "X"}])
    with pytest.raises(preview_service.PreviewError):
        preview_service.create_preview(settings, request, response)
