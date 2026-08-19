"""
Auditoria de solo lectura del libro principal (.xlsm).
No llama a wb.save() en ningun punto. No ejecuta macros.
Uso:
    python audit_workbook.py <ruta_xlsm> [--json salida.json]
"""
import sys
import json
import zipfile
import argparse
from collections import Counter, defaultdict
import openpyxl


def detect_vba(path):
    with zipfile.ZipFile(path, "r") as z:
        names = z.namelist()
        has_vba = "xl/vbaProject.bin" in names
        vba_size = None
        if has_vba:
            vba_size = z.getinfo("xl/vbaProject.bin").file_size
        external_links = [n for n in names if n.startswith("xl/externalLinks/") and n.endswith(".xml")]
        return {
            "tiene_vba": has_vba,
            "tamano_vbaProject_bytes": vba_size,
            "archivos_vinculos_externos": external_links,
        }


def sample_formulas(ws, max_samples=8):
    """Devuelve formulas unicas agrupadas (hasta max_samples) por columna."""
    formulas_por_col = defaultdict(Counter)
    total_formulas = 0
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("="):
                total_formulas += 1
                formulas_por_col[cell.column_letter][cell.value] += 1
    resumen = {}
    for col, counter in formulas_por_col.items():
        resumen[col] = counter.most_common(max_samples)
    return total_formulas, resumen


def audit_sheet(wb, ws_name, wb_values):
    ws = wb[ws_name]
    ws_v = wb_values[ws_name]
    info = {
        "nombre": ws_name,
        "estado_visibilidad": ws.sheet_state,  # visible / hidden / veryHidden
        "dimensiones": ws.dimensions,
        "max_fila": ws.max_row,
        "max_columna": ws.max_column,
    }

    # Encabezados (fila 1)
    headers = []
    for c in range(1, min(ws.max_column, 100) + 1):
        v = ws.cell(row=1, column=c).value
        headers.append(v)
    info["encabezados_fila1_muestra"] = headers[:100]

    # celdas no vacias (aproximado, iterando)
    non_empty = 0
    for row in ws.iter_rows():
        for cell in row:
            if cell.value is not None:
                non_empty += 1
    info["celdas_no_vacias"] = non_empty

    total_formulas, formulas_by_col = sample_formulas(ws)
    info["total_formulas"] = total_formulas
    info["formulas_unicas_por_columna_muestra"] = {
        k: [{"formula": f, "conteo": n} for f, n in v] for k, v in formulas_by_col.items()
    }

    # tablas estructuradas
    tablas = []
    try:
        for tname, trange in ws.tables.items():
            tablas.append({"nombre": tname, "rango": str(trange)})
    except Exception as e:
        tablas.append({"error": str(e)})
    info["tablas"] = tablas

    # celdas combinadas
    info["celdas_combinadas"] = [str(r) for r in ws.merged_cells.ranges][:50]
    info["total_celdas_combinadas"] = len(ws.merged_cells.ranges)

    # validaciones de datos
    dvs = []
    try:
        for dv in ws.data_validations.dataValidation:
            dvs.append({
                "tipo": dv.type,
                "formula1": dv.formula1,
                "rangos": str(dv.sqref),
            })
    except Exception as e:
        dvs.append({"error": str(e)})
    info["validaciones_datos"] = dvs

    # formato condicional
    cf = []
    try:
        for rng, rules in ws.conditional_formatting._cf_rules.items():
            for rule in rules:
                cf.append({"rango": str(rng), "tipo": rule.type})
    except Exception as e:
        cf.append({"error": str(e)})
    info["formato_condicional"] = cf[:50]
    info["total_reglas_formato_condicional"] = len(cf)

    # graficos
    charts = []
    try:
        for ch in ws._charts:
            charts.append({
                "tipo": type(ch).__name__,
                "titulo": str(getattr(ch, "title", None)),
            })
    except Exception as e:
        charts.append({"error": str(e)})
    info["graficos"] = charts

    # imagenes
    try:
        info["total_imagenes"] = len(ws._images)
    except Exception:
        info["total_imagenes"] = "PENDIENTE DE INSPECCION SEGURA"

    # errores almacenados (valores en cache #N/A #REF etc)
    error_tokens = {"#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NULL!", "#NUM!"}
    errores_encontrados = Counter()
    for row in ws_v.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value in error_tokens:
                errores_encontrados[cell.value] += 1
    info["errores_almacenados"] = dict(errores_encontrados)

    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    path = args.path
    print(f"Abriendo (solo lectura, keep_vba=True): {path}")

    wb = openpyxl.load_workbook(path, data_only=False, keep_vba=True, read_only=False)
    wb_values = openpyxl.load_workbook(path, data_only=True, keep_vba=True, read_only=False)

    result = {
        "archivo": path,
        "hojas_orden": wb.sheetnames,
        "nombres_definidos": [],
        "vba": detect_vba(path),
        "hojas": {},
    }

    try:
        for name in wb.defined_names:
            dn = wb.defined_names[name]
            result["nombres_definidos"].append({"nombre": name, "referencia": dn.attr_text})
    except Exception as e:
        result["nombres_definidos"] = f"ERROR: {e}"

    for sheet in wb.sheetnames:
        print(f"Auditando hoja: {sheet}")
        result["hojas"][sheet] = audit_sheet(wb, sheet, wb_values)

    wb.close()
    wb_values.close()

    print("\n=== RESUMEN ===")
    print(f"Hojas encontradas ({len(result['hojas_orden'])}): {result['hojas_orden']}")
    print(f"VBA presente: {result['vba']['tiene_vba']}")
    print(f"Nombres definidos: {len(result['nombres_definidos'])}")
    for sheet, info in result["hojas"].items():
        print(f"  - {sheet}: filas={info['max_fila']} cols={info['max_columna']} "
              f"formulas={info['total_formulas']} tablas={len(info['tablas'])} "
              f"graficos={len(info['graficos'])} visibilidad={info['estado_visibilidad']}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, default=str)
        print(f"\nJSON detallado guardado en: {args.json}")

    print("\nVerificacion: no se llamo wb.save() en ningun punto de este script.")


if __name__ == "__main__":
    main()
