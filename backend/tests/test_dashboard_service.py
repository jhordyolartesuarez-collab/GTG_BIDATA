"""Categoría I del plan de pruebas: dashboard. Integración sobre datos reales."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.exceptions import ExcelFileNotFoundError
from app.services import dashboard_service, excel_reader, vigente_service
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
    # _calcular_conjunto_sin_cache -- no hace falta tocar los globales a mano.
    with pytest.raises(ExcelFileNotFoundError):
        calcular_completo(settings, force_reload=True)
    monkeypatch.undo()

    # Tras el fallo, ninguna caché parcial quedó activa -- una llamada normal
    # vuelve a calcular desde cero con éxito.
    r = calcular_completo(settings, force_reload=True)
    assert r.summary.total_productos == total_productos


def _fake_conjunto(total: int):
    """Conjunto (resumen+detalle) mínimo y COHERENTE: sin errores Campo/Valor,
    así que el detalle va vacío y las invariantes se cumplen."""
    from app.models.dashboard import CampoValorDetalle

    return dashboard_service.ConjuntoDashboard(
        completo=_fake_dashboard(total),
        detalle=CampoValorDetalle(
            total_productos_afectados=0, total_incidencias=0,
            por_tipo={}, productos=[], tipo_filtrado=None,
        ),
    )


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
        return _fake_conjunto(total=100 if settings is settings_a else 200)

    monkeypatch.setattr(dashboard_service, "_calcular_conjunto_sin_cache", _fake_calcular)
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


def test_detalle_reporta_pareja_y_columnas_afectadas():
    """La incidencia de una pareja concreta N debe reportar Campo{N}/Valor{N}.

    Fixture SINTÉTICA a propósito (2026-08-27). Antes esta prueba leía el
    XLSM productivo y exigía `assert con_pareja` -- es decir, exigía que
    producción CONTUVIERA incidencias de pareja. Dejó de pasar cuando el
    equipo terminó de limpiar los datos: hoy quedan 7 incidencias reales y
    todas son NO_TECHNICAL_SPECIFICATIONS, un código de PRODUCTO que lleva
    `numero_pareja=None` por definición, así que el filtro daba [].

    Eso era un fallo por dato limpio, no por regresión. La garantía que la
    prueba quería cubrir nunca fue "producción está sucia", sino el MAPEO
    número de pareja -> nombre de columna en `_a_producto_con_errores`. Se
    conserva esa garantía y se elimina la dependencia del dato productivo;
    la aserción NO se relajó para acomodar el dato de hoy.
    """
    from app.services.audit_service import _build_synthetic_product
    from app.services.dashboard_service import _a_producto_con_errores
    from app.services.validation_service import validar_campo_valor

    # Pareja 1 completa; 3 con campo sin valor; 5 con valor sin campo; 2 y 4
    # quedan como huecos intermedios. Cubre los tres códigos que SÍ llevan
    # número de pareja, no solo uno.
    product = _build_synthetic_product({
        "modelo": "MOD-SINTETICO", "sku": "SKU-SINTETICO",
        "campo1": "Material", "valor1": "Acero",
        "campo3": "Peso",
        "valor5": "Rojo",
    })
    bloqueantes = [i for i in validar_campo_valor(product)[0] if i.bloqueante]
    detalle = _a_producto_con_errores(product, bloqueantes)

    con_pareja = [i for i in detalle.incidencias if i.numero_pareja is not None]
    assert con_pareja, "la fixture debe generar incidencias con pareja concreta"
    for i in con_pareja:
        assert i.columna_campo == f"Campo{i.numero_pareja}"
        assert i.columna_valor == f"Valor{i.numero_pareja}"

    # Y el código de PRODUCTO sigue sin pareja: es la otra mitad del contrato.
    sin_pareja = [i for i in detalle.incidencias if i.numero_pareja is None]
    for i in sin_pareja:
        assert i.columna_campo is None and i.columna_valor is None


def test_detalle_productivo_respeta_el_mapeo_de_pareja(settings):
    """Sobre el dato productivo REAL: no se exige que existan incidencias de
    pareja (producción puede estar limpia, y hoy lo está), pero si existen,
    el mapeo debe cumplirse. Invariante sobre el dato vivo que no se rompe
    porque alguien corrija productos."""
    from app.services.dashboard_service import detalle_campo_valor

    detalle = detalle_campo_valor(settings)
    for p in detalle.productos:
        for i in p.incidencias:
            if i.numero_pareja is None:
                assert i.columna_campo is None and i.columna_valor is None
            else:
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

    monkeypatch.setattr(dashboard_service, "_calcular_conjunto_sin_cache", _boom)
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
    dashboard_service._calcular_conjunto_sin_cache(swr_settings)  # deja los libros en memoria

    contador = _contar_accesos(monkeypatch, swr_settings.ZK_PATH)
    resultado = dashboard_service._calcular_conjunto_sin_cache(swr_settings).completo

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


# --------------------------------------------------------------------------
# Caché del detalle Campo/Valor (2026-08-19)
#
# El detalle sale de la MISMA pasada canónica que el resumen y se guarda con
# él en un solo archivo: no existe un instante en el que uno sea nuevo y el
# otro anterior. Antes, `detalle_campo_valor` recorría los 7.577 productos
# por su cuenta y sin caché -- ~120 s contra el origen productivo.
# --------------------------------------------------------------------------

def _contar_aperturas(monkeypatch):
    """Cuenta aperturas reales de libros (XLSM y ZK)."""
    import openpyxl

    from app.services import excel_reader as _er
    from app.services import vigente_service as _vs

    contador = {"n": 0, "rutas": []}
    original = openpyxl.load_workbook

    def contando(*a, **k):
        contador["n"] += 1
        contador["rutas"].append(Path(str(a[0])).name if a else "?")
        return original(*a, **k)

    monkeypatch.setattr(openpyxl, "load_workbook", contando)
    for modulo in (_er, _vs):
        if hasattr(modulo, "load_workbook"):
            monkeypatch.setattr(modulo, "load_workbook", contando)
    return contador


def test_el_detalle_se_sirve_de_cache_sin_abrir_ningun_excel(swr_settings, monkeypatch):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)   # calienta
    _esperar_refresco(swr_settings)

    contador = _contar_aperturas(monkeypatch)
    detalle = dashboard_service.detalle_campo_valor(swr_settings)

    assert contador["n"] == 0, "no debe abrir ningun libro; abrio: %s" % contador["rutas"]
    assert detalle.total_productos_afectados >= 0


def test_el_detalle_no_vuelve_a_recorrer_los_productos(swr_settings, monkeypatch):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    llamadas = {"n": 0}
    original = dashboard_service._iter_evaluated_products

    def contando(*a, **k):
        llamadas["n"] += 1
        return original(*a, **k)

    monkeypatch.setattr(dashboard_service, "_iter_evaluated_products", contando)
    dashboard_service.detalle_campo_valor(swr_settings)
    assert llamadas["n"] == 0, "con cache valida no debe recorrerse ningun producto"


def test_el_indicador_y_los_productos_unicos_del_detalle_coinciden(swr_settings):
    _arranque_en_frio()
    completo = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)

    assert completo.summary.productos_con_errores_campo_valor == detalle.total_productos_afectados
    assert completo.summary.total_incidencias_campo_valor == detalle.total_incidencias
    claves = [(p.modelo, p.sku, p.excel_row) for p in detalle.productos]
    assert len(set(claves)) == len(claves), "un producto no puede aparecer dos veces"
    assert len(claves) == detalle.total_productos_afectados


def test_un_producto_conserva_todas_sus_incidencias(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)

    for p in detalle.productos:
        assert p.cantidad_incidencias == len(p.incidencias)
        assert p.cantidad_incidencias >= 1
    assert sum(p.cantidad_incidencias for p in detalle.productos) == detalle.total_incidencias


def test_los_productos_sin_errores_no_aparecen_en_el_detalle(swr_settings, total_productos):
    _arranque_en_frio()
    completo = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)

    assert len(detalle.productos) == completo.summary.productos_pendientes
    assert completo.summary.productos_completos + len(detalle.productos) == total_productos


def test_el_filtro_por_tipo_no_altera_las_cifras_globales(swr_settings):
    _arranque_en_frio()
    completo = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)
    _esperar_refresco(swr_settings)
    if not completo.por_tipo:
        pytest.skip("el origen no tiene errores Campo/Valor")

    tipo = next(iter(completo.por_tipo))
    filtrado = dashboard_service.detalle_campo_valor(swr_settings, tipo=tipo, limite=2000)

    assert filtrado.total_productos_afectados == completo.total_productos_afectados
    assert filtrado.total_incidencias == completo.total_incidencias
    assert filtrado.por_tipo == completo.por_tipo
    assert filtrado.tipo_filtrado == tipo
    for p in filtrado.productos:
        assert all(i.tipo == tipo for i in p.incidencias), "solo se listan las del tipo pedido"
        assert p.cantidad_incidencias >= len(p.incidencias), "nunca oculta que hay mas"


# --- cache invalida ---------------------------------------------------------

def test_cache_sin_detalle_se_descarta(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    archivo = dashboard_service._cache_file(swr_settings)
    payload = json.loads(archivo.read_text(encoding="utf-8"))
    del payload["detalle"]
    archivo.write_text(json.dumps(payload), encoding="utf-8")

    assert dashboard_service._load_persisted(swr_settings) is None


def test_cache_con_resumen_y_detalle_incoherentes_se_descarta(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    archivo = dashboard_service._cache_file(swr_settings)
    payload = json.loads(archivo.read_text(encoding="utf-8"))
    payload["dashboard"]["summary"]["productos_con_errores_campo_valor"] += 7
    archivo.write_text(json.dumps(payload), encoding="utf-8")

    assert dashboard_service._load_persisted(swr_settings) is None, \
        "un resumen que no cuadra con su detalle no debe servirse"


def test_cache_con_productos_repetidos_en_el_detalle_se_descarta(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    archivo = dashboard_service._cache_file(swr_settings)
    payload = json.loads(archivo.read_text(encoding="utf-8"))
    if not payload["detalle"]["productos"]:
        pytest.skip("el origen no tiene errores Campo/Valor")
    primero = payload["detalle"]["productos"][0]
    payload["detalle"]["productos"].append(dict(primero))
    payload["detalle"]["total_productos_afectados"] += 1
    payload["dashboard"]["summary"]["productos_con_errores_campo_valor"] += 1
    archivo.write_text(json.dumps(payload), encoding="utf-8")

    assert dashboard_service._load_persisted(swr_settings) is None, \
        "un producto duplicado en el detalle invalida la cache"


def test_cache_truncada_se_descarta(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    archivo = dashboard_service._cache_file(swr_settings)
    texto = archivo.read_text(encoding="utf-8")
    archivo.write_text(texto[: len(texto) // 2], encoding="utf-8")

    assert dashboard_service._load_persisted(swr_settings) is None


def test_cache_con_firma_mal_formada_se_descarta(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    archivo = dashboard_service._cache_file(swr_settings)
    payload = json.loads(archivo.read_text(encoding="utf-8"))
    payload["content_key"] = ["solo-una"]
    archivo.write_text(json.dumps(payload), encoding="utf-8")

    assert dashboard_service._load_persisted(swr_settings) is None


def test_una_cache_invalida_no_sustituye_al_conjunto_en_memoria(swr_settings, total_productos):
    """Rechazar la cache de disco no puede degradar lo que ya hay en memoria."""
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)

    dashboard_service._cache_file(swr_settings).write_text("{ roto", encoding="utf-8")

    detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)
    completo = dashboard_service.calcular_completo_swr(swr_settings)
    assert completo.summary.total_productos == total_productos
    assert detalle.total_productos_afectados == completo.summary.productos_con_errores_campo_valor


# --- publicacion conjunta y concurrencia ------------------------------------

def test_resumen_y_detalle_se_reinician_juntos_tras_reinicio(swr_settings):
    _arranque_en_frio()
    antes_completo = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    antes_detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)

    _arranque_en_frio()   # se pierde la memoria, queda el disco
    despues_completo = dashboard_service.calcular_completo_swr(swr_settings)
    despues_detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)

    assert despues_completo.metadata.persistido is True
    assert despues_completo.summary.model_dump() == antes_completo.summary.model_dump()
    assert despues_detalle.model_dump() == antes_detalle.model_dump()


def test_el_detalle_nunca_pertenece_a_otra_generacion_que_el_resumen(swr_settings):
    """Invariante central: se leen por separado pero salen del mismo conjunto."""
    _arranque_en_frio()
    for _ in range(5):
        completo = dashboard_service.calcular_completo_swr(swr_settings)
        detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)
        assert completo.summary.productos_con_errores_campo_valor == detalle.total_productos_afectados
        assert completo.summary.total_incidencias_campo_valor == detalle.total_incidencias
    _esperar_refresco(swr_settings)


def test_dos_peticiones_simultaneas_al_detalle_son_coherentes(swr_settings):
    import threading

    _arranque_en_frio()
    resultados = []
    errores = []

    def pedir():
        try:
            resultados.append(dashboard_service.detalle_campo_valor(swr_settings, limite=2000))
        except Exception as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=pedir) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=180)

    _esperar_refresco(swr_settings)
    assert not errores, "ninguna peticion debe fallar: %s" % errores
    assert len(resultados) == 2
    assert resultados[0].model_dump() == resultados[1].model_dump()


def test_complete_y_detalle_simultaneos_durante_la_reconstruccion(swr_settings):
    import threading

    _arranque_en_frio()
    salida = {}

    def pedir_completo():
        salida["completo"] = dashboard_service.calcular_completo_swr(swr_settings)

    def pedir_detalle():
        salida["detalle"] = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)

    hilos = [threading.Thread(target=pedir_completo), threading.Thread(target=pedir_detalle)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=180)

    _esperar_refresco(swr_settings)
    assert salida["completo"].summary.productos_con_errores_campo_valor == \
        salida["detalle"].total_productos_afectados


def test_un_fallo_antes_de_persistir_conserva_el_conjunto_anterior(swr_settings, monkeypatch):
    _arranque_en_frio()
    bueno_completo = dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    bueno_detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)

    swr_settings.EXCEL_PATH.touch()
    excel_reader.invalidate_cache()
    vigente_service.invalidate_cache()

    def _boom(*_a, **_kw):
        raise ExcelFileNotFoundError("origen inaccesible simulado")

    monkeypatch.setattr(dashboard_service, "_calcular_conjunto_sin_cache", _boom)
    dashboard_service.solicitar_refresco(swr_settings)
    _esperar_refresco(swr_settings)
    monkeypatch.undo()

    completo = dashboard_service.calcular_completo_swr(swr_settings)
    detalle = dashboard_service.detalle_campo_valor(swr_settings, limite=2000)
    assert completo.summary.model_dump() == bueno_completo.summary.model_dump()
    assert detalle.model_dump() == bueno_detalle.model_dump()


def test_un_fallo_al_escribir_el_temporal_no_toca_la_cache_publicada(swr_settings, monkeypatch):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    archivo = dashboard_service._cache_file(swr_settings)
    contenido_previo = archivo.read_bytes()

    def _falla_al_escribir(self, *a, **k):
        raise OSError("disco lleno simulado")

    monkeypatch.setattr(Path, "write_text", _falla_al_escribir)
    conjunto, _flags = dashboard_service._conjunto_y_flags(
        swr_settings, force_reload=True, swr=False)
    monkeypatch.undo()

    assert conjunto.completo.summary.total_productos > 0, "el calculo si debe completarse"
    assert archivo.read_bytes() == contenido_previo, "la cache publicada no debe alterarse"


def test_el_rango_de_parejas_va_de_campo1_a_campo31(swr_settings):
    """Integridad del rango N:BW sobre el que se calcula todo el detalle."""
    from openpyxl.utils import get_column_letter

    pares = excel_reader.get_bd_productos_cache(swr_settings).column_map.campo_valor_pairs
    assert len(pares) == 31
    assert (pares[0].campo_header, pares[0].valor_header) == ("Campo1", "Valor1")
    assert (pares[-1].campo_header, pares[-1].valor_header) == ("Campo31", "Valor31")
    assert get_column_letter(pares[0].campo_col) == "N"
    assert get_column_letter(pares[-1].valor_col) == "BW"
    for par in pares:
        assert par.valor_col == par.campo_col + 1, "Campo y Valor deben ser adyacentes"


# --------------------------------------------------------------------------
# Endpoints legacy derivados del resultado canónico (2026-08-20)
#
# `/summary`, `/by-brand`, `/by-family`, `/by-subfamily` y `/by-business-line`
# tenían su propio cálculo: `calcular_resumen` repetía el bucle del resumen y
# `_agrupar_por` repetía la agregación, cada una recorriendo los 7.591
# productos por su cuenta, sin caché, con su VLOOKUP de VIGENTE y sus 15.156
# accesos al sistema de archivos. Ahora se derivan del mismo resultado
# canónico cacheado que sirve `/complete`.
# --------------------------------------------------------------------------

def _contar_accesos_a_ambos(monkeypatch, *rutas):
    """Cuenta `stat()` y `resolve()` por separado sobre las rutas dadas.

    Son operaciones distintas y el presupuesto se expresa en `stat()`. Se
    cuentan aparte porque en Windows `Path.resolve()` llama internamente a
    `Path.stat()`: sumarlas daría un número que no corresponde a ninguna
    magnitud real.
    """
    from pathlib import Path as _P

    contador = {"stat": 0, "resolve": 0, "por_ruta": {}}
    objetivos = {r.name for r in rutas}
    stat_original, resolve_original = _P.stat, _P.resolve

    def _anotar(self, clave):
        contador[clave] += 1
        contador["por_ruta"][self.name] = contador["por_ruta"].get(self.name, 0) + 1

    def stat_contando(self, *a, **k):
        if self.name in objetivos:
            _anotar(self, "stat")
        return stat_original(self, *a, **k)

    def resolve_contando(self, *a, **k):
        if self.name in objetivos:
            _anotar(self, "resolve")
        return resolve_original(self, *a, **k)

    monkeypatch.setattr(_P, "stat", stat_contando)
    monkeypatch.setattr(_P, "resolve", resolve_contando)
    return contador


def _calentar(settings):
    dashboard_service.calcular_completo_swr(settings)
    _esperar_refresco(settings)


def _legacy_todos(settings):
    return {
        "summary": calcular_resumen(settings),
        "por_marca": resumen_por_marca(settings),
        "por_familia": resumen_por_familia(settings),
        "por_subfamilia": resumen_por_subfamilia(settings),
        "por_linea_negocio": resumen_por_linea_negocio(settings),
    }


# 1-4. Equivalencia con /complete ------------------------------------------

def test_legacy_equivale_al_canonico_en_las_cuatro_secciones(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    completo = dashboard_service.calcular_completo_swr(swr_settings)
    legacy = _legacy_todos(swr_settings)

    assert legacy["summary"].model_dump() == completo.summary.model_dump()
    for clave in ("por_marca", "por_familia", "por_linea_negocio"):
        assert [g.model_dump() for g in legacy[clave]] == [
            g.model_dump() for g in getattr(completo, clave)
        ], clave


def test_legacy_devuelve_listas_propias_no_la_cacheada(swr_settings):
    """Cada llamada devuelve su propia lista: vaciarla u ordenarla no puede
    corromper la caché compartida."""
    _arranque_en_frio()
    _calentar(swr_settings)

    primera = resumen_por_marca(swr_settings)
    primera.clear()
    assert resumen_por_marca(swr_settings), "vaciar la lista devuelta no debe vaciar la caché"


# 5-7. Invariantes de los grupos -------------------------------------------

def test_grupo_vacio_no_divide_entre_cero():
    vacio = dashboard_service._build_breakdown("(sin productos)", 0, 0)
    assert vacio.total == 0
    assert vacio.completos == 0
    assert vacio.pendientes == 0
    assert vacio.porcentaje_completo == 0.0
    assert vacio.porcentaje_pendiente == 0.0


def test_completos_mas_pendientes_igual_al_total_en_cada_grupo(swr_settings):
    _arranque_en_frio()
    _calentar(swr_settings)
    legacy = _legacy_todos(swr_settings)

    for clave in ("por_marca", "por_familia", "por_subfamilia", "por_linea_negocio"):
        grupos = legacy[clave]
        assert grupos, clave
        for g in grupos:
            assert g.completos + g.pendientes == g.total, f"{clave}/{g.nombre}"
        assert sum(g.total for g in grupos) == legacy["summary"].total_productos, clave


def test_porcentajes_coherentes_en_cada_grupo(swr_settings):
    _arranque_en_frio()
    _calentar(swr_settings)
    legacy = _legacy_todos(swr_settings)

    for clave in ("por_marca", "por_familia", "por_subfamilia", "por_linea_negocio"):
        for g in legacy[clave]:
            assert 0.0 <= g.porcentaje_completo <= 100.0, f"{clave}/{g.nombre}"
            assert 0.0 <= g.porcentaje_pendiente <= 100.0, f"{clave}/{g.nombre}"
            assert abs(g.porcentaje_completo + g.porcentaje_pendiente - 100.0) < 0.02
            assert g.porcentaje_completo == round(100 * g.completos / g.total, 2)


def test_los_grupos_van_ordenados_por_total_descendente(swr_settings):
    """Orden relevante del contrato: la pasada canónica ya ordena así."""
    _arranque_en_frio()
    _calentar(swr_settings)
    legacy = _legacy_todos(swr_settings)

    for clave in ("por_marca", "por_familia", "por_subfamilia", "por_linea_negocio"):
        totales = [g.total for g in legacy[clave]]
        assert totales == sorted(totales, reverse=True), clave


# 8. Coste con caché válida -------------------------------------------------

def test_con_cache_valida_los_legacy_no_abren_ni_recorren_nada(swr_settings, monkeypatch):
    _arranque_en_frio()
    _calentar(swr_settings)

    aperturas = _contar_aperturas(monkeypatch)
    recorridos = {"n": 0}
    original = dashboard_service._iter_evaluated_products

    def contando(*a, **k):
        recorridos["n"] += 1
        return original(*a, **k)

    monkeypatch.setattr(dashboard_service, "_iter_evaluated_products", contando)
    _legacy_todos(swr_settings)

    assert aperturas["n"] == 0, "no debe abrirse ningún libro; abrió: %s" % aperturas["rutas"]
    assert recorridos["n"] == 0, "con caché válida no debe recorrerse ningún producto"


def test_con_cache_valida_un_legacy_cuesta_cuatro_stat_o_menos(swr_settings, monkeypatch):
    """Antes cada endpoint legacy costaba 15.156 accesos al sistema de archivos
    (dos por producto). Ahora el camino con caché válida es el mismo que el de
    `/complete`: `_path_key` resuelve las dos rutas y `_content_key` pide la
    firma de los dos libros -- 4 `stat()` y 2 `resolve()`, sin abrir nada."""
    _arranque_en_frio()
    _calentar(swr_settings)

    for fn in (calcular_resumen, resumen_por_marca, resumen_por_familia,
               resumen_por_subfamilia, resumen_por_linea_negocio):
        contador = _contar_accesos_a_ambos(monkeypatch, swr_settings.EXCEL_PATH, swr_settings.ZK_PATH)
        fn(swr_settings)
        assert contador["stat"] <= 4, f"{fn.__name__}: demasiados stat(): {contador}"
        assert contador["resolve"] <= 2, f"{fn.__name__}: demasiados resolve(): {contador}"
        monkeypatch.undo()


def test_un_legacy_no_cuesta_mas_accesos_que_complete(swr_settings, monkeypatch):
    """Invariante robusta frente a los detalles internos de `pathlib`: derivar
    no puede salir más caro que el endpoint del que se deriva."""
    _arranque_en_frio()
    _calentar(swr_settings)

    contador = _contar_accesos_a_ambos(monkeypatch, swr_settings.EXCEL_PATH, swr_settings.ZK_PATH)
    dashboard_service.calcular_completo_swr(swr_settings)
    completo = (contador["stat"], contador["resolve"])
    monkeypatch.undo()

    contador = _contar_accesos_a_ambos(monkeypatch, swr_settings.EXCEL_PATH, swr_settings.ZK_PATH)
    calcular_resumen(swr_settings)
    legacy = (contador["stat"], contador["resolve"])

    assert legacy <= completo, f"legacy {legacy} cuesta más que /complete {completo}"


def test_no_se_vuelve_a_validar_campo_valor_con_cache_valida(swr_settings, monkeypatch):
    from app.services import validation_service

    _arranque_en_frio()
    _calentar(swr_settings)

    llamadas = {"n": 0}
    original = validation_service.validar_campo_valor

    def contando(*a, **k):
        llamadas["n"] += 1
        return original(*a, **k)

    monkeypatch.setattr(validation_service, "validar_campo_valor", contando)
    _legacy_todos(swr_settings)
    assert llamadas["n"] == 0


# 9. Concurrencia -----------------------------------------------------------

def test_peticiones_legacy_simultaneas_no_reconstruyen_por_duplicado(swr_settings, monkeypatch):
    import threading

    _arranque_en_frio()

    construcciones = {"n": 0}
    original = dashboard_service._calcular_conjunto_sin_cache
    cerrojo = threading.Lock()

    def contando(*a, **k):
        with cerrojo:
            construcciones["n"] += 1
        return original(*a, **k)

    monkeypatch.setattr(dashboard_service, "_calcular_conjunto_sin_cache", contando)

    errores = []

    def pedir(fn):
        try:
            fn(swr_settings)
        except Exception as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [
        threading.Thread(target=pedir, args=(f,))
        for f in (calcular_resumen, resumen_por_marca, resumen_por_familia,
                  resumen_por_linea_negocio, dashboard_service.calcular_completo_swr)
    ]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=300)

    _esperar_refresco(swr_settings)
    assert not errores, errores
    assert construcciones["n"] == 1, f"se reconstruyó {construcciones['n']} veces"


# 10-11. /by-subfamily ------------------------------------------------------

def test_by_subfamily_conserva_su_contrato(swr_settings):
    _arranque_en_frio()
    dashboard_service.calcular_completo_swr(swr_settings)
    _esperar_refresco(swr_settings)
    completo = dashboard_service.calcular_completo_swr(swr_settings)

    grupos = resumen_por_subfamilia(swr_settings)
    assert isinstance(grupos, list) and grupos
    assert set(grupos[0].model_dump().keys()) == {
        "nombre", "total", "completos", "pendientes", "porcentaje_completo", "porcentaje_pendiente",
    }
    assert [g.model_dump() for g in grupos] == [g.model_dump() for g in completo.por_subfamilia]


def test_pedir_by_subfamily_no_altera_la_forma_de_complete(swr_settings):
    """Las subfamilias se sirven sin agrandar la respuesta principal:
    `/complete` mantiene exactamente sus claves antes y después."""
    _arranque_en_frio()
    antes = set(dashboard_service.calcular_completo_swr(swr_settings).model_dump().keys())
    _esperar_refresco(swr_settings)

    resumen_por_subfamilia(swr_settings)

    despues = set(dashboard_service.calcular_completo_swr(swr_settings).model_dump().keys())
    assert antes == despues == {
        "summary", "por_marca", "por_familia", "por_subfamilia", "por_linea_negocio", "metadata",
    }


# 12. Revalidación fallida --------------------------------------------------

def test_fallo_de_revalidacion_conserva_el_ultimo_resultado_valido(swr_settings, monkeypatch):
    import os

    _arranque_en_frio()
    _calentar(swr_settings)
    esperado = calcular_resumen(swr_settings).model_dump()

    def explota(*_a, **_k):
        raise ExcelFileNotFoundError("origen no disponible durante la revalidación")

    monkeypatch.setattr(dashboard_service, "_calcular_conjunto_sin_cache", explota)
    st = swr_settings.EXCEL_PATH.stat()
    os.utime(swr_settings.EXCEL_PATH, (st.st_atime + 10, st.st_mtime + 10))

    obtenido = calcular_resumen(swr_settings).model_dump()
    _esperar_refresco(swr_settings)

    assert obtenido == esperado, "debe seguir sirviéndose el último resultado válido"


# 13. Equivalencia numérica con la implementación anterior -------------------

def _resumen_y_grupos_a_la_antigua(settings):
    """Reimplementación independiente del cálculo que hacían `calcular_resumen`
    y `_agrupar_por` antes de derivarlos del canónico. Es el oráculo: si el
    resultado canónico difiere aunque sea en un grupo, esta prueba lo dice."""
    from collections import defaultdict as _dd

    from app.utils.normalization import is_blank as _is_blank

    total = completos = 0
    con_errores = total_incidencias = 0
    vig = desc = nodet = 0
    ft_act_si = ft_act_no = ft_pro_si = ft_pro_no = 0
    pend = _dd(int)
    grupos = {a: _dd(lambda: {"total": 0, "completos": 0}) for a in dashboard_service._AGRUPAR_ATRIBUTOS}

    for product, avance, ft_web, vigente in dashboard_service._iter_evaluated_products(settings):
        total += 1
        if avance.errores_bloqueantes:
            con_errores += 1
            total_incidencias += len(avance.errores_bloqueantes)
        else:
            completos += 1
        actual = (product.ft_web_actual or "").strip().upper()
        ft_act_si += actual == "SI"
        ft_act_no += actual == "NO"
        ft_pro_si += ft_web.ft_web_propuesto == "SI"
        ft_pro_no += ft_web.ft_web_propuesto == "NO"
        if vigente.estado == "VIGENTE":
            vig += 1
        elif vigente.estado == "DESCONTINUADO":
            desc += 1
        else:
            nodet += 1
        for campo, valor in (
            ("aplicacion", product.aplicacion),
            ("recomendaciones", product.recomendaciones),
            ("observaciones", product.observaciones),
            ("accesorios", dashboard_service._valor_caracteristica(product, 1)),
            ("medidas", dashboard_service._valor_caracteristica(product, 2)),
            ("peso", dashboard_service._valor_caracteristica(product, 3)),
            ("empaque", dashboard_service._valor_caracteristica(product, 4)),
        ):
            if _is_blank(valor):
                pend[campo] += 1
        for attr in dashboard_service._AGRUPAR_ATRIBUTOS:
            g = grupos[attr][getattr(product, attr) or "(sin especificar)"]
            g["total"] += 1
            if not avance.errores_bloqueantes:
                g["completos"] += 1

    resumen = {
        "total_productos": total,
        "productos_completos": completos,
        "productos_pendientes": total - completos,
        "ft_web_actual_si": ft_act_si, "ft_web_actual_no": ft_act_no,
        "ft_web_propuesto_si": ft_pro_si, "ft_web_propuesto_no": ft_pro_no,
        "vigente": vig, "descontinuado": desc, "vigente_no_determinado": nodet,
        "productos_con_errores_campo_valor": con_errores,
        "total_incidencias_campo_valor": total_incidencias,
        "pendientes_aplicacion": pend["aplicacion"],
        "pendientes_recomendaciones": pend["recomendaciones"],
        "pendientes_observaciones": pend["observaciones"],
        "pendientes_accesorios": pend["accesorios"],
        "pendientes_medidas": pend["medidas"],
        "pendientes_peso": pend["peso"],
        "pendientes_empaque": pend["empaque"],
    }
    agrupado = {
        attr: [
            dashboard_service._build_breakdown(n, g["total"], g["completos"]).model_dump()
            for n, g in sorted(grupos[attr].items(), key=lambda kv: -kv[1]["total"])
        ]
        for attr in dashboard_service._AGRUPAR_ATRIBUTOS
    }
    return resumen, agrupado


def test_sin_diferencia_numerica_con_la_implementacion_anterior(swr_settings):
    """Instantánea controlada: copia aislada del origen, recalculada a la
    antigua y comparada con la derivación canónica."""
    _arranque_en_frio()
    esperado_resumen, esperado_grupos = _resumen_y_grupos_a_la_antigua(swr_settings)

    _arranque_en_frio()
    _calentar(swr_settings)
    legacy = _legacy_todos(swr_settings)

    obtenido = legacy["summary"].model_dump()
    # `pendientes` es un campo NUEVO (2026-08-25) que este oráculo no
    # reimplementa. En vez de relajar la comparación, se saca y se comprueba
    # aparte contra las MISMAS cifras que el oráculo sí calcula: así el resto
    # del resumen se sigue comparando entero y el campo nuevo queda atado al
    # mismo origen independiente.
    pendientes = obtenido.pop("pendientes")
    assert obtenido == esperado_resumen
    for campo in ("aplicacion", "recomendaciones", "observaciones",
                  "accesorios", "medidas", "peso", "empaque"):
        assert pendientes[campo] == esperado_resumen[f"pendientes_{campo}"], campo
    assert pendientes["con_errores"] == esperado_resumen["productos_con_errores_campo_valor"]
    assert pendientes["completo"] == esperado_resumen["productos_completos"]
    assert pendientes["incompleto"] == pendientes["con_errores"], "sinónimo exacto"
    for attr, clave in (("marca", "por_marca"), ("familia", "por_familia"),
                        ("subfamilia", "por_subfamilia"), ("l_negocio", "por_linea_negocio")):
        assert [g.model_dump() for g in legacy[clave]] == esperado_grupos[attr], clave
