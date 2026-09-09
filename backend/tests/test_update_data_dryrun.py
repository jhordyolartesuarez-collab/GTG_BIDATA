"""Dry-run AISLADO por modo de ACTUALIZAR DATA (fase 2026-08-27, Fase 5).

Usa un libro sintetico PROPIO (no el `build_bd` de
`test_actualizar_data_service.py`): este dry-run llega hasta
`xlsm_xml_writer.write_plan`, que exige una tabla `data` real (Etapa 4) --
`build_bd` no la crea porque las pruebas de `update_data_plan_service` nunca
escriben, solo leen. Reutiliza `synthetic_workbook.headers()` (el layout de
90 columnas ya verificado) para no inventar un segundo layout.

Ningun dry-run de este archivo toca el XLSM productivo real ni la base
auxiliar real: BD/ZK sinteticos y `META_DB_PATH` viven en `tmp_path`.
"""
from __future__ import annotations

import openpyxl
import pytest
from openpyxl.worksheet.table import Table

from app.services import actualizar_data_service, excel_reader, history_db, integrity_service
from app.services import update_data_dryrun_service as dryrun_service
from app.services import update_data_plan_service as plan_service
from app.services import vigente_service, zk_consulta_service
from app.services.actualizar_data_service import ActualizarDataError
from tests.synthetic_workbook import SHEET_NAME, TABLE_NAME
from tests.synthetic_workbook import headers as synthetic_headers
from tests.test_zk_consulta_service import build_zk

_LOGICAL_TO_HEADER = {
    "modelo": "Modelo", "sku": "Sku", "descripcion": "Descripción Corta", "marca": "Marca",
    "codigo_familia": "CODIGO FAMILIA", "familia": "FAMILIA",
    "codigo_subfamilia": "CODIGO SUB-FAMILIA", "subfamilia": "SUB-FAMILIA",
    "lnegocio": "L.NEGOCIO", "orden": "ORDEN",
}


def build_bd_con_tabla(path, productos: list[dict]):
    """XLSM sintetico de 90 columnas CON tabla `data` real (Table de openpyxl).

    Cada producto trae Nº ORDEN/AVANCE/VIGENTE/FT. WEB como VALOR puro (ni una
    sola formula) -- el estado productivo real desde la migracion CJ/CK/CL.
    AVANCE/FT. WEB no son decorativos: se dejan REALMENTE completos (aplicacion,
    recomendaciones, observaciones y Carac1..4 llenos) para que
    `avance_service` los recalcule EXACTAMENTE igual al tocar una fila -- si no,
    la invariante "CJ no se reescribe innecesariamente" fallaria por un defecto
    del fixture, no del escritor.
    """
    cols = synthetic_headers()
    idx = {h: i for i, h in enumerate(cols)}
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet(SHEET_NAME)
    ws.append(cols)
    for n, p in enumerate(productos, start=1):
        row = [None] * len(cols)
        row[idx["Campo1"]] = "Color"
        row[idx["Valor1"]] = "Rojo"
        row[idx["Aplicación"]] = "Uso general."
        row[idx["Recomendaciones"]] = "Ninguna."
        row[idx["Observaciones"]] = "Sin observaciones."
        row[idx["Carac1"]] = "Accesorios"
        row[idx["Valor.1"]] = "Ninguno"
        row[idx["Carac2"]] = "Medidas"
        row[idx["Valor.2"]] = "1x1x1 cm"
        row[idx["Carac3"]] = "Peso"
        row[idx["Valor.3"]] = "1 kg"
        row[idx["Carac4"]] = "Empaque"
        row[idx["Valor.4"]] = "Caja"
        row[idx["Nº ORDEN"]] = n
        row[idx["AVANCE"]] = ""  # producto completo -> avance_service.propuesto == ""
        row[idx["VIGENTE"]] = "VIGENTE"
        row[idx["FT. WEB"]] = "SI"
        for logical, value in p.items():
            header = _LOGICAL_TO_HEADER.get(logical)
            if header:
                row[idx[header]] = value
        ws.append(row)
    ultima = len(productos) + 1
    ws.add_table(Table(displayName=TABLE_NAME, ref=f"A1:CL{ultima}"))
    if path.exists():
        path.unlink()
    wb.save(path)
    wb.close()
    return path


def _reescribir_descripcion(settings, modelo, valor):
    """Mueve produccion: reescribe una celda del BD sintetico (simula un
    guardado real ocurrido despues de crear el plan)."""
    wb = openpyxl.load_workbook(settings.EXCEL_PATH, keep_vba=False)
    ws = wb[SHEET_NAME]
    encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    columna = encabezados.index("Descripción Corta") + 1
    for fila in range(2, ws.max_row + 1):
        if str(ws.cell(fila, 1).value) == modelo:
            ws.cell(fila, columna).value = valor
    wb.save(settings.EXCEL_PATH)
    wb.close()
    excel_reader.invalidate_cache()


@pytest.fixture
def entorno(settings, tmp_path):
    """BD y ZK sinteticos con un caso de cada naturaleza (mismo escenario que
    `test_update_data_plan.entorno`, pero con tabla `data` real)."""
    bd = build_bd_con_tabla(tmp_path / "bd.xlsm", [
        dict(modelo="SUSTANTIVO", sku="1", descripcion="VIEJA", marca="M", codigo_familia="0001",
             familia="F", codigo_subfamilia="01", subfamilia="S", lnegocio="MAQUINARIA", orden="01"),
        dict(modelo="NORMALIZA", sku="2", descripcion="A", marca="M", codigo_familia="2",
             familia="F", codigo_subfamilia="02", subfamilia="S", lnegocio="MAQUINARIA", orden="02"),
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


def _analisis(entorno):
    return actualizar_data_service.analizar(entorno, usuario="pytest")


def _crear_plan(entorno, modo):
    return plan_service.crear_plan(entorno, _analisis(entorno), usuario="pytest", modo=modo)


def _celdas(resultado) -> set[tuple[str, str]]:
    return {(c["clave"], c["campo"]) for c in resultado.celdas_aplicadas}


# --------------------------------------------------------------------------
# 1. Cada modo escribe solo lo suyo, y nunca toca produccion
# --------------------------------------------------------------------------

def test_solo_cambios_sustantivos_escribe_solo_el_cambio_sustantivo(entorno):
    hash_antes = integrity_service.compute_sha256(entorno.EXCEL_PATH)
    plan = _crear_plan(entorno, "SOLO_CAMBIOS_SUSTANTIVOS")

    r = dryrun_service.ejecutar(entorno, plan["plan_id"], usuario="pytest")

    assert r.resultado == "OK", r.invariantes_fallos
    assert r.modo == "SOLO_CAMBIOS_SUSTANTIVOS"
    assert _celdas(r) == {("SUSTANTIVO", "descripcion")}
    assert r.celdas_escritas == 1 and r.cambios_sustantivos == 1 and r.normalizaciones == 0
    assert r.conflictos == 0
    assert r.invariantes_fallos == []
    assert integrity_service.compute_sha256(entorno.EXCEL_PATH) == hash_antes, \
        "un dry-run jamas debe tocar el archivo productivo"


def test_solo_normalizaciones_escribe_solo_la_normalizacion(entorno):
    plan = _crear_plan(entorno, "SOLO_NORMALIZACIONES")
    r = dryrun_service.ejecutar(entorno, plan["plan_id"], usuario="pytest")

    assert r.resultado == "OK", r.invariantes_fallos
    assert _celdas(r) == {("NORMALIZA", "codigo_familia")}
    assert r.celdas_escritas == 1 and r.normalizaciones == 1 and r.cambios_sustantivos == 0
    assert r.invariantes_fallos == []


def test_cambios_y_normalizaciones_escribe_las_dos_naturalezas(entorno):
    plan = _crear_plan(entorno, "CAMBIOS_Y_NORMALIZACIONES")
    r = dryrun_service.ejecutar(entorno, plan["plan_id"], usuario="pytest")

    assert r.resultado == "OK", r.invariantes_fallos
    assert _celdas(r) == {("SUSTANTIVO", "descripcion"), ("NORMALIZA", "codigo_familia")}
    assert r.celdas_escritas == 2 and r.cambios_sustantivos == 1 and r.normalizaciones == 1


# --------------------------------------------------------------------------
# 2. Particion: el modo combinado es EXACTAMENTE la union sin duplicados
# --------------------------------------------------------------------------

def test_particion_el_modo_combinado_es_la_union_de_los_otros_dos(entorno):
    plan_a = _crear_plan(entorno, "SOLO_CAMBIOS_SUSTANTIVOS")
    plan_b = _crear_plan(entorno, "SOLO_NORMALIZACIONES")
    plan_c = _crear_plan(entorno, "CAMBIOS_Y_NORMALIZACIONES")

    ra = dryrun_service.ejecutar(entorno, plan_a["plan_id"], usuario="pytest")
    rb = dryrun_service.ejecutar(entorno, plan_b["plan_id"], usuario="pytest")
    rc = dryrun_service.ejecutar(entorno, plan_c["plan_id"], usuario="pytest")

    celdas_a, celdas_b, celdas_c = _celdas(ra), _celdas(rb), _celdas(rc)
    assert celdas_a & celdas_b == set(), "interseccion indebida entre sustantivos y normalizaciones"
    assert celdas_c == celdas_a | celdas_b


# --------------------------------------------------------------------------
# 3. Un conflicto real bloquea; produccion ya en el valor propuesto no deja
#    nada aplicable
# --------------------------------------------------------------------------

def test_un_conflicto_real_bloquea_y_no_escribe_nada(entorno):
    plan = _crear_plan(entorno, "SOLO_CAMBIOS_SUSTANTIVOS")
    _reescribir_descripcion(entorno, "SUSTANTIVO", "UN TERCER VALOR")

    r = dryrun_service.ejecutar(entorno, plan["plan_id"], usuario="pytest")

    assert r.resultado == "BLOQUEADO"
    assert r.conflictos == 1
    assert r.celdas_escritas == 0
    assert r.hash_final is None


def test_produccion_ya_en_el_valor_propuesto_no_deja_nada_aplicable(entorno):
    plan = _crear_plan(entorno, "SOLO_CAMBIOS_SUSTANTIVOS")
    _reescribir_descripcion(entorno, "SUSTANTIVO", "NUEVA")

    r = dryrun_service.ejecutar(entorno, plan["plan_id"], usuario="pytest")

    assert r.resultado == "SIN_CAMBIOS_APLICABLES"
    assert r.conflictos == 0
    assert r.celdas_escritas == 0


# --------------------------------------------------------------------------
# 4. No se reutiliza una copia entre modos, y se limpia lo propio
# --------------------------------------------------------------------------

def test_cada_ejecucion_usa_una_copia_propia_y_no_deja_temporales(entorno):
    plan_a = _crear_plan(entorno, "SOLO_CAMBIOS_SUSTANTIVOS")
    plan_b = _crear_plan(entorno, "SOLO_NORMALIZACIONES")

    ra = dryrun_service.ejecutar(entorno, plan_a["plan_id"], usuario="pytest")
    rb = dryrun_service.ejecutar(entorno, plan_b["plan_id"], usuario="pytest")

    assert ra.operation_id != rb.operation_id
    assert not list(entorno.TEMP_DIR.glob("dryrun_*")), "no deben quedar temporales de dry-run"


# --------------------------------------------------------------------------
# 5. Historial: cada ensayo queda registrado y se puede reconstruir
# --------------------------------------------------------------------------

def test_el_historial_guarda_y_reconstruye_el_resultado(entorno):
    plan = _crear_plan(entorno, "SOLO_CAMBIOS_SUSTANTIVOS")
    r = dryrun_service.ejecutar(entorno, plan["plan_id"], usuario="pytest")

    with history_db.session(entorno.META_DB_PATH) as conn:
        fila = history_db.get_update_data_dryrun(conn, r.operation_id)
        listado = history_db.list_update_data_dryruns(conn, plan["plan_id"])

    assert fila is not None and fila["plan_id"] == plan["plan_id"]
    assert len(listado) == 1
    reconstruido = dryrun_service.resultado_desde_fila(fila)
    assert reconstruido["resultado"] == "OK"
    assert reconstruido["celdas_escritas"] == 1
    assert reconstruido["invariantes"]["n_orden_intacta"] is True


def test_un_plan_inexistente_es_un_error_explicito(entorno):
    with pytest.raises(ActualizarDataError, match="No existe el plan"):
        dryrun_service.ejecutar(entorno, "no-existe", usuario="pytest")
