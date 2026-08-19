"""Categoría D (Etapa 3): clasificación híbrida y reserva de Nº ORDEN.
Integración de solo lectura sobre BD_PRODUCTOS real."""
from __future__ import annotations

from app.services.excel_reader import get_bd_productos_cache
from app.services.hybrid_service import classify_entry, max_norden, reserve_norden


def test_existente(settings):
    cache = get_bd_productos_cache(settings)
    clasificacion, pos = classify_entry(cache, "241208", "10006", {})
    assert clasificacion == "EXISTENTE"
    assert cache.rows[pos].values["Modelo"] == 241208


def test_nuevo(settings):
    cache = get_bd_productos_cache(settings)
    clasificacion, pos = classify_entry(cache, "MODELO-QUE-NO-EXISTE-999", "SKU-QUE-NO-EXISTE-999", {})
    assert clasificacion == "NUEVO"
    assert pos is None


def test_conflicto_modelo_de_uno_sku_de_otro(settings):
    cache = get_bd_productos_cache(settings)
    clasificacion, pos = classify_entry(cache, "241208", "11169", {})  # SKU de AEGC-8802
    assert clasificacion == "CONFLICTIVO"


def test_conflicto_solo_modelo_existe(settings):
    cache = get_bd_productos_cache(settings)
    clasificacion, _ = classify_entry(cache, "241208", "SKU-INEXISTENTE-999", {})
    assert clasificacion == "CONFLICTIVO"


def test_conflicto_solo_sku_existe(settings):
    cache = get_bd_productos_cache(settings)
    clasificacion, _ = classify_entry(cache, "MODELO-INEXISTENTE-999", "10006", {})
    assert clasificacion == "CONFLICTIVO"


def test_duplicado_en_carga(settings):
    cache = get_bd_productos_cache(settings)
    seen = {}
    clasificacion1, _ = classify_entry(cache, "241208", "10006", seen)
    seen[("241208", "10006")] = 1
    clasificacion2, _ = classify_entry(cache, "241208", "10006", seen)
    assert clasificacion1 == "EXISTENTE"
    assert clasificacion2 == "DUPLICADO_EN_CARGA"


def test_invalido_modelo_vacio(settings):
    cache = get_bd_productos_cache(settings)
    clasificacion, _ = classify_entry(cache, None, "10006", {})
    assert clasificacion == "INVALIDO"


def test_invalido_sku_vacio(settings):
    cache = get_bd_productos_cache(settings)
    clasificacion, _ = classify_entry(cache, "241208", "", {})
    assert clasificacion == "INVALIDO"


def test_max_norden_coincide_con_el_libro(settings):
    """El máximo de Nº ORDEN ya no se congela como literal: cada alta real por
    el modo ADD lo incrementa legítimamente (la auditoría de la Etapa 1 midió
    7579; hoy el libro productivo va por 7585). Se comprueba la INVARIANTE --
    que sea el máximo real de la columna -- en vez de una cifra que un alta
    legítima vuelve a romper. Mismo criterio que la fixture `total_productos`
    de conftest.py."""
    cache = get_bd_productos_cache(settings)
    columna = cache.column_map.col("norden")
    encabezado = str(cache.column_map.headers[columna - 1]).strip()
    valores = []
    for row in cache.rows:
        crudo = row.values.get(encabezado)
        try:
            valores.append(int(str(crudo).strip()))
        except (TypeError, ValueError):
            continue
    assert max_norden(cache, cache.column_map) == max(valores)
    assert max(valores) >= 7579  # nunca decrece: solo se asignan máximo+1


def test_reserve_norden_consecutivo_sin_reutilizar_huecos(settings):
    cache = get_bd_productos_cache(settings)
    base = max_norden(cache, cache.column_map)
    reservados = reserve_norden(cache, cache.column_map, 5)
    assert reservados == [base + 1, base + 2, base + 3, base + 4, base + 5]


def test_reserve_norden_no_persiste_nada(settings):
    """Llamar dos veces devuelve el MISMO rango -- confirma que no hay
    persistencia ni efecto colateral sobre la caché."""
    cache = get_bd_productos_cache(settings)
    base = max_norden(cache, cache.column_map)
    primera = reserve_norden(cache, cache.column_map, 3)
    segunda = reserve_norden(cache, cache.column_map, 3)
    assert primera == segunda == [base + 1, base + 2, base + 3]
