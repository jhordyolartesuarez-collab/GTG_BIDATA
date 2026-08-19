"""Categoría F del plan de pruebas: VIGENTE. Integración sobre ZK real (solo
lectura) + simulaciones de fuente no disponible / duplicado (sin tocar el Excel)."""
from __future__ import annotations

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


def test_zk_sin_duplicados_reales(settings):
    """Canario de regresión: la auditoría Etapa 1 confirmó 0 CODIGO duplicados en TOTAL_ZK."""
    cache = get_zk_cache(settings)
    assert cache.duplicados == {}
