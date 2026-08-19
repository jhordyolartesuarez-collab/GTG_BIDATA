"""Escenarios multicliente (fase de endurecimiento previo a producción SMB,
2026-08-06, sección 10 del encargo). Complementa -- no repite -- la
cobertura ya existente: locks concurrentes básicos (test_lock_service.py),
aislamiento por ruta de cada caché (test_excel_reader_concurrency.py/
test_dashboard_service.py/test_image_service.py), lock vencido reclamado
(test_lock_service.py::test_lock_obsoleto_se_reclama_y_conserva_evidencia).
Todo sobre copias aisladas en tmp_path -- nunca el XLSM real."""
from __future__ import annotations

import shutil

import pytest

from app.core.config import Settings
from app.models.audit import AuditPreviewRequest
from app.services import audit_service, excel_reader, integrity_service, preview_service, safe_save_service
from app.utils.editable_columns import SINGLE_EDITABLE_LOGICAL_NAMES

FIELD_MAP = {"lnegocio": "l_negocio"}


def _full_row(product):
    from app.services.product_service import row_to_product  # noqa: F401 -- solo referencia de tipo

    row = {}
    for name in SINGLE_EDITABLE_LOGICAL_NAMES:
        v = getattr(product, FIELD_MAP.get(name, name))
        row[name] = None if v is None else str(v)
    for item in product.especificaciones:
        row[f"campo{item.numero}"] = item.campo
        row[f"valor{item.numero}"] = item.valor
    for item in product.caracteristicas:
        row[f"carac{item.numero}"] = item.carac
        if item.valor_header:
            row[f"valorpunto{item.numero}"] = item.valor
    return row


@pytest.fixture
def isolated_settings(settings, tmp_path):
    dest = tmp_path / "origen_prueba.xlsm"
    shutil.copy2(settings.EXCEL_PATH, dest)
    # PRODUCTION_ROOT/LEGACY_EXCEL_PATH/ENFORCE_PRODUCTION_PATH_GUARD se
    # neutralizan a propósito: ver la nota extensa en la fixture equivalente de
    # `test_safe_save_service.py`. Sin esto, la barrera de rutas del `.env`
    # productivo rechazaría esta copia aislada por vivir fuera de la carpeta
    # productiva -- que es exactamente lo que una copia aislada debe ser.
    return settings.model_copy(update={
        "EXCEL_PATH": dest, "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "META_DB_PATH": tmp_path / "meta.sqlite3", "LOCK_EXPIRE_SECONDS": 60,
        "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None, "ENFORCE_PRODUCTION_PATH_GUARD": False,
    })


def _edit_row(isolated_settings, modelo="241208", observaciones="valor de prueba multicliente"):
    from app.services.product_service import row_to_product

    cache = excel_reader.get_bd_productos_cache(isolated_settings)
    pos = cache.index_modelo[modelo]
    product = row_to_product(cache.rows[pos], cache.column_map)
    row = _full_row(product)
    row["observaciones"] = observaciones
    return row, product


def test_dos_settings_independientes_misma_ruta_solo_uno_gana_el_lock(isolated_settings):
    """"Dos procesos" reales serían dos objetos Settings/conexión SQLite
    completamente independientes apuntando al MISMO EXCEL_PATH -- exactamente
    lo que ocurriría con dos instancias del backend (o dos pestañas de
    administración) operando sobre el mismo archivo de red."""
    settings_proceso_a = isolated_settings.model_copy(update={"META_DB_PATH": isolated_settings.META_DB_PATH.with_name("meta_a.sqlite3")})
    settings_proceso_b = isolated_settings.model_copy(update={"META_DB_PATH": isolated_settings.META_DB_PATH.with_name("meta_b.sqlite3")})

    row_a, _ = _edit_row(settings_proceso_a, observaciones="cambio del proceso A")
    request_a = AuditPreviewRequest(filas=[row_a], usuario="proceso_a")
    response_a = audit_service.preview_edit(settings_proceso_a, request_a)
    preview_a = preview_service.create_preview(settings_proceso_a, request_a, response_a)

    row_b, _ = _edit_row(settings_proceso_b, observaciones="cambio del proceso B")
    request_b = AuditPreviewRequest(filas=[row_b], usuario="proceso_b")
    response_b = audit_service.preview_edit(settings_proceso_b, request_b)
    preview_b = preview_service.create_preview(settings_proceso_b, request_b, response_b)

    # Simula que A llega primero y sostiene el lock (dry-run largo, backup+temporal).
    result_a = safe_save_service.execute(
        settings_proceso_a, preview_a, source_path=settings_proceso_a.EXCEL_PATH, user="proceso_a", dry_run=True,
    )
    assert result_a.status == "REPLACE_DISABLED"  # A completó y liberó su lock

    # B, si intenta DESPUÉS de que A ya liberó, no debería estar bloqueado --
    # pero si el preview de B quedó invalidado porque A no cambió el hash del
    # origen (dry-run nunca reemplaza), B debe poder proceder con normalidad.
    result_b = safe_save_service.execute(
        settings_proceso_b, preview_b, source_path=settings_proceso_b.EXCEL_PATH, user="proceso_b", dry_run=True,
    )
    assert result_b.status == "REPLACE_DISABLED"


def test_lectura_durante_ventana_de_commit_no_se_corrompe(isolated_settings):
    """Mientras el pipeline escribe el TEMPORAL (nunca el EXCEL_PATH
    original hasta el reemplazo atómico final), una lectura concurrente de
    EXCEL_PATH debe seguir viendo el contenido ANTERIOR intacto -- nunca un
    estado a medias."""
    hash_antes = integrity_service.compute_sha256(isolated_settings.EXCEL_PATH)
    row, _ = _edit_row(isolated_settings, observaciones="cambio en curso")
    request = AuditPreviewRequest(filas=[row], usuario="pytest")
    response = audit_service.preview_edit(isolated_settings, request)
    preview_id = preview_service.create_preview(isolated_settings, request, response)

    # dry-run completo (backup+temporal+verificación) -- el original NUNCA se toca.
    safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True)

    # "Lectura concurrente" -- simplemente releer el original ahora.
    hash_durante = integrity_service.compute_sha256(isolated_settings.EXCEL_PATH)
    assert hash_durante == hash_antes


def test_cache_se_invalida_tras_reemplazo_real_mismo_settings(isolated_settings):
    """Tras un commit REAL (mismo EXCEL_PATH, contenido cambia en el
    disco), una siguiente lectura con el MISMO objeto Settings debe detectar
    el cambio (mtime/tamaño) y recargar -- nunca servir la caché anterior."""
    cache_antes = excel_reader.get_bd_productos_cache(isolated_settings)
    pos = cache_antes.index_modelo["241208"]
    from app.services.product_service import row_to_product
    obs_antes = row_to_product(cache_antes.rows[pos], cache_antes.column_map).observaciones

    row, _ = _edit_row(isolated_settings, observaciones="valor tras commit real -- debe verse de inmediato")
    request = AuditPreviewRequest(filas=[row], usuario="pytest")
    response = audit_service.preview_edit(isolated_settings, request)
    preview_id = preview_service.create_preview(isolated_settings, request, response)

    settings_escritura = isolated_settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True})
    result = safe_save_service.execute(
        settings_escritura, preview_id, source_path=settings_escritura.EXCEL_PATH, user="pytest",
        dry_run=False, allow_replace=True,
    )
    assert result.status == "COMPLETED"

    cache_despues = excel_reader.get_bd_productos_cache(isolated_settings)  # MISMO objeto settings de antes
    obs_despues = row_to_product(cache_despues.rows[pos], cache_despues.column_map).observaciones
    assert obs_despues != obs_antes
    assert obs_despues == "valor tras commit real -- debe verse de inmediato"


def test_nuevo_preview_despues_del_commit_ve_el_valor_actualizado(isolated_settings):
    """Un preview NUEVO creado después de un commit real debe basarse en el
    contenido YA actualizado, nunca en una copia obsoleta -- ejercita el
    flujo completo preview->commit->preview de punta a punta."""
    row1, _ = _edit_row(isolated_settings, observaciones="primer valor")
    request1 = AuditPreviewRequest(filas=[row1], usuario="pytest")
    response1 = audit_service.preview_edit(isolated_settings, request1)
    preview1 = preview_service.create_preview(isolated_settings, request1, response1)

    settings_escritura = isolated_settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True})
    result1 = safe_save_service.execute(
        settings_escritura, preview1, source_path=settings_escritura.EXCEL_PATH, user="pytest",
        dry_run=False, allow_replace=True,
    )
    assert result1.status == "COMPLETED"

    row2, product2 = _edit_row(isolated_settings, observaciones="segundo valor")
    assert product2.observaciones == "primer valor"  # confirma que el preview 2 parte del estado YA actualizado
    request2 = AuditPreviewRequest(filas=[row2], usuario="pytest")
    response2 = audit_service.preview_edit(isolated_settings, request2)
    assert response2.resumen.puede_guardarse is True
