"""Reproducción de la hoja CONSULTA de ZK (sección 24 del encargo: inspección
y resolución ZK -- fuente real, encabezados, tipos, claves, valores vacíos,
duplicados, colisiones de normalización).

Las fixtures son libros XLSX SINTÉTICOS construidos aquí: ninguna prueba de
este archivo abre ni modifica `ZK_ORDENAMIENTO.xlsx` real, salvo la marcada
explícitamente como de integración (solo lectura).
"""
from __future__ import annotations

import pytest
from openpyxl import Workbook

from app.core.config import Settings
from app.core.exceptions import ExcelFileNotFoundError, SheetNotFoundError
from app.services import zk_consulta_service
from app.services.zk_consulta_service import AUTHORIZED_FIELDS, CONSULTA_FIELD_SOURCES

TOTAL_ZK_HEADERS = ["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"]
SISTEMAS_HEADERS = ["modelo", "sku", "Cod_Familia", "Familia", "CodSub", "SubFamilia", "nombre", "Ordenamiento"]


def build_zk(path, total_zk_rows, sistemas_rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "CONSULTA"
    ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "CODIGO\nFAMILIA", "FAMILIA",
               "CODIGO\nSUB-FAM", "SUB-FAMILIA", "L.NEGOCIO", "ORDEN"])
    ws2 = wb.create_sheet("SISTEMAS")
    ws2.append(SISTEMAS_HEADERS)
    for r in sistemas_rows:
        ws2.append(r)
    ws3 = wb.create_sheet("TOTAL_ZK")
    ws3.append(TOTAL_ZK_HEADERS)
    for r in total_zk_rows:
        ws3.append(r)
    wb.save(path)
    wb.close()
    return path


@pytest.fixture
def zk_settings(tmp_path):
    """ZK sintético con los casos que importan, uno por fila."""
    path = tmp_path / "zk.xlsx"
    build_zk(
        path,
        total_zk_rows=[
            # CODIGO, SKU, NOMBRE, MARCA, FAMILIA, SUB-FAMILIA, MAQUINARIA, ORDEN, ESTADO
            ["241208", "10006", "AMOLADORA", "LACELA", "SM01 - HERR", "01AMOLADORAS", "MAQUINARIA", "04", "VIGENTE"],
            ["A-100", "10007", "TALADRO", "TOTAL", "SM02", "02TALADROS", "AUTOPARTES", None, "VIGENTE"],
            ["0055", "10008", "LLAVE", "TOTAL", "SM03", "03LLAVES", "REPUESTOS", "07", "DESCONTINUADO"],
            ["solo-en-zk", "10009", "SOLO ZK", "X", "SMX", "SUBX", "OTROS", "01", "VIGENTE"],
            ["dup", "1", "A", "A", "A", "A", "A", "01", "VIGENTE"],
            ["DUP", "2", "B", "B", "B", "B", "B", "02", "VIGENTE"],
        ],
        sistemas_rows=[
            ["241208", "10006", "0187", "SM01 - HERR", "01", "01AMOLADORAS", "AMOLADORA", ""],
            ["A-100", "10007", "0228", "SM02", "02", "02TALADROS", "TALADRO", ""],
            # '0055' ausente a propósito: prueba clave presente en TOTAL_ZK y no en SISTEMAS
        ],
    )
    return Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=path, META_DB_PATH=tmp_path / "m.sqlite3")


@pytest.fixture(autouse=True)
def _clean_cache():
    zk_consulta_service.invalidate_cache()
    yield
    zk_consulta_service.invalidate_cache()


# --------------------------------------------------------------- estructura

def test_los_nueve_campos_autorizados_son_exactamente_los_de_consulta():
    assert len(CONSULTA_FIELD_SOURCES) == 9
    assert AUTHORIZED_FIELDS == {
        "sku", "descripcion", "marca", "codigo_familia", "familia",
        "codigo_subfamilia", "subfamilia", "lnegocio", "orden",
    }
    # Ninguna columna calculada ni identificadora puede colarse.
    for prohibida in ("modelo", "norden", "avance", "vigente", "ftweb", "observaciones"):
        assert prohibida not in AUTHORIZED_FIELDS


def test_cada_campo_declara_su_hoja_y_encabezado_de_origen_real():
    """Las dos fuentes de CONSULTA, confirmadas por la auditoría de fórmulas:
    CODIGO FAMILIA y CODIGO SUB-FAM vienen de SISTEMAS; el resto de TOTAL_ZK."""
    por_campo = {n: (h, e) for n, h, e in CONSULTA_FIELD_SOURCES}
    assert por_campo["codigo_familia"] == ("SISTEMAS", "Cod_Familia")
    assert por_campo["codigo_subfamilia"] == ("SISTEMAS", "CodSub")
    assert por_campo["sku"] == ("TOTAL_ZK", "SKU")
    assert por_campo["descripcion"] == ("TOTAL_ZK", "NOMBRE")
    assert por_campo["marca"] == ("TOTAL_ZK", "MARCA")
    assert por_campo["familia"] == ("TOTAL_ZK", "FAMILIA")
    assert por_campo["subfamilia"] == ("TOTAL_ZK", "SUB-FAMILIA")
    # L.NEGOCIO se lee de la columna llamada MAQUINARIA -- el nombre no coincide.
    assert por_campo["lnegocio"] == ("TOTAL_ZK", "MAQUINARIA")
    assert por_campo["orden"] == ("TOTAL_ZK", "ORDEN")


def test_carga_indexa_ambas_hojas(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert cache.filas_total_zk == 6
    assert cache.filas_sistemas == 2
    assert "241208" in cache.total_zk
    assert "241208" in cache.sistemas


def test_sku_index_resuelve_codigo_por_sku(zk_settings):
    """ALTA DESDE ZK necesita buscar por SKU además de por Modelo -- CONSULTA
    solo resuelve por CODIGO, así que esto es la única pieza que faltaba."""
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert [f.codigo_normalizado for f in cache.filas_por_sku_total_zk["10006"]] == ["241208"]
    assert [f.codigo_normalizado for f in cache.filas_por_sku_total_zk["10009"]] == ["SOLO-EN-ZK"]
    assert "no-existe-sku" not in cache.filas_por_sku_total_zk


def test_sku_index_detecta_ambiguedad_entre_codigos_distintos(tmp_path):
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["CODA", "MISMO-SKU", "A", "M", "F", "S", "OTROS", "01", "VIGENTE"],
            ["CODB", "MISMO-SKU", "B", "M", "F", "S", "OTROS", "02", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3")
    cache = zk_consulta_service.get_consulta_cache(s)
    assert sorted(f.codigo_normalizado for f in cache.filas_por_sku_total_zk["MISMO-SKU"]) == ["CODA", "CODB"]


def test_sku_index_no_pierde_el_sku_de_un_codigo_duplicado(tmp_path):
    """Bug real (2026-08-31): un CODIGO duplicado por normalización (aquí, un
    espacio de más al final) hacía que `_read_sheet` guardara solo la
    PRIMERA fila por clave -- el SKU de la SEGUNDA fila desaparecía por
    completo del índice, y buscarlo devolvía "no encontrado" en vez de
    reflejar que el Modelo es ambiguo. Ahora se conservan las DOS filas
    físicas, cada una resoluble por su propio SKU (ajuste 2026-08-31)."""
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["BK-GS800Y-SP-001 ", "28040", "CEPILLO A", "SAFARI", "F", "S", "OTROS", "01", "VIGENTE"],
            ["BK-GS800Y-SP-001", "28085", "CEPILLO B", "SAFARI", "F", "S", "OTROS", "02", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3")
    cache = zk_consulta_service.get_consulta_cache(s)
    assert cache.duplicados_total_zk["BK-GS800Y-SP-001"] == 2
    assert [f.codigo_normalizado for f in cache.filas_por_sku_total_zk["28040"]] == ["BK-GS800Y-SP-001"]
    assert [f.codigo_normalizado for f in cache.filas_por_sku_total_zk["28085"]] == ["BK-GS800Y-SP-001"]
    assert cache.filas_por_sku_total_zk["28040"][0].valores["NOMBRE"] == "CEPILLO A"
    assert cache.filas_por_sku_total_zk["28085"][0].valores["NOMBRE"] == "CEPILLO B"


def test_lookup_fila_exacta_resuelve_la_fila_correcta_por_sku(tmp_path):
    """Núcleo del ajuste 2026-08-31: dos filas comparten CODIGO normalizado
    (mismo escenario real de BK-GS800Y-SP-001) pero cada SKU identifica su
    propia fila sin ambigüedad -- `lookup_fila_exacta` debe traer los datos
    de la fila que corresponde al SKU pedido, nunca la otra."""
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["BK-GS800Y-SP-001 ", "28040", "CEPILLO A", "SAFARI", "F", "S", "OTROS", "01", "VIGENTE"],
            ["BK-GS800Y-SP-001", "28085", "CEPILLO B", "SAFARI", "F", "S", "OTROS", "02", "VIGENTE"],
        ],
        sistemas_rows=[
            ["BK-GS800Y-SP-001", "28040", "0228", "FAM", "35", "SUB", "nombre A", ""],
            ["BK-GS800Y-SP-001", "28085", "0229", "FAM", "36", "SUB", "nombre B", ""],
        ],
    )
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3")
    cache = zk_consulta_service.get_consulta_cache(s)

    r40 = zk_consulta_service.lookup_fila_exacta(cache, codigo="BK-GS800Y-SP-001", sku="28040")
    assert r40.campos["descripcion"].valor == "CEPILLO A"
    assert r40.campos["codigo_familia"].valor == "0228"

    r85 = zk_consulta_service.lookup_fila_exacta(cache, codigo="BK-GS800Y-SP-001", sku="28085")
    assert r85.campos["descripcion"].valor == "CEPILLO B"
    assert r85.campos["codigo_familia"].valor == "0229"


def test_lookup_fila_exacta_sin_sku_que_desambigue_deja_el_campo_ausente(tmp_path):
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["DUP", "1", "A", "M", "F", "S", "OTROS", "01", "VIGENTE"],
            ["DUP", "2", "B", "M", "F", "S", "OTROS", "02", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3")
    cache = zk_consulta_service.get_consulta_cache(s)
    r = zk_consulta_service.lookup_fila_exacta(cache, codigo="DUP", sku=None)
    assert r.campos["descripcion"].clave_ausente is True
    assert r.campos["descripcion"].valor is None


def test_candidatos_por_codigo_enumera_sku_y_descripcion_sin_elegir(tmp_path):
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["BK-GS800Y-SP-001 ", "28040", "CEPILLO A", "SAFARI", "F", "S", "OTROS", "01", "VIGENTE"],
            ["BK-GS800Y-SP-001", "28085", "CEPILLO B", "SAFARI", "F", "S", "OTROS", "02", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3")
    cache = zk_consulta_service.get_consulta_cache(s)
    candidatos = zk_consulta_service.candidatos_por_codigo(cache, "BK-GS800Y-SP-001")
    assert sorted(candidatos, key=lambda c: c["sku"]) == [
        {"sku": "28040", "descripcion": "CEPILLO A"},
        {"sku": "28085", "descripcion": "CEPILLO B"},
    ]


def test_zk_inexistente_falla_explicito(tmp_path):
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=tmp_path / "no-existe.xlsx",
                 META_DB_PATH=tmp_path / "m.sqlite3")
    with pytest.raises(ExcelFileNotFoundError):
        zk_consulta_service.get_consulta_cache(s)


def test_encabezado_faltante_falla_explicito_y_nombra_la_columna(tmp_path):
    path = tmp_path / "zk.xlsx"
    wb = Workbook()
    wb.active.title = "CONSULTA"
    ws2 = wb.create_sheet("SISTEMAS")
    ws2.append(SISTEMAS_HEADERS)
    ws3 = wb.create_sheet("TOTAL_ZK")
    ws3.append([h for h in TOTAL_ZK_HEADERS if h != "MAQUINARIA"])  # falta el origen de L.NEGOCIO
    wb.save(path)
    wb.close()
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=path, META_DB_PATH=tmp_path / "m.sqlite3")
    with pytest.raises(SheetNotFoundError) as exc:
        zk_consulta_service.get_consulta_cache(s)
    assert "MAQUINARIA" in str(exc.value)


def test_hoja_faltante_falla_explicito(tmp_path):
    path = tmp_path / "zk.xlsx"
    wb = Workbook()
    wb.active.title = "TOTAL_ZK"
    wb["TOTAL_ZK"].append(TOTAL_ZK_HEADERS)
    wb.save(path)  # sin SISTEMAS
    wb.close()
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=path, META_DB_PATH=tmp_path / "m.sqlite3")
    with pytest.raises(SheetNotFoundError) as exc:
        zk_consulta_service.get_consulta_cache(s)
    assert "SISTEMAS" in str(exc.value)


# ------------------------------------------------------------------ lookup

def test_lookup_resuelve_los_nueve_campos_desde_su_hoja_correcta(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    r = zk_consulta_service.lookup(cache, "241208")
    assert r.encontrado_en_total_zk and r.encontrado_en_sistemas
    assert r.campos["sku"].valor == "10006"
    assert r.campos["descripcion"].valor == "AMOLADORA"
    assert r.campos["marca"].valor == "LACELA"
    assert r.campos["codigo_familia"].valor == "0187"     # de SISTEMAS
    assert r.campos["familia"].valor == "SM01 - HERR"      # de TOTAL_ZK
    assert r.campos["codigo_subfamilia"].valor == "01"     # de SISTEMAS
    assert r.campos["subfamilia"].valor == "01AMOLADORAS"  # de TOTAL_ZK
    assert r.campos["lnegocio"].valor == "MAQUINARIA"      # columna MAQUINARIA
    assert r.campos["orden"].valor == "04"


def test_lookup_conserva_trazabilidad_de_hoja_y_fila(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    r = zk_consulta_service.lookup(cache, "241208")
    assert r.campos["marca"].hoja_origen == "TOTAL_ZK"
    assert r.campos["marca"].fila_origen == r.fila_total_zk
    assert r.campos["codigo_familia"].hoja_origen == "SISTEMAS"
    assert r.campos["codigo_familia"].fila_origen == r.fila_sistemas


def test_orden_vacio_en_zk_produce_el_espacio_literal_de_la_formula(zk_settings):
    """`IF(VLOOKUP(...)="", " ", ...)`: es el único campo cuya fórmula
    convierte el vacío en un espacio, y se reproduce fiel a CONSULTA por
    decisión explícita del usuario (2026-08-07)."""
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    r = zk_consulta_service.lookup(cache, "A-100")
    assert r.campos["orden"].valor == " "
    assert r.campos["orden"].valor != ""


def test_clave_ausente_en_sistemas_no_se_confunde_con_celda_vacia(zk_settings):
    """La fórmula de Excel (IFERROR -> "") no puede distinguir estos dos casos;
    aquí sí, y esa distinción es la que permite no borrar nada."""
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    r = zk_consulta_service.lookup(cache, "0055")
    assert r.encontrado_en_total_zk is True
    assert r.encontrado_en_sistemas is False
    assert r.campos["codigo_familia"].clave_ausente is True
    assert r.campos["codigo_familia"].valor is None
    assert r.campos["marca"].clave_ausente is False  # sí está en TOTAL_ZK


def test_clave_inexistente_marca_todos_los_campos_como_ausentes(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    r = zk_consulta_service.lookup(cache, "NO-EXISTE")
    assert not r.encontrado_en_total_zk and not r.encontrado_en_sistemas
    assert all(c.clave_ausente for c in r.campos.values())


def test_ceros_iniciales_se_preservan_como_texto(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert "0055" in cache.total_zk
    r = zk_consulta_service.lookup(cache, "0055")
    assert r.campos["orden"].valor == "07"  # nunca 7


def test_espacios_exteriores_de_la_clave_se_recortan_para_buscar(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert zk_consulta_service.lookup(cache, "  241208  ").encontrado_en_total_zk


def test_busqueda_insensible_a_mayusculas_como_vlookup(zk_settings):
    """VLOOKUP de Excel es insensible a mayúsculas; `normalize_modelo` lo
    reproduce. Confirmado en datos reales: 'ADJZ2050iDM' (BD_PRODUCTOS y
    TOTAL_ZK) vs 'ADJZ2050IDM' (SISTEMAS) son el mismo producto."""
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert zk_consulta_service.lookup(cache, "a-100").encontrado_en_total_zk


def test_modelo_numerico_se_resuelve_igual_que_texto(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert zk_consulta_service.lookup(cache, 241208).campos["sku"].valor == "10006"


def test_duplicados_en_total_zk_se_detectan_sin_elegir_coincidencia(zk_settings):
    """'dup'/'DUP' son la misma clave: se cuentan como duplicado. El servicio
    de comparación bloquea la clave; nunca elige la primera ni la última."""
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert cache.duplicados_total_zk.get("DUP") == 2


def test_colision_de_normalizacion_se_registra_con_sus_originales(zk_settings):
    cache = zk_consulta_service.get_consulta_cache(zk_settings)
    assert sorted(cache.colisiones["DUP"]) == ["DUP", "dup"]


def test_filas_totalmente_vacias_se_ignoran(tmp_path):
    path = tmp_path / "zk.xlsx"
    build_zk(
        path,
        total_zk_rows=[["A", "1", "N", "M", "F", "S", "MAQ", "01", "VIGENTE"], [None] * 9,
                       ["B", "2", "N", "M", "F", "S", "MAQ", "02", "VIGENTE"]],
        sistemas_rows=[["A", "1", "0001", "F", "01", "S", "N", ""]],
    )
    s = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=path, META_DB_PATH=tmp_path / "m.sqlite3")
    cache = zk_consulta_service.get_consulta_cache(s)
    assert cache.filas_total_zk == 2


# -------------------------------------------------------------------- caché

def test_dos_rutas_distintas_no_se_contaminan(tmp_path):
    """Mismo riesgo que ya se corrigió en `excel_reader` y `vigente_service`:
    una caché con un único slot global devolvería datos de la otra ruta."""
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    build_zk(a, [["A", "1", "DESDE-A", "M", "F", "S", "MAQ", "01", "VIGENTE"]], [])
    build_zk(b, [["A", "9", "DESDE-B", "M", "F", "S", "MAQ", "09", "VIGENTE"]], [])
    sa = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=a, META_DB_PATH=tmp_path / "m.sqlite3")
    sb = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=b, META_DB_PATH=tmp_path / "m.sqlite3")

    ca = zk_consulta_service.get_consulta_cache(sa)
    cb = zk_consulta_service.get_consulta_cache(sb)
    assert zk_consulta_service.lookup(ca, "A").campos["descripcion"].valor == "DESDE-A"
    assert zk_consulta_service.lookup(cb, "A").campos["descripcion"].valor == "DESDE-B"
    # y la primera sigue intacta después de cargar la segunda
    assert zk_consulta_service.lookup(
        zk_consulta_service.get_consulta_cache(sa), "A"
    ).campos["descripcion"].valor == "DESDE-A"


def test_invalidate_cache_por_ruta_no_afecta_a_otra(tmp_path):
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    build_zk(a, [["A", "1", "A", "M", "F", "S", "MAQ", "01", "VIGENTE"]], [])
    build_zk(b, [["A", "1", "B", "M", "F", "S", "MAQ", "01", "VIGENTE"]], [])
    sa = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=a, META_DB_PATH=tmp_path / "m.sqlite3")
    sb = Settings(EXCEL_PATH=tmp_path / "x.xlsm", ZK_PATH=b, META_DB_PATH=tmp_path / "m.sqlite3")
    zk_consulta_service.get_consulta_cache(sa)
    zk_consulta_service.get_consulta_cache(sb)
    zk_consulta_service.invalidate_cache(a)
    assert not zk_consulta_service.is_cache_loaded(a)
    assert zk_consulta_service.is_cache_loaded(b)


# ------------------------------------------------------- integración (real)

def test_integracion_zk_real_resuelve_un_producto_conocido(settings):
    """Solo lectura sobre el ZK real. Modelo 241208 (SKU 10006) es el producto
    de referencia usado en todas las fases anteriores del proyecto."""
    cache = zk_consulta_service.get_consulta_cache(settings)
    r = zk_consulta_service.lookup(cache, "241208")
    assert r.encontrado_en_total_zk
    assert r.campos["sku"].valor == "10006"
    assert r.campos["lnegocio"].valor == "MAQUINARIA"
    # Los códigos vienen de ZK como texto con ceros a la izquierda.
    assert r.campos["codigo_familia"].valor == "0187"
    assert r.campos["codigo_subfamilia"].valor == "01"
    assert r.campos["orden"].valor == "04"
