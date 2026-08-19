"""Diagnóstico de integridad de TOTAL_ZK (2026-08-19). Fixtures controlados:
ninguna prueba de este archivo depende del ZK productivo.

La severidad se CALCULA a partir de lo encontrado; estas pruebas fijan esa
derivación para que no se pueda codificar un caso concreto.
"""
from __future__ import annotations

import openpyxl
import pytest

from app.core.config import Settings
from app.services import excel_reader, vigente_service, zk_integrity_service

ZK_HEADERS = ["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"]


def _fila(codigo, *, sku="1", nombre="ARTICULO", marca="M", familia="F",
          subfamilia="SF", maquinaria="", orden=1, estado="VIGENTE"):
    return [codigo, sku, nombre, marca, familia, subfamilia, maquinaria, orden, estado]


@pytest.fixture(autouse=True)
def _cache_limpia():
    vigente_service.invalidate_cache()
    excel_reader.invalidate_cache()
    yield
    vigente_service.invalidate_cache()
    excel_reader.invalidate_cache()


def _zk(tmp_path, filas, nombre="zk.xlsx"):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("TOTAL_ZK")
    ws.append(ZK_HEADERS)
    for f in filas:
        ws.append(f)
    ruta = tmp_path / nombre
    wb.save(ruta)
    wb.close()
    return ruta


def _settings(settings, ruta_zk):
    return Settings(EXCEL_PATH=settings.EXCEL_PATH, ZK_PATH=ruta_zk)


def _diag(settings, ruta_zk):
    """Diagnóstico sin abrir BD_PRODUCTOS: aísla la derivación de severidad."""
    return zk_integrity_service.diagnosticar(_settings(settings, ruta_zk), incluir_productos=False)


# --- severidad derivada -----------------------------------------------------

def test_sin_duplicados_es_ok(settings, tmp_path):
    d = _diag(settings, _zk(tmp_path, [_fila("A"), _fila("B"), _fila("C")]))
    assert d.severidad == "OK"
    assert d.codigos_duplicados == 0
    assert d.filas_afectadas == 0
    assert d.codigo_salida == 0


def test_duplicados_identicos_son_advertencia(settings, tmp_path):
    d = _diag(settings, _zk(tmp_path, [_fila("DUP"), _fila("DUP"), _fila("B")]))
    assert d.severidad == "ADVERTENCIA"
    assert d.codigos_duplicados == 1
    assert d.filas_afectadas == 2
    assert d.duplicados[0].identico is True
    assert d.codigo_salida == 1


@pytest.mark.parametrize("campo,valor", [
    ("sku", "999"), ("nombre", "OTRO"), ("subfamilia", "OTRA"),
])
def test_duplicados_que_describen_articulos_distintos_son_riesgo(settings, tmp_path, campo, valor):
    """Caso del ZK productivo del 2026-08-19: mismo CODIGO, artículo distinto."""
    d = _diag(settings, _zk(tmp_path, [_fila("DUP"), _fila("DUP", **{campo: valor})]))
    assert d.severidad == "RIESGO"
    assert d.duplicados[0].identico is False
    assert campo.upper().replace("SUBFAMILIA", "SUB-FAMILIA") in [
        c.upper() for c in d.duplicados[0].columnas_distintas
    ]
    assert d.codigo_salida == 2


def test_estado_contradictorio_es_bloqueante_aunque_no_haya_productos(settings, tmp_path):
    """Si discrepa la única columna que decide VIGENTE, la regla no puede
    resolver: es bloqueante aunque hoy nadie use ese código."""
    d = _diag(settings, _zk(tmp_path, [
        _fila("DUP", estado="VIGENTE"), _fila("DUP", estado="DESCONTINUADO"),
    ]))
    assert d.severidad == "BLOQUEANTE"
    assert d.duplicados[0].estado_contradictorio is True
    assert d.codigo_salida == 3


def test_la_severidad_se_calcula_no_esta_codificada(settings, tmp_path):
    """El mismo archivo, con una fila más, cambia de severidad por sí solo."""
    identicos = _diag(settings, _zk(tmp_path, [_fila("DUP"), _fila("DUP")], "a.xlsx"))
    distintos = _diag(settings, _zk(tmp_path, [_fila("DUP"), _fila("DUP", sku="2")], "b.xlsx"))
    contradictorios = _diag(settings, _zk(
        tmp_path, [_fila("DUP"), _fila("DUP", estado="DESCONTINUADO")], "c.xlsx"))
    assert [identicos.severidad, distintos.severidad, contradictorios.severidad] == [
        "ADVERTENCIA", "RIESGO", "BLOQUEANTE"
    ]
    assert identicos.codigo_salida < distintos.codigo_salida < contradictorios.codigo_salida


# --- conteos ----------------------------------------------------------------

def test_reporta_filas_y_codigos_afectados(settings, tmp_path):
    d = _diag(settings, _zk(tmp_path, [
        _fila("D1"), _fila("D1", sku="2"),
        _fila("D2"), _fila("D2", sku="2"), _fila("D2", sku="3"),
        _fila("UNICO"),
    ]))
    assert d.codigos_duplicados == 2
    assert d.filas_afectadas == 5           # 2 + 3
    assert d.total_filas == 6
    assert d.total_codigos == 3
    assert {dup.codigo: dup.repeticiones for dup in d.duplicados} == {"D1": 2, "D2": 3}


def test_reporta_las_filas_de_excel_de_cada_duplicado(settings, tmp_path):
    d = _diag(settings, _zk(tmp_path, [_fila("A"), _fila("DUP"), _fila("B"), _fila("DUP", sku="2")]))
    # fila 1 = encabezado; los duplicados están en la 3 y la 5
    assert d.duplicados[0].filas == [3, 5]


def test_el_resumen_no_expone_datos_comerciales(settings, tmp_path):
    """El resumen lleva códigos y números, nunca nombres ni descripciones."""
    d = _diag(settings, _zk(tmp_path, [
        _fila("DUP", nombre="NOMBRE COMERCIAL SECRETO"),
        _fila("DUP", sku="2", nombre="OTRO NOMBRE COMERCIAL"),
    ]))
    resumen = zk_integrity_service.formato_resumen(d)
    assert "DUP" in resumen
    assert "NOMBRE COMERCIAL SECRETO" not in resumen
    assert "OTRO NOMBRE COMERCIAL" not in resumen


def test_no_modifica_el_archivo(settings, tmp_path):
    import hashlib

    ruta = _zk(tmp_path, [_fila("DUP"), _fila("DUP", sku="2")])
    antes = hashlib.sha256(ruta.read_bytes()).hexdigest()
    _diag(settings, ruta)
    assert hashlib.sha256(ruta.read_bytes()).hexdigest() == antes


# --- integración con productos ----------------------------------------------

def test_un_duplicado_vinculado_a_un_producto_real_es_bloqueante(settings, tmp_path):
    """Con BD_PRODUCTOS de por medio: si un producto usa un código duplicado,
    el diagnóstico sube a BLOQUEANTE y lo cuenta."""
    from app.services.product_service import row_to_product

    bd = excel_reader.get_bd_productos_cache(settings)
    modelo_real = str(row_to_product(bd.rows[0], bd.column_map).modelo)

    ruta = _zk(tmp_path, [_fila(modelo_real), _fila(modelo_real, sku="2", nombre="OTRO")])
    d = zk_integrity_service.diagnosticar(_settings(settings, ruta), incluir_productos=True)

    assert d.severidad == "BLOQUEANTE"
    assert d.productos_vinculados >= 1
    assert d.productos_ambiguos >= 1


def test_duplicados_sin_producto_vinculado_no_son_bloqueantes(settings, tmp_path):
    """El estado real de producción hoy: duplicados presentes, 0 productos
    vinculados, 0 AMBIGUO."""
    ruta = _zk(tmp_path, [_fila("CODIGO-QUE-NADIE-USA-XYZ"),
                          _fila("CODIGO-QUE-NADIE-USA-XYZ", sku="2", nombre="OTRO")])
    d = zk_integrity_service.diagnosticar(_settings(settings, ruta), incluir_productos=True)

    assert d.severidad == "RIESGO"
    assert d.productos_vinculados == 0
    assert d.productos_ambiguos == 0
    assert d.total_productos > 0
