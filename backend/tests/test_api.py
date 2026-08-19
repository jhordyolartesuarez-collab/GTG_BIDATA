"""Pruebas de integración de la API completa vía TestClient (in-process,
sin levantar un puerto real). Verifica también la restricción de solo lectura
a nivel de esquema OpenAPI (sección 5 del encargo)."""
from __future__ import annotations

import pytest


def test_health_endpoint(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["data"]["estado"] == "ok"
    assert body["data"]["modo"] == "solo_lectura"


def test_metadata_workbook_endpoint(client, total_productos):
    r = client.get("/api/metadata/workbook")
    body = r.json()
    assert body["data"]["cantidad_productos"] == total_productos
    assert body["data"]["hoja_maestra"] == "BD_PRODUCTOS"


def test_by_model_encontrado(client):
    r = client.get("/api/products/by-model/241208")
    assert r.status_code == 200
    assert r.json()["data"]["encontrado"] is True


def test_by_model_no_encontrado_no_es_error_http(client):
    """Buscar y no encontrar es un resultado válido (200), no un 404 --
    el 404 se reserva para operar sobre un recurso que debe existir."""
    r = client.get("/api/products/by-model/NOEXISTE-XYZ-999")
    assert r.status_code == 200
    assert r.json()["data"]["encontrado"] is False


def test_by_model_path_param_con_barra_no_soportado(client):
    """Limitación documentada: Starlette decodifica '%2F' antes de resolver
    la ruta, por lo que un Modelo con '/' nunca llega al handler vía la ruta
    de path -- produce el 404 genérico de ASGI (sin el envoltorio
    success/data/errors de la app), no el 200 con encontrado=False que da
    una búsqueda normal. Confirma por qué existe `/by-model` por query."""
    r = client.get("/api/products/by-model/8100B-S%2F24")
    assert r.status_code == 404
    assert "success" not in r.json()


def test_by_model_query_encuentra_modelo_con_barra(client):
    """Caso real de la corrección: Modelo '8100B-S/24' (SKU 24928, TILER,
    fila 4743 de BD_PRODUCTOS) -- confirmado en la sesión de la corrección
    con una consulta de solo lectura directa a la caché real."""
    r = client.get("/api/products/by-model", params={"modelo": "8100B-S/24"})
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["encontrado"] is True
    assert str(body["producto"]["modelo"]) == "8100B-S/24"
    assert str(body["producto"]["sku"]) == "24928"
    assert body["producto"]["marca"] == "TILER"


def test_by_model_query_equivalente_a_path_param_sin_caracteres_reservados(client):
    r_query = client.get("/api/products/by-model", params={"modelo": "241208"})
    r_path = client.get("/api/products/by-model/241208")
    assert r_query.json()["data"] == r_path.json()["data"]


def test_by_model_query_falta_parametro(client):
    r = client.get("/api/products/by-model")
    assert r.status_code == 422


def test_by_model_query_vacio(client):
    r = client.get("/api/products/by-model", params={"modelo": ""})
    assert r.status_code == 422


def test_by_model_query_sin_sesion_es_401(real_client):
    r = real_client.get("/api/products/by-model", params={"modelo": "241208"})
    assert r.status_code == 401


def test_by_model_query_no_expone_ruta_local_en_no_encontrado(client):
    r = client.get("/api/products/by-model", params={"modelo": "NOEXISTE-XYZ-999"})
    assert r.status_code == 200
    texto = r.text
    assert "C:\\" not in texto
    assert "BD_MEJORADA" not in texto


@pytest.mark.parametrize(
    "modelo",
    [
        "8100B-S/24",  # barra real (caso de la corrección)
        "MODELO CON ESPACIOS",
        "MODELO+PLUS",
        "MODELO#HASH",
        "MODELO?QUERY",
        "MODELO%PERCENT",
        "MODELO&AMP",
        "MODELO(PAREN)",
        "MODELO-GUION",
        "MODELO_GUION_BAJO",
        "MODELO-ÑÁÉÍÓÚ",
        "241208",  # numérico puro, ya cubierto arriba pero incluido por completitud
        "007",  # ceros iniciales
    ],
)
def test_by_model_query_tolera_caracteres_reservados_sin_error_500(client, modelo):
    """No se afirma que estos Modelos ficticios existan (solo '8100B-S/24' y
    '241208' son reales) -- lo que se prueba es que ningún carácter reservado
    provoca un error 500 ni rompe el parseo de la query string; el resultado
    esperado para los ficticios es 200 con encontrado=False."""
    r = client.get("/api/products/by-model", params={"modelo": modelo})
    assert r.status_code == 200
    assert r.json()["success"] is True


def test_validation_not_found_es_404_en_espanol(client):
    r = client.get("/api/products/NOEXISTE-XYZ-999/validation")
    assert r.status_code == 404
    body = r.json()
    assert body["success"] is False
    assert body["errors"][0]["codigo"] == "PRODUCTO_NO_ENCONTRADO"
    assert "no se encontr" in body["errors"][0]["mensaje"].lower()


def test_search_bulk_sin_datos_es_422(client):
    r = client.post("/api/products/search-bulk", json={})
    assert r.status_code == 422
    assert r.json()["success"] is False


def test_search_bulk_texto_pegado(client):
    r = client.post("/api/products/search-bulk", json={"texto_pegado": "241208\n10006", "tipo": "auto"})
    assert r.status_code == 200
    assert r.json()["data"]["total_recibido"] == 2


def test_dashboard_summary_endpoint(client, total_productos):
    r = client.get("/api/dashboard/summary")
    assert r.json()["data"]["total_productos"] == total_productos


def test_dashboard_by_business_line_endpoint(client):
    r = client.get("/api/dashboard/by-business-line")
    nombres = {g["nombre"] for g in r.json()["data"]}
    assert "AUTOPARTES" in nombres


def test_openapi_docs_disponible(client):
    assert client.get("/docs").status_code == 200
    spec = client.get("/openapi.json").json()
    assert "/api/products/search-bulk" in spec["paths"]


def test_no_existen_endpoints_de_escritura(client):
    spec = client.get("/openapi.json").json()
    metodos_prohibidos = {"put", "patch", "delete"}
    for path, operaciones in spec["paths"].items():
        encontrados = metodos_prohibidos & set(operaciones.keys())
        assert not encontrados, f"{path} expone métodos de escritura no permitidos en esta etapa: {encontrados}"


def test_solo_los_post_no_destructivos_conocidos_existen(client):
    """Actualizado en la Etapa 3: los 3 endpoints de auditoría previa
    (preview-edit/add/hybrid) son POST legítimos (búsqueda/validación en
    memoria, sin persistencia) -- ver test_audit_api.py para la verificación
    detallada de que ninguno modifica el Excel.

    Actualizado en la Etapa 5: 3 POST nuevos del guardado seguro --
    /api/save/prepare (se detiene antes de escribir mientras WRITE_ENABLED
    sea false, ver test_save_api.py), /api/save/dry-run (solo trabaja sobre
    una copia aislada de configuración, nunca el original) y
    /api/save/commit (siempre responde 503 WRITE_DISABLED, no ejecuta nada).

    Actualizado en la Etapa 6: 3 POST nuevos de autenticación real --
    /api/auth/login, /api/auth/logout, /api/auth/change-password. Ninguno
    toca el Excel; los tres operan exclusivamente sobre la base auxiliar
    SQLite de usuarios/sesiones (ver test_auth_api.py). También
    /api/audit/parse-tsv -- solo diagnóstico de encabezados en memoria
    (reutiliza tsv_parser_service, Etapa 3), no persiste preview ni modifica
    nada.

    Actualizado en ACTUALIZAR DATA (2026-08-07): 2 POST nuevos.
    /api/actualizar-data/analizar solo LEE BD_PRODUCTOS y ZK y devuelve la
    comparación (es POST, no GET, porque es una operación cara y con efecto de
    caché de servidor, no una consulta idempotente barata); no escribe en
    ningún archivo -- verificado por
    test_actualizar_data_api.py::test_analizar_devuelve_resumen_fingerprints_y_no_escribe.
    /api/actualizar-data/preview crea un preview INMUTABLE reutilizando
    exactamente el mismo camino que /api/audit/preview-edit (solo persiste en
    la base auxiliar SQLite, nunca en el Excel). No existe ningún endpoint de
    escritura propio de ACTUALIZAR DATA: el dry-run y el commit siguen siendo
    los de /api/save, para no crear un segundo pipeline de escritura.

    Actualizado en el primer despliegue productivo (2026-08-07): 1 POST nuevo,
    /api/save/reconciliar -- cierre ADMINISTRATIVO de una operación que quedó
    en UNCERTAIN_REQUIRES_RECONCILIATION; no modifica ningún Excel, solo agrega
    una entrada de historial que desbloquea nuevos commits. En esa misma fase
    /api/save/commit dejó de responder 503 incondicionalmente y quedó conectado
    al pipeline real, pero SIGUE protegido por el doble candado de
    configuración (WRITE_ENABLED + ALLOW_ORIGINAL_REPLACEMENT), ambos en false
    por defecto -- ver test_save_api.py::test_commit_503_si_los_interruptores_estan_en_false."""
    spec = client.get("/openapi.json").json()
    posts = {path for path, ops in spec["paths"].items() if "post" in ops}
    assert posts == {
        "/api/products/search-bulk",
        "/api/audit/preview-edit",
        "/api/audit/preview-add",
        "/api/audit/preview-hybrid",
        "/api/audit/parse-tsv",
        "/api/actualizar-data/analizar",
        "/api/actualizar-data/preview",
        "/api/save/prepare",
        "/api/save/dry-run",
        "/api/save/commit",
        "/api/save/reconciliar",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/change-password",
    }
