"""Categoría C del plan de pruebas: búsqueda. Integración sobre datos reales."""
from __future__ import annotations

from app.models.search import BulkSearchRequest
from app.services.excel_reader import get_bd_productos_cache
from app.services.search_service import buscar_masivo, buscar_por_modelo, buscar_por_sku, parse_bulk_input


def test_modelo_existente(settings):
    r = buscar_por_modelo(settings, "241208")
    assert r.encontrado is True
    assert r.tipo_coincidencia == "MODELO"


def test_sku_existente(settings):
    r = buscar_por_sku(settings, "10006")
    assert r.encontrado is True
    assert r.tipo_coincidencia == "SKU"


def test_modelo_inexistente(settings):
    r = buscar_por_modelo(settings, "NO-EXISTE-999-XYZ")
    assert r.encontrado is False


def test_sku_inexistente(settings):
    r = buscar_por_sku(settings, "999999999")
    assert r.encontrado is False


def test_mayusculas_minusculas(settings):
    r = buscar_por_modelo(settings, "aegc-8802")
    assert r.encontrado is True


def test_espacios_externos(settings):
    r = buscar_por_modelo(settings, "  241208  ")
    assert r.encontrado is True
    assert any("espacio" in a.lower() for a in r.advertencias)


def test_modelo_numerico(settings):
    r = buscar_por_modelo(settings, 241208)
    assert r.encontrado is True


def test_lista_masiva(settings):
    resp = buscar_masivo(settings, BulkSearchRequest(entradas=["241208", "10006"], tipo="auto"))
    assert resp.total_recibido == 2
    assert resp.total_encontrado == 2


def test_duplicados_en_consulta(settings):
    resp = buscar_masivo(settings, BulkSearchRequest(entradas=["241208", "241208"], tipo="modelo"))
    assert resp.total_duplicado == 1
    assert resp.resultados[1].estado == "DUPLICADO_EN_CONSULTA"


def test_modo_auto(settings):
    resp = buscar_masivo(settings, BulkSearchRequest(entradas=["241208", "10006", "NOEXISTE"], tipo="auto"))
    estados = {r.entrada_original: r.estado for r in resp.resultados}
    assert estados["241208"] == "ENCONTRADO_POR_MODELO"
    assert estados["10006"] == "ENCONTRADO_POR_SKU"
    assert estados["NOEXISTE"] == "NO_ENCONTRADO"


def test_ambiguedad_simulada(settings, monkeypatch):
    """Los datos reales no tienen ambigüedad (0 cruces Modelo/SKU, auditoría
    Etapa 1); se simula forzando el índice SKU en memoria, sin tocar el Excel."""
    import app.services.search_service as ss

    cache = get_bd_productos_cache(settings)
    modelo_key = next(iter(cache.index_modelo))
    otra_posicion = next(pos for pos in cache.index_sku.values() if pos != cache.index_modelo[modelo_key])

    class FakeCache:
        pass

    fake = FakeCache()
    fake.__dict__.update(cache.__dict__)
    fake.index_sku = dict(cache.index_sku)
    fake.index_sku[modelo_key] = otra_posicion  # ahora modelo_key coincide con Modelo Y con SKU de otro producto

    monkeypatch.setattr(ss, "get_bd_productos_cache", lambda s, force_reload=False: fake)
    resp = buscar_masivo(settings, BulkSearchRequest(entradas=[modelo_key], tipo="auto"))
    assert resp.resultados[0].estado == "AMBIGUO"


def test_parse_bulk_input_multiples_formatos():
    """Saltos \\r\\n y \\n, líneas vacías descartadas, tabulación accidental tolerada."""
    texto = "modelo1\r\nmodelo2\n\nmodelo3\tcolumna_extra\r\n   \nmodelo4"
    resultado = parse_bulk_input(BulkSearchRequest(texto_pegado=texto))
    assert resultado == ["modelo1", "modelo2", "modelo3", "modelo4"]
