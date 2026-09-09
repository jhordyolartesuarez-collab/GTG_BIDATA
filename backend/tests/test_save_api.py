"""Categoría I (Etapa 5): endpoints /api/save/* vía TestClient. Verifica
explícitamente que ningún hash real cambia y que `commit` respeta el doble
candado de configuración (secciones 22 y 29 del encargo).

Desde el primer despliegue productivo (2026-08-07) el `.env` real puede tener
la escritura HABILITADA, así que las pruebas que necesitan el estado bloqueado
lo fuerzan con la fixture `client_bloqueado` en vez de depender del despliegue
-- `/api/save/dry-run` exige `WRITE_ENABLED=false` por diseño, y las pruebas de
"commit rechazado" deben ejercitar precisamente ese camino.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.services import excel_reader
from app.services.product_service import row_to_product
from app.utils.editable_columns import SINGLE_EDITABLE_LOGICAL_NAMES
from tests.conftest import EXCEL_ESPERADOS_EN_LA_RAIZ

FIELD_MAP = {"lnegocio": "l_negocio"}


@pytest.fixture
def client_bloqueado(client, settings):
    """Cliente con el doble candado FORZADO en false, independientemente de
    cómo esté el `.env` real. Devuelve (cliente, settings bloqueados)."""
    from app.main import app

    bloqueados = settings.model_copy(update={
        "WRITE_ENABLED": False, "ALLOW_ORIGINAL_REPLACEMENT": False, "DRY_RUN": True,
    })
    previo = app.dependency_overrides.get(get_settings)
    app.dependency_overrides[get_settings] = lambda: bloqueados
    yield client, bloqueados
    app.dependency_overrides.pop(get_settings, None)
    if previo is not None:
        app.dependency_overrides[get_settings] = previo


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _full_row(product) -> dict:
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


def _preview_id_edit_241208(client, settings, texto="Prueba API Etapa 5"):
    cache = excel_reader.get_bd_productos_cache(settings)
    pos = cache.index_modelo["241208"]
    product = row_to_product(cache.rows[pos], cache.column_map)
    row = _full_row(product)
    row["observaciones"] = texto
    r = client.post("/api/audit/preview-edit", json={"filas": [row]})
    assert r.status_code == 200
    body = r.json()
    assert body["data"]["resumen"]["puede_guardarse"] is True
    return body["metadata"]["preview_id"]


def test_prepare_endpoint(client, settings):
    preview_id = _preview_id_edit_241208(client, settings, "prepare-endpoint")
    r = client.post("/api/save/prepare", json={"preview_id": preview_id, "usuario": "pytest"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["status"] in ("REPLACE_DISABLED", "READY_TO_REPLACE")
    assert data["original_modified"] is False


def test_prepare_con_preview_inexistente(client):
    r = client.post("/api/save/prepare", json={"preview_id": "no-existe-nunca", "usuario": "pytest"})
    assert r.status_code == 200  # el error es de dominio dentro del resultado, no HTTP
    data = r.json()["data"]
    assert data["status"] == "VALIDATION_FAILED"
    assert data["success"] is False


def test_dry_run_endpoint_no_toca_el_original(client_bloqueado, settings):
    client, _ = client_bloqueado
    hash_antes = _sha256(settings.EXCEL_PATH)
    hash_zk_antes = _sha256(settings.ZK_PATH)

    preview_id = _preview_id_edit_241208(client, settings, "dry-run-endpoint")
    r = client.post("/api/save/dry-run", json={"preview_id": preview_id, "usuario": "pytest"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["status"] == "REPLACE_DISABLED"
    assert data["original_modified"] is False
    assert data["replacement_performed"] is False
    assert data["temporary_verified"] is True

    assert _sha256(settings.EXCEL_PATH) == hash_antes
    assert _sha256(settings.ZK_PATH) == hash_zk_antes


def test_commit_503_si_los_interruptores_estan_en_false(client_bloqueado):
    """Desde el primer despliegue productivo (2026-08-07) `/commit` está
    conectado al pipeline real, pero el DOBLE candado de configuración sigue
    siendo la única llave: con `WRITE_ENABLED=false` o
    `ALLOW_ORIGINAL_REPLACEMENT=false` responde 503 sin tocar nada.

    Se envía un `preview_id` inexistente a propósito: el rechazo debe ocurrir
    por los interruptores, ANTES de siquiera buscar el preview.
    """
    client, _ = client_bloqueado
    r = client.post("/api/save/commit", json={"preview_id": "no-existe", "usuario": "pytest"})
    assert r.status_code == 503
    body = r.json()
    assert body["success"] is False
    assert body["errors"][0]["codigo"] == "WRITE_DISABLED"
    assert "WRITE_ENABLED" in body["errors"][0]["mensaje"]


def test_commit_exige_preview_id(client):
    r = client.post("/api/save/commit", json={})
    assert r.status_code == 422


def test_commit_no_acepta_una_ruta_destino_del_cuerpo(client_bloqueado, settings):
    """El destino siempre es `settings.EXCEL_PATH`; nada del cuerpo puede
    redirigirlo (ni al legacy, ni a ninguna otra ruta)."""
    client, _ = client_bloqueado
    hash_antes = _sha256(settings.EXCEL_PATH)
    r = client.post("/api/save/commit", json={
        "preview_id": "no-existe", "usuario": "pytest",
        "source_path": "C:\\otra\\ruta.xlsm", "destino": "\\\\servidor\\legacy.xlsm",
    })
    assert r.status_code == 503  # rechazado por los interruptores, campos extra ignorados
    assert _sha256(settings.EXCEL_PATH) == hash_antes


def test_el_cierre_sin_reautenticacion_ya_no_existe(client):
    """`/api/save/reconciliar` se retiró el 2026-08-24: desbloqueaba los
    guardados sin diagnóstico, sin verificar la contraseña, sin token de un
    solo uso y tomando el nombre del responsable del CUERPO de la petición.
    Mientras existiera, todas las barreras del Centro de conciliación eran
    opcionales -- bastaba no usar la pantalla que las aplica.

    404 o 405 según qué llegue a resolver la ruta (el catch-all del frontend de
    origen único responde 405 a un POST); lo que importa es que ya no ejecuta
    nada. Que además desapareció del contrato lo comprueba
    test_api.py::test_solo_los_post_no_destructivos_conocidos_existen."""
    r = client.post("/api/save/reconciliar", json={"usuario": "qa", "nota": "x" * 20})
    assert r.status_code in (404, 405)


def test_check_availability_no_crea_operaciones_ni_consume_preview(client, settings):
    """Sección 13: pulsar "Comprobar nuevamente" veinte veces debe dejar el
    sistema exactamente igual que no pulsarlo."""
    from app.services import history_db

    def _contar():
        with history_db.session(settings.META_DB_PATH) as conn:
            return conn.execute("SELECT COUNT(*) FROM operations").fetchone()[0]

    antes_ops, antes_hash = _contar(), _sha256(settings.EXCEL_PATH)
    for _ in range(3):
        r = client.post("/api/save/check-availability", json={})
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["archivo_alias"] == settings.EXCEL_PATH.name
        # Nunca la ruta completa, solo el nombre del archivo.
        assert str(settings.EXCEL_PATH.parent) not in r.text
    assert _contar() == antes_ops
    assert _sha256(settings.EXCEL_PATH) == antes_hash


def test_check_availability_reporta_preview_inexistente(client):
    r = client.post("/api/save/check-availability", json={"preview_id": "no-existe"})
    assert r.status_code == 200
    assert r.json()["data"]["preview_vigente"] is False


def test_dry_run_rechaza_si_app_env_no_es_dev_o_test(client):
    from app.main import app

    settings_prod = get_settings().model_copy(update={"APP_ENV": "production"})
    app.dependency_overrides[get_settings] = lambda: settings_prod
    try:
        r = client.post("/api/save/dry-run", json={"preview_id": "cualquiera", "usuario": "pytest"})
        assert r.status_code == 403
        assert r.json()["errors"][0]["codigo"] == "DRY_RUN_NO_DISPONIBLE"
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_dry_run_funciona_con_write_enabled_true(client, settings, tmp_path):
    """Regresión del candado obsoleto retirado el 2026-08-07.

    Hasta esa fecha `/dry-run` exigía `WRITE_ENABLED=false`, heredado de la
    Etapa 5 (cuando la escritura real no existía). Con el despliegue
    productivo `WRITE_ENABLED=true` es el estado normal, y ese candado dejaba
    el dry-run inutilizable justo cuando más se necesita: ensayar un cambio
    ANTES de confirmarlo. La seguridad del dry-run no viene de ese
    interruptor sino del destino aislado + `allow_replace=False`, y esta
    prueba lo demuestra: con la escritura HABILITADA el pipeline corre
    entero y aun así el original no se toca.
    """
    from app.main import app

    target = tmp_path / "dry_run_target.xlsm"
    settings_write = settings.model_copy(update={
        "WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True, "DRY_RUN_TARGET_PATH": target,
    })
    hash_antes = _sha256(settings.EXCEL_PATH)
    hash_zk_antes = _sha256(settings.ZK_PATH)

    app.dependency_overrides[get_settings] = lambda: settings_write
    try:
        preview_id = _preview_id_edit_241208(client, settings, "dry-run con escritura habilitada")
        r = client.post("/api/save/dry-run", json={"preview_id": preview_id, "usuario": "pytest"})
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["status"] == "REPLACE_DISABLED"
        assert data["replacement_performed"] is False
        assert data["original_modified"] is False
        assert data["temporary_verified"] is True
    finally:
        app.dependency_overrides.pop(get_settings, None)

    # El destino AISLADO es el que recibió el ensayo, no el archivo oficial.
    assert target.exists()
    assert _sha256(settings.EXCEL_PATH) == hash_antes
    assert _sha256(settings.ZK_PATH) == hash_zk_antes


def test_dry_run_rechaza_target_dentro_de_production_root(client, settings, tmp_path):
    """El destino del ensayo nunca puede caer dentro de la carpeta productiva."""
    from app.main import app

    production_root = tmp_path / "PRODUCCION"
    production_root.mkdir()
    settings_malo = settings.model_copy(update={
        "PRODUCTION_ROOT": production_root,
        "DRY_RUN_TARGET_PATH": production_root / "destino_indebido.xlsm",
    })
    app.dependency_overrides[get_settings] = lambda: settings_malo
    try:
        r = client.post("/api/save/dry-run", json={"preview_id": "cualquiera", "usuario": "pytest"})
        assert r.status_code == 400
        assert r.json()["errors"][0]["codigo"] == "DESTINO_DE_GUARDADO_RECHAZADO"
        assert not (production_root / "destino_indebido.xlsm").exists()
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_dry_run_rechaza_target_igual_al_legacy(client, settings, tmp_path):
    """El archivo LEGACY protegido no puede ser destino ni siquiera de un ensayo."""
    from app.main import app

    legacy = tmp_path / "legacy.xlsm"
    settings_malo = settings.model_copy(update={
        "LEGACY_EXCEL_PATH": legacy, "DRY_RUN_TARGET_PATH": legacy, "PRODUCTION_ROOT": None,
    })
    app.dependency_overrides[get_settings] = lambda: settings_malo
    try:
        r = client.post("/api/save/dry-run", json={"preview_id": "cualquiera", "usuario": "pytest"})
        assert r.status_code == 400
        assert "LEGACY" in r.json()["errors"][0]["mensaje"]
        assert not legacy.exists(), "el legacy nunca debe crearse ni tocarse"
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_dry_run_rechaza_preview_vencido(client, settings, tmp_path):
    """`PREVIEW_EXPIRE_MINUTES=0` hace que el preview nazca ya vencido: el
    pipeline debe detenerse en la validación, sin crear respaldo ni temporal."""
    from app.main import app

    settings_vencido = settings.model_copy(update={
        "PREVIEW_EXPIRE_MINUTES": 0, "DRY_RUN_TARGET_PATH": tmp_path / "target.xlsm",
    })
    app.dependency_overrides[get_settings] = lambda: settings_vencido
    try:
        preview_id = _preview_id_edit_241208(client, settings, "preview vencido")
        r = client.post("/api/save/dry-run", json={"preview_id": preview_id, "usuario": "pytest"})
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["status"] == "PREVIEW_EXPIRED"
        assert data["success"] is False
        assert data["replacement_performed"] is False
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_dry_run_rechaza_si_la_fuente_cambio_despues_del_preview(client, settings, tmp_path):
    """Huella de origen: si el XLSM cambió entre el preview y el ensayo, el
    preview deja de ser válido. Se simula apuntando `EXCEL_PATH` a una copia
    ALTERADA después de crear el preview -- así el destino aislado se refresca
    desde un contenido cuyo hash ya no coincide con el registrado."""
    from app.main import app

    preview_id = _preview_id_edit_241208(client, settings, "fuente modificada")

    alterado = tmp_path / "alterado.xlsm"
    alterado.write_bytes(settings.EXCEL_PATH.read_bytes() + b"\n<!-- byte extra que cambia el hash -->")
    settings_alterado = settings.model_copy(update={
        "EXCEL_PATH": alterado, "DRY_RUN_TARGET_PATH": tmp_path / "target.xlsm",
    })
    app.dependency_overrides[get_settings] = lambda: settings_alterado
    try:
        r = client.post("/api/save/dry-run", json={"preview_id": preview_id, "usuario": "pytest"})
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["success"] is False
        assert data["status"] in ("VALIDATION_FAILED", "SOURCE_CHANGED")
        assert data["replacement_performed"] is False
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_dry_run_sin_sesion_es_401(real_client):
    """La autenticación administrativa se evalúa antes que cualquier
    comprobación de configuración del dry-run."""
    r = real_client.post("/api/save/dry-run", json={"preview_id": "x", "usuario": "y"})
    assert r.status_code == 401


def test_dry_run_rechaza_sin_target_configurado(client_bloqueado):
    from app.main import app

    client, bloqueados = client_bloqueado
    settings_sin_target = bloqueados.model_copy(update={"DRY_RUN_TARGET_PATH": None})
    app.dependency_overrides[get_settings] = lambda: settings_sin_target
    try:
        r = client.post("/api/save/dry-run", json={"preview_id": "cualquiera", "usuario": "pytest"})
        assert r.status_code == 400
        assert r.json()["errors"][0]["codigo"] == "DESTINO_DE_GUARDADO_RECHAZADO"
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_dry_run_rechaza_target_igual_al_original(client_bloqueado, settings):
    from app.main import app

    client, bloqueados = client_bloqueado
    settings_target_original = bloqueados.model_copy(update={"DRY_RUN_TARGET_PATH": settings.EXCEL_PATH})
    app.dependency_overrides[get_settings] = lambda: settings_target_original
    try:
        r = client.post("/api/save/dry-run", json={"preview_id": "cualquiera", "usuario": "pytest"})
        assert r.status_code == 400
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_no_existen_metodos_put_patch_delete_en_save(client):
    spec = client.get("/openapi.json").json()
    for path, ops in spec["paths"].items():
        if path.startswith("/api/save"):
            assert set(ops.keys()) == {"post"}


def test_no_aparece_xlsm_nuevo_fuera_de_temp_tras_endpoints_de_save(client, settings):
    root = settings.PROJECT_ROOT
    en_raiz = {p.name for p in list(root.glob("*.xlsm")) + list(root.glob("*.xlsx"))}
    assert en_raiz == EXCEL_ESPERADOS_EN_LA_RAIZ
