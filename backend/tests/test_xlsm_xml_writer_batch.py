"""Equivalencia entre el escritor celda a celda (`write_plan`, oraculo) y el
escritor por lote (`write_plan_batch`) -- fase 2026-08-27, seccion 6 del
encargo.

El criterio de equivalencia es el mas fuerte que tiene sentido aqui: para el
MISMO plan, los dos escritores deben producir paquetes con la MISMA lista de
entradas y con el contenido de cada entrada byte a byte identico. No se
compara el SHA-256 del .xlsm completo a proposito: el ZIP guarda marcas de
tiempo por entrada, asi que dos paquetes funcionalmente identicos pueden tener
hashes distintos sin que eso signifique nada. Comparando entrada por entrada se
cubre hoja, tabla, workbook, estilos, sharedStrings, dibujos, imagenes,
printerSettings y el proyecto VBA de una vez.

Cada prueba copia el libro real a `tmp_path` ANTES de tocarlo; el XLSM
productivo nunca se abre en modo escritura.
"""
from __future__ import annotations

import shutil
import uuid
import zipfile
from pathlib import Path

import openpyxl
import pytest

from app.models.xml_write_plan import CellChange, XmlWritePlan
from app.services import integrity_service
from app.services.xlsm_xml_writer import (
    XmlWriterError,
    _BatchSheet,
    write_plan,
    write_plan_batch,
)

ZK_REAL = Path(__file__).resolve().parents[2] / "ZK_ORDENAMIENTO.xlsx"


@pytest.fixture
def source_copy(settings, tmp_path):
    dest = tmp_path / "origen.xlsm"
    shutil.copy2(settings.EXCEL_PATH, dest)
    return dest


def _current_text(source_copy: Path, ref: str):
    from app.utils import shared_strings as ss
    from app.utils import worksheet_xml as wx

    with zipfile.ZipFile(source_copy) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    shared = ss.parse_shared_strings(source_copy)
    cell = wx.get_cell(sheet_xml, ref)
    if cell is None:
        return None, None
    return cell, ss.resolve_cell_text(cell.t, cell.value, cell.inline_text, shared)


def _cambio(source_copy: Path, fila: int, letra: str, encabezado: str, nuevo, tipo="UPDATE") -> CellChange:
    _, actual = _current_text(source_copy, f"{letra}{fila}")
    return CellChange(
        row_number=fila, column_header=encabezado, column_letter=letra,
        expected_old_value=actual, new_value=nuevo,
        change_type=tipo, editable=True, calculated=False, source="USER",
    )


def _comparar_escritores(source_copy: Path, tmp_path: Path, cambios: list[CellChange]) -> dict:
    """Ejecuta AMBOS escritores sobre el mismo plan y exige equivalencia
    funcional completa. Devuelve los dos manifiestos para aserciones extra."""
    comun = dict(
        source_path=source_copy,
        source_hash_expected=integrity_service.compute_sha256(source_copy),
        mode="UPDATE_CELLS",
        changes=cambios,
        reason="equivalencia escritor por lote",
    )
    salida_a = tmp_path / "salida_celda_a_celda.xlsm"
    salida_b = tmp_path / "salida_lote.xlsm"

    plan_a = XmlWritePlan(operation_id=uuid.uuid4().hex, output_path=salida_a, **comun)
    plan_b = XmlWritePlan(operation_id=uuid.uuid4().hex, output_path=salida_b, **comun)

    res_a = write_plan(plan_a, allowed_output_dir=tmp_path, zk_path=ZK_REAL)
    res_b = write_plan_batch(plan_b, allowed_output_dir=tmp_path, zk_path=ZK_REAL)

    with zipfile.ZipFile(salida_a) as za, zipfile.ZipFile(salida_b) as zb:
        nombres_a, nombres_b = sorted(za.namelist()), sorted(zb.namelist())
        assert nombres_a == nombres_b, (
            f"los dos escritores produjeron entradas distintas: "
            f"solo A={set(nombres_a) - set(nombres_b)} solo B={set(nombres_b) - set(nombres_a)}"
        )
        distintas = [n for n in nombres_a if za.read(n) != zb.read(n)]
        assert not distintas, f"entradas con contenido distinto entre escritores: {distintas}"

    # El manifiesto tambien debe contar lo mismo.
    for campo in ("rows_updated", "rows_added", "cells_updated", "cells_cleared",
                  "components_modified", "components_unchanged", "table_updated"):
        assert getattr(res_a.manifest, campo) == getattr(res_b.manifest, campo), (
            f"manifiesto difiere en '{campo}': "
            f"{getattr(res_a.manifest, campo)!r} vs {getattr(res_b.manifest, campo)!r}"
        )
    return {"a": res_a, "b": res_b, "salida_a": salida_a, "salida_b": salida_b}


# --------------------------------------------------------------------------
# A. `_BatchSheet`: indexado, edicion local y serializacion
# --------------------------------------------------------------------------

def test_batchsheet_serializa_sin_cambios_byte_a_byte(source_copy):
    """Indexar y volver a serializar sin tocar nada debe devolver la hoja
    EXACTAMENTE igual: es la garantia de que el indice no pierde ni reordena
    texto entre filas."""
    with zipfile.ZipFile(source_copy) as z:
        original = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert _BatchSheet(original).serialize() == original


def test_batchsheet_no_confunde_filas_autocontenidas_con_las_siguientes():
    """Una `<row .../>` autocontenida no debe hacer que el patron se trague las
    filas siguientes (el fallo del patron combinado ingenuo)."""
    xml = (
        '<worksheet><sheetData>'
        '<row r="1" spans="1:2"><c r="A1"><v>1</v></c></row>'
        '<row r="2" spans="1:2"/>'
        '<row r="3" spans="1:2"><c r="A3"><v>3</v></c></row>'
        '</sheetData></worksheet>'
    )
    hoja = _BatchSheet(xml)
    assert hoja.has_row(1) and hoja.has_row(2) and hoja.has_row(3)
    assert hoja.max_row_number() == 3
    assert hoja.serialize() == xml


def test_batchsheet_preserva_el_orden_fisico_de_celdas_desordenadas():
    """Si una fila trae sus celdas en un orden fisico distinto del alfabetico,
    reemplazar una NO debe reordenar las demas."""
    xml = (
        '<worksheet><sheetData>'
        '<row r="5"><c r="C5"><v>c</v></c><c r="A5"><v>a</v></c><c r="B5"><v>b</v></c></row>'
        '</sheetData></worksheet>'
    )
    hoja = _BatchSheet(xml)
    hoja.set_cell(5, "A5", '<c r="A5"><v>NUEVO</v></c>')
    resultado = hoja.serialize()
    assert resultado.index("C5") < resultado.index("A5") < resultado.index("B5")
    assert "NUEVO" in resultado


def test_batchsheet_inserta_celda_inexistente_en_su_posicion():
    xml = (
        '<worksheet><sheetData>'
        '<row r="2"><c r="A2"><v>a</v></c><c r="C2"><v>c</v></c></row>'
        '</sheetData></worksheet>'
    )
    hoja = _BatchSheet(xml)
    assert hoja.get_cell(2, "B2") is None
    hoja.set_cell(2, "B2", '<c r="B2"><v>b</v></c>')
    resultado = hoja.serialize()
    assert resultado.index('r="A2"') < resultado.index('r="B2"') < resultado.index('r="C2"')


# --------------------------------------------------------------------------
# B. Equivalencia con el escritor celda a celda
# --------------------------------------------------------------------------

def test_equivalencia_una_celda(source_copy, tmp_path):
    _comparar_escritores(source_copy, tmp_path, [
        _cambio(source_copy, 2, "M", "Observaciones", "una sola celda"),
    ])


def test_equivalencia_varias_celdas_de_una_fila(source_copy, tmp_path):
    _comparar_escritores(source_copy, tmp_path, [
        _cambio(source_copy, 2, "M", "Observaciones", "obs fila 2"),
        _cambio(source_copy, 2, "L", "Recomendaciones", "rec fila 2"),
        _cambio(source_copy, 2, "K", "Aplicación", "apl fila 2"),
    ])


def test_equivalencia_varias_filas_y_columnas_distintas(source_copy, tmp_path):
    cambios = []
    for fila in (2, 3, 4, 5, 6):
        cambios.append(_cambio(source_copy, fila, "M", "Observaciones", f"obs {fila}"))
        cambios.append(_cambio(source_copy, fila, "L", "Recomendaciones", f"rec {fila}"))
    _comparar_escritores(source_copy, tmp_path, cambios)


def test_equivalencia_acentos_y_caracteres_xml(source_copy, tmp_path):
    _comparar_escritores(source_copy, tmp_path, [
        _cambio(source_copy, 2, "M", "Observaciones", 'áéíóú ñ Ü & <tag> "comillas" \''),
    ])


def test_equivalencia_ceros_iniciales_y_numeros_como_texto(source_copy, tmp_path):
    """ORDEN es columna identificadora: "007" debe seguir siendo texto en los
    dos escritores, no un 7 numerico."""
    resultado = _comparar_escritores(source_copy, tmp_path, [
        _cambio(source_copy, 2, "J", "ORDEN", "007"),
    ])
    for salida in (resultado["salida_a"], resultado["salida_b"]):
        wb = openpyxl.load_workbook(salida, read_only=True, data_only=True)
        assert wb["BD_PRODUCTOS"]["J2"].value == "007"
        wb.close()


def test_equivalencia_valores_que_empiezan_como_formula(source_copy, tmp_path):
    """`=`, `+`, `-`, `@` son TEXTO: ninguno de los dos escritores puede
    convertirlos en `<f>`."""
    valores = ["=SUMA(A1:A2)", "+34 600 000", "-guion inicial", "@arroba"]
    cambios = [
        _cambio(source_copy, 2 + i, "M", "Observaciones", v)
        for i, v in enumerate(valores)
    ]
    resultado = _comparar_escritores(source_copy, tmp_path, cambios)
    with zipfile.ZipFile(resultado["salida_b"]) as z:
        hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "<f>" not in hoja and "<f " not in hoja, "el escritor por lote introdujo una formula"


def test_equivalencia_vacios_y_clear(source_copy, tmp_path):
    _comparar_escritores(source_copy, tmp_path, [
        _cambio(source_copy, 3, "M", "Observaciones", None, tipo="CLEAR"),
        _cambio(source_copy, 4, "L", "Recomendaciones", "", tipo="UPDATE"),
    ])


def test_equivalencia_plan_combinado(source_copy, tmp_path):
    """Mezcla en un solo plan: texto, vacio, CLEAR, identificador con ceros y
    caracteres XML, sobre filas y columnas distintas."""
    _comparar_escritores(source_copy, tmp_path, [
        _cambio(source_copy, 2, "M", "Observaciones", "texto normal"),
        _cambio(source_copy, 2, "J", "ORDEN", "0042"),
        _cambio(source_copy, 3, "L", "Recomendaciones", "a & b < c"),
        _cambio(source_copy, 4, "M", "Observaciones", None, tipo="CLEAR"),
        _cambio(source_copy, 5, "K", "Aplicación", ""),
        _cambio(source_copy, 6, "C", "Descripción Corta", "=texto que parece formula"),
    ])


def test_equivalencia_celda_calculada_ausente_se_crea_igual(source_copy, tmp_path):
    """Si CJ de una fila no existe (caso real: 47 filas del libro productivo),
    los dos escritores deben crearla con el mismo estilo predominante."""
    from app.utils import worksheet_xml as wx

    with zipfile.ZipFile(source_copy) as z:
        nombres = z.namelist()
        contenido = {n: z.read(n) for n in nombres}
    hoja = contenido["xl/worksheets/sheet1.xml"].decode("utf-8")
    span = wx.find_cell_span(hoja, "CJ7")
    if span is None:
        # El libro real YA tiene filas sin celda CJ: sirve tal cual.
        sin_cj = source_copy
    else:
        inicio, fin, _ = span
        contenido["xl/worksheets/sheet1.xml"] = (hoja[:inicio] + hoja[fin:]).encode("utf-8")
        sin_cj = tmp_path / "sin_cj.xlsm"
        with zipfile.ZipFile(sin_cj, "w", zipfile.ZIP_DEFLATED) as z:
            for n in nombres:
                z.writestr(n, contenido[n])
    assert wx.find_cell_span(
        zipfile.ZipFile(sin_cj).read("xl/worksheets/sheet1.xml").decode("utf-8"), "CJ7"
    ) is None, "la prueba exige que CJ7 no exista"

    _comparar_escritores(sin_cj, tmp_path, [
        _cambio(sin_cj, 7, "M", "Observaciones", "fuerza recalculo de CJ ausente"),
    ])


# --------------------------------------------------------------------------
# C. Garantia propia del lote: plan inequivoco
# --------------------------------------------------------------------------

def test_lote_rechaza_dos_valores_distintos_para_la_misma_celda(source_copy, tmp_path):
    uno = _cambio(source_copy, 2, "M", "Observaciones", "primero")
    otro = _cambio(source_copy, 2, "M", "Observaciones", "segundo")
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=source_copy,
        source_hash_expected=integrity_service.compute_sha256(source_copy),
        output_path=tmp_path / "salida.xlsm", mode="UPDATE_CELLS",
        changes=[uno, otro], reason="celda duplicada con valores distintos",
    )
    with pytest.raises(XmlWriterError, match="dos valores finales distintos"):
        write_plan_batch(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)


def test_lote_acepta_la_misma_celda_repetida_con_el_mismo_valor(source_copy, tmp_path):
    """Repetir una celda con identico valor es idempotente, no ambiguo."""
    cambio = _cambio(source_copy, 2, "M", "Observaciones", "mismo valor")
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=source_copy,
        source_hash_expected=integrity_service.compute_sha256(source_copy),
        output_path=tmp_path / "salida.xlsm", mode="UPDATE_CELLS",
        changes=[cambio, cambio.model_copy()], reason="celda repetida identica",
    )
    resultado = write_plan_batch(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)
    assert resultado.manifest.classification == "PASS"
    wb = openpyxl.load_workbook(resultado.manifest.output_path, read_only=True, data_only=True)
    assert wb["BD_PRODUCTOS"]["M2"].value == "mismo valor"
    wb.close()


# --------------------------------------------------------------------------
# D. Garantias del paquete tras una escritura por lote
# --------------------------------------------------------------------------

def test_lote_no_modifica_el_origen(source_copy, tmp_path):
    antes = integrity_service.compute_sha256(source_copy)
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=source_copy,
        source_hash_expected=antes, output_path=tmp_path / "salida.xlsm",
        mode="UPDATE_CELLS",
        changes=[_cambio(source_copy, 2, "M", "Observaciones", "no toca el origen")],
        reason="origen intacto",
    )
    write_plan_batch(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)
    assert integrity_service.compute_sha256(source_copy) == antes


def test_lote_conserva_vba_y_elimina_calcchain(source_copy, tmp_path):
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=source_copy,
        source_hash_expected=integrity_service.compute_sha256(source_copy),
        output_path=tmp_path / "salida.xlsm", mode="UPDATE_CELLS",
        changes=[_cambio(source_copy, 2, "M", "Observaciones", "vba intacto")],
        reason="paquete integro",
    )
    resultado = write_plan_batch(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)

    with zipfile.ZipFile(source_copy) as z_ori, zipfile.ZipFile(resultado.manifest.output_path) as z_out:
        nombres_out = z_out.namelist()
        assert len(nombres_out) == len(set(nombres_out)), "el paquete tiene entradas duplicadas"
        assert "xl/vbaProject.bin" in nombres_out
        assert z_out.read("xl/vbaProject.bin") == z_ori.read("xl/vbaProject.bin")
        assert "xl/calcChain.xml" not in nombres_out
        assert not any(n.startswith("xl/externalLinks/") for n in nombres_out)
        assert "xl/connections.xml" not in nombres_out
        # Todo lo que no sea la hoja se copia byte a byte.
        for nombre in z_ori.namelist():
            if nombre in ("xl/worksheets/sheet1.xml", "xl/calcChain.xml"):
                continue
            if nombre in ("[Content_Types].xml", "xl/_rels/workbook.xml.rels"):
                continue  # pueden ajustarse si se elimino calcChain
            assert z_out.read(nombre) == z_ori.read(nombre), f"cambio inesperado en {nombre}"


def test_lote_no_toca_celdas_fuera_del_plan(source_copy, tmp_path):
    """Diferencia exacta a nivel de celda: solo la del plan mas CJ/CK/CL de su
    fila (recalculadas por regla)."""
    from app.utils import worksheet_xml as wx

    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=source_copy,
        source_hash_expected=integrity_service.compute_sha256(source_copy),
        output_path=tmp_path / "salida.xlsm", mode="UPDATE_CELLS",
        changes=[_cambio(source_copy, 2, "M", "Observaciones", "solo esta celda")],
        reason="alcance exacto",
    )
    resultado = write_plan_batch(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)

    with zipfile.ZipFile(source_copy) as z:
        antes = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    with zipfile.ZipFile(resultado.manifest.output_path) as z:
        despues = z.read("xl/worksheets/sheet1.xml").decode("utf-8")

    fila_antes = wx.find_row_span(antes, 2)[2]
    fila_despues = wx.find_row_span(despues, 2)[2]
    # Fuera de la fila 2 no debe cambiar ni un byte.
    assert antes.replace(fila_antes, "@@FILA@@") == despues.replace(fila_despues, "@@FILA@@")


# --------------------------------------------------------------------------
# E. Formulas compartidas (el unico camino que necesita ver la hoja entera)
# --------------------------------------------------------------------------

def _con_grupo_compartido(source_copy: Path, destino: Path) -> str:
    """Inyecta un grupo de formula compartida (maestra M2 + seguidoras M3/M4)
    en una copia del libro real.

    El libro productivo tiene CERO formulas desde la migracion CJ/CK/CL, asi
    que sin esta fixture el camino de disolucion no se ejercitaria nunca --
    justo el que hay que probar tras cambiar como se detectan las maestras.
    Devuelve el valor cacheado de la maestra (el `expected_old_value`).
    """
    from app.utils import worksheet_xml as wx

    with zipfile.ZipFile(source_copy) as z:
        nombres = z.namelist()
        contenido = {n: z.read(n) for n in nombres}
    hoja = contenido["xl/worksheets/sheet1.xml"].decode("utf-8")

    for ref, nueva in (
        ("M2", '<c r="M2" s="10" t="str"><f t="shared" ref="M2:M4" si="990">B2</f><v>MAESTRA</v></c>'),
        ("M3", '<c r="M3" s="10" t="str"><f t="shared" si="990"/><v>SEGUIDORA3</v></c>'),
        ("M4", '<c r="M4" s="10" t="str"><f t="shared" si="990"/><v>SEGUIDORA4</v></c>'),
    ):
        span = wx.find_cell_span(hoja, ref)
        assert span is not None, f"{ref} deberia existir en el libro real"
        inicio, fin, _ = span
        hoja = hoja[:inicio] + nueva + hoja[fin:]

    contenido["xl/worksheets/sheet1.xml"] = hoja.encode("utf-8")
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for n in nombres:
            z.writestr(n, contenido[n])
    return "MAESTRA"


def test_equivalencia_al_reescribir_la_maestra_de_una_formula_compartida(source_copy, tmp_path):
    """Reescribir la MAESTRA debe disolver el grupo en los dos escritores: si
    no, las seguidoras quedan apuntando a una formula que ya no existe y Excel
    pide reparar el archivo (defecto real del 2026-08-07)."""
    con_grupo = tmp_path / "con_grupo.xlsm"
    actual = _con_grupo_compartido(source_copy, con_grupo)

    resultado = _comparar_escritores(con_grupo, tmp_path, [
        CellChange(
            row_number=2, column_header="Observaciones", column_letter="M",
            expected_old_value=actual, new_value="reescribe la maestra",
            change_type="UPDATE", editable=True, calculated=False, source="USER",
        ),
    ])

    with zipfile.ZipFile(resultado["salida_b"]) as z:
        hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert 'si="990"' not in hoja, "el grupo compartido no se disolvio"
    # Las seguidoras conservan su valor visible, ahora como celda de valor puro.
    assert "SEGUIDORA3" in hoja and "SEGUIDORA4" in hoja


def test_una_formula_compartida_ajena_al_plan_no_se_toca(source_copy, tmp_path):
    """Solo se disuelven los grupos cuya MAESTRA esta en el conjunto de celdas
    a escribir. Un grupo en otra columna se conserva intacto."""
    con_grupo = tmp_path / "con_grupo2.xlsm"
    _con_grupo_compartido(source_copy, con_grupo)

    _, actual_l = _current_text(con_grupo, "L5")
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=con_grupo,
        source_hash_expected=integrity_service.compute_sha256(con_grupo),
        output_path=tmp_path / "salida.xlsm", mode="UPDATE_CELLS",
        changes=[CellChange(
            row_number=5, column_header="Recomendaciones", column_letter="L",
            expected_old_value=actual_l, new_value="otra columna, otra fila",
            change_type="UPDATE", editable=True, calculated=False, source="USER",
        )],
        reason="grupo compartido ajeno al plan",
    )
    resultado = write_plan_batch(plan, allowed_output_dir=tmp_path, zk_path=ZK_REAL)

    with zipfile.ZipFile(resultado.manifest.output_path) as z:
        hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert 'si="990"' in hoja, "se disolvio un grupo que el plan no tocaba"
    assert 'ref="M2:M4"' in hoja, "se perdio la maestra del grupo ajeno"
