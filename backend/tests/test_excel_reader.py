"""Categoría B del plan de pruebas: lectura. Integración sobre el Excel real,
siempre en modo lectura -- ninguna prueba llama a wb.save()."""
from __future__ import annotations

import inspect

from app.services import excel_reader
from app.services.excel_reader import get_bd_productos_cache


def test_bd_productos_existe_y_carga(settings):
    cache = get_bd_productos_cache(settings, force_reload=True)
    assert len(cache.rows) > 0


def test_tabla_data_detectada(settings):
    cache = get_bd_productos_cache(settings)
    assert cache.tabla_detectada == "data"


def test_31_parejas_campo_valor_detectadas(settings):
    cache = get_bd_productos_cache(settings)
    assert len(cache.column_map.campo_valor_pairs) == 31
    assert cache.column_map.campo_valor_pairs[0].campo_header == "Campo1"
    assert cache.column_map.campo_valor_pairs[-1].campo_header == "Campo31"


def test_columnas_criticas_presentes(settings):
    cache = get_bd_productos_cache(settings)
    for nombre in (
        "modelo", "sku", "descripcion", "marca", "lnegocio",
        "aplicacion", "recomendaciones", "observaciones",
        "norden", "avance", "vigente", "ftweb",
    ):
        assert nombre in cache.column_map.single


def test_cantidad_de_productos_esperada(settings, total_productos):
    """El censo ya no se congela como literal: cada alta real por el modo ADD
    lo incrementa legítimamente (ver la fixture `total_productos` en
    conftest.py). Aquí se comprueba que el lector es coherente consigo mismo y
    que sigue leyendo el libro real, no una fixture reducida."""
    cache = get_bd_productos_cache(settings)
    assert len(cache.rows) == total_productos
    assert len(cache.rows) > 7000


def test_no_se_guarda_el_libro():
    """El CÓDIGO (sin contar comentarios/docstrings, que mencionan '.save()' a
    propósito para advertir que no debe usarse) no debe llamar a wb.save()."""
    import re

    source = inspect.getsource(excel_reader)
    codigo_sin_docstrings_ni_comentarios = re.sub(r'"""[\s\S]*?"""', "", source)
    codigo_sin_docstrings_ni_comentarios = re.sub(r"#.*", "", codigo_sin_docstrings_ni_comentarios)
    assert ".save(" not in codigo_sin_docstrings_ni_comentarios
    assert "save_as" not in codigo_sin_docstrings_ni_comentarios


def test_indices_modelo_y_sku_sin_duplicados(settings):
    cache = get_bd_productos_cache(settings)
    assert len(cache.index_modelo) == len(cache.rows)
    assert len(cache.index_sku) == len(cache.rows)


def test_cache_se_reutiliza_sin_forzar_recarga(settings):
    c1 = get_bd_productos_cache(settings)
    c2 = get_bd_productos_cache(settings)
    assert c1 is c2  # misma instancia en memoria: no se releyó el archivo
