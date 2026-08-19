"""Categoría I del plan de pruebas: dashboard. Integración sobre datos reales."""
from __future__ import annotations

import pytest

from app.services import dashboard_service
from app.services.dashboard_service import (
    calcular_completo,
    calcular_resumen,
    resumen_por_familia,
    resumen_por_linea_negocio,
    resumen_por_marca,
    resumen_por_subfamilia,
)


def test_totales_consistentes(settings, total_productos):
    r = calcular_resumen(settings)
    assert r.total_productos == total_productos
    # COMPLETO = sin ningún Error Campo/Valor; PENDIENTE = con al menos uno.
    assert r.productos_completos + r.productos_pendientes == r.total_productos
    assert r.productos_pendientes == r.productos_con_errores_campo_valor
    assert r.vigente + r.descontinuado + r.vigente_no_determinado == r.total_productos


def test_cifras_coinciden_con_auditoria_etapa_1(settings, total_productos):
    """Las cifras de la auditoría de la Etapa 1 que siguen siendo estables se
    comprueban tal cual; `vigente`/`descontinuado` NO lo son -- dependen de
    ZK y de las altas reales (7368 -> 7374 al darse de alta 6 productos
    VIGENTE), así que se comprueba la invariante: particionan el total y el
    grueso del catálogo sigue vigente. Congelar el absoluto solo garantiza
    que la prueba vuelva a romperse en la siguiente alta."""
    r = calcular_resumen(settings)
    # `productos_sin_especificaciones`/`productos_con_huecos_intermedios` se
    # retiraron: quedaron unificados bajo el indicador único de la fase
    # 2026-08-13. Los 11 sin especificaciones siguen contándose ahí dentro.
    assert r.productos_con_errores_campo_valor == r.productos_pendientes
    assert r.vigente + r.descontinuado + r.vigente_no_determinado == total_productos
    assert r.vigente > r.descontinuado * 10
    assert r.descontinuado > 0


def test_agrupacion_por_marca_suma_el_total(settings, total_productos):
    grupos = resumen_por_marca(settings)
    assert sum(g.total for g in grupos) == total_productos


def test_agrupacion_por_familia_suma_el_total(settings, total_productos):
    grupos = resumen_por_familia(settings)
    assert sum(g.total for g in grupos) == total_productos


def test_agrupacion_por_subfamilia_suma_el_total(settings, total_productos):
    grupos = resumen_por_subfamilia(settings)
    assert sum(g.total for g in grupos) == total_productos


def test_agrupacion_por_linea_de_negocio(settings, total_productos):
    grupos = resumen_por_linea_negocio(settings)
    nombres = {g.nombre for g in grupos}
    assert {"AUTOPARTES", "MAQUINARIA", "REPUESTOS", "MERCHANDISING", "OTROS"}.issubset(nombres)
    assert sum(g.total for g in grupos) == total_productos


def test_no_usa_rangos_fijos_como_el_excel():
    """Verificación estática: el CÓDIGO (sin contar el docstring del módulo,
    que menciona el hallazgo a propósito) no debe contener literales de rango
    tipo '$D$2:$D$7542' (el hallazgo de riesgo #3 de la auditoría Etapa 1)."""
    import inspect
    import re

    from app.services import dashboard_service

    source = inspect.getsource(dashboard_service)
    codigo_sin_docstring = re.sub(r'"""[\s\S]*?"""', "", source, count=1)
    assert "7542" not in codigo_sin_docstring
    assert "$D$2" not in codigo_sin_docstring


def test_completo_coincide_con_endpoints_individuales(settings):
    r = calcular_completo(settings, force_reload=True)
    assert r.summary.model_dump() == calcular_resumen(settings).model_dump()
    assert [g.model_dump() for g in r.por_marca] == [g.model_dump() for g in resumen_por_marca(settings)]
    assert [g.model_dump() for g in r.por_familia] == [g.model_dump() for g in resumen_por_familia(settings)]
    assert [g.model_dump() for g in r.por_subfamilia] == [
        g.model_dump() for g in resumen_por_subfamilia(settings)
    ]
    assert [g.model_dump() for g in r.por_linea_negocio] == [
        g.model_dump() for g in resumen_por_linea_negocio(settings)
    ]


def test_completo_segunda_llamada_usa_cache_por_huella(settings):
    r1 = calcular_completo(settings, force_reload=True)
    assert r1.metadata.cached is False
    r2 = calcular_completo(settings)
    assert r2.metadata.cached is True
    assert r2.summary == r1.summary


def test_completo_force_reload_ignora_cache(settings):
    r1 = calcular_completo(settings)
    r2 = calcular_completo(settings, force_reload=True)
    assert r2.metadata.cached is False
    assert r1.summary == r2.summary


def test_completo_fingerprint_cambia_si_cambia_el_origen(settings, tmp_path, monkeypatch):
    """Simula un XLSM modificado (copia con contenido distinto, nunca el
    original) para confirmar que la caché del dashboard se invalida por
    huella de origen, no solo por tiempo."""
    from app.services import excel_reader

    r1 = calcular_completo(settings, force_reload=True)

    fake_xlsm = tmp_path / "fake.xlsm"
    fake_xlsm.write_bytes(settings.EXCEL_PATH.read_bytes() + b"\x00")
    monkeypatch.setattr(settings, "EXCEL_PATH", fake_xlsm)
    excel_reader.invalidate_cache()
    try:
        r2 = calcular_completo(settings)
    finally:
        excel_reader.invalidate_cache()

    assert r2.metadata.xlsm_fingerprint != r1.metadata.xlsm_fingerprint
    assert r2.metadata.cached is False


def test_completo_fingerprint_cambia_si_cambia_zk(settings, tmp_path, monkeypatch):
    """Objetivo 5 (fase de cierre 2026-08-06): un cambio SOLO en ZK_ORDENAMIENTO.xlsx
    (VIGENTE), sin tocar el XLSM principal, también debe invalidar la caché del
    dashboard -- antes esta fase solo tenía cubierto el caso del XLSM."""
    from app.services import vigente_service

    r1 = calcular_completo(settings, force_reload=True)

    fake_zk = tmp_path / "fake_zk.xlsx"
    fake_zk.write_bytes(settings.ZK_PATH.read_bytes() + b"\x00")
    monkeypatch.setattr(settings, "ZK_PATH", fake_zk)
    vigente_service.invalidate_cache()
    try:
        r2 = calcular_completo(settings)
    finally:
        vigente_service.invalidate_cache()

    assert r2.metadata.zk_fingerprint != r1.metadata.zk_fingerprint
    assert r2.metadata.xlsm_fingerprint == r1.metadata.xlsm_fingerprint  # el XLSM no cambió
    assert r2.metadata.cached is False


def test_completo_no_envenena_la_cache_si_falla_a_mitad_del_calculo(settings, total_productos, monkeypatch):
    """Objetivo 5: si el cálculo falla a mitad de camino (ZK inaccesible, por
    ejemplo), no debe quedar una caché parcial/corrupta -- la siguiente
    llamada debe reintentar el cálculo completo, nunca servir un resultado a
    medias."""
    from app.core.exceptions import ExcelFileNotFoundError
    from app.services import dashboard_service

    calcular_completo(settings, force_reload=True)  # cachea un resultado bueno

    def _boom(*_a, **_kw):
        raise ExcelFileNotFoundError("ZK simulado inaccesible durante el cálculo")

    # dashboard_service importa `consultar_vigente` con `from ... import` --
    # el parche debe apuntar al nombre ya vinculado en ESTE módulo, no en
    # vigente_service (donde vive la función original), o no tendría efecto.
    monkeypatch.setattr(dashboard_service, "consultar_vigente", _boom)
    # force_reload=True se salta la lectura de la caché y fuerza el paso por
    # _calcular_completo_sin_cache -- no hace falta tocar los globales a mano.
    with pytest.raises(ExcelFileNotFoundError):
        calcular_completo(settings, force_reload=True)
    monkeypatch.undo()

    # Tras el fallo, ninguna caché parcial quedó activa -- una llamada normal
    # vuelve a calcular desde cero con éxito.
    r = calcular_completo(settings, force_reload=True)
    assert r.summary.total_productos == total_productos


def _fake_dashboard(total: int) -> "DashboardComplete":
    from app.models.dashboard import DashboardComplete, DashboardMetadata, DashboardSummary

    return DashboardComplete(
        summary=DashboardSummary(
            total_productos=total, productos_completos=0, productos_pendientes=0,
            ft_web_actual_si=0, ft_web_actual_no=0, ft_web_propuesto_si=0,
            ft_web_propuesto_no=0, vigente=0, descontinuado=0, vigente_no_determinado=0,
            productos_con_errores_campo_valor=0, total_incidencias_campo_valor=0,
            pendientes_aplicacion=0, pendientes_recomendaciones=0, pendientes_observaciones=0,
            pendientes_accesorios=0, pendientes_medidas=0, pendientes_peso=0, pendientes_empaque=0,
        ),
        por_marca=[], por_familia=[], por_subfamilia=[], por_linea_negocio=[],
        metadata=DashboardMetadata(generated_at="2026-01-01T00:00:00Z", calc_ms=0.0, cached=False,
                                    xlsm_fingerprint="fp", zk_fingerprint="fp"),
    )


def test_dos_rutas_con_la_misma_huella_de_contenido_no_se_contaminan(tmp_path, monkeypatch):
    """Regresión (fase de endurecimiento SMB, 2026-08-06): antes de esta
    corrección, la clave de `_complete_cache`/`_complete_cache_key` era SOLO
    la huella de contenido (mtime+tamaño), sin la ruta -- dos archivos
    DISTINTOS en rutas distintas comparten esa huella si uno se copió del
    otro con `shutil.copy2` (preserva mtime), exactamente como ocurre al
    preparar una copia de prueba o una incorporación a producción. Sin la
    ruta en la clave, esta caché podía devolver el dashboard de la ruta
    ANTERIOR. Se reproduce aquí la colisión de huella a propósito."""
    import shutil
    from app.core.config import Settings
    from app.services import dashboard_service

    excel_a = tmp_path / "a.xlsm"
    excel_a.write_bytes(b"contenido identico")
    zk_a = tmp_path / "zk_a.xlsx"
    zk_a.write_bytes(b"contenido zk identico")
    excel_b = tmp_path / "b.xlsm"
    zk_b = tmp_path / "zk_b.xlsx"
    shutil.copy2(excel_a, excel_b)  # preserva mtime -- misma huella que A
    shutil.copy2(zk_a, zk_b)
    assert excel_a.stat().st_mtime == excel_b.stat().st_mtime
    assert excel_a.stat().st_size == excel_b.stat().st_size

    settings_a = Settings(EXCEL_PATH=excel_a, ZK_PATH=zk_a)
    settings_b = Settings(EXCEL_PATH=excel_b, ZK_PATH=zk_b)

    class _FakeBdCache:
        mtime = 123.0
        size = 10

    class _FakeZkCache:
        mtime = 456.0
        size = 20

    monkeypatch.setattr(dashboard_service, "get_bd_productos_cache", lambda settings: _FakeBdCache())
    monkeypatch.setattr(dashboard_service, "get_zk_cache", lambda settings: _FakeZkCache())

    calls = {"n": 0}

    def _fake_calcular(settings):
        calls["n"] += 1
        return _fake_dashboard(total=100 if settings is settings_a else 200)

    monkeypatch.setattr(dashboard_service, "_calcular_completo_sin_cache", _fake_calcular)
    dashboard_service.invalidate_cache()

    r_a = dashboard_service.calcular_completo(settings_a)
    r_b = dashboard_service.calcular_completo(settings_b)
    assert r_a.summary.total_productos == 100
    assert r_b.summary.total_productos == 200
    assert calls["n"] == 2  # ambas rutas calcularon de verdad, ninguna reutilizó la otra

    # Releer A después de B -- si compartieran slot por huella de contenido,
    # A habría devuelto el resultado de B (o viceversa).
    r_a_otra_vez = dashboard_service.calcular_completo(settings_a)
    assert r_a_otra_vez.summary.total_productos == 100
    assert r_a_otra_vez.metadata.cached is True
    assert calls["n"] == 2  # cache hit real, no una tercera recarga

    dashboard_service.invalidate_cache(settings_a)
    assert dashboard_service._complete_cache_by_path.get(dashboard_service._path_key(settings_a)) is None
    assert dashboard_service._complete_cache_by_path.get(dashboard_service._path_key(settings_b)) is not None
    dashboard_service.invalidate_cache()


# ===========================================================================
# Definiciones unificadas del dashboard (fase 2026-08-13):
#   COMPLETO  = producto SIN ningún Error Campo/Valor
#   PENDIENTE = producto CON al menos un Error Campo/Valor
# ===========================================================================

def test_grupos_completos_mas_pendientes_igual_al_total(settings):
    for grupos in (resumen_por_marca(settings), resumen_por_familia(settings),
                   resumen_por_linea_negocio(settings)):
        for g in grupos:
            assert g.completos + g.pendientes == g.total, g.nombre


def test_grupos_porcentajes_suman_cien(settings):
    """Completo% + pendiente% == 100, salvo diferencia mínima por redondeo a
    dos decimales."""
    for g in resumen_por_marca(settings):
        assert abs(g.porcentaje_completo + g.porcentaje_pendiente - 100.0) <= 0.01, g.nombre


def test_grupos_porcentaje_coincide_con_las_cantidades(settings):
    for g in resumen_por_marca(settings):
        assert g.porcentaje_completo == round(100 * g.completos / g.total, 2)
        assert g.porcentaje_pendiente == round(100 * g.pendientes / g.total, 2)


def test_grupo_vacio_no_divide_entre_cero():
    """Un grupo sin productos da 0.0 en ambos porcentajes en vez de reventar."""
    from app.services.dashboard_service import _build_breakdown

    g = _build_breakdown("GRUPO VACIO", total=0, completos=0)
    assert g.porcentaje_completo == 0.0
    assert g.porcentaje_pendiente == 0.0
    assert g.completos + g.pendientes == g.total == 0


def test_ningun_producto_se_cuenta_dos_veces_en_un_grupo(settings, total_productos):
    """Cada producto pertenece a exactamente un grupo por criterio."""
    for grupos in (resumen_por_marca(settings), resumen_por_familia(settings),
                   resumen_por_linea_negocio(settings)):
        assert sum(g.total for g in grupos) == total_productos
        assert len({g.nombre for g in grupos}) == len(grupos)  # sin nombres repetidos


def test_indicadores_retirados_ya_no_existen(settings):
    """Los indicadores ambiguos se eliminaron del modelo, no solo de la
    pantalla: si alguien los reintroduce, esta prueba lo detecta."""
    campos = set(calcular_resumen(settings).model_dump().keys())
    retirados = {
        "completos_avance_propuesto", "incompletos_avance_propuesto", "porcentaje_completitud",
        "productos_sin_especificaciones", "productos_con_huecos_intermedios",
        "total_errores_campo_valor",
    }
    assert campos & retirados == set()
    assert {"productos_completos", "productos_pendientes", "productos_con_errores_campo_valor",
            "total_incidencias_campo_valor"} <= campos

    campos_grupo = set(resumen_por_marca(settings)[0].model_dump().keys())
    assert campos_grupo & {"incompletos", "porcentaje_completitud",
                           "productos_con_errores_campo_valor"} == set()
    assert {"completos", "pendientes", "porcentaje_completo", "porcentaje_pendiente"} <= campos_grupo


def test_errores_campo_valor_cuenta_productos_unicos_no_incidencias(settings):
    """El defecto que corrige esta fase: la tarjeta contaba 38 incidencias
    junto a 33 productos como si fueran magnitudes equiparables."""
    from app.services.dashboard_service import detalle_campo_valor

    resumen = calcular_resumen(settings)
    detalle = detalle_campo_valor(settings)

    assert detalle.total_productos_afectados == resumen.productos_con_errores_campo_valor
    assert detalle.total_incidencias == resumen.total_incidencias_campo_valor
    # Hay más incidencias que productos: son magnitudes distintas a propósito.
    assert detalle.total_incidencias >= detalle.total_productos_afectados
    # Cada producto aparece UNA sola vez en el detalle.
    modelos = [p.modelo for p in detalle.productos]
    assert len(modelos) == len(set(modelos))


def test_detalle_filtra_por_tipo_de_error(settings):
    from app.services.dashboard_service import detalle_campo_valor

    completo = detalle_campo_valor(settings)
    assert completo.por_tipo, "deberia haber al menos un tipo de error en los datos reales"
    tipo = next(iter(completo.por_tipo))

    filtrado = detalle_campo_valor(settings, tipo=tipo)
    assert filtrado.tipo_filtrado == tipo
    assert all(any(i.tipo == tipo for i in p.incidencias) for p in filtrado.productos)
    # Los totales globales no cambian al filtrar: el filtro es de presentación.
    assert filtrado.total_productos_afectados == completo.total_productos_afectados


def test_detalle_reporta_pareja_y_columnas_afectadas(settings):
    from app.services.dashboard_service import detalle_campo_valor

    detalle = detalle_campo_valor(settings)
    con_pareja = [
        i for p in detalle.productos for i in p.incidencias if i.numero_pareja is not None
    ]
    assert con_pareja, "los datos reales tienen incidencias con pareja concreta"
    for i in con_pareja[:20]:
        assert i.columna_campo == f"Campo{i.numero_pareja}"
        assert i.columna_valor == f"Valor{i.numero_pareja}"


def test_backend_y_definicion_de_pendiente_coinciden_con_el_listado(settings):
    """El dashboard y el listado deben coincidir en qué productos tienen
    error: ambos consumen validation_service, no dos reglas paralelas."""
    from app.services.listing_service import listar_productos

    resumen = calcular_resumen(settings)
    con_errores = listar_productos(settings, page=1, page_size=1, con_errores=True)
    assert con_errores.total_items == resumen.productos_con_errores_campo_valor


# ===========================================================================
# Caché PERSISTENTE / stale-while-revalidate (fase 2026-08-13)
# ===========================================================================

@pytest.fixture
def swr_settings(settings, tmp_path):
    """Copia aislada del origen + DATA_DIR propio, para no tocar ni el Excel
    real ni la caché persistente del despliegue."""
    import shutil

    bd = tmp_path / "bd.xlsm"
    zk = tmp_path / "zk.xlsx"
    shutil.copy2(settings.EXCEL_PATH, bd)
    shutil.copy2(settings.ZK_PATH, zk)
    aislado = settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "DATA_DIR": tmp_path,
        "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None, "ENFORCE_PRODUCTION_PATH_GUARD": False,
    })
    yield aislado
    _arranque_en_frio()


def _arranque_en_frio():
    """Vacía TODA la caché de proceso: equivale a reiniciar el backend."""
    from app.services import excel_reader, vigente_service

    excel_reader.invalidate_cache()
    vigente_service.invalidate_cache()
    dashboard_service.invalidate_cache()


def _esperar_refresco(settings, timeout=180):
    import time

    t0 = time.perf_counter()
    while dashboard_service.esta_refrescando(settings) and time.perf_counter() - t0 < timeout:
        time.sleep(0.1)
    assert not dashboard_service.esta_refrescando(settings), "la revalidación no terminó a tiempo"


def test_arranque_sin_cache_reconstruye_correctamente(swr_settings, total_productos):
    _arranque_en_frio()
    assert not dashboard_service._cache_file(swr_settings).exists()
    r = dashboard_service.calcular_completo_swr(swr_settings)
    assert r.summary.total_productos == total_productos
    assert dashboard_service._cache_file(swr_settings).exists(), "debió persistir la caché"


def test_arranque_con_cache_valido_responde_sin_esperar_el_recalculo(swr_settings):
    import time

    _arranque_en_frio()
    referencia = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    _arranque_en_frio()   # simula reiniciar el backend: memoria vacía, disco intacto
    t0 = time.perf_counter()
    r = dashboard_service.calcular_completo_swr(swr_settings)
    transcurrido = time.perf_counter() - t0

    assert r.metadata.persistido is True
    assert r.summary.model_dump() == referencia.summary.model_dump()
    # El recálculo completo cuesta segundos; servir la caché de disco debe ser
    # inmediato. Umbral holgado para no depender de la velocidad de la máquina.
    assert transcurrido < 1.5, f"tardó {transcurrido:.2f}s: no se sirvió desde la caché persistente"
    _esperar_refresco(swr_settings)


def test_origen_cambiado_sirve_datos_anteriores_marcados_como_actualizando(swr_settings):
    from app.services import excel_reader, vigente_service

    _arranque_en_frio()
    previo = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    swr_settings.EXCEL_PATH.touch()   # el origen cambió
    excel_reader.invalidate_cache()
    vigente_service.invalidate_cache()

    r = dashboard_service.calcular_completo_swr(swr_settings)
    assert r.metadata.stale is True, "debe declarar que son datos anteriores"
    assert r.metadata.actualizando is True, "debe declarar que hay un recálculo en curso"
    assert r.summary.model_dump() == previo.summary.model_dump(), "nunca una pantalla vacía"

    _esperar_refresco(swr_settings)
    fresco = dashboard_service.calcular_completo_swr(swr_settings)
    assert fresco.metadata.stale is False
    assert fresco.metadata.actualizando is False


def test_cache_corrupta_no_sustituye_a_datos_validos(swr_settings, total_productos):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    dashboard_service._cache_file(swr_settings).write_text("{ esto no es JSON", encoding="utf-8")
    _arranque_en_frio()

    r = dashboard_service.calcular_completo_swr(swr_settings)
    assert r.summary.total_productos == total_productos, "debió recalcular, no servir basura"
    _esperar_refresco(swr_settings)


def test_cache_de_otra_version_se_descarta(swr_settings):
    import json

    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    archivo = dashboard_service._cache_file(swr_settings)
    payload = json.loads(archivo.read_text(encoding="utf-8"))
    payload["version"] = dashboard_service._CACHE_VERSION - 1
    archivo.write_text(json.dumps(payload), encoding="utf-8")

    assert dashboard_service._load_persisted(swr_settings) is None


def test_escritura_de_la_cache_es_atomica(swr_settings):
    """No debe quedar ningún temporal, y el archivo final siempre es un JSON
    completo -- se escribe aparte y se renombra con os.replace()."""
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    archivo = dashboard_service._cache_file(swr_settings)
    assert archivo.exists()
    assert dashboard_service._load_persisted(swr_settings) is not None
    temporales = list(swr_settings.DATA_DIR.glob("dashboard_cache_*.tmp_*"))
    assert temporales == [], f"quedaron temporales sin renombrar: {temporales}"


def test_fallo_de_reconciliacion_conserva_el_ultimo_dato_valido(swr_settings, monkeypatch):
    from app.core.exceptions import ExcelFileNotFoundError
    from app.services import excel_reader, vigente_service

    _arranque_en_frio()
    bueno = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    swr_settings.EXCEL_PATH.touch()
    excel_reader.invalidate_cache()
    vigente_service.invalidate_cache()

    def _boom(*_a, **_kw):
        raise ExcelFileNotFoundError("origen inaccesible simulado")

    monkeypatch.setattr(dashboard_service, "_calcular_completo_sin_cache", _boom)
    dashboard_service.solicitar_refresco(swr_settings)
    _esperar_refresco(swr_settings)
    monkeypatch.undo()

    r = dashboard_service.calcular_completo_swr(swr_settings)
    assert r.summary.model_dump() == bueno.summary.model_dump(), "se perdió el último dato válido"
    assert r.metadata.stale is True, "y debe seguir avisando de que están desactualizados"
    _esperar_refresco(swr_settings)


def test_no_hay_reconstrucciones_concurrentes(swr_settings):
    from app.services import excel_reader, vigente_service

    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    swr_settings.EXCEL_PATH.touch()
    excel_reader.invalidate_cache()
    vigente_service.invalidate_cache()

    lanzados = sum(1 for _ in range(5) if dashboard_service.solicitar_refresco(swr_settings))
    assert lanzados == 1, f"5 solicitudes simultáneas lanzaron {lanzados} reconstrucciones"
    _esperar_refresco(swr_settings)


def test_reinicio_del_backend_mantiene_el_ultimo_estado_valido(swr_settings):
    _arranque_en_frio()
    antes = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    for _ in range(3):   # tres "reinicios" seguidos
        _arranque_en_frio()
        despues = dashboard_service.calcular_completo_swr(swr_settings)
        assert despues.summary.model_dump() == antes.summary.model_dump()
        _esperar_refresco(swr_settings)


def test_force_reload_recalcula_de_forma_sincrona(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    r = dashboard_service.calcular_completo_swr(swr_settings, force_reload=True)
    assert r.metadata.cached is False, "Reintentar debe traer el dato recién calculado"
    assert r.metadata.stale is False


def test_la_cache_no_lleva_la_ruta_del_excel_en_el_nombre(swr_settings):
    """El directorio de datos no debe filtrar dónde vive el Excel productivo."""
    nombre = dashboard_service._cache_file(swr_settings).name
    assert "192.168" not in nombre
    assert swr_settings.EXCEL_PATH.stem not in nombre
    assert nombre.startswith("dashboard_cache_") and nombre.endswith(".json")


# --------------------------------------------------------------------------
# Accesos al sistema de archivos por construcción (optimización 2026-08-19)
#
# `consultar_vigente` se llamaba una vez POR PRODUCTO y cada llamada resolvía
# la caché del ZK por su cuenta: `Path.resolve()` + `Path.stat()`, dos accesos
# al sistema de archivos multiplicados por 7.577 productos = 15.156 medidos.
# Sobre SMB cada uno es un viaje de red (~7,4 ms), y eso convertía la
# agregación en minutos. Estas pruebas fijan el límite para que no vuelva.
# --------------------------------------------------------------------------

def _contar_accesos(monkeypatch, ruta_objetivo):
    """Cuenta stat()+resolve() sobre un archivo concreto."""
    from pathlib import Path

    contador = {"n": 0}
    objetivo = ruta_objetivo.name
    stat_original = Path.stat
    resolve_original = Path.resolve

    def stat_contando(self, *a, **k):
        if self.name == objetivo:
            contador["n"] += 1
        return stat_original(self, *a, **k)

    def resolve_contando(self, *a, **k):
        if self.name == objetivo:
            contador["n"] += 1
        return resolve_original(self, *a, **k)

    monkeypatch.setattr(Path, "stat", stat_contando)
    monkeypatch.setattr(Path, "resolve", resolve_contando)
    return contador


def test_una_construccion_completa_no_toca_el_zk_por_producto(swr_settings, monkeypatch, total_productos):
    """Límite duro: 4 accesos (dos por libro), no uno por producto."""
    _arranque_en_frio()
    dashboard_service._calcular_completo_sin_cache(swr_settings)  # deja los libros en memoria

    contador = _contar_accesos(monkeypatch, swr_settings.ZK_PATH)
    resultado = dashboard_service._calcular_completo_sin_cache(swr_settings)

    assert resultado.summary.total_productos == total_productos
    assert contador["n"] <= 4, (
        f"{contador['n']} accesos al ZK para {total_productos} productos: la caché del ZK "
        "volvió a resolverse dentro del bucle"
    )


def test_las_consultas_de_un_solo_producto_siguen_validando_frescura(swr_settings, monkeypatch):
    """La optimización NO debe desactivar la comprobación por llamada suelta:
    sin `cache=`, `consultar_vigente` sigue comprobando el archivo."""
    from app.services import vigente_service

    _arranque_en_frio()
    vigente_service.get_zk_cache(swr_settings)

    contador = _contar_accesos(monkeypatch, swr_settings.ZK_PATH)
    vigente_service.consultar_vigente(swr_settings, "241208")
    assert contador["n"] >= 1, "una consulta suelta debe seguir comprobando la frescura del ZK"


def test_un_cambio_de_firma_del_zk_sigue_invalidando(swr_settings):
    """Pasar la caché ya resuelta no puede ocultar un ZK que cambió entre
    peticiones: la construcción siguiente debe volver a leerlo."""
    import os
    import time as _t

    from app.services import vigente_service

    _arranque_en_frio()
    primera = vigente_service.get_zk_cache(swr_settings)

    nuevo_mtime = primera.mtime + 10
    os.utime(swr_settings.ZK_PATH, (nuevo_mtime, nuevo_mtime))
    _t.sleep(0.01)

    segunda = vigente_service.get_zk_cache(swr_settings)
    assert segunda.mtime != primera.mtime, "un ZK con firma nueva debe recargarse"


def test_el_resultado_es_identico_producto_por_producto(swr_settings):
    """Equivalencia exacta: pasar la caché resuelta no cambia ni un valor."""
    _arranque_en_frio()
    fuentes = dashboard_service._resolver_fuentes(swr_settings)

    con_cache = [
        (p.modelo, p.sku, v.estado, len(a.errores_bloqueantes), f.ft_web_propuesto)
        for p, a, f, v in dashboard_service._iter_evaluated_products(swr_settings, fuentes)
    ]
    sin_cache = [
        (p.modelo, p.sku, v.estado, len(a.errores_bloqueantes), f.ft_web_propuesto)
        for p, a, f, v in dashboard_service._iter_evaluated_products(swr_settings, None)
    ]
    assert con_cache == sin_cache
