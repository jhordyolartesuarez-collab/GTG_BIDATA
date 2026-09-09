"""Contrato HTTP del Centro de conciliación (secciones 20 y 22 del encargo).

Se comprueba lo que la API PROMETE, no cómo lo calcula (eso es
test_reconciliation_service.py): que exige administrador, que no expone rutas
ni trazas, que no acepta rutas en la petición y que no existe ninguna vía de
forzado.
"""
from __future__ import annotations

import pytest

BASE = "/api/admin/reconciliation"


def test_pending_responde_sin_rutas_del_servidor(client, settings):
    r = client.get(f"{BASE}/pending")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["archivo_alias"] == settings.EXCEL_PATH.name
    assert str(settings.EXCEL_PATH.parent) not in r.text
    assert "WinError" not in r.text and "Traceback" not in r.text


def test_operacion_inexistente_da_404_sin_traza(client):
    r = client.get(f"{BASE}/no-existe-esta-operacion")
    assert r.status_code == 404
    assert r.json()["errors"][0]["codigo"] == "CONCILIACION_NO_ENCONTRADA"
    assert "Traceback" not in r.text


def test_resolve_exige_la_palabra_conciliar(client):
    r = client.post(f"{BASE}/cualquiera/resolve", json={
        "token": "x", "confirmacion": "ok", "motivo": "un motivo suficientemente largo",
        "accion": "CERRAR_COMO_NO_APLICADA", "clasificacion_vista": "NOT_APPLIED_SOURCE_INTACT",
    })
    assert r.status_code == 400
    assert "CONCILIAR" in r.json()["errors"][0]["mensaje"]


def test_resolve_exige_motivo_de_al_menos_diez_caracteres(client):
    r = client.post(f"{BASE}/cualquiera/resolve", json={
        "token": "x", "confirmacion": "CONCILIAR", "motivo": "corto",
        "accion": "CERRAR_COMO_NO_APLICADA", "clasificacion_vista": "NOT_APPLIED_SOURCE_INTACT",
    })
    assert r.status_code == 422


def test_resolve_rechaza_una_accion_inventada(client):
    r = client.post(f"{BASE}/cualquiera/resolve", json={
        "token": "x", "confirmacion": "CONCILIAR", "motivo": "motivo suficientemente largo",
        "accion": "FORZAR", "clasificacion_vista": "NOT_APPLIED_SOURCE_INTACT",
    })
    assert r.status_code == 422, "el modelo solo admite las cuatro acciones declaradas"


def test_reauthenticate_exige_contrasena(client):
    assert client.post(f"{BASE}/cualquiera/reauthenticate", json={}).status_code == 422


def test_ningun_endpoint_acepta_una_ruta(client):
    """Sección 20: el archivo siempre es el configurado en el servidor. Un
    campo extra con una ruta debe ignorarse, nunca usarse como destino."""
    r = client.post(f"{BASE}/cualquiera/reauthenticate", json={
        "password": "x", "source_path": "C:\\otra\\ruta.xlsm", "destino": "\\\\servidor\\legacy.xlsm",
    })
    # 400 (contraseña incorrecta) es la respuesta correcta: la ruta se ignoró.
    assert r.status_code in (400, 404)
    assert "otra\\ruta" not in r.text


def test_los_modelos_no_declaran_campos_de_ruta_ni_hashes_completos():
    """Se comprueba sobre los modelos y no sobre el OpenAPI porque estos
    endpoints no declaran `response_model` (envuelven todo en
    `success_response`), así que sus esquemas no llegan a `components`."""
    from app.models.reconciliation import FileEvidence, PendingOperationCard, ReconciliationDiagnosis

    prohibidos = ("path", "ruta", "source_path", "backup_path", "temp_path", "hash_sha256", "token")
    for modelo in (ReconciliationDiagnosis, FileEvidence, PendingOperationCard):
        campos = set(modelo.model_fields)
        assert not (campos & set(prohibidos)), f"{modelo.__name__} expone campos prohibidos"
    assert "hash_corto" in FileEvidence.model_fields
    assert "alias" in FileEvidence.model_fields


def test_no_existe_ningun_endpoint_de_forzado(client):
    spec = client.get("/openapi.json").json()
    prohibidas = ("force", "forzar", "ignorar", "ignore", "unlock", "desbloquear", "kill")
    assert not [p for p in spec["paths"] if any(t in p.lower() for t in prohibidas)]


@pytest.mark.parametrize("metodo, ruta, cuerpo", [
    ("get", f"{BASE}/pending", None),
    ("get", f"{BASE}/algo", None),
    ("post", f"{BASE}/algo/diagnose", {}),
    ("post", f"{BASE}/algo/reauthenticate", {"password": "x"}),
    ("post", f"{BASE}/algo/resolve", {
        "token": "x", "confirmacion": "CONCILIAR", "motivo": "motivo suficientemente largo",
        "accion": "CERRAR_COMO_NO_APLICADA", "clasificacion_vista": "NOT_APPLIED_SOURCE_INTACT",
    }),
])
def test_todo_el_centro_exige_sesion(real_client, metodo, ruta, cuerpo):
    """`real_client` (conftest) retira las sobreescrituras de autenticación de
    la fixture `client`, que es de ámbito de sesión y si no dejaría pasar a un
    administrador simulado -- la prueba pasaría sin comprobar nada."""
    r = getattr(real_client, metodo)(ruta, **({"json": cuerpo} if cuerpo is not None else {}))
    assert r.status_code in (401, 403)
    assert r.json()["errors"][0]["codigo"] in (
        "NO_AUTENTICADO", "SESION_EXPIRADA", "ACCESO_DENEGADO", "DISPOSITIVO_NO_AUTORIZADO",
    )
