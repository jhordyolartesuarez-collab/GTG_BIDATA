"""Orquestador de guardado seguro (Etapa 5) -- categorías A (integridad),
D (fallos inyectados), G (reemplazo/rollback sobre fixture), J (regresión) y
pruebas de integración controladas (sección 26 del encargo: EDIT/ADD/HYBRID,
lote, cambio externo simulado, archivo bloqueado).

Reglas respetadas en TODA esta suite: el XLSM original (`settings.EXCEL_PATH`)
NUNCA es el `destination` de un reemplazo -- cuando se prueba reemplazo real
(`allow_replace=True`), el destino es siempre una copia en `tmp_path`.
"""
from __future__ import annotations

import shutil

import pytest

from app.core.config import Settings
from app.models.audit import AuditPreviewRequest
from app.services import audit_service, excel_reader, history_db, integrity_service, lock_service
from app.services import preview_service, safe_save_service, temp_verification_service, vigente_service
from app.utils.editable_columns import SINGLE_EDITABLE_LOGICAL_NAMES

FIELD_MAP = {"lnegocio": "l_negocio"}


def _full_row(product) -> dict:
    from app.services.product_service import row_to_product  # noqa: F401 -- solo para referencia de tipo

    row: dict = {}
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
    """Copia AISLADA del XLSM real -- ninguna prueba de este archivo escribe
    jamás sobre `settings.EXCEL_PATH`.

    `PRODUCTION_ROOT`/`LEGACY_EXCEL_PATH`/`ENFORCE_PRODUCTION_PATH_GUARD` se
    neutralizan a propósito: desde el despliegue productivo (2026-08-07) el
    `.env` real los trae activos, y `production_path_guard` -- correctamente,
    fallando cerrado -- rechazaría esta copia por vivir FUERA de la carpeta
    productiva, que es justo lo que una copia aislada tiene que ser. Sin esto
    la fixture dependería del despliegue en vez del contrato que quiere probar
    (el pipeline de guardado seguro). La barrera de rutas tiene sus propias 17
    pruebas dedicadas en `test_production_path_guard.py`; aquí no se está
    debilitando nada, se está aislando. Mismo criterio que la fixture
    `copia_real` de `test_actualizar_data_service.py`.
    """
    dest = tmp_path / "origen_prueba.xlsm"
    shutil.copy2(settings.EXCEL_PATH, dest)
    return settings.model_copy(update={
        "EXCEL_PATH": dest,
        "BACKUP_DIR": tmp_path / "backups",
        "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks",
        "META_DB_PATH": tmp_path / "meta.sqlite3",
        "LOCK_EXPIRE_SECONDS": 60,
        "PRODUCTION_ROOT": None,
        "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False,
    })


def _create_preview_for_edit(isolated_settings, filas, modo="preview_edit"):
    request = AuditPreviewRequest(filas=filas, usuario="pytest")
    response = getattr(audit_service, modo)(isolated_settings, request)
    preview_id = preview_service.create_preview(isolated_settings, request, response)
    return preview_id, response


@pytest.fixture(autouse=True)
def _clean_vigente_cache():
    yield
    vigente_service.invalidate_cache()


def _one_real_edit_row(isolated_settings, modelo="241208", observaciones="Observación de prueba Etapa 5"):
    from app.services.product_service import row_to_product

    cache = excel_reader.get_bd_productos_cache(isolated_settings)
    pos = cache.index_modelo[modelo]
    product = row_to_product(cache.rows[pos], cache.column_map)
    row = _full_row(product)
    row["observaciones"] = observaciones
    return row


# --------------------------------------------------------------------------
# A. Camino feliz: dry-run (nunca reemplaza)
# --------------------------------------------------------------------------

def test_execute_dry_run_edit_llega_a_temp_verified_y_no_reemplaza(isolated_settings):
    row = _one_real_edit_row(isolated_settings)
    preview_id, response = _create_preview_for_edit(isolated_settings, [row])
    assert response.resumen.puede_guardarse is True

    result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True, allow_replace=False)

    assert result.status == "REPLACE_DISABLED"
    assert result.success is True
    assert result.backup_created is True
    assert result.temporary_created is True
    assert result.temporary_verified is True
    assert result.replacement_performed is False
    assert result.original_modified is False
    estados = [t.estado for t in result.transitions]
    assert estados == [
        "PREVIEW_CREATED", "PREVIEW_VALID", "WAITING_FOR_LOCK", "LOCK_ACQUIRED",
        "BACKUP_CREATED", "TEMP_CREATED", "XML_WRITTEN", "TEMP_VERIFIED", "REPLACE_DISABLED",
    ]
    # El origen (la copia aislada) NUNCA se modificó -- solo se generaron backup/temp.
    backup_hash = integrity_service.compute_sha256(result.data["backup_path"])
    assert integrity_service.compute_sha256(isolated_settings.EXCEL_PATH) == backup_hash


# --------------------------------------------------------------------------
# B. Reemplazo real + rollback -- SIEMPRE sobre la copia aislada (fixture)
# --------------------------------------------------------------------------

def test_execute_reemplazo_real_sobre_fixture_completa(isolated_settings):
    row = _one_real_edit_row(isolated_settings, observaciones="Valor final tras reemplazo real de prueba")
    preview_id, _ = _create_preview_for_edit(isolated_settings, [row])

    settings_con_escritura = isolated_settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True})
    original_hash = integrity_service.compute_sha256(settings_con_escritura.EXCEL_PATH)

    result = safe_save_service.execute(
        settings_con_escritura, preview_id, source_path=settings_con_escritura.EXCEL_PATH, user="pytest",
        dry_run=False, allow_replace=True,
    )

    assert result.status == "COMPLETED"
    assert result.replacement_performed is True
    assert result.original_modified is True
    assert integrity_service.compute_sha256(settings_con_escritura.EXCEL_PATH) != original_hash
    # El respaldo conserva el contenido ANTERIOR intacto.
    backup_path = result.data["backup_path"]
    assert integrity_service.compute_sha256(backup_path) == original_hash


def test_el_guardado_no_bloquea_la_base_auxiliar_mientras_escribe(isolated_settings, monkeypatch):
    """2026-10-31: una sola transacción para todo el guardado dejó al equipo sin poder escribir en la base
    auxiliar durante horas. Mientras corre el escritor, otra conexión tiene que poder escribir al instante."""
    import sqlite3

    row = _one_real_edit_row(isolated_settings)
    preview_id, _ = _create_preview_for_edit(isolated_settings, [row])
    escribir = safe_save_service.write_plan_batch

    def escribir_y_probar(*args, **kwargs):
        otra = sqlite3.connect(isolated_settings.META_DB_PATH, timeout=0.1)
        try:
            otra.execute("BEGIN IMMEDIATE")  # pide el candado de escritura: falla si alguien lo tiene
            otra.rollback()
        finally:
            otra.close()
        return escribir(*args, **kwargs)

    monkeypatch.setattr(safe_save_service, "write_plan_batch", escribir_y_probar)
    result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH,
                                       user="pytest", dry_run=True, allow_replace=False)
    assert result.status == "REPLACE_DISABLED", result.errors


def test_rollback_si_la_verificacion_posterior_al_reemplazo_falla(isolated_settings, monkeypatch):
    row = _one_real_edit_row(isolated_settings, observaciones="No debería sobrevivir -- prueba de rollback")
    preview_id, _ = _create_preview_for_edit(isolated_settings, [row])
    settings_con_escritura = isolated_settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True})
    original_bytes = settings_con_escritura.EXCEL_PATH.read_bytes()

    # OJO: `safe_save_service.replace_service` es el MISMO objeto módulo que
    # cualquier otro `import app.services.replace_service` -- si la función
    # de reemplazo llamara de nuevo a `safe_save_service.replace_service.atomic_replace`
    # DESPUÉS de parchearlo, se llamaría a sí misma (recursión infinita). Se
    # guarda la referencia ORIGINAL antes de parchear para evitarlo.
    original_atomic_replace = safe_save_service.replace_service.atomic_replace

    def _fake_atomic_replace(*, temp_path, destination, expected_destination_hash, expected_temp_hash=None):
        result = original_atomic_replace(
            temp_path=temp_path, destination=destination, expected_destination_hash=expected_destination_hash,
            expected_temp_hash=expected_temp_hash,
        )
        destination.write_bytes(destination.read_bytes() + b"CORRUPCION_SIMULADA")  # dana el destino DESPUES del reemplazo
        return result

    monkeypatch.setattr(safe_save_service.replace_service, "atomic_replace", _fake_atomic_replace)

    result = safe_save_service.execute(
        settings_con_escritura, preview_id, source_path=settings_con_escritura.EXCEL_PATH, user="pytest",
        dry_run=False, allow_replace=True,
    )

    assert result.status == "ROLLED_BACK"
    assert result.rollback_performed is True
    assert settings_con_escritura.EXCEL_PATH.read_bytes() == original_bytes  # restaurado exactamente


# --------------------------------------------------------------------------
# D. Fallos inyectados en fases específicas
# --------------------------------------------------------------------------

def test_preview_expirado_aborta_antes_del_lock(isolated_settings):
    row = _one_real_edit_row(isolated_settings)
    settings_expira_ya = isolated_settings.model_copy(update={"PREVIEW_EXPIRE_MINUTES": -1})
    preview_id, _ = _create_preview_for_edit(settings_expira_ya, [row])

    result = safe_save_service.execute(settings_expira_ya, preview_id, source_path=settings_expira_ya.EXCEL_PATH, user="pytest", dry_run=True)

    assert result.status == "PREVIEW_EXPIRED"
    assert result.backup_created is False
    assert result.temporary_created is False


def test_lock_ya_tomado_por_otra_operacion_aborta(isolated_settings):
    row = _one_real_edit_row(isolated_settings)
    preview_id, _ = _create_preview_for_edit(isolated_settings, [row])

    lock_service.acquire(isolated_settings.LOCK_DIR, isolated_settings.EXCEL_PATH, operation_id="otra_operacion_en_curso", user="otro")
    try:
        result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True)
        assert result.status == "FAILED"
        assert "bloqueado" in result.errors[0].lower() or "otra_operacion_en_curso" in result.errors[0]
        assert result.backup_created is False
    finally:
        lock_service.release(isolated_settings.LOCK_DIR, isolated_settings.EXCEL_PATH, "otra_operacion_en_curso")


def test_cambio_externo_del_origen_durante_la_operacion_aborta(isolated_settings, monkeypatch):
    """Simula OneDrive/Excel tocando el archivo justo después del respaldo
    (incidente documentado en ESTADO_PROYECTO.md sección H) -- debe abortar
    con CONCURRENT_SOURCE_CHANGE, sin reemplazar nada, conservando el backup
    como evidencia."""
    row = _one_real_edit_row(isolated_settings)
    preview_id, _ = _create_preview_for_edit(isolated_settings, [row])

    original_create_backup = safe_save_service.backup_service.create_backup  # ver nota de recursión arriba

    def _fake_create_backup(source, backup_dir):
        result = original_create_backup(source, backup_dir)
        source.write_bytes(source.read_bytes() + b"\x00")  # "otro proceso" tocó el archivo
        return result

    monkeypatch.setattr(safe_save_service.backup_service, "create_backup", _fake_create_backup)

    result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True)

    assert result.status == "CONCURRENT_SOURCE_CHANGE"
    assert result.backup_created is True  # se conserva como evidencia
    assert result.temporary_created is False
    assert result.replacement_performed is False


def test_verificacion_de_temporal_fallida_impide_reemplazo(isolated_settings, monkeypatch):
    row = _one_real_edit_row(isolated_settings)
    preview_id, _ = _create_preview_for_edit(isolated_settings, [row])

    fake_result = temp_verification_service.TempVerificationResult(passed=False, critical_differences=["simulado: componente crítico alterado"])
    monkeypatch.setattr(safe_save_service.temp_verification_service, "verify_temp", lambda **kwargs: fake_result)

    result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True)

    assert result.status == "TEMP_VERIFICATION_FAILED"
    assert result.temporary_verified is False
    assert result.replacement_performed is False
    assert "simulado" in result.errors[0]


def test_preview_sin_cambios_aplicables_es_validation_failed(isolated_settings):
    """Editar sin cambiar nada real (fila idéntica) -> SIN_CAMBIOS -> ningún
    cambio aplicable -> VALIDATION_FAILED (no FAILED genérico)."""
    row = _one_real_edit_row(isolated_settings)
    row["observaciones"] = _one_real_edit_row(isolated_settings, observaciones="__marcador__")["observaciones"]
    from app.services.product_service import row_to_product
    cache = excel_reader.get_bd_productos_cache(isolated_settings)
    pos = cache.index_modelo["241208"]
    product = row_to_product(cache.rows[pos], cache.column_map)
    row_sin_cambios = _full_row(product)  # idéntico al existente

    preview_id, response = _create_preview_for_edit(isolated_settings, [row_sin_cambios])
    assert response.detalle[0].clasificacion == "SIN_CAMBIOS"

    result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True)
    assert result.status == "VALIDATION_FAILED"
    assert result.backup_created is True  # ocurre después del respaldo, se conserva como evidencia


# --------------------------------------------------------------------------
# Integración: ADD con un Modelo real de ZK ausente de BD_PRODUCTOS
# --------------------------------------------------------------------------

def test_integracion_add_modelo_real_presente_en_zk_ausente_en_bd(isolated_settings):
    cache_bd = excel_reader.get_bd_productos_cache(isolated_settings)
    zk_cache = vigente_service.get_zk_cache(isolated_settings)
    candidato = next((cod for cod in zk_cache.index_codigo if cod not in cache_bd.index_modelo), None)
    if candidato is None:
        pytest.skip("No se encontró ningún CODIGO de ZK ausente en BD_PRODUCTOS en esta corrida de datos.")

    fila_nueva = {
        "modelo": candidato, "sku": "999999-PYTEST", "descripcion": "Producto de prueba ADD Etapa 5",
        "marca": "MARCA_PRUEBA", "lnegocio": "OTROS", "aplicacion": "Prueba", "campo1": "Campo", "valor1": "Valor",
    }
    preview_id, response = _create_preview_for_edit(isolated_settings, [fila_nueva], modo="preview_add")
    assert response.detalle[0].clasificacion == "NUEVO"
    assert response.detalle[0].puede_guardarse is True

    result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True)
    assert result.status == "REPLACE_DISABLED"
    assert result.temporary_verified is True


# --------------------------------------------------------------------------
# H. Resultado incierto (fase de endurecimiento SMB, 2026-08-06, sección 5)
# --------------------------------------------------------------------------

def test_fallo_de_os_replace_marca_incierto_y_bloquea_nuevos_commits(isolated_settings):
    """Simula una desconexión justo en os.replace() (WinError 5 real
    observado sobre SMB en esta fase) -- debe marcarse
    UNCERTAIN_REQUIRES_RECONCILIATION (nunca ROLLED_BACK/FAILED normal), con
    rollback defensivo intentado, y debe bloquear cualquier commit nuevo
    sobre el mismo EXCEL_PATH hasta una reconciliación explícita."""
    row = _one_real_edit_row(isolated_settings, observaciones="No debería sobrevivir -- prueba de resultado incierto")
    preview_id, _ = _create_preview_for_edit(isolated_settings, [row])
    settings_con_escritura = isolated_settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True})
    original_bytes = settings_con_escritura.EXCEL_PATH.read_bytes()

    def _boom(*_a, **_kw):
        raise safe_save_service.replace_service.ReplaceUncertainError(
            "simulado: desconexión de red durante os.replace() sobre SMB"
        )

    monkeypatch_target = safe_save_service.replace_service.atomic_replace
    safe_save_service.replace_service.atomic_replace = _boom
    try:
        result = safe_save_service.execute(
            settings_con_escritura, preview_id, source_path=settings_con_escritura.EXCEL_PATH, user="pytest",
            dry_run=False, allow_replace=True,
        )
    finally:
        safe_save_service.replace_service.atomic_replace = monkeypatch_target

    assert result.status == "UNCERTAIN_REQUIRES_RECONCILIATION"
    # Rollback defensivo: como atomic_replace nunca devolvió éxito, el
    # archivo real nunca se tocó -- el rollback restaura desde un respaldo
    # idéntico al original, así que el resultado observable es "sin cambios".
    assert settings_con_escritura.EXCEL_PATH.read_bytes() == original_bytes

    # Notificaciones (fase 2026-09-04): un resultado incierto debe crear una
    # notificación in-app apuntando al centro de conciliación.
    with history_db.session(settings_con_escritura.META_DB_PATH) as conn:
        notis = conn.execute(
            "SELECT * FROM notifications WHERE tipo = 'RECONCILIACION_PENDIENTE' ORDER BY creado_at DESC"
        ).fetchall()
    assert notis and notis[0]["enlace"] == "/administracion/conciliacion"

    # Un intento de commit NUEVO sobre el MISMO EXCEL_PATH debe bloquearse.
    row2 = _one_real_edit_row(isolated_settings, observaciones="Segundo intento -- debe bloquearse")
    preview_id2, _ = _create_preview_for_edit(settings_con_escritura, [row2])
    result2 = safe_save_service.execute(
        settings_con_escritura, preview_id2, source_path=settings_con_escritura.EXCEL_PATH, user="pytest",
        dry_run=True, allow_replace=False,
    )
    assert result2.status == "BLOCKED_PENDING_RECONCILIATION"
    assert result2.backup_created is False  # bloqueado ANTES de tocar nada

    # prepare() también debe bloquearse igual.
    preview_id3, _ = _create_preview_for_edit(settings_con_escritura, [row2])
    result3 = safe_save_service.prepare(settings_con_escritura, preview_id3, source_path=settings_con_escritura.EXCEL_PATH, user="pytest")
    assert result3.status == "BLOCKED_PENDING_RECONCILIATION"


def test_mark_reconciled_desbloquea_nuevos_commits(isolated_settings):
    settings = isolated_settings
    safe_save_service.mark_reconciled(
        settings, settings.EXCEL_PATH, resolved_by="pytest_admin",
        note="Verificado manualmente: el archivo real no se tocó, hash confirmado igual al esperado.",
    )
    assert safe_save_service.check_pending_reconciliation(settings, settings.EXCEL_PATH) is None

    # Simula el bloqueo real y luego la reconciliación que lo levanta.
    row = _one_real_edit_row(settings, observaciones="Genera bloqueo para luego reconciliar")
    preview_id, _ = _create_preview_for_edit(settings, [row])
    settings_con_escritura = settings.model_copy(update={"WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True})

    def _boom(*_a, **_kw):
        raise safe_save_service.replace_service.ReplaceUncertainError("simulado")

    original = safe_save_service.replace_service.atomic_replace
    safe_save_service.replace_service.atomic_replace = _boom
    try:
        result = safe_save_service.execute(
            settings_con_escritura, preview_id, source_path=settings_con_escritura.EXCEL_PATH, user="pytest",
            dry_run=False, allow_replace=True,
        )
    finally:
        safe_save_service.replace_service.atomic_replace = original
    assert result.status == "UNCERTAIN_REQUIRES_RECONCILIATION"
    assert safe_save_service.check_pending_reconciliation(settings, settings.EXCEL_PATH) is not None

    safe_save_service.mark_reconciled(
        settings, settings.EXCEL_PATH, resolved_by="pytest_admin",
        note="Confirmado manualmente tras la corrida de prueba: hash del archivo verificado, sin cambios reales.",
    )
    assert safe_save_service.check_pending_reconciliation(settings, settings.EXCEL_PATH) is None

    # Un nuevo commit normal ahora debe proceder sin bloquearse.
    row2 = _one_real_edit_row(settings, observaciones="Tras reconciliar, este commit sí debe proceder")
    preview_id2, _ = _create_preview_for_edit(settings_con_escritura, [row2])
    result2 = safe_save_service.execute(
        settings_con_escritura, preview_id2, source_path=settings_con_escritura.EXCEL_PATH, user="pytest",
        dry_run=True, allow_replace=False,
    )
    assert result2.status == "REPLACE_DISABLED"  # llegó al final normal del dry-run, no bloqueado


# --------------------------------------------------------------------------
# Lote de 10 registros
# --------------------------------------------------------------------------

def test_integracion_lote_de_10_registros(isolated_settings):
    cache = excel_reader.get_bd_productos_cache(isolated_settings)
    from app.services.product_service import row_to_product
    modelos = list(cache.index_modelo.keys())[:10]
    filas = []
    for modelo in modelos:
        pos = cache.index_modelo[modelo]
        product = row_to_product(cache.rows[pos], cache.column_map)
        row = _full_row(product)
        row["observaciones"] = f"Lote de prueba Etapa 5 -- {modelo}"
        filas.append(row)

    preview_id, response = _create_preview_for_edit(isolated_settings, filas)
    assert response.resumen.total_recibidos == 10
    assert response.resumen.puede_guardarse is True

    result = safe_save_service.execute(isolated_settings, preview_id, source_path=isolated_settings.EXCEL_PATH, user="pytest", dry_run=True)
    assert result.status == "REPLACE_DISABLED"
    assert result.temporary_verified is True
