"""GET /api/health/live y /api/health/ready (sección 22 del encargo de la
fase PWA) -- públicos, sin sesión, sin hash/ruta completa en el cuerpo."""
from __future__ import annotations

from app.main import docs_kwargs


def test_health_live_es_publico(real_client):
    r = real_client.get("/api/health/live")
    assert r.status_code == 200
    assert r.json()["data"]["vivo"] is True


def test_health_ready_es_publico_y_no_expone_ruta_ni_hash(real_client, settings):
    r = real_client.get("/api/health/ready")
    assert r.status_code == 200
    data = r.json()["data"]
    assert set(data) == {
        "listo", "excel_principal_disponible", "excel_zk_disponible",
        "escritura_habilitada", "cache_activa",
    }
    assert data["listo"] is True
    # Este endpoint es PÚBLICO (sin sesión) y su función es que un monitor
    # externo sepa el estado real. Debe REPORTAR el valor, no fijarlo: desde el
    # despliegue productivo (2026-08-07) la escritura puede estar habilitada.
    # Lo que sigue garantizado es que solo expone booleanos, nunca rutas ni hashes.
    assert data["escritura_habilitada"] is settings.WRITE_ENABLED
    assert all(isinstance(v, bool) for v in data.values())
    texto = r.text
    assert "C:\\" not in texto and "/home/" not in texto  # sin ruta absoluta
    assert len(texto) < 2000  # cuerpo pequeño -- indicio indirecto de que no lleva hash/ruta


def test_health_detallado_sigue_protegido(real_client):
    r = real_client.get("/api/health")
    assert r.status_code == 401


def test_health_ready_no_requiere_sesion_a_diferencia_del_detallado(real_client):
    assert real_client.get("/api/health/ready").status_code != 401
    assert real_client.get("/api/health").status_code == 401


def test_docs_kwargs_habilitado():
    assert docs_kwargs(True) == {
        "docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json",
    }


def test_docs_kwargs_deshabilitado():
    assert docs_kwargs(False) == {"docs_url": None, "redoc_url": None, "openapi_url": None}
