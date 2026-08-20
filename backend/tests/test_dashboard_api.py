"""Endpoint consolidado /api/dashboard/complete (fase UX remota 2026-08-06):
una sola respuesta en vez de las 4-5 llamadas paralelas que el dashboard
disparaba antes (ver docs/DASHBOARD_REMOTE_OPTIMIZATION.md)."""
from __future__ import annotations


def test_complete_requiere_sesion(real_client):
    r = real_client.get("/api/dashboard/complete")
    assert r.status_code == 401


def test_complete_estructura(client, total_productos):
    r = client.get("/api/dashboard/complete")
    assert r.status_code == 200
    data = r.json()["data"]
    assert set(data.keys()) == {"summary", "por_marca", "por_familia", "por_subfamilia", "por_linea_negocio", "metadata"}
    assert data["summary"]["total_productos"] == total_productos
    assert data["metadata"]["calc_ms"] >= 0
    assert isinstance(data["metadata"]["cached"], bool)


def test_complete_coincide_con_endpoints_individuales(client):
    complete = client.get("/api/dashboard/complete").json()["data"]
    summary = client.get("/api/dashboard/summary").json()["data"]
    marca = client.get("/api/dashboard/by-brand").json()["data"]
    familia = client.get("/api/dashboard/by-family").json()["data"]
    subfamilia = client.get("/api/dashboard/by-subfamily").json()["data"]
    linea = client.get("/api/dashboard/by-business-line").json()["data"]

    assert complete["summary"] == summary
    assert complete["por_marca"] == marca
    assert complete["por_familia"] == familia
    assert complete["por_subfamilia"] == subfamilia
    assert complete["por_linea_negocio"] == linea


def test_complete_segunda_llamada_usa_cache_de_proceso(client):
    r1 = client.get("/api/dashboard/complete").json()["data"]
    r2 = client.get("/api/dashboard/complete").json()["data"]
    assert r2["metadata"]["cached"] is True
    assert r1["metadata"]["xlsm_fingerprint"] == r2["metadata"]["xlsm_fingerprint"]
    assert r1["summary"] == r2["summary"]


def test_complete_refresh_fuerza_recalculo(client):
    r = client.get("/api/dashboard/complete?refresh=true").json()["data"]
    assert r["metadata"]["cached"] is False


def test_complete_no_expone_rutas_ni_hash_completo(client, settings):
    r = client.get("/api/dashboard/complete")
    payload_text = r.text

    hash_completo_xlsm = "8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10"
    assert hash_completo_xlsm not in payload_text
    assert str(settings.EXCEL_PATH) not in payload_text
    assert str(settings.ZK_PATH) not in payload_text
    assert str(settings.PROJECT_ROOT) not in payload_text

    data = r.json()["data"]["metadata"]
    # huella corta, nunca el hash SHA-256 completo (64 hex) del archivo real
    assert len(data["xlsm_fingerprint"]) == 12
    assert len(data["zk_fingerprint"]) == 12


def test_endpoints_individuales_se_conservan_por_compatibilidad(client):
    for path in (
        "/api/dashboard/summary",
        "/api/dashboard/by-brand",
        "/api/dashboard/by-family",
        "/api/dashboard/by-subfamily",
        "/api/dashboard/by-business-line",
    ):
        assert client.get(path).status_code == 200


# ---------------------------------------------------------------------------
# GET /api/dashboard/campo-valor-detalle (fase 2026-08-13)
# ---------------------------------------------------------------------------

def test_campo_valor_detalle_estructura(client):
    r = client.get("/api/dashboard/campo-valor-detalle")
    assert r.status_code == 200
    data = r.json()["data"]
    assert set(data.keys()) == {
        "total_productos_afectados", "total_incidencias", "por_tipo", "productos", "tipo_filtrado",
    }
    assert data["total_incidencias"] >= data["total_productos_afectados"]


def test_campo_valor_detalle_coincide_con_la_tarjeta(client):
    resumen = client.get("/api/dashboard/complete").json()["data"]["summary"]
    detalle = client.get("/api/dashboard/campo-valor-detalle").json()["data"]
    assert detalle["total_productos_afectados"] == resumen["productos_con_errores_campo_valor"]
    assert detalle["total_incidencias"] == resumen["total_incidencias_campo_valor"]


def test_campo_valor_detalle_filtra_por_tipo(client):
    completo = client.get("/api/dashboard/campo-valor-detalle").json()["data"]
    tipo = next(iter(completo["por_tipo"]))
    r = client.get(f"/api/dashboard/campo-valor-detalle?tipo={tipo}")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["tipo_filtrado"] == tipo
    for p in data["productos"]:
        assert any(i["tipo"] == tipo for i in p["incidencias"])


def test_campo_valor_detalle_requiere_sesion(real_client):
    assert real_client.get("/api/dashboard/campo-valor-detalle").status_code == 401


# ---------------------------------------------------------------------------
# Rutas legacy derivadas del resultado canónico (2026-08-20)
#
# Ya no calculan nada: derivan del mismo resultado cacheado que `/complete`.
# Estas pruebas fijan el contrato HTTP que no puede cambiar por ello.
# ---------------------------------------------------------------------------

_LEGACY = {
    "/api/dashboard/summary": "summary",
    "/api/dashboard/by-brand": "por_marca",
    "/api/dashboard/by-family": "por_familia",
    "/api/dashboard/by-subfamily": "por_subfamilia",
    "/api/dashboard/by-business-line": "por_linea_negocio",
}


def test_cada_legacy_equivale_a_su_seccion_de_complete(client):
    complete = client.get("/api/dashboard/complete").json()["data"]
    for ruta, clave in _LEGACY.items():
        r = client.get(ruta)
        assert r.status_code == 200, ruta
        cuerpo = r.json()
        assert cuerpo["success"] is True, ruta
        assert cuerpo["data"] == complete[clave], ruta


def test_los_legacy_devuelven_lista_salvo_summary(client):
    for ruta, clave in _LEGACY.items():
        data = client.get(ruta).json()["data"]
        if clave == "summary":
            assert isinstance(data, dict)
            assert data["productos_completos"] + data["productos_pendientes"] == data["total_productos"]
        else:
            assert isinstance(data, list) and data, ruta
            for g in data:
                assert set(g.keys()) == {
                    "nombre", "total", "completos", "pendientes",
                    "porcentaje_completo", "porcentaje_pendiente",
                }, ruta
                assert g["completos"] + g["pendientes"] == g["total"], ruta
            totales = [g["total"] for g in data]
            assert totales == sorted(totales, reverse=True), ruta


def test_los_legacy_estan_marcados_deprecated_en_el_esquema():
    """El marcado es el mecanismo real de FastAPI (`deprecated=True`), visible
    en el esquema OpenAPI. No cambia el comportamiento ni rompe consumidores:
    las rutas siguen respondiendo 200."""
    from app.main import app

    paths = app.openapi()["paths"]
    for ruta in _LEGACY:
        assert ruta in paths, ruta
        assert paths[ruta]["get"].get("deprecated") is True, ruta

    for vigente in ("/api/dashboard/complete", "/api/dashboard/campo-valor-detalle"):
        assert vigente in paths, vigente
        assert paths[vigente]["get"].get("deprecated", False) is False, vigente


def test_los_legacy_siguen_exigiendo_sesion(real_client):
    for ruta in _LEGACY:
        assert real_client.get(ruta).status_code == 401, ruta


def test_by_subfamily_no_agranda_la_respuesta_de_complete(client):
    """Pedir subfamilias no puede cambiar la forma ni el tamaño de `/complete`."""
    antes = client.get("/api/dashboard/complete")
    client.get("/api/dashboard/by-subfamily")
    despues = client.get("/api/dashboard/complete")

    assert set(antes.json()["data"].keys()) == set(despues.json()["data"].keys())
    assert antes.json()["data"]["por_subfamilia"] == despues.json()["data"]["por_subfamilia"]


def test_complete_no_incluye_el_detalle_campo_valor(client):
    """El detalle viaja solo en su propia ruta: `/complete` no engorda con él."""
    data = client.get("/api/dashboard/complete").json()["data"]
    assert "detalle" not in data
    assert "campo_valor_detalle" not in data
    assert set(data.keys()) == {
        "summary", "por_marca", "por_familia", "por_subfamilia", "por_linea_negocio", "metadata",
    }
