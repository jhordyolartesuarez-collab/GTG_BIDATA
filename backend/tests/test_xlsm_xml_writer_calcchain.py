"""Política de calcChain del escritor XML (fase 2026-08-24).

Regresión del incidente real: `removals.add("xl/calcChain.xml")` vivía dentro
del `if appended_rows_xml:`, así que en un EDIT la cadena se copiaba intacta
mientras `_recompute_calculated_cells_for_row` eliminaba las fórmulas de
CJ/CK/CL. Resultado: Excel abrió el libro productivo con «Registros quitados:
Fórmula de /xl/calcChain.xml parte». Ver docs/CALCCHAIN_INCIDENT_20260824.md.

El origen es un libro **sintético** (`tests/synthetic_workbook.py`), no una
copia del productivo. La versión anterior copiaba el XLSM real y exigía que
trajera celdas con fórmula; el 2026-08-25 la migración global CJ/CK/CL dejó el
libro productivo sin ninguna y las siete pruebas empezaron a fallar en el
setup. La ausencia de fórmulas en CJ:CL **es ahora el estado productivo
correcto**: una prueba del escritor no puede depender de lo contrario.

El libro sintético trae, a propósito, lo que estas pruebas necesitan y el
productivo ya no tiene: fórmulas en CJ/CK/CL (una de ellas como grupo
COMPARTIDO, con maestro y seguidoras) y una `calcChain.xml` coherente.
"""
from __future__ import annotations

import re
import uuid
import zipfile
from pathlib import Path

import openpyxl
import pytest

from app.models.xml_write_plan import CellChange, RowAppend, XmlWritePlan
from app.services import integrity_service
from app.services.xlsm_xml_writer import resolve_bd_productos_sheet_path, write_plan
from app.utils import calc_chain
from tests import synthetic_workbook

CHAIN_PART = synthetic_workbook.CHAIN_PART


def _celdas_con_formula(sheet_xml: str) -> list[str]:
    return [ref for ref, body in calc_chain.iter_cells(sheet_xml) if re.search(r"<f[\s/>]", body)]


@pytest.fixture(scope="module")
def _libro_base(tmp_path_factory) -> synthetic_workbook.LibroSintetico:
    """Se construye UNA vez por módulo: el escritor nunca modifica su origen,
    así que las pruebas pueden compartir el mismo archivo de entrada."""
    destino = tmp_path_factory.mktemp("libro_sintetico") / "origen_con_chain.xlsm"
    return synthetic_workbook.construir(destino, filas_de_datos=20, fila_editable=10)


@pytest.fixture
def origen_con_calcchain(_libro_base) -> Path:
    """Libro sintético con `calcChain.xml` coherente y fórmulas en CJ/CK/CL.

    No toca `settings.EXCEL_PATH`: ni lo lee ni lo copia. Producción no
    interviene en estas pruebas.
    """
    assert calc_chain.audit(_libro_base.path).present, "la fixture debe partir CON cadena de cálculo"
    return _libro_base.path


@pytest.fixture
def fila_editable(_libro_base) -> int:
    """Fila con texto en Observaciones y fórmulas en CJ/CK/CL.

    Antes era la constante `4060`, que solo tenía sentido contra el libro real.
    Ahora la elige quien construye el libro, y es una SEGUIDORA del grupo de
    fórmula compartida -- el caso que de verdad ejercita el escritor.
    """
    assert _libro_base.fila != _libro_base.fila_maestra_compartida
    return _libro_base.fila


@pytest.fixture
def zk_para(tmp_path):
    def _build(modelo: str, estado: str = "VIGENTE") -> Path:
        path = tmp_path / f"zk_{uuid.uuid4().hex[:8]}.xlsx"
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        ws = wb.create_sheet("TOTAL_ZK")
        ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
        ws.append([modelo, "999999", "PRUEBA", "MARCA", "PRUEBAS", "PRUEBAS", "", 1, estado])
        wb.save(path)
        wb.close()
        return path
    return _build


def _modelo_de_fila(origen: Path, fila: int) -> str:
    wb = openpyxl.load_workbook(origen, read_only=True, data_only=True)
    try:
        ws = wb["BD_PRODUCTOS"]
        for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if i == fila:
                return str(row[0])
    finally:
        wb.close()
    raise AssertionError(f"no existe la fila {fila}")


def _valor_actual(origen: Path, columna: str, fila: int) -> str | None:
    """El escritor exige que `expected_old_value` coincida con el archivo, así
    que se lee en vez de suponerlo."""
    from app.utils import shared_strings, worksheet_xml

    with zipfile.ZipFile(origen) as z:
        sheet = z.read(resolve_bd_productos_sheet_path(z)).decode("utf-8")
        cadenas = shared_strings.parse_shared_strings(origen)
    celda = worksheet_xml.get_cell(sheet, f"{columna}{fila}")
    if celda is None:
        return None
    return shared_strings.resolve_cell_text(celda.t, celda.value, celda.inline_text, cadenas)


def _cambio_observaciones(origen: Path, fila: int, nuevo: str | None, tipo: str = "UPDATE") -> CellChange:
    return CellChange(
        row_number=fila, column_header="Observaciones", column_letter="M",
        expected_old_value=_valor_actual(origen, "M", fila), new_value=nuevo,
        change_type=tipo, editable=True, calculated=False,
    )


def _ejecutar(origen, tmp_path, zk_path, *, changes=(), rows_to_append=(), mode="UPDATE_CELLS"):
    salida = tmp_path / f"salida_{uuid.uuid4().hex[:8]}.xlsm"
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=origen,
        source_hash_expected=integrity_service.compute_sha256(origen),
        output_path=salida, mode=mode, changes=list(changes),
        rows_to_append=list(rows_to_append), reason="prueba de calcChain",
    )
    write_plan(plan, allowed_output_dir=tmp_path, zk_path=zk_path)
    return salida


def _sin_rastro_de_calcchain(salida: Path) -> None:
    """Las tres eliminaciones que exige la política, comprobadas juntas."""
    with zipfile.ZipFile(salida) as z:
        nombres = z.namelist()
        rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        content_types = z.read("[Content_Types].xml").decode("utf-8")
    assert CHAIN_PART not in nombres, "la parte calcChain.xml debe eliminarse"
    assert "calcChain" not in rels, "la relación a calcChain debe eliminarse"
    assert "calcChain" not in content_types, "el Override de calcChain debe eliminarse"
    auditoria = calc_chain.audit(salida)
    assert auditoria.present is False and auditoria.consistent


# --------------------------------------------------------------------------
# 1. EDIT -- el caso que causó el incidente
# --------------------------------------------------------------------------

def test_edit_elimina_calcchain_y_deja_cj_ck_cl_como_valores(origen_con_calcchain, tmp_path, zk_para, fila_editable):
    fila = fila_editable
    modelo = _modelo_de_fila(origen_con_calcchain, fila)
    salida = _ejecutar(
        origen_con_calcchain, tmp_path, zk_para(modelo),
        changes=[_cambio_observaciones(origen_con_calcchain, fila, "prueba calcChain", "UPDATE")],
    )
    _sin_rastro_de_calcchain(salida)

    with zipfile.ZipFile(salida) as z:
        sheet = z.read(resolve_bd_productos_sheet_path(z)).decode("utf-8")
    cuerpos = dict(calc_chain.iter_cells(sheet))
    for col in ("CJ", "CK", "CL"):
        assert not re.search(r"<f[\s/>]", cuerpos[f"{col}{fila}"]), f"{col}{fila} debe quedar SIN fórmula"
    assert "VIGENTE" in cuerpos[f"CK{fila}"], "CK debe conservar el valor calculado"


def test_clear_tambien_elimina_calcchain(origen_con_calcchain, tmp_path, zk_para, fila_editable):
    fila = fila_editable
    modelo = _modelo_de_fila(origen_con_calcchain, fila)
    salida = _ejecutar(
        origen_con_calcchain, tmp_path, zk_para(modelo),
        changes=[_cambio_observaciones(origen_con_calcchain, fila, None, "CLEAR")],
    )
    _sin_rastro_de_calcchain(salida)


# --------------------------------------------------------------------------
# 2. ADD y MIXED -- el comportamiento anterior debe seguir igual
# --------------------------------------------------------------------------

def _fila_nueva(modelo: str) -> dict:
    return {
        "Modelo": modelo, "Sku": "999999", "Descripción Corta": "PRODUCTO DE PRUEBA",
        "Marca": "MARCA", "Familia": "PRUEBAS", "Sub-Familia": "PRUEBAS",
        "L.NEGOCIO": "MAQUINARIA",
    }


def test_add_conserva_el_comportamiento_de_eliminar_calcchain(origen_con_calcchain, tmp_path, zk_para, fila_editable):
    modelo = f"PRUEBA-CC-{uuid.uuid4().hex[:6].upper()}"
    salida = _ejecutar(
        origen_con_calcchain, tmp_path, zk_para(modelo), mode="APPEND_ROWS",
        rows_to_append=[RowAppend(index_in_batch=1, values=_fila_nueva(modelo))],
    )
    _sin_rastro_de_calcchain(salida)


def test_mixed_conserva_el_comportamiento(origen_con_calcchain, tmp_path, zk_para, fila_editable):
    fila = fila_editable
    modelo_existente = _modelo_de_fila(origen_con_calcchain, fila)
    modelo_nuevo = f"PRUEBA-CC-{uuid.uuid4().hex[:6].upper()}"

    zk = tmp_path / f"zk_mixto_{uuid.uuid4().hex[:6]}.xlsx"
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    ws = wb.create_sheet("TOTAL_ZK")
    ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
    ws.append([modelo_existente, "999998", "A", "MARCA", "PRUEBAS", "PRUEBAS", "", 1, "VIGENTE"])
    ws.append([modelo_nuevo, "999999", "B", "MARCA", "PRUEBAS", "PRUEBAS", "", 2, "VIGENTE"])
    wb.save(zk); wb.close()

    salida = _ejecutar(
        origen_con_calcchain, tmp_path, zk, mode="MIXED",
        changes=[_cambio_observaciones(origen_con_calcchain, fila, "mixto", "UPDATE")],
        rows_to_append=[RowAppend(index_in_batch=1, values=_fila_nueva(modelo_nuevo))],
    )
    _sin_rastro_de_calcchain(salida)


# --------------------------------------------------------------------------
# 3. Integridad del resto del paquete
# --------------------------------------------------------------------------

def test_solo_cambian_las_partes_esperadas(origen_con_calcchain, tmp_path, zk_para, fila_editable):
    """Diferencias permitidas: la hoja (que es lo que se edita), la cadena de
    cálculo (eliminada) y las dos partes que la referenciaban."""
    fila = fila_editable
    modelo = _modelo_de_fila(origen_con_calcchain, fila)
    salida = _ejecutar(
        origen_con_calcchain, tmp_path, zk_para(modelo),
        changes=[_cambio_observaciones(origen_con_calcchain, fila, "integridad", "UPDATE")],
    )
    with zipfile.ZipFile(origen_con_calcchain) as a, zipfile.ZipFile(salida) as b:
        antes = {i.filename: i.CRC for i in a.infolist()}
        despues = {i.filename: i.CRC for i in b.infolist()}

    permitidas = {CHAIN_PART, "xl/_rels/workbook.xml.rels", "[Content_Types].xml",
                  "xl/worksheets/sheet1.xml"}
    distintas = {n for n in set(antes) | set(despues) if antes.get(n) != despues.get(n)}
    assert distintas <= permitidas, f"partes cambiadas inesperadamente: {sorted(distintas - permitidas)}"

    # Componentes críticos, byte a byte.
    for parte in ("xl/vbaProject.bin", "xl/tables/table1.xml", "xl/styles.xml",
                  "xl/sharedStrings.xml", "xl/externalLinks/externalLink1.xml",
                  "xl/externalLinks/externalLink2.xml", "xl/theme/theme1.xml"):
        if parte in antes:
            assert antes[parte] == despues.get(parte), f"{parte} debe quedar intacto"


def test_la_salida_abre_con_openpyxl_en_ambos_modos(origen_con_calcchain, tmp_path, zk_para, fila_editable):
    fila = fila_editable
    modelo = _modelo_de_fila(origen_con_calcchain, fila)
    salida = _ejecutar(
        origen_con_calcchain, tmp_path, zk_para(modelo),
        changes=[_cambio_observaciones(origen_con_calcchain, fila, "apertura", "UPDATE")],
    )
    assert zipfile.is_zipfile(salida)
    for data_only in (True, False):
        wb = openpyxl.load_workbook(salida, read_only=True, data_only=data_only)
        try:
            assert "BD_PRODUCTOS" in wb.sheetnames
        finally:
            wb.close()


def test_las_formulas_compartidas_conservan_sus_maestros(origen_con_calcchain, tmp_path, zk_para, fila_editable):
    """Quitar CJ/CL de una fila elimina SEGUIDORAS de grupos compartidos.
    Ningún maestro puede perderse, o el resto del grupo quedaría huérfano."""
    fila = fila_editable
    modelo = _modelo_de_fila(origen_con_calcchain, fila)
    salida = _ejecutar(
        origen_con_calcchain, tmp_path, zk_para(modelo),
        changes=[_cambio_observaciones(origen_con_calcchain, fila, "compartidas", "UPDATE")],
    )

    def grupos(path: Path):
        with zipfile.ZipFile(path) as z:
            sheet = z.read(resolve_bd_productos_sheet_path(z)).decode("utf-8")
        maestros, seguidores = set(), set()
        for _ref, body in calc_chain.iter_cells(sheet):
            m = re.search(r"<f\b([^>]*?)/?>", body)
            if not m:
                continue
            attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
            if attrs.get("t") != "shared":
                continue
            (maestros if "ref" in attrs else seguidores).add(attrs.get("si"))
        return maestros, seguidores

    m_antes, _ = grupos(origen_con_calcchain)
    m_despues, s_despues = grupos(salida)
    assert m_antes <= m_despues, f"maestros perdidos: {sorted(m_antes - m_despues)}"
    assert not (s_despues - m_despues), f"grupos huérfanos creados: {sorted(s_despues - m_despues)}"


# --------------------------------------------------------------------------
# 4. Política documentada para el caso sin cadena de origen
# --------------------------------------------------------------------------

def test_origen_sin_calcchain_produce_salida_sin_calcchain(tmp_path, zk_para):
    """Si el origen no trae cadena no hay nada que eliminar, y la salida
    tampoco la inventa. Es el estado en que el escritor deja siempre el libro,
    y por eso el incidente no pudo ocurrir hasta que Excel introdujo una.

    Antes esta prueba se SALTABA cuando el libro real traía cadena, así que
    dependía de un estado que nadie controlaba. Ahora el caso se construye."""
    libro = synthetic_workbook.construir(
        tmp_path / "origen_sin_chain.xlsm", filas_de_datos=6, fila_editable=4, con_calcchain=False,
    )
    origen, fila = libro.path, libro.fila
    with zipfile.ZipFile(origen) as z:
        assert CHAIN_PART not in z.namelist(), "la fixture debe partir SIN cadena de cálculo"

    modelo = _modelo_de_fila(origen, fila)
    salida = _ejecutar(
        origen, tmp_path, zk_para(modelo),
        changes=[_cambio_observaciones(origen, fila, "sin cadena", "UPDATE")],
    )
    _sin_rastro_de_calcchain(salida)
