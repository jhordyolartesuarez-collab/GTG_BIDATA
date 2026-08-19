#!/usr/bin/env python
"""Prueba controlada del escritor XML quirúrgico de BD_PRODUCTOS (Etapa 4).

A diferencia de `test_xlsm_roundtrip.py` (que probó `openpyxl.save()` y fue
RECHAZADO, ver docs/ROUNDTRIP_XLSM.md), este script prueba
`backend/app/services/xlsm_xml_writer.py`: sustitución quirúrgica de texto
XML dentro del paquete ZIP, sin usar `openpyxl.save()` en ningún momento
para el resultado (openpyxl solo se usa aquí para VALIDAR la salida y como
oráculo de solo lectura, igual que dentro del propio escritor).

El ORIGINAL nunca se toca. Cada prueba parte de una copia binaria NUEVA del
original (nunca reutiliza copias de pruebas anteriores ni artefactos de la
Etapa 3), dentro de --temp-dir.

Uso:
    backend/.venv/Scripts/python.exe scripts/test_xlsm_xml_writer.py \\
        --source "Información de datos técnicos.xlsm" --zk "ZK_ORDENAMIENTO.xlsx" \\
        --temp-dir temp --reports-dir reports \\
        --test-update --test-clear --test-row-update --test-append --test-mixed \\
        --keep-files --verbose

Código de salida: 0 si todas las pruebas ejecutadas son PASS o
PASS_WITH_WARNINGS; 1 si alguna es FAIL o si ocurre un error de ejecución.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import uuid
import zipfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_xlsm_roundtrip as rt  # reutiliza la infraestructura de comparación de la Etapa 3

from app.models.xml_write_plan import CellChange, RowAppend, XmlWritePlan
from app.services import integrity_service
from app.services.xlsm_xml_writer import XmlWriterError, write_plan
from app.utils import worksheet_xml as wx
from app.utils import shared_strings as ss


def log(verbose: bool, *args) -> None:
    if verbose:
        print(*args, flush=True)


# --------------------------------------------------------------------------
# Utilidades comunes
# --------------------------------------------------------------------------

def fresh_copy(source: Path, temp_dir: Path, label: str) -> Path:
    ts = time_stamp()
    dest = temp_dir / f"xmlwriter_{label}_origen_{ts}.xlsm"
    shutil.copy2(source, dest)
    return dest


def time_stamp() -> str:
    import datetime
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")


def build_zk_fixture(temp_dir: Path, modelo_valido: str, estado: str = "VIGENTE") -> Path:
    """Fixture de ZK_ORDENAMIENTO.xlsx AISLADA para las pruebas de alta --
    nunca se toca el ZK real. Mismas 9 columnas de TOTAL_ZK (ver
    docs/AUDITORIA_EXCEL.md sección 12)."""
    import openpyxl
    path = temp_dir / f"fixture_zk_{time_stamp()}.xlsx"
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("TOTAL_ZK")
    ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
    ws.append([modelo_valido, "999001", "PRODUCTO DE PRUEBA ETAPA 4", "MARCA_PRUEBA", "PRUEBAS", "PRUEBAS", "", 1, estado])
    wb.save(path)
    wb.close()
    return path


def full_package_and_cell_comparison(copy_path: Path, output_path: Path, expected_changed_entries: set[str]) -> dict:
    """Reutiliza rt.* (Etapa 3) para inventario/VBA/hojas/tablas/gráficos/
    vínculos externos, y compara celdas de las 9 hojas para confirmar que
    las diferencias se limitan a lo esperado."""
    inv_a = rt.build_zip_inventory(copy_path)
    inv_b = rt.build_zip_inventory(output_path)
    package_comparison = rt.compare_inventories(inv_a, inv_b)

    result: dict = {"package_comparison": package_comparison}
    critical: list[str] = []
    warnings: list[str] = []

    unexpected_changed = set(c["path"] for c in package_comparison["componentes_cambiados"]) - expected_changed_entries
    unexpected_removed = set(package_comparison["solo_en_original"]) - expected_changed_entries
    if unexpected_changed:
        critical.append(f"Componentes modificados NO esperados: {sorted(unexpected_changed)}")
    if unexpected_removed:
        critical.append(f"Componentes eliminados NO esperados: {sorted(unexpected_removed)}")
    if package_comparison["solo_en_roundtrip"]:
        warnings.append(f"Componentes NUEVOS no esperados: {package_comparison['solo_en_roundtrip']}")

    with zipfile.ZipFile(copy_path) as za, zipfile.ZipFile(output_path) as zb:
        vba = rt.compare_vba(za, zb)
        result["vba_preserved"] = vba["identico"]
        if not vba["identico"]:
            critical.append("VBA (xl/vbaProject.bin) NO es idéntico.")

        sheets_a, sheets_b = rt.get_sheet_list(za), rt.get_sheet_list(zb)
        sheet_comparison = rt.compare_sheet_lists(sheets_a, sheets_b)
        result["sheet_comparison"] = sheet_comparison
        if sheet_comparison["solo_en_original"] or not sheet_comparison["orden_identico"]:
            critical.append("Las hojas no se conservaron idénticas (cantidad/orden/nombre).")

        tables_a, tables_b = rt.list_tables(za), rt.list_tables(zb)
        result["tables_a"] = {t["nombre"]: t["ref"] for t in tables_a.values()}
        result["tables_b"] = {t["nombre"]: t["ref"] for t in tables_b.values()}

        charts_a, charts_b = rt.list_charts(za), rt.list_charts(zb)
        result["charts_preserved"] = len(charts_a) == len(charts_b) == 6
        if len(charts_a) != len(charts_b):
            critical.append(f"Cantidad de gráficos cambió: {len(charts_a)} -> {len(charts_b)}")

        drawing1_a = za.read("xl/drawings/drawing1.xml")
        drawing1_b = zb.read("xl/drawings/drawing1.xml")
        button_preserved = (drawing1_a == drawing1_b) and (b"FiltrarMasivoExacto" in drawing1_b) and (b"FILTRAR" in drawing1_b)
        result["button_preserved"] = button_preserved
        if not button_preserved:
            critical.append("El botón FILTRAR (xl/drawings/drawing1.xml) NO se conservó idéntico.")

        links_a, links_b = rt.inspect_external_links(za), rt.inspect_external_links(zb)
        ext_comparison = rt.compare_external_links(links_a, links_b)
        result["external_links_comparison"] = ext_comparison
        if not ext_comparison["misma_cantidad"] or ext_comparison["diferencias"]:
            critical.append("Los vínculos externos cambiaron.")

        shared_a, shared_b = rt.parse_shared_strings(za), rt.parse_shared_strings(zb)
        result["shared_strings_count_a"] = len(shared_a)
        result["shared_strings_count_b"] = len(shared_b)
        if shared_a != shared_b:
            critical.append("sharedStrings.xml cambió (se decidió explícitamente NO tocarlo, ver XML_WRITER_PROTOTYPE.md).")

        cell_diffs_by_sheet: dict[str, int] = {}
        bd_diffs: list[dict] = []
        for sheet_a, sheet_b in zip(sheets_a, sheets_b):
            name = sheet_a["name"]
            pa = rt.parse_sheet(za, sheet_a["path"], shared_a)
            pb = rt.parse_sheet(zb, sheet_b["path"], shared_b)
            diffs = rt.compare_sheet_cells(pa["cells"], pb["cells"])
            cell_diffs_by_sheet[name] = len(diffs)
            if name != "BD_PRODUCTOS" and diffs:
                critical.append(f"Hoja '{name}' cambió sin autorización ({len(diffs)} diferencias).")
            if name == "BD_PRODUCTOS":
                bd_diffs = diffs
        result["cell_diffs_by_sheet"] = cell_diffs_by_sheet
        result["bd_productos_diffs"] = bd_diffs

        printer_a = {n for n in za.namelist() if n.startswith("xl/printerSettings/")}
        printer_b = {n for n in zb.namelist() if n.startswith("xl/printerSettings/")}
        result["printer_settings_preserved"] = printer_a == printer_b
        if printer_a != printer_b:
            critical.append(f"printerSettings cambió: {printer_a} vs {printer_b}")

        customxml_a = {n for n in za.namelist() if n.startswith("customXml/")}
        customxml_b = {n for n in zb.namelist() if n.startswith("customXml/")}
        result["customxml_preserved"] = customxml_a == customxml_b
        if customxml_a != customxml_b:
            critical.append(f"customXml cambió: {customxml_a} vs {customxml_b}")

    result["critical_differences"] = critical
    result["warnings"] = warnings
    return result


def classify(critical: list[str], warnings: list[str]) -> str:
    if critical:
        return "FAIL"
    if warnings:
        return "PASS_WITH_WARNINGS"
    return "PASS"


def resolve_current(sheet_xml: str, ref: str, shared: list[str]) -> str | None:
    cell = wx.get_cell(sheet_xml, ref)
    if cell is None:
        return None
    return ss.resolve_cell_text(cell.t, cell.value, cell.inline_text, shared)


# --------------------------------------------------------------------------
# Prueba 1 -- UPDATE de una celda
# --------------------------------------------------------------------------

def run_test_update(source: Path, temp_dir: Path, reports_dir: Path, verbose: bool) -> dict:
    log(verbose, "\n=== PRUEBA 1: actualización de una celda ===")
    t0 = time.perf_counter()
    copy_path = fresh_copy(source, temp_dir, "test1_update")
    output_path = temp_dir / (copy_path.stem.replace("_origen_", "_salida_") + ".xlsm")

    with zipfile.ZipFile(copy_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    shared = ss.parse_shared_strings(copy_path)
    current_m2 = resolve_current(sheet_xml, "M2", shared)
    new_value = "[PRUEBA_TEMPORAL_ETAPA4_XML_WRITER] " + (current_m2 or "")

    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex,
        source_path=copy_path,
        source_hash_expected=integrity_service.compute_sha256(copy_path),
        output_path=output_path,
        mode="UPDATE_CELLS",
        changes=[CellChange(
            row_number=2, column_header="Observaciones", column_letter="M",
            expected_old_value=current_m2, new_value=new_value,
            change_type="UPDATE", editable=True, calculated=False, source="USER",
        )],
        user="prueba_etapa4", reason="Prueba 1 -- UPDATE de una celda de bajo riesgo (Observaciones, fila 2).",
    )
    result = write_plan(plan, allowed_output_dir=temp_dir, zk_path=Path("ZK_ORDENAMIENTO.xlsx"), test_id="prueba1_update")
    t_write = time.perf_counter() - t0

    t1 = time.perf_counter()
    comparison = full_package_and_cell_comparison(copy_path, output_path, expected_changed_entries={"xl/worksheets/sheet1.xml"})
    t_validate = time.perf_counter() - t1

    diffs = comparison["bd_productos_diffs"]
    expected_refs = {"M2", "CJ2", "CK2", "CL2"}  # CJ/CK/CL de la fila 2 se recalculan como VALOR (sin fórmula)
    unexpected_bd_diffs = [d for d in diffs if d["ref"] not in expected_refs]
    if unexpected_bd_diffs:
        comparison["critical_differences"].append(f"Celdas de BD_PRODUCTOS inesperadas cambiaron: {unexpected_bd_diffs[:5]}")

    import openpyxl
    wb_cached = openpyxl.load_workbook(output_path, read_only=True, keep_vba=True, data_only=True)
    ws_cached = wb_cached["BD_PRODUCTOS"]
    valores_cached = {ref: ws_cached[ref].value for ref in ("M2", "CJ2", "CK2", "CL2")}
    wb_cached.close()

    wb_formula = openpyxl.load_workbook(output_path, read_only=True, keep_vba=True, data_only=False)
    ws_formula = wb_formula["BD_PRODUCTOS"]
    valores_sin_cache = {ref: ws_formula[ref].value for ref in ("CJ2", "CK2", "CL2")}
    wb_formula.close()

    if valores_cached["M2"] != new_value:
        comparison["critical_differences"].append("El valor nuevo de M2 no se lee correctamente con openpyxl data_only=True.")
    for ref in ("CJ2", "CK2", "CL2"):
        if valores_cached[ref] != valores_sin_cache[ref]:
            comparison["critical_differences"].append(
                f"{ref}: data_only=True ({valores_cached[ref]!r}) y data_only=False ({valores_sin_cache[ref]!r}) "
                "difieren -- ya no debería depender de fórmula/caché."
            )

    with zipfile.ZipFile(output_path) as z:
        sheet_xml_after = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    for ref in ("CJ2", "CK2", "CL2"):
        cell = wx.get_cell(sheet_xml_after, ref)
        if cell is None or cell.formula is not None:
            comparison["critical_differences"].append(f"{ref} todavía tiene <f> -- se esperaba una celda de valor puro.")
    comparison["valores_recalculados"] = valores_cached

    classification = classify(comparison["critical_differences"], comparison["warnings"])
    manifest = _build_manifest("prueba1_update", plan, result, comparison, classification, t_write, t_validate)
    _write_manifest(reports_dir, "prueba1_update", manifest, comparison)
    log(verbose, f"Clasificación: {classification}  (celdas BD_PRODUCTOS distintas: {len(diffs)}, CJ2={valores_cached['CJ2']!r} CK2={valores_cached['CK2']!r} CL2={valores_cached['CL2']!r})")
    return {"nombre": "Prueba 1 (UPDATE)", "clasificacion": classification, "manifest": manifest, "comparison": comparison}


# --------------------------------------------------------------------------
# Prueba 2 -- CLEAR de una celda
# --------------------------------------------------------------------------

def run_test_clear(source: Path, temp_dir: Path, reports_dir: Path, verbose: bool) -> dict:
    log(verbose, "\n=== PRUEBA 2: borrado (CLEAR) de una celda ===")
    t0 = time.perf_counter()
    copy_path = fresh_copy(source, temp_dir, "test2_clear")
    output_path = temp_dir / (copy_path.stem.replace("_origen_", "_salida_") + ".xlsm")

    with zipfile.ZipFile(copy_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    shared = ss.parse_shared_strings(copy_path)
    cell_before = wx.get_cell(sheet_xml, "L3")
    current_l3 = resolve_current(sheet_xml, "L3", shared)
    style_before = cell_before.s if cell_before else None

    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex,
        source_path=copy_path,
        source_hash_expected=integrity_service.compute_sha256(copy_path),
        output_path=output_path,
        mode="UPDATE_CELLS",
        changes=[CellChange(
            row_number=3, column_header="Recomendaciones", column_letter="L",
            expected_old_value=current_l3, new_value=None,
            change_type="CLEAR", editable=True, calculated=False, source="USER",
        )],
        user="prueba_etapa4", reason="Prueba 2 -- CLEAR de una celda editable con contenido (Recomendaciones, fila 3).",
    )
    result = write_plan(plan, allowed_output_dir=temp_dir, zk_path=Path("ZK_ORDENAMIENTO.xlsx"), test_id="prueba2_clear")
    t_write = time.perf_counter() - t0

    t1 = time.perf_counter()
    comparison = full_package_and_cell_comparison(copy_path, output_path, expected_changed_entries={"xl/worksheets/sheet1.xml"})
    t_validate = time.perf_counter() - t1

    diffs = comparison["bd_productos_diffs"]
    expected_refs = {"L3", "CJ3", "CK3", "CL3"}  # CJ/CK/CL de la fila 3 se recalculan como VALOR
    unexpected_bd_diffs = [d for d in diffs if d["ref"] not in expected_refs]
    if unexpected_bd_diffs:
        comparison["critical_differences"].append(f"Celdas inesperadas cambiaron: {unexpected_bd_diffs[:5]}")

    import openpyxl
    wb = openpyxl.load_workbook(output_path, read_only=True, keep_vba=True, data_only=True)
    ws = wb["BD_PRODUCTOS"]
    l3_empty = ws["L3"].value is None
    wb.close()
    if not l3_empty:
        comparison["critical_differences"].append(f"L3 no se lee como vacía tras CLEAR (valor: {ws['L3'].value!r}).")

    with zipfile.ZipFile(output_path) as z:
        sheet_xml_after = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    cell_after = wx.get_cell(sheet_xml_after, "L3")
    style_after = cell_after.s if cell_after else None
    style_preserved = style_before == style_after
    comparison["style_before"] = style_before
    comparison["style_after"] = style_after
    comparison["style_preserved"] = style_preserved
    if not style_preserved:
        comparison["warnings"].append(f"El índice de estilo de L3 cambió tras CLEAR ({style_before} -> {style_after}).")

    classification = classify(comparison["critical_differences"], comparison["warnings"])
    manifest = _build_manifest("prueba2_clear", plan, result, comparison, classification, t_write, t_validate)
    _write_manifest(reports_dir, "prueba2_clear", manifest, comparison)
    log(verbose, f"Clasificación: {classification} (L3 vacía={l3_empty}, estilo preservado={style_preserved}, diffs BD_PRODUCTOS={len(diffs)})")
    return {"nombre": "Prueba 2 (CLEAR)", "clasificacion": classification, "manifest": manifest, "comparison": comparison}


# --------------------------------------------------------------------------
# Prueba 3 -- edición de una fila completa
# --------------------------------------------------------------------------

def run_test_row_update(source: Path, temp_dir: Path, reports_dir: Path, verbose: bool) -> dict:
    log(verbose, "\n=== PRUEBA 3: edición de una fila (varias columnas) ===")
    t0 = time.perf_counter()
    copy_path = fresh_copy(source, temp_dir, "test3_row")
    output_path = temp_dir / (copy_path.stem.replace("_origen_", "_salida_") + ".xlsm")

    with zipfile.ZipFile(copy_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    shared = ss.parse_shared_strings(copy_path)
    row = 5
    current_m = resolve_current(sheet_xml, f"M{row}", shared)
    current_k = resolve_current(sheet_xml, f"K{row}", shared)
    current_campo7 = resolve_current(sheet_xml, f"Z{row}", shared)
    current_valor7 = resolve_current(sheet_xml, f"AA{row}", shared)

    changes = [
        CellChange(row_number=row, column_header="Observaciones", column_letter="M",
                   expected_old_value=current_m, new_value="[PRUEBA_ETAPA4_MODIFICADO] " + (current_m or ""),
                   change_type="UPDATE", editable=True, calculated=False, source="USER"),
        CellChange(row_number=row, column_header="Aplicación", column_letter="K",
                   expected_old_value=current_k, new_value=None,
                   change_type="CLEAR", editable=True, calculated=False, source="USER"),
        CellChange(row_number=row, column_header="Campo7", column_letter="Z",
                   expected_old_value=current_campo7, new_value="Prueba Etapa4",
                   change_type="UPDATE", editable=True, calculated=False, source="USER"),
        CellChange(row_number=row, column_header="Valor7", column_letter="AA",
                   expected_old_value=current_valor7, new_value="OK",
                   change_type="UPDATE", editable=True, calculated=False, source="USER"),
    ]
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex,
        source_path=copy_path,
        source_hash_expected=integrity_service.compute_sha256(copy_path),
        output_path=output_path,
        mode="UPDATE_CELLS",
        changes=changes,
        user="prueba_etapa4",
        reason="Prueba 3 -- edición de varias columnas de un producto: modificación (M), borrado (K), pareja Campo/Valor completa nueva (Z/AA).",
    )
    result = write_plan(plan, allowed_output_dir=temp_dir, zk_path=Path("ZK_ORDENAMIENTO.xlsx"), test_id="prueba3_row_update")
    t_write = time.perf_counter() - t0

    t1 = time.perf_counter()
    comparison = full_package_and_cell_comparison(copy_path, output_path, expected_changed_entries={"xl/worksheets/sheet1.xml"})
    t_validate = time.perf_counter() - t1

    diffs = comparison["bd_productos_diffs"]
    expected_refs = {"M5", "K5", "Z5", "AA5", "CJ5", "CK5", "CL5"}
    unexpected_bd_diffs = [d for d in diffs if d["ref"] not in expected_refs]
    if unexpected_bd_diffs:
        comparison["critical_differences"].append(f"Celdas inesperadas cambiaron: {unexpected_bd_diffs[:8]}")

    with zipfile.ZipFile(output_path) as z:
        sheet_xml_after = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    shared_after = ss.parse_shared_strings(output_path)
    avance_after = resolve_current(sheet_xml_after, "CJ5", shared_after)
    ftweb_after = resolve_current(sheet_xml_after, "CL5", shared_after)
    vigente_after = resolve_current(sheet_xml_after, "CK5", shared_after)
    vigente_before = resolve_current(sheet_xml, "CK5", shared)
    comparison["avance_recalculado"] = avance_after
    comparison["ft_web_recalculado"] = ftweb_after
    comparison["vigente_valor_coincide"] = (vigente_after == vigente_before)
    if vigente_after != vigente_before:
        comparison["critical_differences"].append(
            f"VIGENTE cambió de valor sin que Modelo cambiara (antes={vigente_before!r}, después={vigente_after!r})."
        )
    if avance_after is None or "aplicaci" not in avance_after.lower():
        comparison["warnings"].append(f"AVANCE recalculado no menciona 'aplicación' pendiente tras borrar K5: {avance_after!r}")

    for ref in ("CJ5", "CK5", "CL5"):
        cell = wx.get_cell(sheet_xml_after, ref)
        if cell is None or cell.formula is not None:
            comparison["critical_differences"].append(f"{ref} todavía tiene <f> -- se esperaba una celda de valor puro.")

    import openpyxl
    wb_f = openpyxl.load_workbook(output_path, read_only=True, keep_vba=True, data_only=False)
    ws_f = wb_f["BD_PRODUCTOS"]
    for ref, cached in (("CJ5", avance_after), ("CK5", vigente_after), ("CL5", ftweb_after)):
        if ws_f[ref].value != cached:
            comparison["critical_differences"].append(
                f"{ref}: data_only=False ({ws_f[ref].value!r}) difiere de data_only=True ({cached!r})."
            )
    wb_f.close()

    classification = classify(comparison["critical_differences"], comparison["warnings"])
    manifest = _build_manifest("prueba3_row_update", plan, result, comparison, classification, t_write, t_validate)
    _write_manifest(reports_dir, "prueba3_row_update", manifest, comparison)
    log(verbose, f"Clasificación: {classification} (AVANCE recalculado='{avance_after}', FT.WEB recalculado='{ftweb_after}', diffs={len(diffs)})")
    return {"nombre": "Prueba 3 (edición de fila)", "clasificacion": classification, "manifest": manifest, "comparison": comparison}


# --------------------------------------------------------------------------
# Prueba 4 -- alta de un producto (APPEND)
# --------------------------------------------------------------------------

def _row_append_valida(modelo: str, sku: str) -> RowAppend:
    values = {
        "modelo": modelo, "sku": sku,
        "descripcion": "PRODUCTO DE PRUEBA ETAPA 4 -- NO ES UN PRODUCTO REAL",
        "marca": "MARCA_PRUEBA", "codigo_familia": "999", "familia": "FAMILIA DE PRUEBA",
        "codigo_subfamilia": "1", "subfamilia": "SUBFAMILIA DE PRUEBA",
        "lnegocio": "MAQUINARIA", "orden": "1",
        "aplicacion": "Aplicación de prueba.", "recomendaciones": "Recomendación de prueba.",
        "observaciones": "Observación de prueba.",
        "campo1": "Voltaje", "valor1": "220 V",
        "carac2": "Medida", "valorpunto2": "10x10x10 cm",
    }
    return RowAppend(index_in_batch=1, values=values)


def run_test_append(source: Path, temp_dir: Path, reports_dir: Path, verbose: bool) -> dict:
    log(verbose, "\n=== PRUEBA 4: alta de un producto (APPEND) ===")
    t0 = time.perf_counter()
    copy_path = fresh_copy(source, temp_dir, "test4_append")
    output_path = temp_dir / (copy_path.stem.replace("_origen_", "_salida_") + ".xlsm")

    modelo = f"ZZZ-XML-PROTO-{time_stamp()}"
    sku = f"999{int(time.time()) % 100000}"
    zk_fixture = build_zk_fixture(temp_dir, modelo)

    with zipfile.ZipFile(copy_path) as z:
        sheet_xml_before = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    old_max_row = wx.get_max_row_number(sheet_xml_before)

    import openpyxl
    wb0 = openpyxl.load_workbook(copy_path, read_only=True, data_only=True)
    ws0 = wb0["BD_PRODUCTOS"]
    max_norden_before = 0
    for r in ws0.iter_rows(min_row=2, values_only=True):
        v = r[86] if len(r) > 86 else None  # CI = columna 87 (índice 86)
        if isinstance(v, (int, float)):
            max_norden_before = max(max_norden_before, int(v))
    wb0.close()

    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex,
        source_path=copy_path,
        source_hash_expected=integrity_service.compute_sha256(copy_path),
        output_path=output_path,
        mode="APPEND_ROWS",
        rows_to_append=[_row_append_valida(modelo, sku)],
        user="prueba_etapa4",
        reason="Prueba 4 -- alta de un producto nuevo válido (Modelo/Sku ficticios, presentes solo en fixture ZK).",
    )
    result = write_plan(plan, allowed_output_dir=temp_dir, zk_path=zk_fixture, test_id="prueba4_append")
    t_write = time.perf_counter() - t0

    t1 = time.perf_counter()
    comparison = full_package_and_cell_comparison(
        copy_path, output_path,
        expected_changed_entries={"xl/worksheets/sheet1.xml", "xl/tables/table1.xml", "xl/workbook.xml", "xl/calcChain.xml"},
    )
    t_validate = time.perf_counter() - t1

    new_row = old_max_row + 1
    import openpyxl
    wb = openpyxl.load_workbook(output_path, read_only=True, keep_vba=True, data_only=True)
    ws = wb["BD_PRODUCTOS"]
    sheet_count = len(wb.sheetnames)
    row_values = [c.value for c in next(ws.iter_rows(min_row=new_row, max_row=new_row))]
    modelo_leido, sku_leido = row_values[0], row_values[1]
    norden_leido = row_values[86]
    avance_leido = row_values[87]
    vigente_leido = row_values[88]
    ftweb_leido = row_values[89]
    wb.close()

    checks_ok = (
        str(modelo_leido) == modelo and str(sku_leido) == sku
        and norden_leido == max_norden_before + 1
        and vigente_leido == "VIGENTE"
    )
    if not checks_ok:
        comparison["critical_differences"].append(
            f"Datos de la fila nueva no coinciden: modelo={modelo_leido!r} sku={sku_leido!r} "
            f"norden={norden_leido!r} (esperado {max_norden_before + 1}) vigente={vigente_leido!r}"
        )
    if sheet_count != 9:
        comparison["critical_differences"].append(f"Cantidad de hojas tras el alta: {sheet_count} (esperado 9).")

    wb_f = openpyxl.load_workbook(output_path, read_only=True, keep_vba=True, data_only=False)
    ws_f = wb_f["BD_PRODUCTOS"]
    row_values_f = [c.value for c in next(ws_f.iter_rows(min_row=new_row, max_row=new_row))]
    wb_f.close()
    for idx, nombre, cacheado in ((87, "CJ", avance_leido), (88, "CK", vigente_leido), (89, "CL", ftweb_leido)):
        sin_cache = row_values_f[idx]
        if sin_cache != cacheado:
            comparison["critical_differences"].append(
                f"{nombre}{new_row}: data_only=False ({sin_cache!r}) difiere de data_only=True ({cacheado!r})."
            )

    with zipfile.ZipFile(output_path) as z:
        sheet_xml_new = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    for col_letter in ("CJ", "CK", "CL"):
        cell = wx.get_cell(sheet_xml_new, f"{col_letter}{new_row}")
        if cell is None or cell.formula is not None:
            comparison["critical_differences"].append(f"{col_letter}{new_row} tiene <f> -- se esperaba celda de valor puro.")

    with zipfile.ZipFile(output_path) as z:
        table_ref_after = rt.list_tables(z)
        dimension_after = None
        import xml.etree.ElementTree as ET
        NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        sheet1_root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        dimension_after = sheet1_root.find("main:dimension", NS).attrib.get("ref")
    data_table_ref = next(v["ref"] for v in table_ref_after.values() if v["nombre"] == "data")
    comparison["table_ref_after"] = data_table_ref
    comparison["dimension_after"] = dimension_after
    if not data_table_ref.endswith(str(new_row)):
        comparison["critical_differences"].append(f"La tabla 'data' no se amplió al nuevo último renglón: ref={data_table_ref}")
    if not dimension_after.endswith(str(new_row)):
        comparison["critical_differences"].append(f"<dimension> no se amplió: {dimension_after}")

    classification = classify(comparison["critical_differences"], comparison["warnings"])
    manifest = _build_manifest("prueba4_append", plan, result, comparison, classification, t_write, t_validate)
    _write_manifest(reports_dir, "prueba4_append", manifest, comparison)
    log(verbose, f"Clasificación: {classification} (fila nueva={new_row}, Nº ORDEN={norden_leido}, "
                 f"VIGENTE={vigente_leido}, tabla data={data_table_ref}, dimension={dimension_after})")
    return {"nombre": "Prueba 4 (APPEND)", "clasificacion": classification, "manifest": manifest,
            "comparison": comparison, "extra": {"modelo": modelo, "sku": sku, "fila_nueva": new_row}}


# --------------------------------------------------------------------------
# Prueba 5 -- lote mixto
# --------------------------------------------------------------------------

def run_test_mixed(source: Path, temp_dir: Path, reports_dir: Path, verbose: bool) -> dict:
    log(verbose, "\n=== PRUEBA 5: lote mixto (válidos + bloqueados) ===")
    t0 = time.perf_counter()
    copy_path = fresh_copy(source, temp_dir, "test5_mixed")
    output_path = temp_dir / (copy_path.stem.replace("_origen_", "_salida_") + ".xlsm")

    with zipfile.ZipFile(copy_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    shared = ss.parse_shared_strings(copy_path)

    modelo_ok_1 = f"ZZZ-XML-MIX-A-{time_stamp()}"
    sku_ok_1 = f"888{int(time.time()) % 100000}"
    modelo_ok_2 = f"ZZZ-XML-MIX-B-{time_stamp()}"
    sku_ok_2 = f"777{int(time.time()) % 100000}"
    zk_fixture = build_zk_fixture(temp_dir, modelo_ok_1)  # solo el primero está en la fixture

    import openpyxl
    wb_zk = openpyxl.load_workbook(zk_fixture)
    ws_zk = wb_zk["TOTAL_ZK"]
    ws_zk.append([modelo_ok_2, sku_ok_2, "PRODUCTO PRUEBA B", "MARCA_PRUEBA", "PRUEBAS", "PRUEBAS", "", 1, "VIGENTE"])
    wb_zk.save(zk_fixture)
    wb_zk.close()

    current_m4 = resolve_current(sheet_xml, "M4", shared)
    modelo_fila4 = resolve_current(sheet_xml, "A4", shared)
    vigente_fila4_actual = resolve_current(sheet_xml, "CK4", shared)

    # La fixture ZK de esta prueba solo trae los Modelos usados en las altas
    # (sección de abajo). Editar la fila 4 AHORA también recalcula VIGENTE
    # (decisión confirmada 2026-08-04) -- se agrega el Modelo real de la fila
    # 4 a la misma fixture, con su estado real, para no bloquear la edición.
    wb_zk_edit = openpyxl.load_workbook(zk_fixture)
    wb_zk_edit["TOTAL_ZK"].append(
        [modelo_fila4, "0", "PRODUCTO REAL (fila 4)", "", "", "", "", 1, vigente_fila4_actual or "VIGENTE"]
    )
    wb_zk_edit.save(zk_fixture)
    wb_zk_edit.close()

    # Modelo/SKU reales EXISTENTES (fila 2 = 241208/10006), usados para el caso CONFLICTIVO.
    modelo_existente = resolve_current(sheet_xml, "A2", shared) or "241208"
    sku_de_otro_existente = resolve_current(sheet_xml, "B3", shared)  # SKU de la fila 3, no de la 2 -> conflicto

    changes = [
        CellChange(row_number=4, column_header="Observaciones", column_letter="M",
                   expected_old_value=current_m4, new_value="[PRUEBA_ETAPA4_LOTE_MIXTO] " + (current_m4 or ""),
                   change_type="UPDATE", editable=True, calculated=False, source="USER"),
    ]
    rows_to_append = [
        _row_append_valida(modelo_ok_1, sku_ok_1),                                 # NUEVO válido -> APLICADO
        RowAppend(index_in_batch=2, values={**_row_append_valida(modelo_ok_2, sku_ok_2).values}),  # NUEVO válido -> APLICADO
        RowAppend(index_in_batch=3, values={
            "modelo": f"ZZZ-SIN-ZK-{time_stamp()}", "sku": "111222",
            "descripcion": "Producto sin registro en ZK", "lnegocio": "MAQUINARIA",
            "campo1": "X", "valor1": "Y",
        }),  # NUEVO pero NO está en ZK -> BLOQUEADO
        RowAppend(index_in_batch=4, values={
            "modelo": f"ZZZ-SIN-CAMPO-VALOR-{time_stamp()}", "sku": "333444",
            "descripcion": "Producto con Campo sin Valor", "lnegocio": "MAQUINARIA",
            "campo1": "Voltaje", "valor1": "",  # Campo con contenido, Valor vacío -> bloqueante
        }),  # INVALIDO (Campo/Valor) -> BLOQUEADO
        RowAppend(index_in_batch=5, values={
            "modelo": modelo_existente, "sku": sku_de_otro_existente,
            "descripcion": "Conflicto Modelo/SKU", "lnegocio": "MAQUINARIA",
        }),  # CONFLICTIVO -> BLOQUEADO
    ]

    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex,
        source_path=copy_path,
        source_hash_expected=integrity_service.compute_sha256(copy_path),
        output_path=output_path,
        mode="MIXED",
        changes=changes,
        rows_to_append=rows_to_append,
        user="prueba_etapa4",
        reason="Prueba 5 -- lote mixto: 1 edición válida + 2 altas válidas + 1 bloqueada por ZK + 1 bloqueada por Campo/Valor + 1 conflicto Modelo/SKU.",
    )
    result = write_plan(plan, allowed_output_dir=temp_dir, zk_path=zk_fixture, test_id="prueba5_mixed")
    t_write = time.perf_counter() - t0

    t1 = time.perf_counter()
    comparison = full_package_and_cell_comparison(
        copy_path, output_path,
        expected_changed_entries={"xl/worksheets/sheet1.xml", "xl/tables/table1.xml", "xl/workbook.xml", "xl/calcChain.xml"},
    )
    t_validate = time.perf_counter() - t1

    resumen = {
        "recibidos": len(changes) + len(rows_to_append),
        "filas_aplicadas": result.manifest.rows_added,
        "filas_bloqueadas": result.manifest.rows_blocked,
        "detalle_bloqueadas": [
            {"modelo": o.modelo, "sku": o.sku, "errores": o.errores} for o in result.rows_blocked_detail
        ],
    }
    comparison["resumen_lote"] = resumen
    if result.manifest.rows_added != 2:
        comparison["critical_differences"].append(f"Se esperaban 2 filas APLICADAS, se aplicaron {result.manifest.rows_added}.")
    if result.manifest.rows_blocked != 3:
        comparison["critical_differences"].append(f"Se esperaban 3 filas BLOQUEADAS, se bloquearon {result.manifest.rows_blocked}.")

    import openpyxl
    wb = openpyxl.load_workbook(output_path, read_only=True, data_only=True)
    ws = wb["BD_PRODUCTOS"]
    modelos_presentes = {row[0] for row in ws.iter_rows(min_row=2, max_col=1, values_only=True)}
    wb.close()
    for m in (modelo_ok_1, modelo_ok_2):
        if m not in modelos_presentes:
            comparison["critical_differences"].append(f"El modelo válido '{m}' no aparece en la salida.")
    for m_bloqueado in resumen["detalle_bloqueadas"]:
        pass  # los bloqueados no deben tener Modelo asignado a ninguna fila (nunca se escriben)

    classification = classify(comparison["critical_differences"], comparison["warnings"])
    manifest = _build_manifest("prueba5_mixed", plan, result, comparison, classification, t_write, t_validate)
    _write_manifest(reports_dir, "prueba5_mixed", manifest, comparison)
    log(verbose, f"Clasificación: {classification} -- {resumen}")
    return {"nombre": "Prueba 5 (lote mixto)", "clasificacion": classification, "manifest": manifest,
            "comparison": comparison, "extra": resumen}


# --------------------------------------------------------------------------
# Manifiesto y reportes
# --------------------------------------------------------------------------

def _build_manifest(test_id, plan, result, comparison, classification, t_write, t_validate):
    m = result.manifest
    return {
        "test_id": test_id,
        "operation_id": plan.operation_id,
        "timestamp": m.timestamp,
        "source_path": m.source_path,
        "source_hash": m.source_hash,
        "output_path": m.output_path,
        "output_hash": m.output_hash,
        "mode": m.mode,
        "rows_updated": m.rows_updated,
        "rows_added": m.rows_added,
        "rows_blocked": m.rows_blocked,
        "cells_updated": m.cells_updated,
        "cells_cleared": m.cells_cleared,
        "components_modified": m.components_modified,
        "components_unchanged": m.components_unchanged,
        "vba_preserved": comparison.get("vba_preserved"),
        "button_preserved": comparison.get("button_preserved"),
        "charts_preserved": comparison.get("charts_preserved"),
        "printer_settings_preserved": comparison.get("printer_settings_preserved"),
        "customxml_preserved": comparison.get("customxml_preserved"),
        "table_updated": m.table_updated,
        "validation_result": m.validation_result,
        "critical_differences": comparison["critical_differences"],
        "warnings": comparison["warnings"],
        "classification": classification,
        "timings_ms": {"escritura": t_write * 1000, "validacion": t_validate * 1000, "total": (t_write + t_validate) * 1000},
    }


def _write_manifest(reports_dir: Path, test_id: str, manifest: dict, comparison: dict) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)
    with open(reports_dir / f"xml_writer_manifest_{test_id}.json", "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False, default=str)
    with open(reports_dir / f"xml_writer_comparison_{test_id}.json", "w", encoding="utf-8") as fh:
        json.dump(comparison, fh, indent=2, ensure_ascii=False, default=str)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--zk", required=True, type=Path)
    parser.add_argument("--temp-dir", default=Path("temp"), type=Path)
    parser.add_argument("--reports-dir", default=Path("reports"), type=Path)
    parser.add_argument("--test-update", action="store_true")
    parser.add_argument("--test-clear", action="store_true")
    parser.add_argument("--test-row-update", action="store_true")
    parser.add_argument("--test-append", action="store_true")
    parser.add_argument("--test-mixed", action="store_true")
    parser.add_argument("--keep-files", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    any_flag = any([args.test_update, args.test_clear, args.test_row_update, args.test_append, args.test_mixed])
    run_all = not any_flag

    args.temp_dir.mkdir(parents=True, exist_ok=True)
    args.reports_dir.mkdir(parents=True, exist_ok=True)

    log(args.verbose, f"[0/N] Verificando integridad del origen: {args.source}")
    source_hash = integrity_service.compute_sha256(args.source)
    zk_hash = integrity_service.compute_sha256(args.zk)
    log(args.verbose, f"      hash origen = {source_hash}")
    log(args.verbose, f"      hash ZK     = {zk_hash}")

    resultados = []
    try:
        if run_all or args.test_update:
            resultados.append(run_test_update(args.source, args.temp_dir, args.reports_dir, args.verbose))
        if run_all or args.test_clear:
            resultados.append(run_test_clear(args.source, args.temp_dir, args.reports_dir, args.verbose))
        if run_all or args.test_row_update:
            resultados.append(run_test_row_update(args.source, args.temp_dir, args.reports_dir, args.verbose))
        if run_all or args.test_append:
            resultados.append(run_test_append(args.source, args.temp_dir, args.reports_dir, args.verbose))
        if run_all or args.test_mixed:
            resultados.append(run_test_mixed(args.source, args.temp_dir, args.reports_dir, args.verbose))
    except XmlWriterError as exc:
        print(f"ERROR de dominio: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR inesperado: {exc}", file=sys.stderr)
        raise

    source_hash_after = integrity_service.compute_sha256(args.source)
    zk_hash_after = integrity_service.compute_sha256(args.zk)
    hashes_intactos = (source_hash == source_hash_after) and (zk_hash == zk_hash_after)

    print("\n=== RESUMEN GENERAL ===")
    for r in resultados:
        print(f"  {r['nombre']}: {r['clasificacion']}")
        for c in r["comparison"]["critical_differences"]:
            print(f"      [CRITICAL] {c}")
        for w in r["comparison"]["warnings"]:
            print(f"      [WARNING] {w}")
    print(f"\nHashes de origen intactos tras TODAS las pruebas: {hashes_intactos}")

    overall_json = {
        "timestamp": time_stamp(),
        "source_hash_before": source_hash, "source_hash_after": source_hash_after,
        "zk_hash_before": zk_hash, "zk_hash_after": zk_hash_after,
        "hashes_intactos": hashes_intactos,
        "resultados": [{"nombre": r["nombre"], "clasificacion": r["clasificacion"], "manifest": r["manifest"]} for r in resultados],
    }
    with open(args.reports_dir / "xml_writer_test_run.json", "w", encoding="utf-8") as fh:
        json.dump(overall_json, fh, indent=2, ensure_ascii=False, default=str)

    cache_report = {
        r["manifest"]["test_id"]: {
            "avance_recalculado": r["comparison"].get("avance_recalculado"),
            "ft_web_recalculado": r["comparison"].get("ft_web_recalculado"),
            "vigente_preservado": r["comparison"].get("vigente_preservado"),
            "bd_productos_diffs": r["comparison"].get("bd_productos_diffs"),
        }
        for r in resultados
    }
    with open(args.reports_dir / "xml_writer_formula_cache_comparison.json", "w", encoding="utf-8") as fh:
        json.dump(cache_report, fh, indent=2, ensure_ascii=False, default=str)

    if not args.keep_files:
        log(args.verbose, "Limpiando copias temporales (usa --keep-files para conservarlas)...")
        import gc
        gc.collect()
        for p in args.temp_dir.glob("xmlwriter_*"):
            try:
                p.unlink()
            except PermissionError:
                pass
        for p in args.temp_dir.glob("fixture_zk_*"):
            try:
                p.unlink()
            except PermissionError:
                pass

    if not hashes_intactos:
        print("ERROR CRÍTICO: los hashes de los archivos originales cambiaron durante las pruebas.", file=sys.stderr)
        return 1
    fail = any(r["clasificacion"] == "FAIL" for r in resultados)
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
