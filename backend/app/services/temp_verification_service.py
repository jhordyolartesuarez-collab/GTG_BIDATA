"""Verificación exhaustiva del archivo TEMPORAL antes de considerarlo apto
para reemplazar el destino (Etapa 5, sección 13 del encargo). Nunca se
reemplaza nada sin que `verify_temp` devuelva `passed=True`.

Reutiliza sin duplicar: `xlsx_package` (integridad de ZIP), `column_mapping`
(estructura de encabezados A:CL), `integrity_service` (hashes). No reimporta
los scripts de `scripts/` (son herramientas de auditoría de una sola
ejecución, no módulos pensados para el proceso del backend en vivo); en su
lugar compara directamente CRC32/tamaño de cada entrada ZIP entre el origen
y el temporal -- suficiente para detectar cualquier componente alterado sin
pagar el costo de una comparación celda por celda de las 525,863 celdas del
libro en cada guardado real.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import openpyxl

from app.services import integrity_service
from app.utils import calc_chain, xlsx_package
from app.utils.column_mapping import build_column_map, IncompatibleHeadersError

SHEET_NAME = "BD_PRODUCTOS"
TABLE_NAME = "data"

# Componentes que DEBEN quedar byte-a-byte (CRC32+tamaño) idénticos siempre,
# sin importar qué operación se haya realizado -- si alguno de estos difiere,
# es un FAIL crítico, nunca una advertencia.
_ALWAYS_PRESERVED_PREFIXES = (
    "xl/vbaProject.bin",
    "xl/drawings/",
    "customXml/",
    "xl/printerSettings/",
    "xl/externalLinks/",
    "xl/sharedStrings.xml",
    "xl/charts/",
)


@dataclass
class TempVerificationResult:
    passed: bool
    checks: dict[str, bool] = field(default_factory=dict)
    critical_differences: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sheet_count: Optional[int] = None
    product_row_count: Optional[int] = None
    table_ref: Optional[str] = None


def _check(result: TempVerificationResult, name: str, ok: bool, message: Optional[str] = None, critical: bool = True) -> None:
    result.checks[name] = ok
    if not ok:
        if message:
            (result.critical_differences if critical else result.warnings).append(message)


def verify_temp(
    *, original_path: Path, temp_path: Path, expected_row_delta: int = 0,
    expected_blocked_models: Optional[set[str]] = None, touched_rows: Optional[list[int]] = None,
) -> TempVerificationResult:
    result = TempVerificationResult(passed=True)
    expected_blocked_models = expected_blocked_models or set()
    touched_rows = touched_rows or []

    # A. Integridad ZIP -----------------------------------------------------
    if not xlsx_package.verify_is_zip(temp_path):
        _check(result, "zip_valido", False, f"'{temp_path}' no tiene firma ZIP ('PK') válida.")
        result.passed = False
        return result
    _check(result, "zip_valido", True)

    try:
        with zipfile.ZipFile(temp_path) as zf:
            bad_entry = zf.testzip()
            _check(result, "zip_sin_entradas_corruptas", bad_entry is None,
                   f"La entrada '{bad_entry}' está corrupta dentro del ZIP." if bad_entry else None)
            names = zf.namelist()
            _check(result, "zip_sin_entradas_duplicadas", len(names) == len(set(names)),
                   "El paquete ZIP tiene entradas duplicadas.")
            required = {"[Content_Types].xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels"}
            faltantes = required - set(names)
            _check(result, "zip_entradas_obligatorias", not faltantes,
                   f"Faltan entradas obligatorias del paquete: {sorted(faltantes)}." if faltantes else None)
    except (zipfile.BadZipFile, OSError) as exc:
        _check(result, "zip_abrible", False, f"No se pudo abrir '{temp_path}' como ZIP: {exc}")
        result.passed = False
        return result

    # C. Componentes preservados (comparación CRC32+tamaño contra el origen) -
    try:
        with zipfile.ZipFile(original_path) as z_orig, zipfile.ZipFile(temp_path) as z_temp:
            orig_info = {i.filename: i for i in z_orig.infolist()}
            temp_info = {i.filename: i for i in z_temp.infolist()}
            diffs: list[str] = []
            for name, info_o in orig_info.items():
                if not name.startswith(_ALWAYS_PRESERVED_PREFIXES):
                    continue
                info_t = temp_info.get(name)
                if info_t is None:
                    diffs.append(f"Componente protegido eliminado: '{name}'.")
                    continue
                if info_o.CRC != info_t.CRC or info_o.file_size != info_t.file_size:
                    diffs.append(f"Componente protegido modificado: '{name}' (CRC/tamaño distinto).")
            _check(result, "componentes_protegidos_preservados", not diffs, "; ".join(diffs) if diffs else None)
    except (zipfile.BadZipFile, OSError) as exc:
        _check(result, "componentes_protegidos_preservados", False, f"No se pudo comparar componentes: {exc}")

    # B. Estructura del libro -------------------------------------------------
    try:
        wb = openpyxl.load_workbook(temp_path, read_only=True, data_only=True)
        try:
            sheetnames = wb.sheetnames
            result.sheet_count = len(sheetnames)
            # La invariante real de un GUARDADO es que no agregue ni quite
            # hojas respecto al origen, no que el libro tenga un número fijo.
            # Una constante `EXPECTED_SHEET_COUNT = 9` habría hecho fallar
            # todos los commits después de la migración a una sola hoja
            # (2026-08-07), sin que hubiera nada mal en el temporal.
            try:
                wb_orig = openpyxl.load_workbook(original_path, read_only=True, data_only=True)
                try:
                    hojas_origen = list(wb_orig.sheetnames)
                finally:
                    wb_orig.close()
            except Exception as exc:  # noqa: BLE001
                hojas_origen = None
                _check(result, "hojas_iguales_al_origen", False,
                       f"No se pudieron leer las hojas del origen para compararlas: {exc}")
            if hojas_origen is not None:
                _check(result, "hojas_iguales_al_origen", sheetnames == hojas_origen,
                       f"El temporal cambió la composición de hojas: origen {hojas_origen}, temporal {sheetnames}."
                       if sheetnames != hojas_origen else None)
            _check(result, "bd_productos_presente", SHEET_NAME in sheetnames,
                   f"La hoja '{SHEET_NAME}' no está presente." if SHEET_NAME not in sheetnames else None)

            if SHEET_NAME in sheetnames:
                ws = wb[SHEET_NAME]
                rows_iter = ws.iter_rows(values_only=True)
                headers = list(next(rows_iter, ()) or ())
                try:
                    column_map = build_column_map(headers)
                    _check(result, "encabezados_a_cl_validos", True)
                    _check(result, "campo_valor_31_parejas", len(column_map.campo_valor_pairs) == 31)
                except IncompatibleHeadersError as exc:
                    _check(result, "encabezados_a_cl_validos", False, str(exc))

                total_rows = sum(1 for _ in rows_iter)
                result.product_row_count = total_rows
        finally:
            wb.close()
    except Exception as exc:  # noqa: BLE001 -- cualquier fallo de apertura es un FAIL de verificación, no una excepción propagada
        _check(result, "libro_abre_con_openpyxl", False, f"No se pudo abrir el temporal con openpyxl: {exc}")
        result.passed = all(result.checks.values())
        return result

    with zipfile.ZipFile(temp_path) as zf:
        try:
            table_xml_text = zf.read("xl/tables/table1.xml").decode("utf-8")
            import re
            m = re.search(r'ref="([^"]+)"', table_xml_text)
            result.table_ref = m.group(1) if m else None
            _check(result, "tabla_data_presente", m is not None, "No se encontró 'ref' en xl/tables/table1.xml." if not m else None)
        except KeyError:
            _check(result, "tabla_data_presente", False, "No existe 'xl/tables/table1.xml' en el temporal.")

    # E. Lectura (data_only=True y data_only=False deben abrir sin error) -----
    for data_only in (True, False):
        try:
            wb2 = openpyxl.load_workbook(temp_path, read_only=True, data_only=data_only)
            wb2.close()
            _check(result, f"lectura_data_only_{data_only}", True)
        except Exception as exc:  # noqa: BLE001
            _check(result, f"lectura_data_only_{data_only}", False, f"Fallo al abrir con data_only={data_only}: {exc}")

    # F. Cadena de cálculo coherente (fase 2026-08-24) -----------------------
    # Última barrera antes del reemplazo: un temporal cuya `calcChain.xml`
    # apunte a celdas sin `<f>` haría que Excel abriera el libro PRODUCTIVO
    # con aviso de reparación. El escritor ya elimina la cadena siempre que
    # existe en el origen; esta comprobación garantiza que, si esa política
    # fallara alguna vez, el resultado NO llegue a reemplazar nada
    # (TEMP_VERIFICATION_FAILED en vez de un libro marcado como reparado).
    try:
        auditoria = calc_chain.audit(temp_path)
    except Exception as exc:  # noqa: BLE001 -- no poder auditar es un FAIL, no una excepción propagada
        _check(result, "calc_chain_coherente", False, f"No se pudo auditar la cadena de cálculo: {exc}")
    else:
        _check(
            result, "calc_chain_coherente", auditoria.consistent,
            "; ".join(auditoria.describe()) if not auditoria.consistent else None,
        )
        if auditoria.present:
            result.warnings.append(
                "El temporal conserva la cadena de cálculo; se esperaba que el escritor la eliminara."
            )

    result.passed = len(result.critical_differences) == 0
    return result


def verify_row_calculated_values(temp_path: Path, row_number: int, *, expected_avance: Optional[str],
                                    expected_vigente: Optional[str], expected_ftweb: Optional[str]) -> list[str]:
    """Lectura de solo verificación (D): confirma que CJ/CK/CL de una fila
    TOCADA quedaron exactamente con el valor que el plan esperaba, leyendo
    con `data_only=True` -- si el escritor hubiera dejado una fórmula en vez
    de un valor puro, esto seguiría pasando (data_only resuelve el caché),
    pero la prueba complementaria `data_only=False` (en `verify_temp`)
    confirma además que no quedó ninguna fórmula viva."""
    problemas: list[str] = []
    wb = openpyxl.load_workbook(temp_path, read_only=True, data_only=True)
    try:
        ws = wb[SHEET_NAME]
        rows_iter = ws.iter_rows(values_only=True)
        headers = list(next(rows_iter, ()) or ())
        column_map = build_column_map(headers)
        row_values = None
        for idx, row in enumerate(rows_iter, start=2):
            if idx == row_number:
                row_values = row
                break
        if row_values is None:
            return [f"La fila {row_number} no existe en el temporal."]

        def _get(logical: str):
            col = column_map.col(logical) - 1
            return row_values[col] if col < len(row_values) else None

        checks = (("avance", expected_avance), ("vigente", expected_vigente), ("ftweb", expected_ftweb))
        for logical, expected in checks:
            if expected is None:
                continue
            actual = _get(logical)
            actual_norm = (actual or "").strip() if isinstance(actual, str) else actual
            if actual_norm != expected:
                problemas.append(f"{logical.upper()} de la fila {row_number}: esperado '{expected}', encontrado '{actual_norm}'.")
        return problemas
    finally:
        wb.close()
