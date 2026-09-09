"""Plan inmutable de ACTUALIZAR DATA y revalidacion de tres vias
(fase 2026-08-27).

Todo con fuentes SINTETICAS y base auxiliar en `tmp_path`: ninguna prueba de
este archivo lee el XLSM productivo ni escribe en la base real.
"""
from __future__ import annotations

import pytest

from app.services import actualizar_data_service, excel_reader, history_db, vigente_service, zk_consulta_service
from app.services import update_data_plan_service as plan_service
from app.services.actualizar_data_service import ActualizarDataError
from tests.test_actualizar_data_service import build_bd
from tests.test_zk_consulta_service import build_zk


@pytest.fixture
def entorno(settings, tmp_path):
    """BD y ZK sinteticos con un caso de cada naturaleza."""
    bd = build_bd(tmp_path / "bd.xlsm", [
        # Cambio SUSTANTIVO: la descripcion es otra.
        dict(modelo="SUSTANTIVO", sku="1", descripcion="VIEJA", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
        # NORMALIZACION: mismo codigo sin el cero inicial.
        dict(modelo="NORMALIZA", sku="2", descripcion="A", marca="M", codigo_familia="2",
             familia="F", codigo_subfamilia="02", subfamilia="S", lnegocio="MAQUINARIA", orden="02"),
        # SIN CAMBIOS.
        dict(modelo="IGUAL", sku="3", descripcion="C", marca="M", codigo_familia="0003",
             familia="F", codigo_subfamilia="03", subfamilia="S", lnegocio="OTROS", orden="03"),
    ])
    zk = build_zk(tmp_path / "zk.xlsx", [
        ["SUSTANTIVO", "1", "NUEVA", "M", "F", "S", "MAQUINARIA", "01", "VIGENTE"],
        ["NORMALIZA", "2", "A", "M", "F", "S", "MAQUINARIA", "02", "VIGENTE"],
        ["IGUAL", "3", "C", "M", "F", "S", "OTROS", "03", "VIGENTE"],
    ], [
        ["SUSTANTIVO", "1", "0001", "F", "01", "S", "A", ""],
        ["NORMALIZA", "2", "0002", "F", "02", "S", "B", ""],
        ["IGUAL", "3", "0003", "F", "03", "S", "C", ""],
    ])
    aislada = settings.model_copy(update={
        "EXCEL_PATH": bd, "ZK_PATH": zk, "META_DB_PATH": tmp_path / "meta.sqlite3",
        "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False,
    })
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    actualizar_data_service.clear_analisis_cache()
    yield aislada
    for mod in (excel_reader, vigente_service, zk_consulta_service):
        mod.invalidate_cache()
    actualizar_data_service.clear_analisis_cache()


def _analisis(aislada):
    return actualizar_data_service.analizar(aislada, usuario="pytest")


# --------------------------------------------------------------------------
# 1. El analisis sintetico produce lo que la prueba supone
# --------------------------------------------------------------------------

def test_el_entorno_produce_un_cambio_sustantivo_y_una_normalizacion(entorno):
    analisis = _analisis(entorno)
    por_clave = {p.clave: p for p in analisis.productos}
    sustantiva = [c for c in por_clave["SUSTANTIVO"].campos if c.seleccionable]
    normaliza = [c for c in por_clave["NORMALIZA"].campos if c.seleccionable]
    assert [c.clasificacion for c in sustantiva] == ["ACTUALIZAR_DESDE_ZK"]
    assert [c.clasificacion for c in normaliza] == ["VALORES_EQUIVALENTES_NORMALIZADOS"]
    assert not [c for c in por_clave["IGUAL"].campos if c.seleccionable]


# --------------------------------------------------------------------------
# 2. Modos
# --------------------------------------------------------------------------

def test_el_modo_por_defecto_es_solo_cambios_sustantivos():
    assert plan_service.MODO_POR_DEFECTO == "SOLO_CAMBIOS_SUSTANTIVOS"


def test_solo_cambios_sustantivos_deja_fuera_las_normalizaciones(entorno):
    celdas = plan_service.celdas_candidatas(_analisis(entorno), "SOLO_CAMBIOS_SUSTANTIVOS")
    assert {c["clave"] for c in celdas} == {"SUSTANTIVO"}
    assert all(c["clasificacion"] == "ACTUALIZAR_DESDE_ZK" for c in celdas)


def test_solo_normalizaciones_deja_fuera_los_cambios_de_dato(entorno):
    celdas = plan_service.celdas_candidatas(_analisis(entorno), "SOLO_NORMALIZACIONES")
    assert {c["clave"] for c in celdas} == {"NORMALIZA"}
    assert all(c["clasificacion"] == "VALORES_EQUIVALENTES_NORMALIZADOS" for c in celdas)


def test_ambos_modos_juntos_incluyen_las_dos_naturalezas(entorno):
    celdas = plan_service.celdas_candidatas(_analisis(entorno), "CAMBIOS_Y_NORMALIZACIONES")
    assert {c["clave"] for c in celdas} == {"SUSTANTIVO", "NORMALIZA"}


def test_un_modo_desconocido_es_un_error_explicito():
    with pytest.raises(ActualizarDataError, match="Modo de plan desconocido"):
        plan_service.clasificaciones_del_modo("TODO_JUNTO")


# --------------------------------------------------------------------------
# 3. Inclusion y exclusion
# --------------------------------------------------------------------------

def test_un_producto_excluido_queda_en_el_plan_pero_marcado(entorno):
    """Excluir no es borrar: la celda queda registrada con su motivo, porque el
    plan tiene que poder explicar tambien lo que decidio NO hacer."""
    celdas = plan_service.celdas_candidatas(
        _analisis(entorno), "CAMBIOS_Y_NORMALIZACIONES", excluidos=frozenset({"NORMALIZA"})
    )
    por_clave = {c["clave"]: c for c in celdas}
    assert por_clave["SUSTANTIVO"]["incluida"] is True
    assert por_clave["NORMALIZA"]["incluida"] is False
    assert "administrador" in por_clave["NORMALIZA"]["motivo_exclusion"]


# --------------------------------------------------------------------------
# 4. El plan inmutable
# --------------------------------------------------------------------------

def test_crear_plan_guarda_estado_de_fuentes_versiones_y_celdas(entorno):
    analisis = _analisis(entorno)
    plan = plan_service.crear_plan(entorno, analisis, usuario="pytest")

    assert plan["modo"] == "SOLO_CAMBIOS_SUSTANTIVOS"
    assert plan["source_hash"] == analisis.excel_fingerprint
    assert plan["zk_hash"] == analisis.zk_fingerprint
    assert plan["source_size"] > 0 and plan["source_mtime"]
    assert plan["rules_version"] == analisis.version_algoritmo
    assert plan["code_version"] == plan_service.CODE_VERSION
    assert plan["productos"] == 1 and plan["celdas"] == 1
    assert len(plan["plan_fingerprint"]) == 64

    with history_db.session(entorno.META_DB_PATH) as conn:
        guardado = history_db.get_update_data_plan(conn, plan["plan_id"])
        celdas = history_db.get_update_data_plan_cells(conn, plan["plan_id"])
    assert guardado["usuario"] == "pytest"
    assert [c["campo"] for c in celdas] == ["descripcion"]
    assert celdas[0]["valor_actual"] == "VIEJA"
    assert celdas[0]["valor_propuesto"] == "NUEVA"
    assert celdas[0]["politica_vacio"] == "EMPTY_DOES_NOT_OVERWRITE"


def test_el_fingerprint_no_depende_del_orden_pero_si_del_contenido(entorno):
    analisis = _analisis(entorno)
    celdas = plan_service.celdas_candidatas(analisis, "CAMBIOS_Y_NORMALIZACIONES")
    assert plan_service._fingerprint(celdas) == plan_service._fingerprint(list(reversed(celdas)))
    alteradas = [dict(c) for c in celdas]
    alteradas[0]["valor_propuesto"] = "OTRA COSA"
    assert plan_service._fingerprint(alteradas) != plan_service._fingerprint(celdas)


def test_un_modo_sin_celdas_no_crea_un_plan_vacio(entorno):
    """Un plan vacio con aspecto de plan valido es justo el objeto que no puede
    existir."""
    analisis = _analisis(entorno)
    with pytest.raises(ActualizarDataError, match="no deja ninguna celda"):
        plan_service.crear_plan(
            entorno, analisis, usuario="pytest", modo="SOLO_CAMBIOS_SUSTANTIVOS",
            excluidos=frozenset({"SUSTANTIVO"}),
        )


def test_no_se_crea_un_plan_si_la_fuente_cambio_desde_el_analisis(entorno):
    analisis = _analisis(entorno)
    entorno.EXCEL_PATH.write_bytes(entorno.EXCEL_PATH.read_bytes() + b"\x00")
    with pytest.raises(ActualizarDataError, match="libro cambio"):
        plan_service.crear_plan(entorno, analisis, usuario="pytest")


def test_no_se_crea_un_plan_si_zk_cambio_desde_el_analisis(entorno):
    analisis = _analisis(entorno)
    entorno.ZK_PATH.write_bytes(entorno.ZK_PATH.read_bytes() + b"\x00")
    with pytest.raises(ActualizarDataError, match="ZK cambio"):
        plan_service.crear_plan(entorno, analisis, usuario="pytest")


# --------------------------------------------------------------------------
# 5. Revalidacion de tres vias
# --------------------------------------------------------------------------

def test_sin_cambios_la_revalidacion_deja_la_celda_aplicable(entorno):
    plan = plan_service.crear_plan(_analisis(entorno), usuario="pytest", settings=entorno) \
        if False else plan_service.crear_plan(entorno, _analisis(entorno), usuario="pytest")
    r = plan_service.revalidar(entorno, plan["plan_id"])
    assert not r.fuente_cambio and not r.zk_cambio
    assert [c.clasificacion for c in r.celdas] == ["SOURCE_UNCHANGED_PROPOSAL_CHANGED"]
    assert r.puede_continuar and r.aplicables == 1 and r.bloqueantes == 0


def _reescribir_descripcion(settings, modelo, valor):
    """Mueve produccion: reescribe una celda del BD sintetico."""
    import openpyxl

    wb = openpyxl.load_workbook(settings.EXCEL_PATH, keep_vba=False)
    ws = wb["BD_PRODUCTOS"]
    encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    columna = encabezados.index("Descripción Corta") + 1
    for fila in range(2, ws.max_row + 1):
        if str(ws.cell(fila, 1).value) == modelo:
            ws.cell(fila, columna).value = valor
    wb.save(settings.EXCEL_PATH)
    wb.close()
    excel_reader.invalidate_cache()


def test_si_produccion_llego_al_mismo_valor_no_queda_nada_que_aplicar(entorno):
    plan = plan_service.crear_plan(entorno, _analisis(entorno), usuario="pytest")
    _reescribir_descripcion(entorno, "SUSTANTIVO", "NUEVA")
    r = plan_service.revalidar(entorno, plan["plan_id"])
    assert r.fuente_cambio, "el hash global cambio"
    assert [c.clasificacion for c in r.celdas] == ["SOURCE_CHANGED_PROPOSAL_SAME"]
    assert r.puede_continuar, "un hash distinto no invalida el plan por si solo"
    assert r.aplicables == 0


def test_si_produccion_se_movio_a_otro_valor_es_conflicto_bloqueante(entorno):
    plan = plan_service.crear_plan(entorno, _analisis(entorno), usuario="pytest")
    _reescribir_descripcion(entorno, "SUSTANTIVO", "UN TERCER VALOR")
    r = plan_service.revalidar(entorno, plan["plan_id"])
    assert [c.clasificacion for c in r.celdas] == ["SOURCE_CHANGED_PROPOSAL_DIFFERENT"]
    assert r.bloqueantes == 1 and not r.puede_continuar
    celda = r.celdas[0]
    assert (celda.valor_al_auditar, celda.valor_productivo, celda.valor_propuesto) == (
        "VIEJA", "UN TERCER VALOR", "NUEVA",
    )


def test_un_hash_distinto_con_la_fila_intacta_no_bloquea(entorno):
    """El hash global cambia con cualquier guardado. Lo que decide es la CELDA."""
    plan = plan_service.crear_plan(entorno, _analisis(entorno), usuario="pytest")
    _reescribir_descripcion(entorno, "IGUAL", "OTRA COSA QUE NO ESTA EN EL PLAN")
    r = plan_service.revalidar(entorno, plan["plan_id"])
    assert r.fuente_cambio
    assert [c.clasificacion for c in r.celdas] == ["SOURCE_UNCHANGED_PROPOSAL_CHANGED"]
    assert r.puede_continuar and r.aplicables == 1


def test_la_revalidacion_reutiliza_el_motor_de_la_importacion_xlsx():
    """Seccion 19: no existe una segunda logica de comparacion."""
    import inspect

    from app.services import import_service

    fuente = inspect.getsource(plan_service.revalidar)
    assert "import_service.clasificar_celda" in fuente
    assert set(plan_service._TRES_VIAS) <= {
        "NO_CHANGE", "USER_CHANGED_SOURCE_UNCHANGED", "USER_CHANGED_SOURCE_CHANGED_SAME_VALUE",
        "USER_CHANGED_SOURCE_CHANGED_DIFFERENT", "SOURCE_CHANGED_USER_UNCHANGED",
        "USER_CLEARED_SOURCE_UNCHANGED", "USER_CLEARED_SOURCE_CHANGED",
    }
    assert import_service.clasificar_celda("x", "x", "z", hay_evidencia=True)[0] == "USER_CHANGED_SOURCE_UNCHANGED"


def test_revalidar_un_plan_inexistente_es_un_error_explicito(entorno):
    with pytest.raises(ActualizarDataError, match="No existe el plan"):
        plan_service.revalidar(entorno, "no-existe")
