"""API del bridge Selenium de Copilot (fase 2B). Nunca Copilot real -- usa
el mismo `FakeCopilotDriver` de `test_copilot_bridge_service.py` inyectado
vía monkeypatch de `copilot_bridge_service._crear_driver`. La lógica de
negocio ya la cubre esa suite; esta solo verifica el contrato HTTP (rutas,
administrador exigido, forma de la respuesta).
"""
from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.services import copilot_bridge_service as bridge
from app.services import history_db, togroup_prompt_templates
from tests.test_copilot_bridge_service import FICHA_VALIDA, FakeCopilotDriver
from tests.test_zk_consulta_service import build_zk


def _reset_bridge_workers() -> None:
    """Los `_WorkerState` (fase de paralelización) son estado de PROCESO real
    -- se resetean entre pruebas para que no se contaminen entre sí, para
    TODOS los workers (no solo el 0, algunas pruebas de coordinador usan
    varios)."""
    for st in bridge._workers.values():
        if st.driver_lock.locked():
            st.driver_lock.release()
    bridge._workers.clear()


@pytest.fixture(autouse=True)
def _reset_bridge_globals():
    _reset_bridge_workers()
    yield
    _reset_bridge_workers()


@pytest.fixture
def copilot_client(tmp_path):
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"sintetico")
    zk = tmp_path / "zk.xlsx"
    build_zk(zk, total_zk_rows=[], sistemas_rows=[])
    aislado = Settings(
        EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest", COPILOT_CHROME_PROFILE_DIR=tmp_path / "perfil-copilot",
        COPILOT_POLL_INTERVAL_SECONDS=0.01, COPILOT_STABLE_SECONDS=0.0,
        LOCK_DIR=tmp_path / "locks",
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
    yield tc, aislado
    tc.close()
    for dep, previo in previos.items():
        if previo is not None:
            fastapi_app.dependency_overrides[dep] = previo
        else:
            fastapi_app.dependency_overrides.pop(dep, None)


def _preparar_item(settings, batch_id, codigo, modelo, estado="ESPERANDO_COPILOT"):
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        if history_db.get_togroup_batch(conn, batch_id) is None:
            history_db.create_togroup_batch(
                conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
                workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
            )
        history_db.insert_togroup_batch_items(conn, batch_id, [{
            "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": estado,
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, prompt_preparado=1, prompt_version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA, preparado_en=ahora,
            fuentes_json='{"modelo": "%s", "sku_ingresado": null, "descripcion": "d", "especificaciones": ["Spec A"], '
                         '"medida": "10x10", "peso": "1kg", '
                         '"imagen": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                         '"manual": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                         '"observaciones": []}' % modelo,
            medida="10x10cm", peso="1.5kg", actualizado_at=ahora,
        )


def _esperar(timeout: float = 3.0) -> None:
    import time
    fin = time.monotonic() + timeout
    while bridge._estado(0).driver_lock.locked() and time.monotonic() < fin:
        time.sleep(0.01)
    assert not bridge._estado(0).driver_lock.locked()


def test_status_exige_administrador(copilot_client):
    tc, _ = copilot_client
    fastapi_app.dependency_overrides[get_current_user] = lambda: None
    r = tc.get("/api/admin/copilot/status")
    assert r.status_code == 401


def test_status_reporta_no_configurado(copilot_client):
    tc, settings = copilot_client
    settings.COPILOT_CHROME_PROFILE_DIR = None
    r = tc.get("/api/admin/copilot/status")
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["configurado"] is False
    assert body["ejecucion_activa"] is False


def test_profile_open_y_close(copilot_client, monkeypatch):
    tc, settings = copilot_client
    fake = FakeCopilotDriver()
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    r = tc.post("/api/admin/copilot/profile/open")
    assert r.status_code == 200
    assert r.json()["data"]["navegador_abierto"] is True

    r2 = tc.post("/api/admin/copilot/profile/close")
    assert r2.status_code == 200
    assert r2.json()["data"]["navegador_abierto"] is False
    assert fake.cerrado is True


def test_profile_close_sin_navegador_abierto_da_409(copilot_client):
    tc, _ = copilot_client
    r = tc.post("/api/admin/copilot/profile/close")
    assert r.status_code == 409
    assert r.json()["errors"][0]["codigo"] == "TOGROUP_COPILOT_NAVEGADOR_NO_ABIERTO"


def test_copilot_start_lote_o_item_inexistente_da_404(copilot_client):
    tc, _ = copilot_client
    r = tc.post("/api/admin/togroup-pipeline/batches/no-existe/items/TAC0501/copilot/start")
    assert r.status_code == 404


def test_copilot_start_feliz_marca_listo(copilot_client, monkeypatch):
    tc, settings = copilot_client
    _preparar_item(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    r = tc.post("/api/admin/togroup-pipeline/batches/b1/items/TAC0501/copilot/start")
    assert r.status_code == 200
    _esperar()

    r2 = tc.get("/api/admin/togroup-pipeline/batches/b1")
    item = r2.json()["data"]["items"][0]
    assert item["estado"] == "LISTO"
    assert item["medida"] == "10x10cm"


def test_copilot_encolar_feliz_habilita_sin_disparar(copilot_client, monkeypatch):
    tc, settings = copilot_client
    _preparar_item(settings, "b1", "A1", "A1")
    _preparar_item(settings, "b1", "A2", "A2")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    r = tc.post(
        "/api/admin/togroup-pipeline/batches/b1/copilot/encolar",
        json={"codigos_ingresados": ["A1", "A2"]},
    )
    assert r.status_code == 200
    resultados = {row["codigo_ingresado"]: row for row in r.json()["data"]["resultados"]}
    assert resultados["A1"]["encolado"] is True
    assert resultados["A2"]["encolado"] is True
    assert not fake.enviados  # nada se disparó todavía

    r2 = tc.get("/api/admin/togroup-pipeline/batches/b1")
    for item in r2.json()["data"]["items"]:
        assert item["copilot_queue_enabled"] is True
        assert item["estado"] == "ESPERANDO_COPILOT"


def test_copilot_encolar_lote_inexistente_da_404(copilot_client):
    tc, _ = copilot_client
    r = tc.post(
        "/api/admin/togroup-pipeline/batches/no-existe/copilot/encolar",
        json={"codigos_ingresados": ["A1"]},
    )
    assert r.status_code == 404


def test_copilot_encolar_lista_vacia_es_422(copilot_client):
    tc, _ = copilot_client
    r = tc.post(
        "/api/admin/togroup-pipeline/batches/b1/copilot/encolar",
        json={"codigos_ingresados": []},
    )
    assert r.status_code == 422


def test_copilot_start_item_ya_activo_da_409(copilot_client, monkeypatch):
    tc, settings = copilot_client
    _preparar_item(settings, "b1", "TAC0501", "TAC0501")
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: FakeCopilotDriver(respuestas=[FICHA_VALIDA]))
    assert bridge._estado(0).driver_lock.acquire(blocking=False)
    try:
        r = tc.post("/api/admin/togroup-pipeline/batches/b1/items/TAC0501/copilot/start")
        assert r.status_code == 409
        assert r.json()["errors"][0]["codigo"] == "TOGROUP_COPILOT_OCUPADO"
    finally:
        bridge._estado(0).driver_lock.release()


def test_audit_answer_feliz(copilot_client, monkeypatch):
    """Fase 2B.1: `audit-answer` guarda y responde YA (LISTA_PARA_REANUDAR),
    nunca ejecuta Selenium dentro del request -- se confirma que el estado
    inmediato ya es ese, y que el trabajo real de Selenium recién ocurre
    cuando algo (el coordinador, acá invocado directamente igual que lo
    haría el coordinador en su próximo tick) llama a
    `procesar_siguiente_de_cola`."""
    tc, settings = copilot_client
    _preparar_item(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=["AUDITORIA: ¿110V o 220V?"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    tc.post("/api/admin/togroup-pipeline/batches/b1/items/TAC0501/copilot/start")
    _esperar()

    # Escenario "coordinador encendido": el hilo sin coordinador no interviene.
    monkeypatch.setattr(bridge, "reanudar_respondidas_sin_coordinador", lambda s: None)
    fake.respuestas.append(FICHA_VALIDA)
    r = tc.post(
        "/api/admin/togroup-pipeline/batches/b1/audit-answer",
        json={"modelo": "TAC0501", "respuesta": "220V"},
    )
    assert r.status_code == 200
    item = r.json()["data"]["items"][0]
    assert item["estado"] == "LISTA_PARA_REANUDAR"
    assert item["auditorias"][0]["respuesta"] == "220V"

    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar()
    assert tomo_algo is True

    r2 = tc.get("/api/admin/togroup-pipeline/batches/b1")
    item = r2.json()["data"]["items"][0]
    assert item["estado"] == "LISTO"
    assert item["auditorias"][0]["respuesta"] == "220V"


def test_audit_answer_modelo_equivocado_da_409(copilot_client, monkeypatch):
    tc, settings = copilot_client
    _preparar_item(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=["AUDITORIA: ¿110V o 220V?"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    tc.post("/api/admin/togroup-pipeline/batches/b1/items/TAC0501/copilot/start")
    _esperar()

    r = tc.post(
        "/api/admin/togroup-pipeline/batches/b1/audit-answer",
        json={"modelo": "OTRO", "respuesta": "220V"},
    )
    assert r.status_code == 404  # ningún item de ese modelo en el lote


def test_audit_answer_respuesta_vacia_es_422(copilot_client):
    tc, settings = copilot_client
    _preparar_item(settings, "b1", "TAC0501", "TAC0501")
    r = tc.post(
        "/api/admin/togroup-pipeline/batches/b1/audit-answer",
        json={"modelo": "TAC0501", "respuesta": ""},
    )
    assert r.status_code == 422  # min_length=1 del modelo Pydantic


def test_audit_answer_con_candado_interproceso_ocupado_da_409(copilot_client, monkeypatch):
    """Fase 2C.1, sección 8: el mismo mapping ya existente para
    `TogroupCopilotOcupadoError` (409, `TOGROUP_COPILOT_OCUPADO`) cubre
    también el candado interproceso -- no hizo falta un mapping nuevo. 409 es
    un código de error HTTP: ningún cliente (fetch/axios) puede confundirlo
    con un 2xx exitoso."""
    from app.core import copilot_process_lock

    tc, settings = copilot_client
    _preparar_item(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=["AUDITORIA: ¿110V o 220V?"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    tc.post("/api/admin/togroup-pipeline/batches/b1/items/TAC0501/copilot/start")
    _esperar()
    item_antes = tc.get("/api/admin/togroup-pipeline/batches/b1").json()["data"]["items"][0]

    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        r = tc.post(
            "/api/admin/togroup-pipeline/batches/b1/audit-answer",
            json={"modelo": "TAC0501", "respuesta": "220V"},
        )

    assert r.status_code == 409
    cuerpo = r.json()
    assert cuerpo["errors"][0]["codigo"] == "TOGROUP_COPILOT_OCUPADO"
    # El mensaje no debe filtrar rutas del servidor, tokens ni texto de excepción crudo.
    assert "Traceback" not in cuerpo["errors"][0]["mensaje"]
    item_despues = tc.get("/api/admin/togroup-pipeline/batches/b1").json()["data"]["items"][0]
    assert item_despues == item_antes  # ninguna mutación
