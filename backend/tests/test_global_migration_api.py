"""API de la migración global CJ/CK/CL.

Lo que se comprueba aquí es la SUPERFICIE: que exija administrador, que no
acepte rutas, que no exponga rutas ni hashes completos y -- sobre todo -- que
NO exista ningún camino para reemplazar producción en esta fase. Las reglas y
la escritura las cubre `test_global_migration_service.py`.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import global_calculated_columns_migration_service as gm
from tests.conftest_global_migration import FilaSintetica, build_xlsm, build_zk


@pytest.fixture
def migration_client(tmp_path):
    """Cliente con administrador simulado y Settings AISLADOS: Excel/ZK
    sintéticos y base auxiliar en tmp_path -- nunca los archivos reales ni
    `data/bd_mejorada_meta.sqlite3`."""
    filas = [
        FilaSintetica(modelo="A-1", sku="S1", n_orden=1),
        FilaSintetica(modelo="A-2", sku="S2", n_orden=2,
                       caracs={1: "acc", 3: "peso", 4: "empaque"}),
        FilaSintetica(modelo="A-3", sku="S3", n_orden=3, l_negocio="MERCHANDISING"),
    ]
    origen = build_xlsm(tmp_path / "origen.xlsm", filas)
    zk = build_zk(tmp_path / "zk.xlsx", [("A-1", "VIGENTE"), ("A-2", "VIGENTE"), ("A-3", "DESCONTINUADO")])
    aislado = Settings(
        EXCEL_PATH=origen, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        PROJECT_ROOT=tmp_path, REPORT_DIR=tmp_path / "reports", LOCK_DIR=tmp_path / "locks",
        EXCEL_CACHE_TTL_SECONDS=0, SESSION_SECRET="pytest", AUTH_ENABLED=True,
    )
    previos = {
        get_settings: fastapi_app.dependency_overrides.get(get_settings),
        get_current_user: fastapi_app.dependency_overrides.get(get_current_user),
        verify_device: fastapi_app.dependency_overrides.get(verify_device),
    }
    fastapi_app.dependency_overrides[get_settings] = lambda: aislado
    fastapi_app.dependency_overrides[get_current_user] = lambda: {
        "username": "test-admin", "role": "ADMINISTRADOR",
    }
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    tc = TestClient(fastapi_app, base_url="http://127.0.0.1")
    yield tc, aislado, origen, zk
    tc.close()
    for dep, previo in previos.items():
        if previo is not None:
            fastapi_app.dependency_overrides[dep] = previo
        else:
            fastapi_app.dependency_overrides.pop(dep, None)


def _auditar(tc) -> dict:
    r = tc.post("/api/admin/global-migration/audit", json={"motivo": "prueba"})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_listar_arranca_vacio_y_declara_que_no_hay_commit_productivo(migration_client):
    tc, *_ = migration_client
    data = tc.get("/api/admin/global-migration").json()["data"]
    assert data["operaciones"] == []
    assert data["commit_productivo_disponible"] is False
    assert data["version_reglas"] == gm.RULES_VERSION
    assert len(data["version_codigo"]) == 12


def test_la_auditoria_deja_la_operacion_lista_para_planificar(migration_client):
    tc, *_ = migration_client
    data = _auditar(tc)
    assert data["estado"] == "PLAN_CREATED"
    assert data["modo"] == gm.OPERATION_MODE
    assert data["produccion_modificada"] is False
    assert data["commit_productivo_disponible"] is False
    assert data["listo_para_validacion_manual"] is False
    assert data["resumen"]["total_productos"] == 3
    assert data["resumen"]["filas_bloqueadas"] == 0
    assert [e["estado"] for e in data["eventos"]] == [
        "AUDIT_STARTED", "AUDIT_COMPLETED", "PLAN_CREATED",
    ]


def test_la_respuesta_no_expone_rutas_ni_hashes_completos(migration_client):
    tc, _, origen, _ = migration_client
    data = _auditar(tc)
    crudo = tc.get(f"/api/admin/global-migration/{data['operation_id']}").text
    assert str(origen) not in crudo
    assert str(origen.parent) not in crudo
    assert data["archivo_origen"] == origen.name
    # El hash viaja abreviado y marcado, nunca los 64 caracteres.
    assert data["hash_origen_corto"].endswith("…")
    assert len(data["hash_origen_corto"]) == 13


def test_las_filas_se_pueden_filtrar_y_paginar(migration_client):
    tc, *_ = migration_client
    op = _auditar(tc)["operation_id"]
    todos = tc.get(f"/api/admin/global-migration/{op}/rows").json()["data"]
    assert todos["total"] == 3 and len(todos["filas"]) == 3

    # A-1 ya está migrada y coincide; A-2 tiene AVANCE pendiente y A-3 tiene
    # VIGENTE desactualizado respecto de ZK.
    cambian = tc.get(f"/api/admin/global-migration/{op}/rows?filtro=cambiaran").json()["data"]
    assert cambian["total"] == 2
    assert {f["modelo"] for f in cambian["filas"]} == {"A-2", "A-3"}

    coinciden = tc.get(f"/api/admin/global-migration/{op}/rows?filtro=coinciden").json()["data"]
    assert [f["modelo"] for f in coinciden["filas"]] == ["A-1"]

    bloqueados = tc.get(f"/api/admin/global-migration/{op}/rows?filtro=bloqueados").json()["data"]
    assert bloqueados["total"] == 0

    pagina = tc.get(f"/api/admin/global-migration/{op}/rows?por_pagina=2&pagina=2").json()["data"]
    assert pagina["pagina"] == 2 and len(pagina["filas"]) == 1

    busqueda = tc.get(f"/api/admin/global-migration/{op}/rows?busqueda=A-2").json()["data"]
    assert busqueda["total"] == 1 and busqueda["filas"][0]["modelo"] == "A-2"


def test_un_filtro_desconocido_se_rechaza(migration_client):
    tc, *_ = migration_client
    op = _auditar(tc)["operation_id"]
    r = tc.get(f"/api/admin/global-migration/{op}/rows?filtro=../../etc")
    assert r.status_code >= 400
    assert "etc" not in r.text or "Filtro no reconocido" in r.text


def test_solo_se_sirven_reportes_de_la_lista_blanca(migration_client):
    tc, *_ = migration_client
    op = _auditar(tc)["operation_id"]
    ok = tc.get(f"/api/admin/global-migration/{op}/report/audit_summary.json")
    assert ok.status_code == 200 and ok.json()["data"]["total_productos"] == 3
    for nombre in ("../../../.env", "..%2F..%2F.env", "secretos.json"):
        r = tc.get(f"/api/admin/global-migration/{op}/report/{nombre}")
        assert r.status_code >= 400, nombre


def test_la_candidata_queda_lista_para_validacion_y_no_toca_produccion(migration_client):
    tc, settings, origen, zk = migration_client
    from app.services import integrity_service

    antes = integrity_service.compute_sha256(origen), integrity_service.compute_sha256(zk)
    op = _auditar(tc)["operation_id"]
    r = tc.post(f"/api/admin/global-migration/{op}/candidate")
    assert r.status_code == 200, r.text
    data = r.json()["data"]

    assert data["estado"] == "READY_FOR_MANUAL_VALIDATION"
    assert data["listo_para_validacion_manual"] is True
    assert data["produccion_modificada"] is False
    assert data["commit_productivo_disponible"] is False
    assert data["verificacion"]["passed"] is True
    assert data["verificacion"]["comparacion_celdas"]["total_celdas_distintas_fuera_del_rango"] == 0
    assert data["archivo_candidato"].startswith("GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_")
    assert (integrity_service.compute_sha256(origen), integrity_service.compute_sha256(zk)) == antes

    estados = [e["estado"] for e in data["eventos"]]
    assert estados[-4:] == [
        "TEMP_CREATED", "VALUES_WRITTEN", "TEMP_VERIFIED", "READY_FOR_MANUAL_VALIDATION",
    ]


def test_no_existe_ningun_endpoint_que_reemplace_produccion(migration_client):
    """La garantía de esta fase no es una bandera apagada: es que la ruta no
    existe. Si alguien agrega un endpoint de commit, esta prueba falla."""
    tc, *_ = migration_client
    # Se lee del esquema OpenAPI, no de `app.routes`: esta versión de FastAPI
    # envuelve los routers incluidos y sus rutas no aparecen en el primer nivel.
    # El esquema es además lo que de verdad queda EXPUESTO.
    rutas = {
        p for p in fastapi_app.openapi()["paths"]
        if p.startswith("/api/admin/global-migration")
    }
    assert rutas == {
        "/api/admin/global-migration",
        "/api/admin/global-migration/audit",
        "/api/admin/global-migration/{operation_id}",
        "/api/admin/global-migration/{operation_id}/rows",
        "/api/admin/global-migration/{operation_id}/report/{nombre}",
        "/api/admin/global-migration/{operation_id}/candidate",
    }
    prohibidas = ("commit", "replace", "reemplazar", "aprobar", "forzar", "publicar")
    assert not [r for r in rutas for p in prohibidas if p in r]


def test_no_se_puede_generar_una_candidata_dos_veces_desde_la_misma_operacion(migration_client):
    tc, *_ = migration_client
    op = _auditar(tc)["operation_id"]
    assert tc.post(f"/api/admin/global-migration/{op}/candidate").status_code == 200
    segunda = tc.post(f"/api/admin/global-migration/{op}/candidate")
    assert segunda.status_code >= 400
    assert "READY_FOR_MANUAL_VALIDATION" in segunda.text


def test_una_conciliacion_pendiente_bloquea_la_candidata_pero_no_la_auditoria(migration_client):
    tc, settings, origen, _ = migration_client
    from datetime import datetime

    from app.services import history_db

    op = _auditar(tc)["operation_id"]  # auditar SÍ se permite
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_operation(
            conn, operation_id="incidente", usuario="x", modo="EDIT", inicio=ahora,
            estado="UNCERTAIN_REQUIRES_RECONCILIATION", source_path=str(origen),
        )
    otra = _auditar(tc)
    assert otra["estado"] == "PLAN_CREATED"
    assert otra["bloqueos"] and "conciliación" in otra["bloqueos"][0]

    r = tc.post(f"/api/admin/global-migration/{otra['operation_id']}/candidate")
    assert r.status_code >= 400
    assert "conciliación" in r.text


def test_una_operacion_inexistente_responde_error_sin_traza(migration_client):
    tc, *_ = migration_client
    r = tc.get("/api/admin/global-migration/no-existe")
    assert r.status_code >= 400
    assert "Traceback" not in r.text and "File \"" not in r.text


def test_sin_sesion_no_se_puede_auditar(real_client):
    r = real_client.post("/api/admin/global-migration/audit", json={})
    assert r.status_code in (401, 403)
