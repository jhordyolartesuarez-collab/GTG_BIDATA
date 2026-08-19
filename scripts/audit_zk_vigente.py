"""
Analiza en solo lectura la relacion BD_PRODUCTOS.Modelo -> ZK_ORDENAMIENTO.TOTAL_ZK.CODIGO
usada por la formula VIGENTE. No modifica ningun archivo.
"""
import json
import argparse
from collections import Counter
import openpyxl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsm_path")
    ap.add_argument("zk_path")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    print("Leyendo Modelo y VIGENTE de BD_PRODUCTOS...")
    wb1 = openpyxl.load_workbook(args.xlsm_path, data_only=True, keep_vba=True, read_only=True)
    ws1 = wb1["BD_PRODUCTOS"]
    modelos = []
    vigentes = []
    for row in ws1.iter_rows(min_row=2, values_only=True):
        modelos.append(row[0])
        vigentes.append(row[88] if len(row) > 88 else None)  # CK = indice 88 (0-based)
    wb1.close()

    print("Leyendo CODIGO/ESTADO de TOTAL_ZK...")
    wb2 = openpyxl.load_workbook(args.zk_path, data_only=True, read_only=True)
    ws2 = wb2["TOTAL_ZK"]
    codigos = []
    estados = []
    for row in ws2.iter_rows(min_row=2, values_only=True):
        codigos.append(row[0])
        estados.append(row[8] if len(row) > 8 else None)
    wb2.close()

    codigo_norm = [str(c).strip() if c is not None else None for c in codigos]
    codigo_counts = Counter([c for c in codigo_norm if c])
    dup_codigos = {c: n for c, n in codigo_counts.items() if n > 1}

    modelo_norm = [str(m).strip() if m is not None else None for m in modelos]
    codigo_set = set(codigo_norm)
    no_encontrados = [m for m in modelo_norm if m and m not in codigo_set]

    estado_dist = Counter(estados)

    tipo_modelo = Counter(type(m).__name__ for m in modelos if m is not None)
    tipo_codigo = Counter(type(c).__name__ for c in codigos if c is not None)

    result = {
        "total_zk_filas": len(codigos),
        "total_zk_codigos_unicos": len(codigo_counts),
        "total_zk_codigos_duplicados_total": len(dup_codigos),
        "total_zk_codigos_duplicados_muestra": dict(list(dup_codigos.items())[:20]),
        "total_zk_estado_distribucion": dict(estado_dist),
        "bd_productos_modelos_no_encontrados_en_total_zk": len(no_encontrados),
        "bd_productos_modelos_no_encontrados_muestra": no_encontrados[:20],
        "bd_productos_tipo_modelo": dict(tipo_modelo),
        "total_zk_tipo_codigo": dict(tipo_codigo),
    }

    print("\n=== RESUMEN VIGENTE / TOTAL_ZK ===")
    print(f"Filas en TOTAL_ZK: {len(codigos)}")
    print(f"CODIGO unicos: {len(codigo_counts)}  CODIGO duplicados (valores con >1 fila): {len(dup_codigos)}")
    print(f"Distribucion ESTADO en TOTAL_ZK: {dict(estado_dist)}")
    print(f"Modelos de BD_PRODUCTOS NO encontrados en TOTAL_ZK: {len(no_encontrados)}")
    print(f"Tipos de dato Modelo en BD_PRODUCTOS: {dict(tipo_modelo)}")
    print(f"Tipos de dato CODIGO en TOTAL_ZK: {dict(tipo_codigo)}")
    if dup_codigos:
        print(f"Ejemplo CODIGO duplicado: {list(dup_codigos.items())[:5]}")
    if no_encontrados:
        print(f"Ejemplo modelos no encontrados: {no_encontrados[:5]}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, default=str)
        print(f"\nJSON guardado en: {args.json}")


if __name__ == "__main__":
    main()
