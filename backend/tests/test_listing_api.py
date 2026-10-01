"""Categoría D (Etapa 6): listado paginado/filtrado de productos, contra
BD_PRODUCTOS real (7,571 productos, cifras ya confirmadas en Etapas 1-2)."""
from __future__ import annotations


def test_listado_pagina_por_defecto(client, total_productos):
    r = client.get("/api/products?page=1&page_size=10")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total_items"] == total_productos
    assert len(data["items"]) == 10
    assert data["page"] == 1
    assert data["page_size"] == 10


def test_listado_paginacion_avanza_sin_solapar(client):
    p1 = client.get("/api/products?page=1&page_size=20").json()["data"]["items"]
    p2 = client.get("/api/products?page=2&page_size=20").json()["data"]["items"]
    modelos_p1 = {i["modelo"] for i in p1}
    modelos_p2 = {i["modelo"] for i in p2}
    assert modelos_p1.isdisjoint(modelos_p2)


def test_listado_page_size_maximo_500(client):
    """page_size está validado a nivel de esquema (Query(..., le=500)) -- un
    valor mayor se rechaza explícitamente con 422, no se recorta en silencio."""
    r = client.get("/api/products?page=1&page_size=10000")
    assert r.status_code == 422
    assert r.json()["success"] is False

    r = client.get("/api/products?page=1&page_size=500")
    assert r.status_code == 200
    assert r.json()["data"]["page_size"] == 500


def test_listado_filtro_por_linea_negocio(client):
    r = client.get("/api/products?l_negocio=AUTOPARTES&page_size=50")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total_items"] > 0
    assert all(i["l_negocio"] == "AUTOPARTES" for i in data["items"])


def test_listado_filtro_con_errores_campo_valor(client):
    """La auditoría de Etapa 1 confirmó 26 Campo-sin-Valor + 1 Valor-sin-Campo
    -- un subconjunto pequeño y no vacío de productos con error bloqueante."""
    r = client.get("/api/products?con_errores=true&page_size=500")
    assert r.status_code == 200
    data = r.json()["data"]
    assert 0 < data["total_items"] < 100
    assert all(i["tiene_errores_campo_valor"] is True for i in data["items"])


def test_listado_busqueda_de_texto_por_modelo(client):
    r = client.get("/api/products?q=241208")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total_items"] >= 1
    assert any(i["modelo"] == "241208" for i in data["items"])


def test_listado_filtro_marca_inexistente_da_cero_resultados(client):
    r = client.get("/api/products?marca=MARCA-QUE-NO-EXISTE-XYZ")
    assert r.status_code == 200
    assert r.json()["data"]["total_items"] == 0
    assert r.json()["data"]["items"] == []


def test_facets_devuelve_opciones_no_vacias(client):
    r = client.get("/api/products/facets")
    assert r.status_code == 200
    data = r.json()["data"]
    assert len(data["marcas"]) > 0
    assert len(data["lineas_negocio"]) > 0
    assert "AUTOPARTES" in data["lineas_negocio"]


def test_listado_orden_por_modelo_es_ascendente(client):
    r = client.get("/api/products?orden=modelo&page_size=50")
    modelos = [i["modelo"] for i in r.json()["data"]["items"]]
    assert modelos == sorted(modelos)


# ---------------------------------------------------------------------------
# `q_campo`: acota `q` al campo elegido en el selector Modelo/SKU de la
# pantalla de búsqueda (fase "buscar productos", 2026-08-13). Sin el
# parámetro el comportamiento anterior queda intacto.
# ---------------------------------------------------------------------------

def test_q_campo_modelo_solo_busca_en_modelo(client):
    """El SKU 10006 pertenece al Modelo 241208. Acotando a `modelo`, buscar el
    SKU no debe devolver ese producto: es la prueba de que el filtro se acotó
    de verdad y no siguió mirando los tres campos."""
    sin_acotar = client.get("/api/products?q=10006").json()["data"]
    assert any(i["sku"] == "10006" for i in sin_acotar["items"])

    acotado = client.get("/api/products?q=10006&q_campo=modelo").json()["data"]
    assert all(i["sku"] != "10006" or "10006" in i["modelo"] for i in acotado["items"])


def test_q_campo_sku_encuentra_por_sku(client):
    r = client.get("/api/products?q=10006&q_campo=sku")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total_items"] >= 1
    assert all("10006" in i["sku"] for i in data["items"])


def test_q_campo_modelo_encuentra_por_modelo(client):
    r = client.get("/api/products?q=241208&q_campo=modelo")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total_items"] >= 1
    assert all("241208" in i["modelo"] for i in data["items"])


def test_q_campo_no_busca_en_descripcion(client):
    """Sin acotar, `q` mira también la Descripción; acotado a `modelo` no.
    Se usa una palabra que existe en descripciones pero no en ningún Modelo."""
    sin_acotar = client.get("/api/products?q=AMOLADORA").json()["data"]
    assert sin_acotar["total_items"] > 0

    acotado = client.get("/api/products?q=AMOLADORA&q_campo=modelo").json()["data"]
    assert acotado["total_items"] == 0


def test_q_campo_auto_encuentra_por_modelo_o_sku_sin_mirar_la_descripcion(client):
    """Automático: el mismo texto vale como Modelo o como SKU, sin que el usuario
    elija, y nunca mira la Descripción."""
    por_sku = client.get("/api/products?q=10006&q_campo=auto").json()["data"]
    assert any(i["sku"] == "10006" for i in por_sku["items"])
    por_modelo = client.get("/api/products?q=241208&q_campo=auto").json()["data"]
    assert any(i["modelo"] == "241208" for i in por_modelo["items"])
    assert client.get("/api/products?q=AMOLADORA&q_campo=auto").json()["data"]["total_items"] == 0


def test_q_campo_auto_pone_primero_la_coincidencia_exacta(client):
    items = client.get("/api/products?q=10006&q_campo=auto&page_size=500").json()["data"]["items"]
    exactos = [i for i in items if i["sku"] == "10006" or i["modelo"] == "10006"]
    assert exactos and items[: len(exactos)] == exactos


def test_q_campo_valor_invalido_se_rechaza(client):
    """Está tipado como Literal en la ruta: un valor fuera del conjunto es un
    422 explícito, nunca un filtro silenciosamente ignorado."""
    r = client.get("/api/products?q=241208&q_campo=descripcion")
    assert r.status_code == 422
    assert r.json()["success"] is False


def test_q_campo_ausente_conserva_el_comportamiento_anterior(client):
    """Regresión: sin `q_campo`, `q` sigue buscando en Modelo+SKU+Descripción."""
    por_sku = client.get("/api/products?q=10006").json()["data"]
    por_modelo = client.get("/api/products?q=241208").json()["data"]
    assert por_sku["total_items"] >= 1
    assert por_modelo["total_items"] >= 1
