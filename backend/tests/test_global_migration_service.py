"""Migración global de CJ/CK/CL (fase 2026-08-24).

Estas pruebas cubren lo ESPECÍFICO de la migración: resolución dinámica del
layout, escritura quirúrgica del rango, fórmulas compartidas, calcChain,
bloqueo por ZK, concurrencia y verificación de la copia.

Las REGLAS de negocio (qué debe decir CJ, CK y CL) no se vuelven a probar
aquí: ya las cubren `test_avance_service.py` (13), `test_ft_web_service.py`
(11), `test_vigente_service.py` (17) y `test_validation_service.py` (24) sobre
exactamente los mismos servicios que esta migración invoca. Duplicarlas crearía
una segunda definición de la regla que podría divergir en silencio.
"""
from __future__ import annotations

import shutil
import zipfile

import pytest

from app.core.config import Settings
from app.services import global_calculated_columns_migration_service as gm
from app.utils import calc_chain
from tests.conftest_global_migration import FilaSintetica, build_xlsm, build_zk, col_of, col_letter

AVANCE = col_letter(col_of("AVANCE"))
VIGENTE = col_letter(col_of("VIGENTE"))
FTWEB = col_letter(col_of("FT. WEB"))
NORDEN = col_letter(col_of("Nº ORDEN"))

_FORMULA_CJ = 'IF(TRIM(K2)="","Aplicación pendiente, ","")'
_FORMULA_CK = 'IFERROR(VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0),"")'
_FORMULA_CL = 'IF(OR(I2="AUTOPARTES"),IF(CJ2="","SI","NO"),"SI")'


def _completa(modelo: str, **kwargs) -> FilaSintetica:
    """Producto sin ningún pendiente: AVANCE propuesto vacío, FT. WEB = SI."""
    return FilaSintetica(modelo=modelo, sku=f"SKU{modelo}", **kwargs)


def _incompleta(modelo: str, **kwargs) -> FilaSintetica:
    """Producto al que le faltan las medidas: AVANCE con pendiente."""
    kwargs.setdefault("caracs", {1: "accesorios", 3: "peso", 4: "empaque"})
    return FilaSintetica(modelo=modelo, sku=f"SKU{modelo}", **kwargs)


@pytest.fixture
def libro(tmp_path):
    """Diez productos que cubren TODAS las formas de celda que existen hoy en
    el libro real: fórmula completa, maestra compartida, seguidora compartida
    (con y sin caché), celda ya migrada a valor, celda vacía y celda ausente."""
    si_cj, si_cl = "0", "1"
    filas = [
        # 1) fórmula completa en las tres columnas
        _completa("M-001", n_orden=1,
                   avance=("formula", _FORMULA_CJ, None),
                   vigente=("formula", _FORMULA_CK, "VIGENTE"),
                   ftweb=("formula", _FORMULA_CL, "SI")),
        # 2) MAESTRA de grupo compartido en CJ y CL
        _incompleta("M-002", n_orden=2,
                     avance=("shared_master", si_cj, f"{AVANCE}3:{AVANCE}6", _FORMULA_CJ, "Falta medidas, "),
                     vigente=("formula", _FORMULA_CK, "VIGENTE"),
                     ftweb=("shared_master", si_cl, f"{FTWEB}3:{FTWEB}6", _FORMULA_CL, "NO")),
        # 3) SEGUIDORA con caché
        _incompleta("M-003", n_orden=3,
                     avance=("shared_follower", si_cj, "Falta medidas, "),
                     vigente=("formula", _FORMULA_CK, "VIGENTE"),
                     ftweb=("shared_follower", si_cl, "NO")),
        # 4) SEGUIDORA SIN caché (AVANCE vacío) -- la forma que hizo desaparecer
        #    47 celdas CJ del productivo el 2026-08-13
        _completa("M-004", n_orden=4,
                   avance=("shared_follower", si_cj, None),
                   vigente=("formula", _FORMULA_CK, "VIGENTE"),
                   ftweb=("shared_follower", si_cl, "SI")),
        # 5) celda CJ AUSENTE (no existe el nodo <c>)
        _completa("M-005", n_orden=5, avance=("ausente",),
                   vigente=("formula", _FORMULA_CK, "VIGENTE"),
                   ftweb=("shared_follower", si_cl, "SI")),
        # 6) ya migrada a valor y COINCIDE con lo propuesto
        _completa("M-006", n_orden=6, avance=("vacia",),
                   vigente=("valor", "VIGENTE"), ftweb=("valor", "SI")),
        # 7) ya migrada a valor pero con el texto LEGACY (debe normalizarse)
        _incompleta("M-007", n_orden=7, avance=("valor", "Falta medidas, "),
                     vigente=("valor", "VIGENTE"), ftweb=("valor", "NO")),
        # 8) DESCONTINUADO en ZK -- no fuerza FT. WEB = NO
        _completa("M-008", n_orden=8, avance=("vacia",),
                   vigente=("formula", _FORMULA_CK, "VIGENTE"), ftweb=("valor", "SI")),
        # 9) caché de CK desactualizada respecto de ZK
        _completa("M-009", n_orden=9, avance=("vacia",),
                   vigente=("formula", _FORMULA_CK, "DESCONTINUADO"), ftweb=("valor", "SI")),
        # 10) MERCHANDISING incompleto: FT. WEB sigue siendo SI
        _incompleta("M-010", n_orden=10, l_negocio="MERCHANDISING",
                     avance=("shared_follower", si_cj, "Falta medidas, "),
                     vigente=("valor", "VIGENTE"), ftweb=("valor", "SI")),
    ]
    origen = build_xlsm(tmp_path / "origen.xlsm", filas)
    zk = build_zk(tmp_path / "zk.xlsx", [
        (f"M-{i:03d}", "DESCONTINUADO" if i == 8 else "VIGENTE") for i in range(1, 11)
    ])
    settings = Settings(
        EXCEL_PATH=origen, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        PROJECT_ROOT=tmp_path, REPORT_DIR=tmp_path / "reports",
        EXCEL_CACHE_TTL_SECONDS=0,
    )
    return settings, origen, zk, tmp_path


@pytest.fixture
def auditoria(libro):
    settings, *_ = libro
    return settings, gm.audit(settings)


# --------------------------------------------------------------------------
# D. Resolución del layout -- nada codificado por posición
# --------------------------------------------------------------------------

def test_layout_se_resuelve_por_relaciones_y_encabezados(libro):
    _, origen, _, _ = libro
    layout = gm.resolve_layout(origen)
    assert layout.sheet_path == "xl/worksheets/sheet1.xml"
    assert layout.table_name == "data"
    assert layout.table_ref == "A1:CL11"
    assert layout.first_data_row == 2
    assert layout.last_data_row == 11
    assert layout.total_products == 10
    assert layout.letters == {
        "avance": AVANCE, "vigente": VIGENTE, "ftweb": FTWEB, "norden": NORDEN,
        "modelo": "A", "sku": "B", "lnegocio": "I",
    }
    assert layout.migrated_range == f"{AVANCE}2:{FTWEB}11"
    assert gm.validate_layout(layout) == []


def test_layout_rechaza_una_tabla_que_no_llega_hasta_ft_web(libro, tmp_path):
    _, origen, _, _ = libro
    recortado = tmp_path / "recortado.xlsm"
    with zipfile.ZipFile(origen) as src, zipfile.ZipFile(recortado, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/tables/table1.xml":
                data = data.replace(b'ref="A1:CL11"', b'ref="A1:CI11"')
            dst.writestr(item, data)
    problemas = gm.validate_layout(gm.resolve_layout(recortado))
    assert any("no hasta" in p for p in problemas)


# --------------------------------------------------------------------------
# D. Auditoría: inventario y clasificación por tipo de celda
# --------------------------------------------------------------------------

def test_inventario_de_formulas_antes_de_migrar(auditoria):
    _, res = auditoria
    inv = res.inventory_before
    # 5 en CJ (1 completa + 1 maestra + 3 seguidoras), 7 en CK (todas completas)
    # y 5 en CL (1 completa + 1 maestra + 3 seguidoras).
    assert inv["formulas_por_columna"] == {AVANCE: 5, VIGENTE: 7, FTWEB: 5}
    assert inv["formulas_totales"] == 17
    assert inv["grupos_compartidos"] == 2
    assert inv["grupos_sin_maestra"] == []
    assert res.crossing_shared_groups == []
    assert res.structural_problems == []


def test_cada_forma_de_celda_se_clasifica_por_lo_que_es(auditoria):
    _, res = auditoria
    por_fila = {r.fila: r for r in res.rows}
    tipos = {f: por_fila[f].celdas[AVANCE].tipo_actual for f in range(2, 12)}
    assert tipos == {
        2: "FORMULA_COMPLETA", 3: "FORMULA_COMPARTIDA_MAESTRA",
        4: "FORMULA_COMPARTIDA_SEGUIDORA", 5: "FORMULA_COMPARTIDA_SEGUIDORA",
        6: "SIN_CELDA", 7: "CELDA_VACIA", 8: "VALOR", 9: "CELDA_VACIA",
        10: "CELDA_VACIA", 11: "FORMULA_COMPARTIDA_SEGUIDORA",
    }


def test_una_fila_ya_migrada_y_coincidente_no_cambia(auditoria):
    _, res = auditoria
    fila = next(r for r in res.rows if r.modelo == "M-006")
    assert fila.clasificacion == "ALREADY_MIGRATED"
    assert not fila.cambia


def test_un_valor_con_texto_legacy_si_cambia(auditoria):
    """Ya es valor (sin fórmula), pero conserva la redacción heredada."""
    _, res = auditoria
    fila = next(r for r in res.rows if r.modelo == "M-007")
    celda = fila.celdas[AVANCE]
    assert celda.tipo_actual == "VALOR"
    assert celda.clasificacion == "VALUE_DIFFERS_FROM_PROPOSED"
    assert celda.naturaleza == gm.NATURALEZA_REDACCION
    assert celda.valor_cacheado == "Falta medidas, "
    assert celda.valor_propuesto == "Faltan medidas."
    assert fila.clasificacion == "WILL_CHANGE"


def test_una_cache_de_ck_desactualizada_se_explica_como_dato_viejo(auditoria):
    _, res = auditoria
    celda = next(r for r in res.rows if r.modelo == "M-009").celdas[VIGENTE]
    assert celda.valor_cacheado == "DESCONTINUADO"
    assert celda.valor_propuesto == "VIGENTE"
    assert celda.naturaleza == gm.NATURALEZA_CACHE_DESACTUALIZADA


def test_descontinuado_no_fuerza_ft_web_no(auditoria):
    _, res = auditoria
    fila = next(r for r in res.rows if r.modelo == "M-008")
    assert fila.zk_estado == "DESCONTINUADO"
    assert fila.celdas[VIGENTE].valor_propuesto == "DESCONTINUADO"
    assert fila.celdas[FTWEB].valor_propuesto == "SI"


def test_merchandising_incompleto_sigue_en_si(auditoria):
    _, res = auditoria
    fila = next(r for r in res.rows if r.modelo == "M-010")
    assert fila.celdas[AVANCE].valor_propuesto != ""
    assert fila.celdas[FTWEB].valor_propuesto == "SI"


def test_la_auditoria_es_idempotente(libro):
    settings, *_ = libro
    a, b = gm.audit(settings), gm.audit(settings)
    assert a.source_hash == b.source_hash
    assert [gm._row_payload(r) for r in a.rows] == [gm._row_payload(r) for r in b.rows]


def test_la_auditoria_no_modifica_el_origen(libro):
    settings, origen, zk, _ = libro
    from app.services import integrity_service

    antes = integrity_service.compute_sha256(origen), integrity_service.compute_sha256(zk)
    gm.audit(settings)
    assert (integrity_service.compute_sha256(origen), integrity_service.compute_sha256(zk)) == antes


# --------------------------------------------------------------------------
# E. Escritura quirúrgica global
# --------------------------------------------------------------------------

def test_la_candidata_no_conserva_ninguna_formula(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    assert cand.estado == "TEMP_CREATED"
    assert cand.inventory_after["formulas_totales"] == 0
    assert cand.inventory_after["grupos_compartidos"] == 0
    assert cand.outcome.formulas_removed == 17


def test_la_candidata_conserva_estilo_referencia_y_orden_de_celdas(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    with zipfile.ZipFile(cand.candidate_path) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    from openpyxl.utils import column_index_from_string

    for fila in gm.iter_raw_rows(sheet):
        letras = list(fila.cells)
        indices = [column_index_from_string(l) for l in letras]
        assert indices == sorted(indices), f"fila {fila.number} con celdas desordenadas"
        for letra in (AVANCE, VIGENTE, FTWEB):
            celda = fila.cells.get(letra)
            assert celda is not None, f"falta {letra}{fila.number}"
            assert celda.s == "10"
            assert celda.formula is None and not celda.formula_attrs


def test_la_candidata_no_toca_nada_fuera_del_rango(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    comparacion = gm.compare_cells(origen, cand.candidate_path, res.layout)
    assert comparacion["total_celdas_distintas_fuera_del_rango"] == 0
    assert comparacion["filas_origen"] == comparacion["filas_candidata"]


def test_n_orden_no_cambia(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    with zipfile.ZipFile(origen) as zo, zipfile.ZipFile(cand.candidate_path) as zc:
        antes = {f.number: f.cells.get(NORDEN).raw
                  for f in gm.iter_raw_rows(zo.read("xl/worksheets/sheet1.xml").decode("utf-8"))
                  if NORDEN in f.cells}
        despues = {f.number: f.cells.get(NORDEN).raw
                    for f in gm.iter_raw_rows(zc.read("xl/worksheets/sheet1.xml").decode("utf-8"))
                    if NORDEN in f.cells}
    # 11 = las 10 filas de datos MÁS el encabezado, que tampoco debe cambiar.
    assert antes == despues and len(antes) == 11


def test_una_celda_ausente_se_crea_con_el_estilo_de_su_columna(libro, auditoria):
    settings, _, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    with zipfile.ZipFile(cand.candidate_path) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    fila = next(f for f in gm.iter_raw_rows(sheet) if f.number == 6)  # M-005, CJ ausente
    assert fila.cells[AVANCE].raw == f'<c r="{AVANCE}6" s="10"/>'


def test_un_avance_vacio_queda_como_celda_de_valor_vacia_no_desaparece(libro, auditoria):
    settings, _, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    with zipfile.ZipFile(cand.candidate_path) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    for numero in (2, 5, 6, 7, 9, 10):  # productos completos: AVANCE propuesto vacío
        fila = next(f for f in gm.iter_raw_rows(sheet) if f.number == numero)
        assert AVANCE in fila.cells, f"la celda {AVANCE}{numero} desapareció"
        assert fila.cells[AVANCE].value is None and fila.cells[AVANCE].inline_text is None


def test_calcchain_se_elimina_con_su_relacion_y_su_content_type(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    with zipfile.ZipFile(origen) as z:
        assert calc_chain.CALCCHAIN_PART in z.namelist(), "la fixture debe partir CON cadena"
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    assert cand.outcome.calcchain_removed
    with zipfile.ZipFile(cand.candidate_path) as z:
        assert calc_chain.CALCCHAIN_PART not in z.namelist()
        assert "calcChain" not in z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        assert "calcChain" not in z.read("[Content_Types].xml").decode("utf-8")
    assert calc_chain.audit(cand.candidate_path).consistent


def test_calcchain_no_reaparece_si_el_origen_no_la_tenia(tmp_path):
    origen = build_xlsm(tmp_path / "sin_chain.xlsm", [_completa("M-001")], con_calcchain=False)
    zk = build_zk(tmp_path / "zk.xlsx", [("M-001", "VIGENTE")])
    settings = Settings(EXCEL_PATH=origen, ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3",
                         PROJECT_ROOT=tmp_path, EXCEL_CACHE_TTL_SECONDS=0)
    res = gm.audit(settings)
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    assert cand.outcome.calcchain_removed is False
    with zipfile.ZipFile(cand.candidate_path) as z:
        assert calc_chain.CALCCHAIN_PART not in z.namelist()


def test_el_vba_y_los_demas_componentes_salen_intactos(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    comp = gm.compare_components(origen, cand.candidate_path)
    # La hoja cambia siempre; [Content_Types].xml y workbook.xml.rels cambian
    # SOLO porque hay que quitar de ellos la referencia a la cadena de cálculo
    # eliminada -- dejarlas sería justo la incoherencia OPC del 2026-08-19.
    assert comp["modificadas"] == [
        "[Content_Types].xml", "xl/_rels/workbook.xml.rels", "xl/worksheets/sheet1.xml",
    ]
    assert comp["eliminadas"] == [calc_chain.CALCCHAIN_PART]
    assert comp["agregadas"] == []
    with zipfile.ZipFile(origen) as zo, zipfile.ZipFile(cand.candidate_path) as zc:
        assert zo.read("xl/vbaProject.bin") == zc.read("xl/vbaProject.bin")
        assert zo.read("xl/tables/table1.xml") == zc.read("xl/tables/table1.xml")
        assert zo.read("xl/styles.xml") == zc.read("xl/styles.xml")


def test_el_origen_no_se_modifica_al_generar_la_candidata(libro, auditoria):
    settings, origen, zk, tmp_path = libro
    _, res = auditoria
    from app.services import integrity_service

    antes = integrity_service.compute_sha256(origen), integrity_service.compute_sha256(zk)
    gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    assert (integrity_service.compute_sha256(origen), integrity_service.compute_sha256(zk)) == antes


def test_no_se_sobrescribe_una_candidata_existente(libro, auditoria):
    settings, _, _, tmp_path = libro
    _, res = auditoria
    gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    with pytest.raises(gm.GlobalMigrationError, match="No se sobrescribe"):
        gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")


# --------------------------------------------------------------------------
# E. Bloqueos, concurrencia y estados
# --------------------------------------------------------------------------

def test_un_modelo_ausente_de_zk_bloquea_su_fila_y_la_migracion(tmp_path):
    origen = build_xlsm(tmp_path / "o.xlsm", [_completa("M-001"), _completa("M-999")])
    zk = build_zk(tmp_path / "zk.xlsx", [("M-001", "VIGENTE")])
    settings = Settings(EXCEL_PATH=origen, ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3",
                         PROJECT_ROOT=tmp_path, EXCEL_CACHE_TTL_SECONDS=0)
    res = gm.audit(settings)
    bloqueada = next(r for r in res.rows if r.modelo == "M-999")
    assert bloqueada.clasificacion == "BLOCKED_BY_ZK"
    assert bloqueada.zk_estado == "NO_ENCONTRADO"
    assert bloqueada.celdas[VIGENTE].clasificacion == "UNDETERMINED"
    assert bloqueada.celdas[VIGENTE].valor_propuesto is None
    assert res.has_blockers
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    assert cand.estado == "BLOCKED" and cand.candidate_path is None


def test_un_modelo_ambiguo_en_zk_tambien_bloquea(tmp_path):
    origen = build_xlsm(tmp_path / "o.xlsm", [_completa("M-001")])
    zk = build_zk(tmp_path / "zk.xlsx", [("M-001", "VIGENTE"), ("M-001", "DESCONTINUADO")])
    settings = Settings(EXCEL_PATH=origen, ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3",
                         PROJECT_ROOT=tmp_path, EXCEL_CACHE_TTL_SECONDS=0)
    res = gm.audit(settings)
    assert res.rows[0].zk_estado == "AMBIGUO"
    assert res.rows[0].clasificacion == "BLOCKED_BY_ZK"
    assert res.has_blockers


def test_si_el_origen_cambia_despues_de_auditar_no_se_genera_candidata(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    with zipfile.ZipFile(origen, "a") as z:
        z.writestr("docProps/nuevo.xml", "<x/>")
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    assert cand.estado == "SOURCE_CHANGED" and cand.candidate_path is None


def test_si_zk_cambia_despues_de_auditar_no_se_genera_candidata(libro, auditoria, tmp_path):
    settings, _, zk, base = libro
    _, res = auditoria
    build_zk(zk, [("M-001", "DESCONTINUADO")])
    cand = gm.create_candidate(settings, res, output_dir=base / "cand", timestamp="T")
    assert cand.estado == "ZK_CHANGED" and cand.candidate_path is None


def test_un_origen_abierto_por_otro_proceso_no_genera_candidata(libro, auditoria, monkeypatch):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    from app.services import file_availability_service as fa

    monkeypatch.setattr(fa, "check_availability", lambda path: fa.AvailabilityResult(
        status="OPEN_IN_EXCEL", alias=path.name, exists=True, readable=True, writable=False,
        office_lock_marker=True, size_bytes=1, mtime=None,
    ))
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    assert cand.estado == "OPEN_IN_EXCEL" and cand.candidate_path is None


# --------------------------------------------------------------------------
# F. Verificación de la copia
# --------------------------------------------------------------------------

def test_la_verificacion_aprueba_una_candidata_correcta(libro, auditoria):
    settings, origen, _, tmp_path = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    ver = gm.verify_candidate(settings, res, cand.candidate_path, original=origen)
    assert ver["passed"], ver["fallos"]
    assert ver["comparacion_celdas"]["total_celdas_distintas_fuera_del_rango"] == 0
    assert ver["inventario_formulas_despues"]["formulas_totales"] == 0
    assert all(ver["checks"][c] for c in (
        "calcchain_ausente", "cero_formulas_en_rango", "n_orden_intacta",
        "valores_coinciden_con_el_plan", "data_only_true_igual_a_false",
        "sin_diferencias_fuera_del_rango", "solo_componentes_esperados",
    ))


def test_la_verificacion_rechaza_una_candidata_con_una_celda_alterada(libro, auditoria, tmp_path):
    settings, origen, _, base = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=base / "cand", timestamp="T")

    saboteada = base / "saboteada.xlsm"
    with zipfile.ZipFile(cand.candidate_path) as src, zipfile.ZipFile(saboteada, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(
                    f'<c r="{NORDEN}2" s="10"><v>1</v></c>'.encode("utf-8"),
                    f'<c r="{NORDEN}2" s="10"><v>4242</v></c>'.encode("utf-8"),
                )
            dst.writestr(item, data)
    ver = gm.verify_candidate(settings, res, saboteada, original=origen)
    assert not ver["passed"]
    assert ver["checks"]["n_orden_intacta"] is False
    assert ver["checks"]["sin_diferencias_fuera_del_rango"] is False


def test_la_verificacion_rechaza_una_candidata_que_conserva_una_formula(libro, auditoria, tmp_path):
    settings, origen, _, base = libro
    _, res = auditoria
    cand = gm.create_candidate(settings, res, output_dir=base / "cand", timestamp="T")
    saboteada = base / "con_formula.xlsm"
    original = (f'<c r="{VIGENTE}2" s="10" t="inlineStr">'
                 '<is><t xml:space="preserve">VIGENTE</t></is></c>').encode("utf-8")
    con_formula = f'<c r="{VIGENTE}2" s="10" t="str"><f>A1</f><v>VIGENTE</v></c>'.encode("utf-8")
    with zipfile.ZipFile(cand.candidate_path) as src, zipfile.ZipFile(saboteada, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                assert original in data, "la candidata debía tener esa celda como valor puro"
                data = data.replace(original, con_formula)
            dst.writestr(item, data)
    ver = gm.verify_candidate(settings, res, saboteada, original=origen)
    assert not ver["passed"]
    assert ver["checks"]["cero_formulas_en_rango"] is False


# --------------------------------------------------------------------------
# Escala: 100 filas
# --------------------------------------------------------------------------

def test_cien_filas_completas_sin_bloqueantes(tmp_path):
    filas = [
        _incompleta(f"P-{i:04d}", n_orden=i) if i % 3 == 0 else _completa(f"P-{i:04d}", n_orden=i)
        for i in range(1, 101)
    ]
    origen = build_xlsm(tmp_path / "o.xlsm", filas)
    zk = build_zk(tmp_path / "zk.xlsx", [(f"P-{i:04d}", "VIGENTE") for i in range(1, 101)])
    settings = Settings(EXCEL_PATH=origen, ZK_PATH=zk, META_DB_PATH=tmp_path / "m.sqlite3",
                         PROJECT_ROOT=tmp_path, REPORT_DIR=tmp_path / "rep",
                         EXCEL_CACHE_TTL_SECONDS=0)
    res = gm.audit(settings)
    assert len(res.rows) == 100 and not res.has_blockers
    resumen = gm.summarize(res)
    assert resumen["total_productos"] == 100
    assert resumen["filas_bloqueadas"] == 0
    assert resumen["valores_propuestos"]["ftweb"]["NO"] == 33  # los múltiplos de 3
    cand = gm.create_candidate(settings, res, output_dir=tmp_path / "cand", timestamp="T")
    ver = gm.verify_candidate(settings, res, cand.candidate_path, original=origen)
    assert ver["passed"], ver["fallos"]
    assert ver["comparacion_celdas"]["celdas_distintas_en_rango_migrado"] > 0
    assert ver["comparacion_celdas"]["total_celdas_distintas_fuera_del_rango"] == 0
