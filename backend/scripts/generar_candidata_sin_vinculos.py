"""Genera la SEGUNDA copia candidata: la primera, sin los vínculos externos.

Parte de la copia candidata ya verificada (no repite la migración CJ/CK/CL) y
le quita, por edición quirúrgica del paquete Open XML:

1. las tres `<calculatedColumnFormula>` de la tabla `data` (AVANCE, VIGENTE,
   FT. WEB) -- la de VIGENTE es la última referencia viva al vínculo a ZK, y
   las tres son las que reinyectan la fórmula heredada en cada fila nueva;
2. el nombre definido `Tabla1`, única referencia al vínculo a LISTA DE PRECIOS;
3. los dos vínculos externos completos: parte, su `.rels`, su `Override` de
   `[Content_Types].xml`, su `<Relationship>` de `xl/_rels/workbook.xml.rels` y
   su `<externalReference>` de `xl/workbook.xml`.

Cada eliminación se hace SOLO si `external_links_service` clasifica el vínculo
como obsoleto en ese momento; si algo sigue usándolo, el script se detiene.

NUNCA toca el XLSM productivo ni ZK: solo los lee para comprobar por hash que
siguen intactos. No reemplaza nada, no escribe en SQLite y no cambia el estado
de la operación.

    python scripts/generar_candidata_sin_vinculos.py
    python scripts/generar_candidata_sin_vinculos.py --solo-verificar <ruta>
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import excel_reader, external_links_service as els  # noqa: E402
from app.services import integrity_service, temp_verification_service  # noqa: E402
from app.utils import xlsx_package  # noqa: E402
from app.utils.calc_chain import iter_cells  # noqa: E402

OPERATION_ID = "8ae16752a9394df2aec88aa5e1c75007"
CANDIDATA_1 = "GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_20260824_173207.xlsm"
TABLA = "xl/tables/table1.xml"
HOJA = "xl/worksheets/sheet1.xml"
COLUMNAS_CALCULADAS = ("AVANCE", "VIGENTE", "FT. WEB")
NOMBRE_DEFINIDO = "Tabla1"
# Lo único que puede cambiar respecto de la candidata 1.
CAMBIO_PERMITIDO = {TABLA, "xl/workbook.xml", "[Content_Types].xml", "xl/_rels/workbook.xml.rels"}
RASTROS_ZK = ("ZK_ORDENAMIENTO", "TOTAL_ZK", "192.168.2.30", "VLOOKUP", "BUSCARV", "[1]", "[2]")


def diferencias(candidata_1: Path, candidata_2: Path) -> dict:
    """Diff de entradas entre las dos candidatas.

    Se calcula siempre, tambien en `--solo-verificar`, para que el reporte
    lleve la evidencia de que se elimino y que se modifico aunque la
    generacion haya ocurrido en otra corrida.
    """
    with zipfile.ZipFile(candidata_1) as z1, zipfile.ZipFile(candidata_2) as z2:
        n1, n2 = set(z1.namelist()), set(z2.namelist())
        modificadas = {
            n: [z1.getinfo(n).file_size, z2.getinfo(n).file_size]
            for n in sorted(n1 & n2) if z1.read(n) != z2.read(n)
        }
        identicas = sorted(n for n in (n1 & n2) if n not in modificadas)
    return {
        "entradas_candidata_1": len(n1),
        "entradas_candidata_2": len(n2),
        "eliminadas": sorted(n1 - n2),
        "agregadas": sorted(n2 - n1),
        "modificadas": modificadas,
        "identicas_byte_a_byte": identicas,
    }


def _sin_abspath(texto: str) -> str:
    """Quita `<x15ac:absPath/>` antes de buscar rastros del vinculo.

    Es la carpeta donde Excel guardo el libro por ultima vez -- la
    productiva. No es un vinculo, no provoca ningun aviso y Excel la usa
    para resolver rutas relativas: se conserva tal como esta en el
    productivo y en la candidata 1.
    """
    return re.sub("<x15ac:absPath[ ][^>]*/>", "", texto)


def _celdas_por_columna(path: Path, columnas: tuple[str, ...]) -> dict[str, str]:
    """{referencia -> cuerpo XML} de las celdas de esas columnas."""
    with zipfile.ZipFile(path) as z:
        texto = z.read(HOJA).decode("utf-8", "replace")
    salida = {}
    for ref, cuerpo in iter_cells(texto):
        col = re.match(r"([A-Z]+)", ref).group(1)
        if col in columnas:
            salida[ref] = cuerpo
    return salida


def generar(origen: Path, destino: Path, trabajo: Path) -> dict:
    detalle: dict = {"pasos": []}

    # Paso 1: recortes que dejan los dos vínculos sin usuarios ---------------
    tabla_nueva, afectadas = els.quitar_formulas_de_columna_calculada(
        xlsx_package.read_entry(origen, TABLA), COLUMNAS_CALCULADAS
    )
    if sorted(afectadas) != sorted(COLUMNAS_CALCULADAS):
        raise SystemExit(f"Se esperaban las 3 columnas calculadas y se encontraron: {afectadas}")
    wb_nuevo = els.quitar_nombre_definido(
        xlsx_package.read_entry(origen, "xl/workbook.xml"), NOMBRE_DEFINIDO
    )
    paso1 = trabajo / "paso1.xlsm"
    ajustadas = xlsx_package.build_package_with_replacements(
        origen, paso1, {TABLA: tabla_nueva, "xl/workbook.xml": wb_nuevo}
    )
    detalle["pasos"].append({
        "paso": "recortes previos",
        "columnas_calculadas_quitadas": afectadas,
        "nombre_definido_quitado": NOMBRE_DEFINIDO,
        "partes_ajustadas_por_coherencia": sorted(ajustadas),
    })

    # Paso 2 y 3: un vínculo por vez, del índice mayor al menor --------------
    actual = paso1
    for i, esperado in enumerate(("ZK_ORDENAMIENTO.xlsx", "LISTA DE PRECIOS 25-01-27.xlsx"), start=2):
        auditoria = els.audit(actual)
        vinculo = auditoria.por_alias(esperado)
        if vinculo is None:
            raise SystemExit(f"No se encontró el vínculo a {esperado} en {actual.name}")
        if vinculo.clasificacion != els.OBSOLETE_AFTER_MIGRATION:
            raise SystemExit(
                f"{esperado} sigue clasificado como {vinculo.clasificacion}: "
                + "; ".join(r.describe() for r in vinculo.referencias)
            )
        siguiente = trabajo / f"paso{i}.xlsm"
        resultado = els.build_package_without_link(actual, siguiente, vinculo)
        detalle["pasos"].append({
            "paso": f"eliminar vínculo [{vinculo.indice}] {esperado}",
            "clasificacion": vinculo.clasificacion,
            "eliminados": resultado["eliminados"],
            "partes_ajustadas_por_coherencia": resultado["ajustadas"],
            "vinculos_restantes": resultado["vinculos_restantes"],
        })
        actual = siguiente

    shutil.move(str(actual), str(destino))
    return detalle


def verificar(candidata_1: Path, candidata_2: Path, settings) -> dict:
    checks: dict[str, bool] = {}
    fallos: list[str] = []

    def check(nombre: str, ok: bool, detalle: str = "") -> None:
        checks[nombre] = bool(ok)
        if not ok:
            fallos.append(f"{nombre}: {detalle}")

    # 1. ZIP válido + estructura del libro (reutiliza la verificación del pipeline)
    base = temp_verification_service.verify_temp(
        original_path=candidata_1, temp_path=candidata_2
    )
    for k, v in base.checks.items():
        checks[f"temp_{k}"] = v
    # `xl/externalLinks/` está en los componentes SIEMPRE preservados del
    # pipeline de guardado, y eso está bien: un guardado normal jamás debe
    # tirar un vínculo. Aquí la eliminación es el objetivo, así que la única
    # diferencia crítica admitida es exactamente esa, y se comprueba.
    esperada = "componentes_protegidos_preservados"
    for critica in base.critical_differences:
        if "externalLink" in critica and all("externalLink" in t for t in critica.split("; ")):
            continue
        fallos.append(f"verify_temp: {critica}")
    check("solo_fallo_esperado_de_verify_temp",
          all("externalLink" in c for c in base.critical_differences),
          f"diferencias críticas inesperadas: {base.critical_differences}")
    checks[f"temp_{esperada}_esperado_falso"] = not base.checks.get(esperada, True)

    with zipfile.ZipFile(candidata_2) as z2, zipfile.ZipFile(candidata_1) as z1:
        n2, n1 = set(z2.namelist()), set(z1.namelist())
        info1 = {i.filename: i for i in z1.infolist()}
        info2 = {i.filename: i for i in z2.infolist()}

        # 2. cero relaciones huérfanas
        auditoria = els.audit(candidata_2)
        colgantes = xlsx_package.referencias_colgantes(candidata_2)
        forma = xlsx_package.incompatibilidades_de_forma(candidata_2)
        check("cero_referencias_colgantes", not colgantes, str(colgantes))
        check("cero_huerfanos_de_vinculo", not auditoria.huerfanos, str(auditoria.huerfanos))
        check("forma_opc_valida", not forma, str(forma))

        # 3. cero vínculos externos
        check("cero_vinculos_externos", auditoria.total == 0, f"quedan {auditoria.total}")
        check("cero_partes_externalLinks", not [n for n in n2 if "externalLink" in n],
              str([n for n in n2 if "externalLink" in n]))
        wb2 = z2.read("xl/workbook.xml").decode("utf-8")
        check("sin_externalReferences_en_workbook", "externalReference" not in wb2)
        check("sin_relacion_externalLink",
              "externalLink" not in z2.read("xl/_rels/workbook.xml.rels").decode("utf-8"))
        check("sin_content_type_externalLink",
              "externalLink" not in z2.read("[Content_Types].xml").decode("utf-8"))
        check("sin_nombre_definido_Tabla1", 'name="Tabla1"' not in wb2)
        check("conserva_filterdatabase", "_xlnm._FilterDatabase" in wb2)

        # 4. ningún rastro de ZK en ninguna parte del paquete
        rastros: list[str] = []
        for nombre in sorted(n2):
            if nombre.endswith(".bin") or nombre.endswith("sharedStrings.xml"):
                continue
            texto = z2.read(nombre).decode("utf-8", "replace")
            # `x15ac:absPath` es la carpeta donde Excel guardó el libro por
            # última vez -- la productiva. No es un vínculo, no provoca ningún
            # aviso y Excel la usa para resolver rutas relativas: se conserva
            # tal como está en el productivo y en la candidata 1.
            texto = _sin_abspath(texto)
            for patron in RASTROS_ZK:
                if patron in texto:
                    rastros.append(f"{nombre}: {patron}")
        check("cero_rastros_del_vinculo_zk", not rastros, str(rastros[:10]))

        # 5. cero fórmulas en toda la hoja (incluye CJ:CL)
        hoja2 = z2.read(HOJA).decode("utf-8", "replace")
        check("cero_formulas_en_la_hoja", "<f" not in hoja2)
        tabla2 = z2.read(TABLA).decode("utf-8", "replace")
        check("cero_formulas_de_columna_calculada", "calculatedColumnFormula" not in tabla2)

        # 7. tabla data intacta salvo esas fórmulas
        check("tabla_data_ref_intacta", 'ref="A1:CL7623"' in tabla2)
        check("tabla_data_90_columnas", 'count="90"' in tabla2)
        check("tabla_conserva_las_columnas",
              all(f'name="{c}"' in tabla2 for c in COLUMNAS_CALCULADAS + ("Nº ORDEN", "Modelo")))

        # 8/9/10. la hoja no se tocó: byte a byte idéntica a la candidata 1
        check("hoja_identica_a_candidata_1", z1.read(HOJA) == z2.read(HOJA))

        # 11/12. el resto de componentes, idénticos
        check("sin_entradas_agregadas", not (n2 - n1), str(n2 - n1))
        eliminadas = n1 - n2
        check("solo_se_eliminaron_los_vinculos",
              all("externalLink" in n for n in eliminadas), str(eliminadas))
        modificadas = [
            n for n in sorted(n1 & n2)
            if info1[n].CRC != info2[n].CRC or info1[n].file_size != info2[n].file_size
        ]
        check("solo_cambiaron_las_partes_previstas",
              set(modificadas) <= CAMBIO_PERMITIDO, str(modificadas))
        check("vba_identico", z1.read("xl/vbaProject.bin") == z2.read("xl/vbaProject.bin"))
        for parte in ("xl/styles.xml", "xl/sharedStrings.xml", "xl/theme/theme1.xml",
                      "xl/printerSettings/printerSettings1.bin"):
            if parte in n1:
                check(f"identico_{parte.split('/')[-1]}", z1.read(parte) == z2.read(parte))

    # 8/9 explícitos: CI y CJ/CK/CL celda por celda
    for etiqueta, columnas in (("ci", ("CI",)), ("cjckcl", ("CJ", "CK", "CL"))):
        a = _celdas_por_columna(candidata_1, columnas)
        b = _celdas_por_columna(candidata_2, columnas)
        distintas = [r for r in set(a) | set(b) if a.get(r) != b.get(r)]
        check(f"{etiqueta}_identica_celda_por_celda", not distintas,
              f"{len(distintas)} celdas distintas: {distintas[:5]}")

    # 6/13/14. lectura real: openpyxl en los dos modos y el backend aislado
    import openpyxl
    valores = {}
    for data_only in (True, False):
        wb = openpyxl.load_workbook(candidata_2, data_only=data_only, read_only=True)
        ws = wb["BD_PRODUCTOS"]
        filas = list(ws.iter_rows(min_row=1, max_col=90, values_only=True))
        valores[data_only] = [(f[86], f[87], f[88], f[89]) for f in filas]  # CI, CJ, CK, CL
        if data_only:
            check("filas_totales_7623", len(filas) == 7623, f"{len(filas)} filas")
            check("by4060_regletas",
                  filas[4059][76] == "Regletas - Disco de 40T", repr(filas[4059][76]))
        wb.close()
    check("data_only_true_igual_a_false", valores[True] == valores[False])

    aislada = settings.model_copy(update={"EXCEL_PATH": candidata_2})
    excel_reader.invalidate_cache(candidata_2)
    cache = excel_reader.get_bd_productos_cache(aislada, force_reload=True)
    check("backend_aislado_lee_7622_productos", len(cache.rows) == 7622, f"{len(cache.rows)}")
    check("backend_aislado_encuentra_sku_24928", "24928" in cache.index_sku)
    check("backend_aislado_indices_completos",
          len(cache.index_modelo) == 7622 and len(cache.index_sku) == 7622,
          f"modelo={len(cache.index_modelo)} sku={len(cache.index_sku)}")
    excel_reader.invalidate_cache(candidata_2)

    # 15. producción y ZK intactos
    return {"checks": checks, "fallos": fallos, "passed": not fallos}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--carpeta", default=None, help="Carpeta de las candidatas.")
    parser.add_argument("--solo-verificar", default=None,
                        help="No genera nada: verifica la candidata 2 indicada.")
    args = parser.parse_args()

    settings = get_settings()
    carpeta = Path(args.carpeta) if args.carpeta else settings.PROJECT_ROOT / "temp" / "migracion_cjckcl"
    candidata_1 = carpeta / CANDIDATA_1
    if not candidata_1.exists():
        print(f"No existe la candidata 1: {candidata_1}")
        return 1

    hash_prod_antes = integrity_service.compute_sha256(settings.EXCEL_PATH)
    hash_zk_antes = integrity_service.compute_sha256(settings.ZK_PATH)
    hash_c1_antes = integrity_service.compute_sha256(candidata_1)
    print(f"XLSM productivo : {hash_prod_antes}")
    print(f"ZK              : {hash_zk_antes}")
    print(f"Candidata 1     : {hash_c1_antes}")

    if args.solo_verificar:
        candidata_2 = Path(args.solo_verificar)
        detalle = {"pasos": ["(solo verificación)"]}
    else:
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        candidata_2 = carpeta / f"GTG_BIDATA_CJ_CK_CL_MIGRADO_VALIDACION_2_SIN_VINCULOS_{marca}.xlsm"
        with tempfile.TemporaryDirectory(prefix="candidata2_") as tmp:
            detalle = generar(candidata_1, candidata_2, Path(tmp))
        print(f"\nCandidata 2 generada: {candidata_2}")
        for paso in detalle["pasos"]:
            print(f"   {paso}")

    print("\n[VÍNCULOS EXTERNOS]")
    auditorias = {}
    for etiqueta, ruta in (("candidata 1", candidata_1), ("candidata 2", candidata_2)):
        lineas = els.audit(ruta).describe()
        auditorias[etiqueta] = lineas
        print(f"   {etiqueta}:")
        for linea in lineas:
            print(f"     {linea}")

    print("\n[VERIFICACIÓN]")
    resultado = verificar(candidata_1, candidata_2, settings)
    for nombre, ok in sorted(resultado["checks"].items()):
        print(f"   {'OK ' if ok else 'FAIL'}  {nombre}")
    for fallo in resultado["fallos"]:
        print(f"   !! {fallo}")

    hash_prod_despues = integrity_service.compute_sha256(settings.EXCEL_PATH)
    hash_zk_despues = integrity_service.compute_sha256(settings.ZK_PATH)
    hash_c1_despues = integrity_service.compute_sha256(candidata_1)
    hash_c2 = integrity_service.compute_sha256(candidata_2)
    intactos = (
        hash_prod_antes == hash_prod_despues
        and hash_zk_antes == hash_zk_despues
        and hash_c1_antes == hash_c1_despues
    )
    print(f"\nProducción/ZK/candidata 1 intactos: {intactos}")
    print(f"Candidata 2 SHA-256: {hash_c2}")
    print(f"Tamaño: {candidata_2.stat().st_size} bytes "
          f"(candidata 1: {candidata_1.stat().st_size})")

    reporte = {
        "operation_id": OPERATION_ID,
        "generado": datetime.now().isoformat(timespec="seconds"),
        "candidata_1": {"archivo": candidata_1.name, "sha256": hash_c1_despues,
                        "bytes": candidata_1.stat().st_size},
        "candidata_2": {"archivo": candidata_2.name, "sha256": hash_c2,
                        "bytes": candidata_2.stat().st_size},
        "generacion": detalle,
        "diferencias_vs_candidata_1": diferencias(candidata_1, candidata_2),
        "auditoria_de_vinculos": auditorias,
        "verificacion": resultado,
        "produccion_modificada": False,
        "hashes": {
            "xlsm_productivo_antes": hash_prod_antes, "xlsm_productivo_despues": hash_prod_despues,
            "zk_antes": hash_zk_antes, "zk_despues": hash_zk_despues,
            "candidata_1_antes": hash_c1_antes, "candidata_1_despues": hash_c1_despues,
        },
        "intactos": intactos,
    }
    destino_reporte = (
        Path(settings.REPORT_DIR) / "global_calculated_columns_migration" / OPERATION_ID
        / "candidata_2_sin_vinculos.json"
    )
    destino_reporte.parent.mkdir(parents=True, exist_ok=True)
    destino_reporte.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Reporte: {destino_reporte}")

    return 0 if (resultado["passed"] and intactos) else 1


if __name__ == "__main__":
    raise SystemExit(main())
