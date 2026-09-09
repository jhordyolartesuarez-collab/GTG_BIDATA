"""ALTA DESDE ZK: resolución de identidad cuando un Modelo/SKU no está en
BD_PRODUCTOS (encargo "CREAR PRODUCTO DESDE ZK CUANDO NO EXISTE EN BD_PRODUCTOS").

Reutiliza los mismos helpers sintéticos que el resto de la suite
(`build_bd`/`build_zk`) -- ninguna prueba de este archivo toca el XLSM ni el
ZK reales.
"""
from __future__ import annotations

import pytest

from app.services import add_from_zk_service, excel_reader, zk_consulta_service
from tests.test_actualizar_data_service import build_bd
from tests.test_zk_consulta_service import build_zk


@pytest.fixture(autouse=True)
def _clean_caches():
    excel_reader.invalidate_cache()
    zk_consulta_service.invalidate_cache()
    yield
    excel_reader.invalidate_cache()
    zk_consulta_service.invalidate_cache()


@pytest.fixture
def caso(settings, tmp_path):
    bd = build_bd(tmp_path / "bd.xlsm", [
        dict(modelo="EXISTE", sku="1", descripcion="Y", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
    ])
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["SOLO241", "500", "AMOLADORA", "LACELA", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
            # Mismo Modelo normalizado dos veces (mayúsc/minúsc) -> ambiguo.
            ["AMBIG", "601", "A", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
            ["ambig", "602", "B", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
            # Mismo SKU en dos CODIGO distintos -> ambiguo por SKU.
            ["SKUA", "700", "C", "M", "F", "S", "MAQUINARIA", "03", "VIGENTE"],
            ["SKUB", "700", "D", "M", "F", "S", "MAQUINARIA", "04", "VIGENTE"],
            # Modelo y SKU que, cada uno por su lado, resuelven a registros distintos.
            ["CONF1", "800", "E", "M", "F", "S", "MAQUINARIA", "05", "VIGENTE"],
            ["CONF2", "900", "G", "M", "F", "S", "MAQUINARIA", "06", "VIGENTE"],
        ],
        sistemas_rows=[],
    )
    return settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
    })


def test_existe_en_bd_no_consulta_zk(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="EXISTE", sku=None)
    assert r.clasificacion == "EXISTE_EN_BD"
    assert r.datos is None


def test_existe_en_bd_por_sku(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo=None, sku="1")
    assert r.clasificacion == "EXISTE_EN_BD"


def test_solo_en_zk_coincidencia_unica_por_modelo(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="SOLO241", sku=None)
    assert r.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r.datos["sku"] == "500"
    assert r.datos["descripcion"] == "AMOLADORA"
    assert r.datos["modelo"] == "SOLO241"
    # Campos que ZK nunca aporta no aparecen -- no se inventan.
    assert "aplicacion" not in r.datos
    assert "campo1" not in r.datos


def test_solo_en_zk_coincidencia_unica_por_sku(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo=None, sku="500")
    assert r.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r.datos["modelo"] == "SOLO241"


def test_no_existe_en_bd_ni_en_zk(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="NOEXISTE", sku=None)
    assert r.clasificacion == "NO_EXISTE_EN_BD_NI_ZK"


def test_modelo_ambiguo_en_zk_bloquea(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="AMBIG", sku=None)
    assert r.clasificacion == "MODELO_AMBIGUO_EN_ZK"
    assert r.datos is None
    assert r.total_coincidencias == 2
    # Ajuste 2026-08-31 (regla 3): el bloqueo por Modelo ambiguo ofrece un
    # selector con SKU + Descripción de cada fila, nunca elige una sola.
    assert sorted((c.sku, c.descripcion) for c in r.candidatos) == [("601", "A"), ("602", "B")]


def test_sku_unico_de_un_modelo_ambiguo_resuelve_su_fila_exacta(caso):
    """Ajuste 2026-08-31 (regla 1): "AMBIG"/"ambig" normalizan al mismo
    CODIGO, pero 601 y 602 son SKU únicos que identifican cada uno su propia
    fila física -- buscar por ese SKU ya NO bloquea solo porque el Modelo
    esté repetido en ZK_ORDENAMIENTO.xlsx."""
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo=None, sku="601")
    assert r.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r.datos["sku"] == "601"
    assert r.datos["descripcion"] == "A"
    assert r.datos["modelo"] == "AMBIG"  # CODIGO normalizado de ESA fila

    r2 = add_from_zk_service.resolver_identidad_zk(caso, modelo=None, sku="602")
    assert r2.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r2.datos["sku"] == "602"
    assert r2.datos["descripcion"] == "B"
    assert r2.datos["modelo"] == "AMBIG"  # "ambig" normaliza igual que "AMBIG"


def test_modelo_y_sku_unico_de_fila_ambigua_permite_crear(caso):
    """Ajuste 2026-08-31 (regla 4): Modelo Y SKU juntos se permiten si el SKU
    pertenece a esa MISMA fila, aunque el CODIGO esté duplicado."""
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="AMBIG", sku="601")
    assert r.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r.datos["sku"] == "601"

    r2 = add_from_zk_service.resolver_identidad_zk(caso, modelo="ambig", sku="602")
    assert r2.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r2.datos["sku"] == "602"


def test_sku_ambiguo_en_zk_bloquea(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo=None, sku="700")
    assert r.clasificacion == "SKU_AMBIGUO_EN_ZK"
    assert r.datos is None
    assert r.total_coincidencias == 2


def test_modelo_y_sku_apuntan_a_registros_distintos(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="CONF1", sku="900")
    assert r.clasificacion == "MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS"
    assert r.datos is None


def test_modelo_y_sku_del_mismo_registro_no_es_conflicto(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="SOLO241", sku="500")
    assert r.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"


def test_identidad_incompleta_sin_modelo_ni_sku(caso):
    r = add_from_zk_service.resolver_identidad_zk(caso, modelo="", sku=None)
    assert r.clasificacion == "IDENTIDAD_INCOMPLETA"


def test_zk_no_disponible(caso, tmp_path):
    roto = caso.model_copy(update={"ZK_PATH": tmp_path / "no-existe.xlsx"})
    r = add_from_zk_service.resolver_identidad_zk(roto, modelo="SOLO241", sku=None)
    assert r.clasificacion == "ZK_NO_DISPONIBLE"
    # Nunca se filtra la ruta del servidor ni una traza de Python.
    assert str(tmp_path) not in r.mensaje


def test_auto_prueba_modelo_y_luego_sku(caso):
    por_modelo = add_from_zk_service.resolver_identidad_zk_auto(caso, "SOLO241")
    assert por_modelo.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"

    por_sku = add_from_zk_service.resolver_identidad_zk_auto(caso, "500")
    assert por_sku.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert por_sku.datos["modelo"] == "SOLO241"

    ninguno = add_from_zk_service.resolver_identidad_zk_auto(caso, "NOEXISTE")
    assert ninguno.clasificacion == "NO_EXISTE_EN_BD_NI_ZK"


def test_auto_no_combina_modelo_y_sku_de_filas_distintas(caso):
    # "700" es SKU ambiguo (SKUA/SKUB); "auto" no debe confundirlo con un
    # Modelo real ni generar un falso conflicto: el camino de Modelo no
    # encuentra nada, así que cae al camino de SKU y reporta la ambigüedad.
    r = add_from_zk_service.resolver_identidad_zk_auto(caso, "700")
    assert r.clasificacion == "SKU_AMBIGUO_EN_ZK"


# ---------------------------------------------------------------------------
# Caso real (2026-08-31): BK-GS800Y-SP-001 duplicado por un espacio de más al
# final, con SKU 28040/28085 únicos cada uno para su propia fila física.
# Reproduce SISTEMAS también duplicado (así es en ZK_ORDENAMIENTO.xlsx real)
# para probar que codigo_familia/codigo_subfamilia también se desambiguan
# por SKU, no solo los campos de TOTAL_ZK.
# ---------------------------------------------------------------------------

@pytest.fixture
def caso_real(settings, tmp_path):
    bd = build_bd(tmp_path / "bd.xlsm", [])
    zk = build_zk(
        tmp_path / "zk.xlsx",
        total_zk_rows=[
            ["BK-GS800Y-SP-001 ", "28040", "CEPILLO DE BARRIDO P/BK-GS800Y-SP-001", "SAFARI",
             "SR0101 - REPUESTOS", "OTROS", "MAQUINARIA", "01", "VIGENTE"],
            ["BK-GS800Y-SP-001", "28085", "CEPILLO DE BARRIDO P/BK-GS800Y", "SAFARI",
             "SR0101 - REPUESTOS", "OTROS", "MAQUINARIA", "02", "VIGENTE"],
        ],
        sistemas_rows=[
            ["BK-GS800Y-SP-001", "28040", "0228", "SR0101 - REPUESTOS", "35", "OTROS", "nombre A", ""],
            ["BK-GS800Y-SP-001", "28085", "0228", "SR0101 - REPUESTOS", "35", "OTROS", "nombre B", ""],
        ],
    )
    return settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
    })


def test_caso_real_sku_28085_resuelve_su_propia_fila(caso_real):
    r = add_from_zk_service.resolver_identidad_zk(caso_real, modelo=None, sku="28085")
    assert r.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r.datos["modelo"] == "BK-GS800Y-SP-001"
    assert r.datos["sku"] == "28085"
    assert r.datos["descripcion"] == "CEPILLO DE BARRIDO P/BK-GS800Y"
    assert r.datos["codigo_familia"] == "0228"  # SISTEMAS también desambiguado por SKU


def test_caso_real_sku_28040_resuelve_su_propia_fila(caso_real):
    r = add_from_zk_service.resolver_identidad_zk(caso_real, modelo=None, sku="28040")
    assert r.clasificacion == "SOLO_EN_ZK_COINCIDENCIA_UNICA"
    assert r.datos["modelo"] == "BK-GS800Y-SP-001"
    assert r.datos["sku"] == "28040"
    assert r.datos["descripcion"] == "CEPILLO DE BARRIDO P/BK-GS800Y-SP-001"


def test_caso_real_buscar_solo_modelo_muestra_las_dos_opciones_sin_elegir(caso_real):
    r = add_from_zk_service.resolver_identidad_zk(caso_real, modelo="BK-GS800Y-SP-001", sku=None)
    assert r.clasificacion == "MODELO_AMBIGUO_EN_ZK"
    assert r.datos is None
    assert r.total_coincidencias == 2
    assert sorted((c.sku, c.descripcion) for c in r.candidatos) == [
        ("28040", "CEPILLO DE BARRIDO P/BK-GS800Y-SP-001"),
        ("28085", "CEPILLO DE BARRIDO P/BK-GS800Y"),
    ]
