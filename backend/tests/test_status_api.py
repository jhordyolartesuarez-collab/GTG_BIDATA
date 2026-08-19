"""Categoría E (Etapa 6): estado técnico administrativo. Confirma que nunca
expone hash completo ni ruta absoluta completa (sección 29/10 del encargo),
y que refleja fielmente WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT/commit."""
from __future__ import annotations


def test_status_technical_requiere_sesion(real_client):
    r = real_client.get("/api/status/technical")
    assert r.status_code == 401


def test_status_technical_estructura_y_valores(client, settings):
    r = client.get("/api/status/technical")
    assert r.status_code == 200
    data = r.json()["data"]

    # El endpoint debe REPORTAR el estado real de los interruptores, sea cual
    # sea: desde el despliegue productivo (2026-08-07) pueden estar en true.
    # Lo que se garantiza es que el valor expuesto coincide con la configuración
    # -- que es justamente para lo que sirve esta pantalla.
    assert data["write_enabled"] is settings.WRITE_ENABLED
    assert data["allow_original_replacement"] is settings.ALLOW_ORIGINAL_REPLACEMENT
    assert data["dry_run"] is settings.DRY_RUN
    # `commit_habilitado` y `modo_solo_lectura` son derivados del doble candado:
    # deben ser coherentes con él, no valores fijos.
    esperado_commit = settings.WRITE_ENABLED and settings.ALLOW_ORIGINAL_REPLACEMENT
    assert data["commit_habilitado"] is esperado_commit
    assert data["modo_solo_lectura"] is not esperado_commit
    assert data["excel_principal"]["disponible"] is True
    assert data["excel_zk"]["disponible"] is True


def test_status_technical_nunca_expone_hash_completo_ni_ruta_absoluta(client, settings):
    r = client.get("/api/status/technical")
    data = r.json()["data"]
    payload_text = str(data)

    # El hash se calcula, no se fija: desde el primer commit real (2026-08-07)
    # el archivo administrado cambia de contenido de forma legítima, y una
    # constante quedaría obsoleta sin detectar nada nuevo.
    import hashlib

    hash_completo_xlsm = hashlib.sha256(settings.EXCEL_PATH.read_bytes()).hexdigest().upper()
    assert hash_completo_xlsm not in payload_text
    assert str(settings.EXCEL_PATH) not in payload_text
    assert str(settings.PROJECT_ROOT) not in payload_text

    assert data["excel_principal"]["nombre_archivo"] == "Información de datos técnicos.xlsm"
    assert data["excel_principal"]["hash_prefijo"].endswith("...")
    assert len(data["excel_principal"]["hash_prefijo"]) < 20


def test_production_readiness_requiere_sesion(real_client):
    r = real_client.get("/api/status/production-readiness")
    assert r.status_code == 401


def test_production_readiness_estructura_y_nunca_bloqueado_con_settings_reales(client, settings):
    r = client.get("/api/status/production-readiness")
    assert r.status_code == 200
    data = r.json()["data"]

    # Nunca BLOQUEADO con la configuración real; el nivel exacto depende de los
    # interruptores de escritura, que pueden estar habilitados en producción.
    assert data["nivel"] in (
        "LISTO_PARA_SOLO_LECTURA",
        "LISTO_PARA_DRY_RUN",
        "LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO",
    ), data.get("resumen")
    assert isinstance(data["checks"], list) and len(data["checks"]) > 10
    for c in data["checks"]:
        assert set(c.keys()) == {"nombre", "ok", "critico", "detalle"}
    # Nunca escribe ni modifica el Excel real al consultarse por HTTP: se
    # compara el hash ANTES y DESPUÉS de la llamada, no contra una constante
    # (el archivo administrado cambia de forma legítima con cada commit real).
    import hashlib

    antes = hashlib.sha256(settings.EXCEL_PATH.read_bytes()).hexdigest().upper()
    client.get("/api/status/production-readiness")
    assert hashlib.sha256(settings.EXCEL_PATH.read_bytes()).hexdigest().upper() == antes
