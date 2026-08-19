"""Migración del XLSM a una sola hoja (BD_PRODUCTOS).

Todas las pruebas trabajan sobre COPIAS en `tmp_path` del XLSM real: ninguna
escribe jamás sobre `settings.EXCEL_PATH`, y el origen se verifica intacto
después de cada migración.
"""
from __future__ import annotations

import re
import shutil
import zipfile

import openpyxl
import pytest

from app.services import integrity_service, sheet_migration_service
from app.services.sheet_migration_service import SHEET_TO_KEEP, SHEETS_TO_REMOVE, SheetMigrationError


@pytest.fixture
def origen(settings, tmp_path):
    dest = tmp_path / "origen.xlsm"
    shutil.copy2(settings.EXCEL_PATH, dest)
    return dest


@pytest.fixture
def migrado(origen, tmp_path):
    salida = tmp_path / "migrado.xlsm"
    sheet_migration_service.migrate_to_single_sheet(origen, salida)
    return salida


def test_auditoria_no_reporta_bloqueantes_sobre_el_libro_real(origen):
    resultado = sheet_migration_service.audit(origen)
    assert resultado.blockers == []
    nombres = {s.name for s in resultado.sheets}
    assert SHEET_TO_KEEP in nombres
    # BD_PRODUCTOS no debe depender de ninguna hoja que se vaya a eliminar.
    assert resultado.cross_sheet_references_into_kept == {}


def test_auditoria_no_marca_para_eliminar_ninguna_parte_de_bd_productos(origen):
    resultado = sheet_migration_service.audit(origen)
    with zipfile.ZipFile(origen) as z:
        hoja = next(s for s in resultado.sheets if s.name == SHEET_TO_KEEP)
        rels = f"xl/worksheets/_rels/{hoja.part.rsplit('/', 1)[1]}.rels"
        propias = {hoja.part, rels, "xl/tables/table1.xml", "xl/sharedStrings.xml",
                   "xl/styles.xml", "xl/vbaProject.bin"}
        assert propias & resultado.parts_to_remove == set()
        assert "xl/worksheets/sheet1.xml" in z.namelist()


def test_migracion_deja_exactamente_una_hoja(migrado):
    wb = openpyxl.load_workbook(migrado, read_only=True)
    try:
        assert wb.sheetnames == [SHEET_TO_KEEP]
    finally:
        wb.close()


def test_migracion_no_modifica_el_origen(origen, tmp_path):
    antes = integrity_service.compute_sha256(origen)
    sheet_migration_service.migrate_to_single_sheet(origen, tmp_path / "salida.xlsm")
    assert integrity_service.compute_sha256(origen) == antes


def test_el_resultado_sigue_siendo_un_xlsm_con_su_vba_intacto(origen, migrado):
    assert migrado.suffix == ".xlsm"
    with zipfile.ZipFile(origen) as zo, zipfile.ZipFile(migrado) as zm:
        assert "xl/vbaProject.bin" in zm.namelist()
        assert zo.read("xl/vbaProject.bin") == zm.read("xl/vbaProject.bin")
        ct = zm.read("[Content_Types].xml").decode("utf-8")
        # Content type de libro CON macros: nunca se convierte a XLSX.
        assert "macroEnabled.main+xml" in ct


def test_bd_productos_llega_byte_a_byte_identica(origen, migrado):
    with zipfile.ZipFile(origen) as zo, zipfile.ZipFile(migrado) as zm:
        for parte in ("xl/worksheets/sheet1.xml", "xl/tables/table1.xml",
                      "xl/sharedStrings.xml", "xl/styles.xml"):
            assert zo.read(parte) == zm.read(parte), parte


def test_conserva_todos_los_productos_y_los_90_encabezados(origen, migrado):
    def leer(path):
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb[SHEET_TO_KEEP]
            it = ws.iter_rows(values_only=True)
            encabezados = list(next(it))
            return encabezados, sum(1 for _ in it)
        finally:
            wb.close()

    enc_o, filas_o = leer(origen)
    enc_m, filas_m = leer(migrado)
    assert enc_m == enc_o
    assert filas_m == filas_o


def test_elimina_las_partes_de_las_hojas_eliminadas_sin_dejar_huerfanas(migrado):
    with zipfile.ZipFile(migrado) as z:
        nombres = set(z.namelist())
        assert not any(n.startswith("xl/charts/") for n in nombres)
        assert not any(n.startswith("xl/drawings/") for n in nombres)
        assert "xl/calcChain.xml" not in nombres
        assert sum(1 for n in nombres if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)) == 1

        # Ningún Override de [Content_Types].xml puede apuntar a una parte ausente.
        ct = z.read("[Content_Types].xml").decode("utf-8")
        for pn in re.findall(r'PartName="([^"]+)"', ct):
            assert pn.lstrip("/") in nombres, pn

        # Ninguna relación puede apuntar a una parte ausente.
        rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        for target in re.findall(r'Target="([^"]+)"', rels):
            if target.startswith(("http", "mailto:", "file:", "../")):
                continue
            assert f"xl/{target}" in nombres, target


def test_no_quedan_nombres_definidos_de_hojas_eliminadas(migrado):
    with zipfile.ZipFile(migrado) as z:
        wb_xml = z.read("xl/workbook.xml").decode("utf-8")
    for hoja in SHEETS_TO_REMOVE:
        # `[1]Hoja1!...` apunta a un LIBRO EXTERNO, no a la hoja local Hoja1:
        # ese nombre definido se conserva a propósito con su vínculo externo.
        assert not re.search(r"(?<!\])(?<![A-Za-z0-9_])'?" + re.escape(hoja) + r"'?!", wb_xml), hoja
    assert re.findall(r'<sheet name="([^"]+)"', wb_xml) == [SHEET_TO_KEEP]


def test_todo_el_xml_del_paquete_queda_bien_formado(migrado):
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(migrado) as z:
        assert z.testzip() is None
        for nombre in z.namelist():
            if nombre.endswith((".xml", ".rels")):
                ET.fromstring(z.read(nombre))  # lanza si está mal formado


def test_abre_con_openpyxl_en_ambos_modos(migrado):
    for data_only in (True, False):
        wb = openpyxl.load_workbook(migrado, read_only=True, data_only=data_only, keep_vba=True)
        try:
            assert wb.sheetnames == [SHEET_TO_KEEP]
        finally:
            wb.close()


def test_remove_vba_esta_apagado_por_defecto(origen, migrado):
    """Quitar el VBA es una decisión explícita, nunca un efecto colateral."""
    with zipfile.ZipFile(migrado) as z:
        assert "xl/vbaProject.bin" in z.namelist()


def test_remove_vba_deja_un_xlsm_valido_sin_proyecto_vba(origen, tmp_path):
    salida = tmp_path / "migrado_sin_vba.xlsm"
    sheet_migration_service.migrate_to_single_sheet(origen, salida, remove_vba=True)
    with zipfile.ZipFile(salida) as z:
        nombres = set(z.namelist())
        assert not any(n.startswith("xl/vbaProject") for n in nombres)
        ct = z.read("[Content_Types].xml").decode("utf-8")
        # Sigue siendo un libro habilitado para macros (.xlsm), solo que sin
        # macros: NUNCA se convierte a .xlsx.
        assert "macroEnabled.main+xml" in ct
        assert "vbaProject" not in ct
        rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        assert "vbaProject" not in rels
        # `codeName="ThisWorkbook"` sólo tiene sentido con proyecto VBA.
        assert 'codeName="ThisWorkbook"' not in z.read("xl/workbook.xml").decode("utf-8")
        assert z.testzip() is None
    assert salida.suffix == ".xlsm"

    wb = openpyxl.load_workbook(salida, read_only=True, data_only=True)
    try:
        assert wb.sheetnames == [SHEET_TO_KEEP]
    finally:
        wb.close()


def test_remove_vba_no_altera_bd_productos(origen, tmp_path):
    salida = tmp_path / "migrado_sin_vba.xlsm"
    sheet_migration_service.migrate_to_single_sheet(origen, salida, remove_vba=True)
    with zipfile.ZipFile(origen) as zo, zipfile.ZipFile(salida) as zm:
        assert zo.read("xl/worksheets/sheet1.xml") == zm.read("xl/worksheets/sheet1.xml")
        assert zo.read("xl/tables/table1.xml") == zm.read("xl/tables/table1.xml")
        assert zo.read("xl/sharedStrings.xml") == zm.read("xl/sharedStrings.xml")


def test_rechaza_escribir_sobre_el_propio_origen(origen):
    with pytest.raises(SheetMigrationError):
        sheet_migration_service.migrate_to_single_sheet(origen, origen)


def test_se_detiene_si_el_libro_tiene_una_hoja_no_autorizada(origen, tmp_path, monkeypatch):
    """Nunca se elimina una hoja que no esté en la lista autorizada.

    Requiere un libro con VARIAS hojas: si el origen configurado ya está
    migrado a una sola (que es el estado del XLSM productivo desde
    2026-08-08), no hay ninguna hoja "no prevista" que encontrar y la premisa
    de la prueba no existe. Se omite explícitamente en ese caso en vez de
    fallar simulando un defecto que no lo es.
    """
    wb = openpyxl.load_workbook(origen, read_only=True)
    try:
        hojas = list(wb.sheetnames)
    finally:
        wb.close()
    if len(hojas) <= 1:
        pytest.skip(f"el libro de origen ya está migrado a una sola hoja ({hojas}); "
                    "esta prueba necesita un libro multi-hoja")

    monkeypatch.setattr(sheet_migration_service, "SHEETS_TO_REMOVE", ("Hoja1",))
    resultado = sheet_migration_service.audit(origen)
    assert resultado.blockers, "debía bloquear al encontrar hojas no previstas"
    assert "no previstas" in resultado.blockers[0]
    with pytest.raises(SheetMigrationError):
        sheet_migration_service.migrate_to_single_sheet(origen, tmp_path / "no_deberia_existir.xlsm")
    assert not (tmp_path / "no_deberia_existir.xlsm").exists()


def test_se_detiene_si_falta_bd_productos(origen, tmp_path, monkeypatch):
    monkeypatch.setattr(sheet_migration_service, "SHEET_TO_KEEP", "HOJA_INEXISTENTE")
    resultado = sheet_migration_service.audit(origen)
    assert any("no contiene la hoja" in b for b in resultado.blockers)


def test_migrar_dos_veces_es_idempotente_en_el_conjunto_de_hojas(migrado, tmp_path):
    """Aplicar la migración a un libro ya migrado no debe romperlo."""
    segunda = tmp_path / "migrado_otra_vez.xlsm"
    resultado = sheet_migration_service.audit(migrado)
    assert resultado.blockers == []
    assert resultado.warnings, "debía advertir que las hojas ya no existen"
    sheet_migration_service.migrate_to_single_sheet(migrado, segunda)
    wb = openpyxl.load_workbook(segunda, read_only=True)
    try:
        assert wb.sheetnames == [SHEET_TO_KEEP]
    finally:
        wb.close()
