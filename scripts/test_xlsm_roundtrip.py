#!/usr/bin/env python
"""Prueba controlada de round-trip del XLSM (Etapa 3).

Pregunta que responde: ¿puede openpyxl abrir y volver a guardar una COPIA
TEMPORAL del libro principal conservando VBA, hojas, tablas, formulas,
graficos, validaciones y vinculos externos? El ORIGINAL nunca se toca -- toda
escritura ocurre dentro de --temp-dir (por defecto BD_MEJORADA/temp).

Metodo: la comparacion es a nivel de PAQUETE (ZIP) y XML crudo, no solo a
traves de openpyxl -- un XLSM es un ZIP de archivos XML/binarios, y esa es la
unica forma de detectar con certeza si algo se perdio, se reordeno o cambio
de representacion durante el guardado. openpyxl solo se usa para (a) el
guardado round-trip en si y (b) la prueba de apertura final (seccion 15 del
encargo). El resto de la comparacion usa `zipfile` + `xml.etree` (stdlib).

Uso:
    python scripts/test_xlsm_roundtrip.py --source "<ruta al .xlsm>" \\
        --temp-dir temp --reports-dir reports [--keep-files] [--skip-save] [--verbose]

Codigo de salida: 0 si APROBADO o APROBADO CON ADVERTENCIAS sin diferencias
CRITICAS; 1 si RECHAZADO, si el hash de origen cambio respecto al esperado,
o si ocurre un error de ejecucion.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import time
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET

NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}
NS_MAIN = NS["main"]

SHEET_TO_INSPECT_CELLS = None  # None = todas las hojas


# --------------------------------------------------------------------------
# Utilidades basicas
# --------------------------------------------------------------------------

def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def log(verbose: bool, *args) -> None:
    if verbose:
        print(*args, flush=True)


# --------------------------------------------------------------------------
# Inventario del paquete ZIP
# --------------------------------------------------------------------------

def classify_component(name: str) -> str:
    exact = {
        "xl/vbaProject.bin": "VBA",
        "xl/workbook.xml": "WORKBOOK",
        "xl/_rels/workbook.xml.rels": "WORKBOOK_RELS",
        "[Content_Types].xml": "CONTENT_TYPES",
        "xl/styles.xml": "STYLES",
        "xl/sharedStrings.xml": "SHARED_STRINGS",
    }
    if name in exact:
        return exact[name]
    if name.startswith("xl/worksheets/") and "_rels" not in name:
        return "WORKSHEET"
    if name.startswith("xl/tables/"):
        return "TABLE"
    if name.startswith("xl/charts/"):
        return "CHART"
    if name.startswith("xl/drawings/"):
        return "DRAWING"
    if name.startswith("xl/externalLinks/"):
        return "EXTERNAL_LINK"
    if name.startswith("docProps/"):
        return "DOC_PROPS"
    if name.startswith("xl/media/"):
        return "MEDIA"
    if name.startswith("xl/theme/"):
        return "THEME"
    if "_rels" in name:
        return "RELATIONSHIP"
    return "OTHER"


def build_zip_inventory(path: Path) -> dict:
    inventory = {}
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            data = z.read(info.filename)
            inventory[info.filename] = {
                "size": info.file_size,
                "compress_size": info.compress_size,
                "crc32": format(info.CRC & 0xFFFFFFFF, "08X"),
                "sha256": sha256_bytes(data),
                "category": classify_component(info.filename),
            }
    return inventory


def compare_inventories(inv_a: dict, inv_b: dict) -> dict:
    all_names = sorted(set(inv_a) | set(inv_b))
    only_a, only_b, changed, identical = [], [], [], []
    for name in all_names:
        a, b = inv_a.get(name), inv_b.get(name)
        if a is None:
            only_b.append(name)
        elif b is None:
            only_a.append(name)
        elif a["sha256"] == b["sha256"]:
            identical.append(name)
        else:
            changed.append({
                "path": name, "category": a["category"],
                "size_original": a["size"], "size_roundtrip": b["size"],
                "sha256_original": a["sha256"], "sha256_roundtrip": b["sha256"],
            })
    return {
        "total_componentes_original": len(inv_a),
        "total_componentes_roundtrip": len(inv_b),
        "identicos": len(identical),
        "cambiados": len(changed),
        "solo_en_original": only_a,
        "solo_en_roundtrip": only_b,
        "componentes_cambiados": changed,
    }


# --------------------------------------------------------------------------
# VBA
# --------------------------------------------------------------------------

def compare_vba(z_a: zipfile.ZipFile, z_b: zipfile.ZipFile) -> dict:
    path = "xl/vbaProject.bin"
    a_present = path in z_a.namelist()
    b_present = path in z_b.namelist()
    result = {"presente_original": a_present, "presente_roundtrip": b_present}
    if a_present and b_present:
        data_a, data_b = z_a.read(path), z_b.read(path)
        result.update({
            "tamano_original": len(data_a),
            "tamano_roundtrip": len(data_b),
            "sha256_original": sha256_bytes(data_a),
            "sha256_roundtrip": sha256_bytes(data_b),
        })
        result["identico"] = result["sha256_original"] == result["sha256_roundtrip"]
    elif not a_present and not b_present:
        result["identico"] = True  # ninguno de los dos tiene VBA: consistente, nada que se haya perdido
    else:
        result["identico"] = False  # uno lo tiene y el otro no: perdida real de VBA
    return result


def inspect_vba_modules(path: Path) -> Optional[dict]:
    """Enumera modulos VBA con oletools, si esta disponible. No ejecuta macros."""
    try:
        from oletools.olevba import VBA_Parser
    except ImportError:
        return None
    try:
        vba = VBA_Parser(str(path))
        modules = []
        for (_filename, _stream_path, vba_filename, code) in vba.extract_macros():
            modules.append({"modulo": vba_filename, "tiene_codigo": bool(code and code.strip())})
        vba.close()
        return {"total_modulos": len(modules), "modulos": modules}
    except Exception as exc:  # análisis estático best-effort, nunca debe tumbar el script
        return {"error": str(exc)}


# --------------------------------------------------------------------------
# Estructura del libro (hojas, orden, visibilidad)
# --------------------------------------------------------------------------

def get_sheet_list(z: zipfile.ZipFile) -> list[dict]:
    wb_root = ET.fromstring(z.read("xl/workbook.xml"))
    rels_root = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rid_to_target = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root.findall("pr:Relationship", NS)}
    sheets = []
    sheets_el = wb_root.find("main:sheets", NS)
    for sheet_el in sheets_el:
        name = sheet_el.attrib["name"]
        rid = sheet_el.attrib.get("{%s}id" % NS["r"])
        target = rid_to_target.get(rid, "")
        # El Target de una relacion puede venir relativo a xl/ ("worksheets/sheet1.xml",
        # forma mas comun) o absoluto de paquete ("/xl/worksheets/sheet1.xml", tambien
        # valido por el estandar OOXML). Se normalizan ambos casos.
        if target.startswith("/"):
            full_path = target.lstrip("/")
        elif target.startswith("xl/"):
            full_path = target
        else:
            full_path = "xl/" + target
        sheets.append({
            "name": name,
            "path": full_path,
            "sheetId": sheet_el.attrib.get("sheetId"),
            "state": sheet_el.attrib.get("state", "visible"),
        })
    return sheets


def get_defined_names(z: zipfile.ZipFile) -> list[dict]:
    wb_root = ET.fromstring(z.read("xl/workbook.xml"))
    names_el = wb_root.find("main:definedNames", NS)
    if names_el is None:
        return []
    return [{"name": n.attrib.get("name"), "value": (n.text or "")} for n in names_el]


def compare_sheet_lists(sheets_a: list[dict], sheets_b: list[dict]) -> dict:
    names_a = [s["name"] for s in sheets_a]
    names_b = [s["name"] for s in sheets_b]
    by_name_a = {s["name"]: s for s in sheets_a}
    by_name_b = {s["name"]: s for s in sheets_b}
    state_diffs = [
        {"hoja": n, "estado_original": by_name_a[n]["state"], "estado_roundtrip": by_name_b[n]["state"]}
        for n in names_a if n in by_name_b and by_name_a[n]["state"] != by_name_b[n]["state"]
    ]
    return {
        "cantidad_original": len(names_a),
        "cantidad_roundtrip": len(names_b),
        "orden_identico": names_a == names_b,
        "nombres_original": names_a,
        "nombres_roundtrip": names_b,
        "solo_en_original": [n for n in names_a if n not in by_name_b],
        "solo_en_roundtrip": [n for n in names_b if n not in by_name_a],
        "diferencias_de_estado": state_diffs,
    }


# --------------------------------------------------------------------------
# Tablas y graficos (por nombre de archivo interno, con contenido resumido)
# --------------------------------------------------------------------------

def list_tables(z: zipfile.ZipFile) -> dict:
    tables = {}
    for name in z.namelist():
        if name.startswith("xl/tables/") and name.endswith(".xml"):
            root = ET.fromstring(z.read(name))
            tables[name] = {"nombre": root.attrib.get("name"), "ref": root.attrib.get("ref")}
    return tables


def list_charts(z: zipfile.ZipFile) -> list[str]:
    return sorted(n for n in z.namelist() if n.startswith("xl/charts/") and n.endswith(".xml") and "_rels" not in n and "colors" not in n and "style" not in n)


# --------------------------------------------------------------------------
# Vinculos externos
# --------------------------------------------------------------------------

def inspect_external_links(z: zipfile.ZipFile) -> dict:
    links = sorted(n for n in z.namelist() if n.startswith("xl/externalLinks/") and n.endswith(".xml") and "_rels" not in n)
    result = {}
    for link in links:
        rels_path = f"xl/externalLinks/_rels/{Path(link).name}.rels"
        target = None
        if rels_path in z.namelist():
            rels_root = ET.fromstring(z.read(rels_path))
            rel = rels_root.find("pr:Relationship", NS)
            if rel is not None:
                target = rel.attrib.get("Target")
        xml_root = ET.fromstring(z.read(link))
        sheet_names = [s.attrib.get("val") for s in xml_root.iter("{%s}sheetName" % NS_MAIN)]
        result[link] = {"target": target, "sheet_names": sheet_names, "tamano_bytes": len(z.read(link))}
    return result


def compare_external_links(links_a: dict, links_b: dict) -> dict:
    diffs = []
    for name in sorted(set(links_a) | set(links_b)):
        a, b = links_a.get(name), links_b.get(name)
        if a is None or b is None:
            diffs.append({"vinculo": name, "presente_original": a is not None, "presente_roundtrip": b is not None})
            continue
        if a["target"] != b["target"] or a["sheet_names"] != b["sheet_names"]:
            diffs.append({
                "vinculo": name,
                "target_original": a["target"], "target_roundtrip": b["target"],
                "hojas_cacheadas_original": a["sheet_names"], "hojas_cacheadas_roundtrip": b["sheet_names"],
            })
    return {
        "cantidad_original": len(links_a), "cantidad_roundtrip": len(links_b),
        "misma_cantidad": len(links_a) == len(links_b),
        "diferencias": diffs,
    }


# --------------------------------------------------------------------------
# Celdas (valor, formula, tipo, indice de estilo) + metadatos de hoja
# --------------------------------------------------------------------------

def parse_shared_strings(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    strings = []
    for si in root.findall("main:si", NS):
        strings.append("".join(t.text or "" for t in si.iter("{%s}t" % NS_MAIN)))
    return strings


def parse_sheet(z: zipfile.ZipFile, sheet_path: str, shared_strings: list[str]) -> dict:
    xml_bytes = z.read(sheet_path)
    cells: dict[str, dict] = {}
    merged_cells: list[str] = []
    data_validations: list[dict] = []
    autofilter = None
    freeze_pane = None
    dimension = None

    for _event, elem in ET.iterparse(io.BytesIO(xml_bytes), events=("end",)):
        tag = elem.tag.split("}")[-1]
        if tag == "c":
            ref = elem.attrib.get("r")
            ctype = elem.attrib.get("t", "n")
            style = elem.attrib.get("s", "0")
            f_el = elem.find("main:f", NS)
            v_el = elem.find("main:v", NS)
            is_el = elem.find("main:is", NS)
            formula = f_el.text if f_el is not None else None
            if ctype == "s" and v_el is not None and v_el.text is not None:
                idx = int(v_el.text)
                value = shared_strings[idx] if idx < len(shared_strings) else None
            elif ctype == "inlineStr" and is_el is not None:
                value = "".join(t.text or "" for t in is_el.iter("{%s}t" % NS_MAIN))
            elif v_el is not None:
                value = v_el.text
            else:
                value = None
            cells[ref] = {"value": value, "formula": formula, "type": ctype, "style": style}
        elif tag == "mergeCell":
            merged_cells.append(elem.attrib.get("ref"))
        elif tag == "dataValidation":
            f1 = elem.find("main:formula1", NS)
            data_validations.append({
                "type": elem.attrib.get("type"), "sqref": elem.attrib.get("sqref"),
                "formula1": (f1.text if f1 is not None else None),
            })
        elif tag == "autoFilter":
            autofilter = elem.attrib.get("ref")
        elif tag == "pane":
            freeze_pane = dict(elem.attrib)
        elif tag == "dimension":
            dimension = elem.attrib.get("ref")

    return {
        "cells": cells,
        "merged_cells": sorted(merged_cells),
        "data_validations": data_validations,
        "autofilter": autofilter,
        "freeze_pane": freeze_pane,
        "dimension": dimension,
        "cell_count": len(cells),
    }


SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "EXPECTED_SERIALIZATION_DIFFERENCE": 4}


def compare_sheet_cells(cells_a: dict, cells_b: dict) -> list[dict]:
    diffs = []
    for ref in sorted(set(cells_a) | set(cells_b), key=lambda r: (len(r), r)):
        a, b = cells_a.get(ref), cells_b.get(ref)
        if a is None:
            diffs.append({"ref": ref, "categoria": "CELDA_SOLO_EN_ROUNDTRIP", "severidad": "HIGH", "original": None, "roundtrip": b})
            continue
        if b is None:
            diffs.append({"ref": ref, "categoria": "CELDA_SOLO_EN_ORIGINAL", "severidad": "HIGH", "original": a, "roundtrip": None})
            continue
        if a["value"] != b["value"]:
            diffs.append({"ref": ref, "categoria": "VALOR_DISTINTO", "severidad": "CRITICAL", "original": a["value"], "roundtrip": b["value"]})
        if (a["formula"] or None) != (b["formula"] or None):
            diffs.append({"ref": ref, "categoria": "FORMULA_DISTINTA", "severidad": "CRITICAL", "original": a["formula"], "roundtrip": b["formula"]})
        if a["type"] != b["type"]:
            sev = "EXPECTED_SERIALIZATION_DIFFERENCE" if {a["type"], b["type"]} <= {"s", "str", "inlineStr"} else "MEDIUM"
            diffs.append({"ref": ref, "categoria": "TIPO_DISTINTO", "severidad": sev, "original": a["type"], "roundtrip": b["type"]})
        if a["style"] != b["style"]:
            diffs.append({"ref": ref, "categoria": "INDICE_ESTILO_DISTINTO", "severidad": "LOW", "original": a["style"], "roundtrip": b["style"]})
    return diffs


# --------------------------------------------------------------------------
# Orquestacion principal
# --------------------------------------------------------------------------

@dataclass
class RoundtripResult:
    classification: str = "RECHAZADO"
    warnings: list = field(default_factory=list)
    critical_findings: list = field(default_factory=list)


def run_roundtrip(source: Path, temp_dir: Path, reports_dir: Path, keep_files: bool,
                   skip_save: bool, verbose: bool, expected_hash: Optional[str] = None) -> tuple[RoundtripResult, dict]:
    temp_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    timings: dict = {}
    t_start = time.perf_counter()

    log(verbose, f"[1/8] Verificando integridad del origen: {source}")
    if not source.exists():
        raise FileNotFoundError(f"El origen no existe: {source}")
    source_hash = sha256_file(source)
    if expected_hash and source_hash != expected_hash:
        raise RuntimeError(
            f"El hash del origen cambio respecto al esperado. Esperado={expected_hash} Actual={source_hash}. "
            "Se detiene la prueba sin crear la copia round-trip."
        )
    log(verbose, f"      hash origen = {source_hash}")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    copy_path = temp_dir / f"roundtrip_original_copy_{ts}.xlsm"
    output_path = temp_dir / f"roundtrip_openpyxl_output_{ts}.xlsm"

    log(verbose, f"[2/8] Creando copia binaria exacta -> {copy_path.name}")
    t0 = time.perf_counter()
    shutil.copy2(source, copy_path)
    timings["copia_binaria_ms"] = (time.perf_counter() - t0) * 1000
    copy_hash = sha256_file(copy_path)
    if copy_hash != source_hash:
        raise RuntimeError("La copia binaria no coincide en hash con el original -- prueba abortada.")
    log(verbose, f"      copia verificada, hash identico ({copy_hash[:16]}...)")

    if not skip_save:
        log(verbose, "[3/8] Cargando la COPIA con openpyxl (keep_vba=True) y guardando round-trip...")
        import openpyxl
        t0 = time.perf_counter()
        wb = openpyxl.load_workbook(copy_path, keep_vba=True)
        timings["carga_openpyxl_ms"] = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        wb.save(output_path)
        wb.close()
        timings["guardado_openpyxl_ms"] = (time.perf_counter() - t0) * 1000
        log(verbose, f"      guardado -> {output_path.name} ({timings['guardado_openpyxl_ms']:.0f} ms)")
    else:
        log(verbose, "[3/8] --skip-save: se omite el guardado; solo se genera inventario de la copia.")
        output_path = copy_path

    result = RoundtripResult()
    report: dict = {
        "timestamp": ts,
        "source": str(source),
        "copy_path": str(copy_path),
        "output_path": str(output_path),
        "source_hash": source_hash,
        "skip_save": skip_save,
    }

    log(verbose, "[4/8] Comparando inventario del paquete ZIP...")
    t0 = time.perf_counter()
    inv_a = build_zip_inventory(copy_path)
    inv_b = build_zip_inventory(output_path)
    package_comparison = compare_inventories(inv_a, inv_b)
    timings["comparacion_zip_ms"] = (time.perf_counter() - t0) * 1000
    report["package_comparison"] = package_comparison

    if package_comparison["solo_en_original"]:
        result.critical_findings.append(
            f"{len(package_comparison['solo_en_original'])} componentes del paquete desaparecieron en el round-trip: "
            f"{package_comparison['solo_en_original'][:10]}"
        )
    if package_comparison["solo_en_roundtrip"]:
        result.warnings.append(
            f"{len(package_comparison['solo_en_roundtrip'])} componentes NUEVOS aparecieron en el round-trip "
            f"(comun en openpyxl, p.ej. docProps/app.xml regenerado): {package_comparison['solo_en_roundtrip'][:10]}"
        )

    with zipfile.ZipFile(copy_path) as z_a, zipfile.ZipFile(output_path) as z_b:
        log(verbose, "[5/8] Comparando VBA...")
        vba_comparison = compare_vba(z_a, z_b)
        report["vba_comparison"] = vba_comparison
        if not vba_comparison["identico"]:
            result.critical_findings.append("El proyecto VBA (xl/vbaProject.bin) NO es identico tras el round-trip.")

        log(verbose, "[6/8] Comparando hojas, tablas, graficos, nombres definidos y vinculos externos...")
        sheets_a, sheets_b = get_sheet_list(z_a), get_sheet_list(z_b)
        sheet_comparison = compare_sheet_lists(sheets_a, sheets_b)
        report["sheet_comparison"] = sheet_comparison
        if sheet_comparison["solo_en_original"] or not sheet_comparison["orden_identico"]:
            result.critical_findings.append("Las hojas no se conservaron identicas (cantidad/orden/nombre).")

        tables_a, tables_b = list_tables(z_a), list_tables(z_b)
        tables_names_a = sorted(t["nombre"] for t in tables_a.values())
        tables_names_b = sorted(t["nombre"] for t in tables_b.values())
        report["table_comparison"] = {
            "tablas_original": tables_names_a, "tablas_roundtrip": tables_names_b,
            "identicas": tables_names_a == tables_names_b,
            "refs_original": {t["nombre"]: t["ref"] for t in tables_a.values()},
            "refs_roundtrip": {t["nombre"]: t["ref"] for t in tables_b.values()},
        }
        if tables_names_a != tables_names_b:
            result.critical_findings.append(f"Las tablas estructuradas cambiaron: {tables_names_a} vs {tables_names_b}")

        charts_a, charts_b = list_charts(z_a), list_charts(z_b)
        report["chart_comparison"] = {"cantidad_original": len(charts_a), "cantidad_roundtrip": len(charts_b), "conserva_cantidad": len(charts_a) == len(charts_b)}
        if len(charts_a) != len(charts_b):
            result.critical_findings.append(f"Cantidad de graficos cambio: {len(charts_a)} -> {len(charts_b)}")

        names_a, names_b = get_defined_names(z_a), get_defined_names(z_b)
        report["defined_names_comparison"] = {"original": names_a, "roundtrip": names_b, "identicos": names_a == names_b}

        links_a, links_b = inspect_external_links(z_a), inspect_external_links(z_b)
        ext_comparison = compare_external_links(links_a, links_b)
        report["external_links_comparison"] = ext_comparison
        if not ext_comparison["misma_cantidad"]:
            result.warnings.append(f"Cantidad de vinculos externos cambio: {ext_comparison['cantidad_original']} -> {ext_comparison['cantidad_roundtrip']}")
        elif ext_comparison["diferencias"]:
            result.warnings.append(f"{len(ext_comparison['diferencias'])} vinculo(s) externo(s) con diferencias de target/cache -- ver reporte JSON.")

        log(verbose, "[7/8] Comparando celdas de todas las hojas (valor, formula, tipo, estilo)...")
        t0 = time.perf_counter()
        shared_a = parse_shared_strings(z_a)
        shared_b = parse_shared_strings(z_b)
        cell_diffs_by_sheet = {}
        totals = {"celdas_comparadas": 0, "diferencias": 0}
        severity_counts: dict[str, int] = {}
        category_counts: dict[str, int] = {}
        structural_diffs = {}

        for sheet_a, sheet_b in zip(sheets_a, sheets_b):
            name = sheet_a["name"]
            parsed_a = parse_sheet(z_a, sheet_a["path"], shared_a)
            parsed_b = parse_sheet(z_b, sheet_b["path"], shared_b)
            diffs = compare_sheet_cells(parsed_a["cells"], parsed_b["cells"])
            totals["celdas_comparadas"] += max(parsed_a["cell_count"], parsed_b["cell_count"])
            totals["diferencias"] += len(diffs)
            for d in diffs:
                severity_counts[d["severidad"]] = severity_counts.get(d["severidad"], 0) + 1
                category_counts[d["categoria"]] = category_counts.get(d["categoria"], 0) + 1
            cell_diffs_by_sheet[name] = {
                "celdas_original": parsed_a["cell_count"],
                "celdas_roundtrip": parsed_b["cell_count"],
                "diferencias": len(diffs),
                "ejemplos": diffs[:15],
            }
            structural_diffs[name] = {
                "merged_cells_iguales": parsed_a["merged_cells"] == parsed_b["merged_cells"],
                "merged_cells_original": parsed_a["merged_cells"],
                "merged_cells_roundtrip": parsed_b["merged_cells"],
                "data_validations_iguales": parsed_a["data_validations"] == parsed_b["data_validations"],
                "autofilter_original": parsed_a["autofilter"],
                "autofilter_roundtrip": parsed_b["autofilter"],
                "freeze_pane_original": parsed_a["freeze_pane"],
                "freeze_pane_roundtrip": parsed_b["freeze_pane"],
                "dimension_original": parsed_a["dimension"],
                "dimension_roundtrip": parsed_b["dimension"],
            }
            log(verbose, f"      {name}: {parsed_a['cell_count']} celdas, {len(diffs)} diferencias")

        timings["comparacion_celdas_ms"] = (time.perf_counter() - t0) * 1000
        report["cell_comparison_totals"] = totals
        report["cell_comparison_by_severity"] = severity_counts
        report["cell_comparison_by_category"] = category_counts
        report["cell_comparison_by_sheet"] = cell_diffs_by_sheet
        report["structural_comparison_by_sheet"] = structural_diffs

        for sheet_name, diffdata in cell_diffs_by_sheet.items():
            if diffdata["diferencias"] and any(
                d["severidad"] in ("CRITICAL", "HIGH") for d in diffdata["ejemplos"]
            ):
                result.critical_findings.append(
                    f"Hoja '{sheet_name}': {diffdata['diferencias']} diferencias de celda, incluye severidad CRITICAL/HIGH."
                )

    log(verbose, "[8/8] Inspeccion final: apertura de la salida round-trip + oletools...")
    import openpyxl
    t0 = time.perf_counter()
    try:
        wb_check = openpyxl.load_workbook(output_path, read_only=True, keep_vba=True, data_only=True)
        target_sheet = "BD_PRODUCTOS" if "BD_PRODUCTOS" in wb_check.sheetnames else wb_check.sheetnames[0]
        ws_check = wb_check[target_sheet]
        sample_row2 = next(ws_check.iter_rows(min_row=2, max_row=2, values_only=True), None)
        wb_check.close()
        del wb_check
        opening_ok = True
        opening_error = None
    except Exception as exc:
        opening_ok = False
        opening_error = str(exc)
        sample_row2 = None
    timings["prueba_apertura_ms"] = (time.perf_counter() - t0) * 1000
    report["opening_test"] = {"abre_correctamente": opening_ok, "error": opening_error, "modelo_fila2": sample_row2[0] if sample_row2 else None}
    if not opening_ok:
        result.critical_findings.append(f"La salida round-trip NO abre correctamente: {opening_error}")

    vba_modules_original = inspect_vba_modules(copy_path)
    vba_modules_roundtrip = inspect_vba_modules(output_path)
    report["vba_modules_original"] = vba_modules_original
    report["vba_modules_roundtrip"] = vba_modules_roundtrip
    if vba_modules_original and vba_modules_roundtrip and "error" not in vba_modules_original and "error" not in vba_modules_roundtrip:
        mods_a = sorted(m["modulo"] for m in vba_modules_original["modulos"])
        mods_b = sorted(m["modulo"] for m in vba_modules_roundtrip["modulos"])
        if mods_a != mods_b:
            result.critical_findings.append(f"Los modulos VBA detectados por oletools cambiaron: {mods_a} vs {mods_b}")

    timings["tiempo_total_ms"] = (time.perf_counter() - t_start) * 1000
    report["timings_ms"] = timings

    if result.critical_findings:
        result.classification = "RECHAZADO"
    elif result.warnings:
        result.classification = "APROBADO CON ADVERTENCIAS"
    else:
        result.classification = "APROBADO"

    report["classification"] = result.classification
    report["critical_findings"] = result.critical_findings
    report["warnings"] = result.warnings

    if not keep_files:
        log(verbose, "Limpiando archivos temporales (usa --keep-files para conservarlos)...")
        # En Windows un handle de zipfile/openpyxl recien cerrado puede tardar
        # unos milisegundos en liberarse a nivel de SO; se reintenta una vez
        # tras forzar el recolector de basura en lugar de fallar la corrida
        # completa por un detalle de limpieza (no afecta la comparacion ya hecha).
        import gc
        gc.collect()
        for p in {copy_path, output_path}:
            try:
                p.unlink(missing_ok=True)
            except PermissionError:
                gc.collect()
                time.sleep(0.2)
                p.unlink(missing_ok=True)
        report["files_kept"] = False
    else:
        report["files_kept"] = True

    return result, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--temp-dir", default=Path("temp"), type=Path)
    parser.add_argument("--reports-dir", default=Path("reports"), type=Path)
    parser.add_argument("--keep-files", action="store_true")
    parser.add_argument("--skip-save", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--expected-hash", default=None)
    args = parser.parse_args()

    try:
        result, report = run_roundtrip(
            source=args.source, temp_dir=args.temp_dir, reports_dir=args.reports_dir,
            keep_files=args.keep_files, skip_save=args.skip_save, verbose=args.verbose,
            expected_hash=args.expected_hash,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    args.reports_dir.mkdir(parents=True, exist_ok=True)

    cell_diff_keys = (
        "cell_comparison_totals", "cell_comparison_by_severity", "cell_comparison_by_category",
        "cell_comparison_by_sheet", "structural_comparison_by_sheet",
    )
    cell_report = {k: report[k] for k in cell_diff_keys if k in report}
    cell_report["timestamp"] = report.get("timestamp")
    cell_diff_path = args.reports_dir / "roundtrip_cell_differences.json"
    with open(cell_diff_path, "w", encoding="utf-8") as fh:
        json.dump(cell_report, fh, ensure_ascii=False, indent=2, default=str)

    package_report = {k: v for k, v in report.items() if k not in cell_diff_keys}
    report_path = args.reports_dir / "roundtrip_package_comparison.json"
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(package_report, fh, ensure_ascii=False, indent=2, default=str)

    print("\n=== RESUMEN ROUND-TRIP ===")
    print(f"Clasificacion: {result.classification}")
    print(f"Hallazgos criticos: {len(result.critical_findings)}")
    for f in result.critical_findings:
        print(f"  [CRITICAL] {f}")
    print(f"Advertencias: {len(result.warnings)}")
    for w in result.warnings:
        print(f"  [WARNING] {w}")
    print(f"Reporte de paquete: {report_path}")
    print(f"Reporte de diferencias de celdas: {cell_diff_path}")

    return 0 if result.classification in ("APROBADO", "APROBADO CON ADVERTENCIAS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
