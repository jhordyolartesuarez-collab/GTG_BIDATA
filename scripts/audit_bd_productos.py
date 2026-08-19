"""
Auditoria de solo lectura, enfocada en la hoja BD_PRODUCTOS.
No modifica ni guarda el libro. No ejecuta macros.
Uso:
    python audit_bd_productos.py <ruta_xlsm> [--json salida.json]
"""
import re
import sys
import json
import argparse
from collections import Counter, defaultdict
import openpyxl

HEADER_ROW = 1
DATA_START_ROW = 2

# columnas clave (1-indexed) segun estructura esperada
COL_MODELO = 1
COL_SKU = 2
COL_DESC = 3
COL_MARCA = 4
COL_LNEGOCIO = 9
COL_ORDEN = 10
COL_APLICACION = 11
COL_RECOMENDACIONES = 12
COL_OBSERVACIONES = 13
CAMPO_VALOR_START = 14  # N
CAMPO_VALOR_END = 75    # BW
CARAC_START = 76         # BX
CARAC_END = 87            # CH  (Carac6 al final de esta zona, N ORDEN empieza en 87? verificar)
COL_NORDEN = 87  # CI  (ajustado tras verificar encabezados reales)
COL_AVANCE = 88  # CJ
COL_VIGENTE = 89  # CK
COL_FTWEB = 90  # CL


def col_letter(idx):
    return openpyxl.utils.get_column_letter(idx)


def normalize_formula(f):
    """Reemplaza referencias de fila (numeros pegados a letras de columna) por # para agrupar patrones."""
    if not isinstance(f, str):
        return f
    return re.sub(r'(?<=[A-Za-z\$])\d+', '#', f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--json", default=None)
    ap.add_argument("--sheet", default="BD_PRODUCTOS")
    args = ap.parse_args()

    print(f"Cargando valores (data_only=True): {args.path}")
    wb_val = openpyxl.load_workbook(args.path, data_only=True, keep_vba=True, read_only=True)
    ws_val = wb_val[args.sheet]

    print(f"Cargando formulas (data_only=False): {args.path}")
    wb_f = openpyxl.load_workbook(args.path, data_only=False, keep_vba=True, read_only=True)
    ws_f = wb_f[args.sheet]

    max_row = ws_val.max_row
    max_col = ws_val.max_column
    print(f"Dimensiones detectadas: {max_row} filas x {max_col} columnas")

    headers = [c.value for c in next(ws_val.iter_rows(min_row=1, max_row=1))]
    print(f"Encabezados leidos: {len(headers)}")

    # localizar columnas clave dinamicamente por nombre real (mas seguro que indices fijos)
    header_map = {}
    for idx, h in enumerate(headers, start=1):
        if h is not None:
            header_map.setdefault(str(h).strip(), idx)

    def find_col(*names):
        for n in names:
            if n in header_map:
                return header_map[n]
        return None

    col_modelo = find_col("Modelo")
    col_sku = find_col("Sku", "SKU")
    col_lnegocio = find_col("L.NEGOCIO")
    col_orden = find_col("ORDEN")
    col_aplicacion = find_col("Aplicación", "Aplicacion")
    col_recom = find_col("Recomendaciones")
    col_obs = find_col("Observaciones")
    col_norden = find_col("Nº ORDEN", "N ORDEN", "N° ORDEN")
    col_avance = find_col("AVANCE")
    col_vigente = find_col("VIGENTE")
    col_ftweb = find_col("FT. WEB", "FT.WEB", "FT WEB")

    print("Columnas clave localizadas por nombre:")
    print(f"  Modelo={col_modelo} SKU={col_sku} L.NEGOCIO={col_lnegocio} ORDEN={col_orden}")
    print(f"  Aplicacion={col_aplicacion} Recomendaciones={col_recom} Observaciones={col_obs}")
    print(f"  N ORDEN={col_norden} AVANCE={col_avance} VIGENTE={col_vigente} FT.WEB={col_ftweb}")

    # pares Campo/Valor: detectar dinamicamente
    campo_cols = []
    valor_cols = []
    for idx, h in enumerate(headers, start=1):
        if h is None:
            continue
        hs = str(h).strip()
        if re.fullmatch(r"Campo\d+", hs):
            campo_cols.append((idx, hs))
        elif re.fullmatch(r"Valor\d+", hs):
            valor_cols.append((idx, hs))
    print(f"Pares Campo detectados: {len(campo_cols)}  Pares Valor detectados: {len(valor_cols)}")

    # carac cols
    carac_cols = [(idx, str(h).strip()) for idx, h in enumerate(headers, start=1)
                  if h is not None and re.fullmatch(r"Carac\d+", str(h).strip())]
    valorpunto_cols = [(idx, str(h).strip()) for idx, h in enumerate(headers, start=1)
                        if h is not None and re.fullmatch(r"Valor\.\d+", str(h).strip())]
    print(f"Columnas Carac: {carac_cols}")
    print(f"Columnas Valor.N: {valorpunto_cols}")

    # encabezados duplicados / vacios
    header_counts = Counter([str(h).strip() for h in headers if h is not None])
    dup_headers = {h: n for h, n in header_counts.items() if n > 1}
    empty_headers = [col_letter(i) for i, h in enumerate(headers, start=1) if h is None]
    print(f"Encabezados duplicados: {dup_headers}")
    print(f"Columnas con encabezado vacio: {empty_headers}")

    # recorrido de filas
    modelos = []
    skus = []
    modelo_sku_pairs = []
    norden_values = []
    avance_values = []
    vigente_values = []
    ftweb_values = []
    lnegocio_values = Counter()

    col_empty_count = Counter()
    col_nonempty_count = Counter()

    campo_valor_error_campo_sin_valor = 0
    campo_valor_error_valor_sin_campo = 0
    total_huecos = 0
    productos_con_al_menos_un_campo_completo = 0
    productos_sin_ninguna_especificacion = 0
    productos_con_hueco = 0
    pares_completos_por_producto = []
    campo_afectado_counter = Counter()
    valor_afectado_counter = Counter()

    ejemplos_campo_sin_valor = []
    ejemplos_valor_sin_campo = []
    ejemplos_hueco = []

    carac_vacio_valor_presente = Counter()
    valor_presente_carac_vacio = Counter()

    row_count = 0
    for row in ws_val.iter_rows(min_row=DATA_START_ROW, max_row=max_row):
        row_count += 1
        r = row[0].row
        vals = {i: cell.value for i, cell in enumerate(row, start=1)}

        modelo = vals.get(col_modelo)
        sku = vals.get(col_sku)
        modelos.append(modelo)
        skus.append(sku)
        modelo_sku_pairs.append((modelo, sku))

        if col_norden:
            norden_values.append(vals.get(col_norden))
        if col_avance:
            avance_values.append(vals.get(col_avance))
        if col_vigente:
            vigente_values.append(vals.get(col_vigente))
        if col_ftweb:
            ftweb_values.append(vals.get(col_ftweb))
        if col_lnegocio:
            lv = vals.get(col_lnegocio)
            lnegocio_values[lv] += 1

        for idx in range(1, max_col + 1):
            v = vals.get(idx)
            if v is None or (isinstance(v, str) and v.strip() == ""):
                col_empty_count[idx] += 1
            else:
                col_nonempty_count[idx] += 1

        # Campo/Valor pairs, en orden N..BW
        completos_este_producto = 0
        estado_secuencia = []  # 'C' completo, 'V' vacio, 'E' error
        for (ci, cname), (vi, vname) in zip(campo_cols, valor_cols):
            cv = vals.get(ci)
            vv = vals.get(vi)
            c_empty = cv is None or (isinstance(cv, str) and cv.strip() == "")
            v_empty = vv is None or (isinstance(vv, str) and vv.strip() == "")
            if c_empty and v_empty:
                estado_secuencia.append("V")
            elif (not c_empty) and (not v_empty):
                estado_secuencia.append("C")
                completos_este_producto += 1
            elif (not c_empty) and v_empty:
                estado_secuencia.append("E")
                campo_valor_error_campo_sin_valor += 1
                campo_afectado_counter[cname] += 1
                if len(ejemplos_campo_sin_valor) < 25:
                    ejemplos_campo_sin_valor.append({
                        "fila": r, "modelo": modelo, "sku": sku,
                        "columna_campo": cname, "contenido_campo": str(cv)[:80],
                        "columna_valor": vname,
                    })
            else:  # valor presente, campo vacio
                estado_secuencia.append("E")
                campo_valor_error_valor_sin_campo += 1
                valor_afectado_counter[vname] += 1
                if len(ejemplos_valor_sin_campo) < 25:
                    ejemplos_valor_sin_campo.append({
                        "fila": r, "modelo": modelo, "sku": sku,
                        "columna_campo": cname, "columna_valor": vname,
                        "contenido_valor": str(vv)[:80],
                    })

        pares_completos_por_producto.append(completos_este_producto)
        if completos_este_producto > 0:
            productos_con_al_menos_un_campo_completo += 1
        else:
            productos_sin_ninguna_especificacion += 1

        # deteccion de hueco intermedio: patron C ... V ... C
        seen_complete = False
        seen_gap_after_complete = False
        hueco_detectado = False
        for s in estado_secuencia:
            if s == "C":
                if seen_gap_after_complete:
                    hueco_detectado = True
                seen_complete = True
            elif s == "V" and seen_complete:
                seen_gap_after_complete = True
        if hueco_detectado:
            productos_con_hueco += 1
            total_huecos += 1
            if len(ejemplos_hueco) < 25:
                ejemplos_hueco.append({
                    "fila": r, "modelo": modelo, "sku": sku,
                    "patron": "".join(estado_secuencia),
                })

        # Carac / Valor.N
        for (cidx, cname), (vidx, vname) in zip(carac_cols, valorpunto_cols):
            cv = vals.get(cidx)
            vv = vals.get(vidx)
            c_empty = cv is None or (isinstance(cv, str) and cv.strip() == "")
            v_empty = vv is None or (isinstance(vv, str) and vv.strip() == "")
            if (not c_empty) and v_empty:
                carac_vacio_valor_presente[cname] += 1
            if c_empty and (not v_empty):
                valor_presente_carac_vacio[vname] += 1

    print(f"Filas de datos procesadas: {row_count}")

    # Modelo/SKU stats
    modelo_norm = [str(m).strip() if m is not None else None for m in modelos]
    sku_norm = [str(s).strip() if s is not None else None for s in skus]
    modelos_vacios = sum(1 for m in modelo_norm if m is None or m == "")
    skus_vacios = sum(1 for s in sku_norm if s is None or s == "")
    modelo_counts = Counter([m for m in modelo_norm if m])
    sku_counts = Counter([s for s in sku_norm if s])
    modelos_dup = {m: n for m, n in modelo_counts.items() if n > 1}
    skus_dup = {s: n for s, n in sku_counts.items() if n > 1}
    pair_counts = Counter([(m, s) for m, s in zip(modelo_norm, sku_norm) if m and s])
    pares_dup = {k: n for k, n in pair_counts.items() if n > 1}

    modelo_to_skus = defaultdict(set)
    sku_to_modelos = defaultdict(set)
    for m, s in zip(modelo_norm, sku_norm):
        if m and s:
            modelo_to_skus[m].add(s)
            sku_to_modelos[s].add(m)
    modelos_multi_sku = {m: list(s) for m, s in modelo_to_skus.items() if len(s) > 1}
    skus_multi_modelo = {s: list(m) for s, m in sku_to_modelos.items() if len(m) > 1}

    # N ORDEN stats
    norden_nonnull = [v for v in norden_values if v is not None]
    norden_numeric = [v for v in norden_nonnull if isinstance(v, (int, float))]
    norden_dup_counts = Counter(norden_nonnull)
    norden_dup = {k: n for k, n in norden_dup_counts.items() if n > 1}

    result = {
        "archivo": args.path,
        "hoja": args.sheet,
        "filas_datos": row_count,
        "columnas_totales": max_col,
        "encabezados_duplicados": dup_headers,
        "columnas_encabezado_vacio": empty_headers,
        "columnas_completamente_vacias": [col_letter(i) for i in range(1, max_col + 1) if col_nonempty_count[i] == 0],
        "columnas_parcialmente_vacias_pct": {
            col_letter(i): round(100 * col_empty_count[i] / row_count, 2)
            for i in range(1, max_col + 1) if 0 < col_empty_count[i] < row_count
        },
        "modelo": {
            "vacios": modelos_vacios,
            "duplicados_total": len(modelos_dup),
            "duplicados_muestra": dict(list(modelos_dup.items())[:15]),
            "modelos_con_mas_de_un_sku_total": len(modelos_multi_sku),
            "modelos_con_mas_de_un_sku_muestra": dict(list(modelos_multi_sku.items())[:10]),
        },
        "sku": {
            "vacios": skus_vacios,
            "duplicados_total": len(skus_dup),
            "duplicados_muestra": dict(list(skus_dup.items())[:15]),
            "skus_con_mas_de_un_modelo_total": len(skus_multi_modelo),
            "skus_con_mas_de_un_modelo_muestra": dict(list(skus_multi_modelo.items())[:10]),
        },
        "modelo_sku_par": {
            "duplicados_total": len(pares_dup),
            "duplicados_muestra": {f"{k[0]}|{k[1]}": n for k, n in list(pares_dup.items())[:15]},
        },
        "campo_valor": {
            "pares_detectados": len(campo_cols),
            "errores_campo_sin_valor": campo_valor_error_campo_sin_valor,
            "errores_valor_sin_campo": campo_valor_error_valor_sin_campo,
            "total_huecos_intermedios": total_huecos,
            "productos_con_al_menos_una_especificacion_completa": productos_con_al_menos_un_campo_completo,
            "productos_sin_ninguna_especificacion": productos_sin_ninguna_especificacion,
            "productos_con_hueco_intermedio": productos_con_hueco,
            "promedio_especificaciones_completas": round(sum(pares_completos_por_producto) / len(pares_completos_por_producto), 2) if pares_completos_por_producto else 0,
            "maximo_especificaciones_completas": max(pares_completos_por_producto) if pares_completos_por_producto else 0,
            "productos_que_llegan_a_campo31_valor31": sum(1 for x in pares_completos_por_producto if x >= len(campo_cols)),
            "pares_mas_afectados_campo_sin_valor": campo_afectado_counter.most_common(10),
            "pares_mas_afectados_valor_sin_campo": valor_afectado_counter.most_common(10),
            "ejemplos_campo_sin_valor": ejemplos_campo_sin_valor,
            "ejemplos_valor_sin_campo": ejemplos_valor_sin_campo,
            "ejemplos_hueco": ejemplos_hueco,
        },
        "carac_valor": {
            "carac_con_valor_pero_carac_vacio_por_columna": dict(carac_vacio_valor_presente),
            "valor_presente_carac_vacio_por_columna": dict(valor_presente_carac_vacio),
        },
        "l_negocio_distribucion": dict(lnegocio_values.most_common(30)),
        "n_orden": {
            "col_localizada": col_letter(col_norden) if col_norden else None,
            "no_nulos": len(norden_nonnull),
            "nulos": row_count - len(norden_nonnull),
            "numericos": len(norden_numeric),
            "no_numericos": len(norden_nonnull) - len(norden_numeric),
            "duplicados_total": len(norden_dup),
            "duplicados_muestra": dict(list(norden_dup.items())[:15]),
            "minimo": min(norden_numeric) if norden_numeric else None,
            "maximo": max(norden_numeric) if norden_numeric else None,
        },
        "avance_muestra_valores": Counter([str(v)[:60] for v in avance_values]).most_common(20),
        "vigente_muestra_valores": Counter([str(v)[:60] for v in vigente_values]).most_common(20),
        "ftweb_muestra_valores": Counter([str(v)[:60] for v in ftweb_values]).most_common(20),
    }

    # formulas de columnas clave (muestra normalizada)
    print("Extrayendo patrones de formulas de columnas clave (AVANCE, VIGENTE, FT.WEB, N ORDEN)...")
    formula_patterns = {"AVANCE": Counter(), "VIGENTE": Counter(), "FT_WEB": Counter(), "N_ORDEN": Counter()}
    formula_examples = {"AVANCE": None, "VIGENTE": None, "FT_WEB": None, "N_ORDEN": None}
    filas_sin_formula = {"AVANCE": 0, "VIGENTE": 0, "FT_WEB": 0, "N_ORDEN": 0}
    col_targets = {"AVANCE": col_avance, "VIGENTE": col_vigente, "FT_WEB": col_ftweb, "N_ORDEN": col_norden}

    for row in ws_f.iter_rows(min_row=DATA_START_ROW, max_row=max_row):
        for key, cidx in col_targets.items():
            if cidx is None:
                continue
            cell = row[cidx - 1]
            v = cell.value
            if isinstance(v, str) and v.startswith("="):
                norm = normalize_formula(v)
                formula_patterns[key][norm] += 1
                if formula_examples[key] is None:
                    formula_examples[key] = v
            else:
                filas_sin_formula[key] += 1

    result["formulas"] = {
        key: {
            "patrones_unicos": len(formula_patterns[key]),
            "patrones_top": formula_patterns[key].most_common(5),
            "ejemplo_real": formula_examples[key],
            "filas_sin_formula": filas_sin_formula[key],
        }
        for key in formula_patterns
    }

    wb_val.close()
    wb_f.close()

    print("\n=== RESUMEN BD_PRODUCTOS ===")
    print(f"Filas de datos: {row_count}  Columnas: {max_col}")
    print(f"Modelo vacios: {modelos_vacios}  SKU vacios: {skus_vacios}")
    print(f"Modelo duplicados (valores unicos con dup): {len(modelos_dup)}")
    print(f"SKU duplicados (valores unicos con dup): {len(skus_dup)}")
    print(f"Pares Modelo+SKU duplicados: {len(pares_dup)}")
    print(f"Modelos con mas de 1 SKU: {len(modelos_multi_sku)}")
    print(f"SKU con mas de 1 Modelo: {len(skus_multi_modelo)}")
    print(f"Errores Campo sin Valor: {campo_valor_error_campo_sin_valor}")
    print(f"Errores Valor sin Campo: {campo_valor_error_valor_sin_campo}")
    print(f"Huecos intermedios (productos): {productos_con_hueco}")
    print(f"Productos sin ninguna especificacion completa: {productos_sin_ninguna_especificacion}")
    print(f"Promedio especificaciones completas: {result['campo_valor']['promedio_especificaciones_completas']}")
    print(f"Productos que llegan a Campo31/Valor31: {result['campo_valor']['productos_que_llegan_a_campo31_valor31']}")
    for key in ["AVANCE", "VIGENTE", "FT_WEB", "N_ORDEN"]:
        f = result["formulas"][key]
        print(f"{key}: patrones_unicos={f['patrones_unicos']} filas_sin_formula={f['filas_sin_formula']}")
        print(f"   ejemplo: {f['ejemplo_real']}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2, default=str)
        print(f"\nJSON detallado guardado en: {args.json}")

    print("\nVerificacion: no se llamo wb.save() en ningun punto de este script.")


if __name__ == "__main__":
    main()
