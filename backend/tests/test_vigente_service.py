"""Categoría F del plan de pruebas: VIGENTE. Integración sobre ZK real (solo
lectura) + reglas de duplicado sobre fixtures controlados (sin tocar el Excel).

La INTEGRIDAD del ZK productivo (que `CODIGO` sea único) NO se comprueba aquí:
es un archivo mutable que mantiene otro equipo. Ver `scripts/diagnostico_zk.py`
y `docs/ZK_INTEGRIDAD.md`.
"""
from __future__ import annotations

import pytest

from app.core.config import Settings
from app.services import vigente_service
from app.services.product_service import get_by_modelo
from app.services.vigente_service import comparar_con_ck, consultar_vigente, get_zk_cache


def test_modelo_vigente(settings):
    r = consultar_vigente(settings, "241208")
    assert r.estado in ("VIGENTE", "DESCONTINUADO")


def test_modelo_descontinuado_existe_en_el_dataset(settings):
    cache = get_zk_cache(settings)
    descontinuados = [k for k, v in cache.index_codigo.items() if v.strip().upper() == "DESCONTINUADO"]
    assert descontinuados, "Se esperaba al menos un CODIGO en estado DESCONTINUADO en TOTAL_ZK"
    r = consultar_vigente(settings, descontinuados[0])
    assert r.estado == "DESCONTINUADO"


def test_modelo_inexistente(settings):
    r = consultar_vigente(settings, "NO-EXISTE-999-XYZ")
    assert r.estado == "NO_ENCONTRADO"


def test_diferencias_de_tipo_numero_vs_texto(settings):
    assert consultar_vigente(settings, 241208).estado == consultar_vigente(settings, "241208").estado


def test_diferencias_de_mayusculas(settings):
    assert consultar_vigente(settings, "aegc-8802").estado == consultar_vigente(settings, "AEGC-8802").estado


def test_fuente_zk_no_disponible(settings, tmp_path):
    vigente_service.invalidate_cache()
    fake_settings = Settings(EXCEL_PATH=settings.EXCEL_PATH, ZK_PATH=tmp_path / "no_existe.xlsx")
    try:
        r = consultar_vigente(fake_settings, "241208")
        assert r.estado == "ERROR_FUENTE"
    finally:
        vigente_service.invalidate_cache()  # no dejar la caché en un estado inconsistente para el resto de pruebas


def test_duplicado_simulado(settings, monkeypatch):
    cache = get_zk_cache(settings)

    class FakeCache:
        pass

    fake = FakeCache()
    fake.__dict__.update(cache.__dict__)
    fake.duplicados = {"241208": 2}
    monkeypatch.setattr(vigente_service, "get_zk_cache", lambda s, force_reload=False: fake)

    r = consultar_vigente(settings, "241208")
    assert r.estado == "AMBIGUO"


def test_comparacion_ck_vs_zk(settings):
    product, _row = get_by_modelo(settings, "241208")
    calculado = consultar_vigente(settings, product.modelo)
    resultado = comparar_con_ck(calculado, product.vigente_actual)
    assert resultado in ("COINCIDEN", "NO_COINCIDEN", "NO_SE_PUDO_DETERMINAR")


# --------------------------------------------------------------------------
# CODIGO duplicado en TOTAL_ZK — con fixtures controlados (2026-08-19)
#
# Antes había aquí un canario que exigía `cache.duplicados == {}` sobre el ZK
# PRODUCTIVO. Esa prueba afirmaba un hecho de la auditoría de la Etapa 1 sobre
# un archivo que mantiene otro equipo: el 2026-08-19 el ZK se reemplazó y
# aparecieron 10 CODIGO duplicados, así que la suite unitaria empezó a fallar
# por un cambio de datos ajeno, no por una regresión de código.
#
# La regla funcional NO cambia: cualquier CODIGO duplicado produce AMBIGUO
# para el producto que lo use, nunca se elige una de las filas en silencio y
# nunca se resuelve el conflicto por el orden físico. Lo que cambia es dónde
# se comprueba cada cosa: la REGLA con fixtures reproducibles (aquí), y la
# INTEGRIDAD del archivo real con un diagnóstico explícito
# (`scripts/diagnostico_zk.py`, ver docs/ZK_INTEGRIDAD.md).
# --------------------------------------------------------------------------

ZK_HEADERS = ["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"]


def _fila(codigo, *, sku="1", nombre="ARTICULO", marca="M", familia="F",
          subfamilia="SF", maquinaria="", orden=1, estado="VIGENTE"):
    return [codigo, sku, nombre, marca, familia, subfamilia, maquinaria, orden, estado]


def _zk_fixture(path, filas):
    import openpyxl

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("TOTAL_ZK")
    ws.append(ZK_HEADERS)
    for f in filas:
        ws.append(f)
    wb.save(path)
    wb.close()
    return path


def _settings_zk(settings, path):
    vigente_service.invalidate_cache()
    return Settings(EXCEL_PATH=settings.EXCEL_PATH, ZK_PATH=path)


def test_zk_sin_duplicados_no_reporta_ninguno(settings, tmp_path):
    ruta = _zk_fixture(tmp_path / "zk.xlsx", [_fila("A-1"), _fila("A-2"), _fila("A-3")])
    try:
        cache = get_zk_cache(_settings_zk(settings, ruta))
        assert cache.duplicados == {}
        assert consultar_vigente(_settings_zk(settings, ruta), "A-1").estado == "VIGENTE"
    finally:
        vigente_service.invalidate_cache()


def test_duplicados_totalmente_identicos_siguen_siendo_ambiguos(settings, tmp_path):
    """Aunque las dos filas sean idénticas no se elige una: el dato de origen
    está mal y el sistema lo dice en vez de taparlo."""
    ruta = _zk_fixture(tmp_path / "zk.xlsx", [_fila("DUP"), _fila("DUP"), _fila("OTRO")])
    try:
        s = _settings_zk(settings, ruta)
        assert get_zk_cache(s).duplicados == {"DUP": 2}
        assert consultar_vigente(s, "DUP").estado == "AMBIGUO"
        assert consultar_vigente(s, "OTRO").estado == "VIGENTE"
    finally:
        vigente_service.invalidate_cache()


@pytest.mark.parametrize("campo,valor", [
    ("sku", "999"),
    ("nombre", "OTRO ARTICULO"),
    ("subfamilia", "OTRA SUBFAMILIA"),
])
def test_duplicados_que_difieren_en_identidad_son_ambiguos(settings, tmp_path, campo, valor):
    """Caso real del ZK productivo del 2026-08-19: mismo CODIGO describiendo
    artículos distintos (difieren en SKU, NOMBRE o SUB-FAMILIA)."""
    ruta = _zk_fixture(tmp_path / "zk.xlsx", [_fila("DUP"), _fila("DUP", **{campo: valor})])
    try:
        s = _settings_zk(settings, ruta)
        assert get_zk_cache(s).duplicados == {"DUP": 2}
        assert consultar_vigente(s, "DUP").estado == "AMBIGUO"
    finally:
        vigente_service.invalidate_cache()


def test_duplicados_con_estado_distinto_son_ambiguos(settings, tmp_path):
    """El peor caso: la única columna que decide VIGENTE discrepa. Nunca se
    resuelve eligiendo una fila."""
    ruta = _zk_fixture(tmp_path / "zk.xlsx", [
        _fila("DUP", estado="VIGENTE"), _fila("DUP", estado="DESCONTINUADO"),
    ])
    try:
        s = _settings_zk(settings, ruta)
        r = consultar_vigente(s, "DUP")
        assert r.estado == "AMBIGUO"
        assert r.estado not in ("VIGENTE", "DESCONTINUADO"), "no debe adoptar el estado de ninguna fila"
    finally:
        vigente_service.invalidate_cache()


def test_la_clasificacion_no_depende_del_orden_fisico(settings, tmp_path):
    """Invertir el orden de las filas no cambia la clasificación."""
    directo = _zk_fixture(tmp_path / "a.xlsx", [
        _fila("DUP", estado="VIGENTE"), _fila("DUP", estado="DESCONTINUADO"),
    ])
    invertido = _zk_fixture(tmp_path / "b.xlsx", [
        _fila("DUP", estado="DESCONTINUADO"), _fila("DUP", estado="VIGENTE"),
    ])
    try:
        e1 = consultar_vigente(_settings_zk(settings, directo), "DUP").estado
        e2 = consultar_vigente(_settings_zk(settings, invertido), "DUP").estado
        assert e1 == e2 == "AMBIGUO"
    finally:
        vigente_service.invalidate_cache()


def test_estado_original_si_depende_del_orden_fisico(settings, tmp_path):
    """FRAGILIDAD CONOCIDA, expuesta a propósito.

    `_load_zk` indexa con `if key not in index`, así que `index_codigo` -- y
    con él el `estado_original` que acompaña al resultado AMBIGUO -- se queda
    con el de la PRIMERA fila física. La CLASIFICACIÓN no depende del orden
    (la prueba anterior lo fija), pero este campo informativo sí.

    Hoy es inocuo: es informativo y siempre viaja junto a `estado=AMBIGUO`,
    que ya avisa de que el dato no es concluyente. Se documenta y se fija
    aquí para que un cambio futuro sea deliberado y no accidental. Cambiar
    este comportamiento requiere diseño previo (p. ej. no exponer ningún
    estado cuando hay ambigüedad), fuera del alcance de esta corrección.
    """
    directo = _zk_fixture(tmp_path / "a.xlsx", [
        _fila("DUP", estado="VIGENTE"), _fila("DUP", estado="DESCONTINUADO"),
    ])
    invertido = _zk_fixture(tmp_path / "b.xlsx", [
        _fila("DUP", estado="DESCONTINUADO"), _fila("DUP", estado="VIGENTE"),
    ])
    try:
        r1 = consultar_vigente(_settings_zk(settings, directo), "DUP")
        r2 = consultar_vigente(_settings_zk(settings, invertido), "DUP")
        assert r1.estado == r2.estado == "AMBIGUO"
        assert r1.estado_original == "VIGENTE"
        assert r2.estado_original == "DESCONTINUADO"
    finally:
        vigente_service.invalidate_cache()


def test_un_duplicado_no_duplica_ni_pierde_codigos(settings, tmp_path):
    """Sin doble conteo ni pérdida: 4 filas, 3 códigos, y los tres consultables."""
    ruta = _zk_fixture(tmp_path / "zk.xlsx", [
        _fila("DUP"), _fila("DUP", sku="2"), _fila("UNO"), _fila("DOS", estado="DESCONTINUADO"),
    ])
    try:
        s = _settings_zk(settings, ruta)
        cache = get_zk_cache(s)
        assert cache.total_filas == 4
        assert len(cache.index_codigo) == 3, "cada CODIGO entra una sola vez en el índice"
        assert cache.duplicados == {"DUP": 2}
        assert consultar_vigente(s, "UNO").estado == "VIGENTE"
        assert consultar_vigente(s, "DOS").estado == "DESCONTINUADO"
        assert consultar_vigente(s, "DUP").estado == "AMBIGUO"
    finally:
        vigente_service.invalidate_cache()


def test_un_producto_ajeno_a_los_duplicados_no_se_ve_afectado(settings, tmp_path):
    """Es lo que ocurre hoy en producción: hay duplicados, pero ningún
    producto los usa, así que ninguno queda ambiguo."""
    ruta = _zk_fixture(tmp_path / "zk.xlsx", [
        _fila("DUP"), _fila("DUP", sku="2"), _fila("MI-MODELO"),
    ])
    try:
        s = _settings_zk(settings, ruta)
        r = consultar_vigente(s, "MI-MODELO")
        assert r.estado == "VIGENTE"
        assert r.modelo_normalizado == "MI-MODELO"
    finally:
        vigente_service.invalidate_cache()


def test_un_producto_que_usa_un_codigo_duplicado_queda_ambiguo(settings, tmp_path):
    """Y es lo que ocurrirá si alguien da de alta un producto con uno de esos
    códigos: riesgo latente, no inexistente."""
    ruta = _zk_fixture(tmp_path / "zk.xlsx", [
        _fila("MI-MODELO"), _fila("MI-MODELO", sku="2", nombre="OTRO"),
    ])
    try:
        r = consultar_vigente(_settings_zk(settings, ruta), "MI-MODELO")
        assert r.estado == "AMBIGUO"
    finally:
        vigente_service.invalidate_cache()
