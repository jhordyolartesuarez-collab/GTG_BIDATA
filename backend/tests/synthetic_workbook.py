"""Constructor de libros BD_PRODUCTOS **sintéticos** para pruebas.

Por qué existe
--------------
Varias pruebas del escritor XML partían de una copia del XLSM productivo. Eso
las ató a un estado concreto del libro real, y el 2026-08-25 se rompieron: la
migración global CJ/CK/CL dejó el libro **sin una sola fórmula**, y sus
fixtures exigían encontrarlas (`assert refs, "el libro real debe tener celdas
con fórmula"`). La ausencia de fórmulas en CJ:CL no es un fallo: es el estado
productivo correcto desde esa fecha.

Una prueba del escritor no debe depender de qué contiene hoy producción. Este
módulo construye el libro que la prueba necesita, con la estructura que el
escritor exige y con las fórmulas y la cadena de cálculo que hagan falta.

Qué NO es
---------
No es un generador de libros productivos ni se usa fuera de las pruebas. Usa
`openpyxl.save()` sobre un archivo **nuevo**, nunca sobre el maestro: la
prohibición de `openpyxl.save()` aplica al XLSM productivo (ver CLAUDE.md), no
a crear un paquete desde cero en un directorio temporal.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import openpyxl
from openpyxl.worksheet.table import Table

SHEET_NAME = "BD_PRODUCTOS"
TABLE_NAME = "data"

CHAIN_PART = "xl/calcChain.xml"
CHAIN_CT = (
    '<Override PartName="/xl/calcChain.xml" ContentType='
    '"application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"/>'
)
CHAIN_REL = (
    '<Relationship Id="rIdCalcChainSintetico" Type='
    '"http://schemas.openxmlformats.org/officeDocument/2006/relationships/calcChain" '
    'Target="calcChain.xml"/>'
)

#: Grupo de fórmula compartida que se inyecta en AVANCE (CJ).
SHARED_SI = "900"


def headers() -> list[str]:
    """Los 90 encabezados A:CL en el orden real de la tabla `data`.

    El orden no es decorativo: `column_mapping` exige que Campo{n} y Valor{n}
    sean ADYACENTES, y varias pruebas escriben por letra de columna (M =
    Observaciones). `verificar_layout` comprueba las dos cosas.
    """
    cols = [
        "Modelo", "Sku", "Descripción Corta", "Marca", "CODIGO FAMILIA", "FAMILIA",
        "CODIGO SUB-FAMILIA", "SUB-FAMILIA", "L.NEGOCIO", "ORDEN",
        "Aplicación", "Recomendaciones", "Observaciones",
    ]
    for n in range(1, 32):
        cols += [f"Campo{n}", f"Valor{n}"]
    for n in range(1, 6):
        cols += [f"Carac{n}", f"Valor.{n}"]
    cols.append("Carac6")  # Carac6 no tiene Valor.6 (confirmado en auditoría)
    cols += ["Nº ORDEN", "AVANCE", "VIGENTE", "FT. WEB"]
    return cols


def verificar_layout() -> None:
    """Falla si el layout sintético deja de coincidir con el contrato real.

    Sin esto, un cambio en `column_mapping` dejaría las pruebas verdes contra
    un libro que ya no se parece al productivo -- exactamente el problema que
    este módulo viene a evitar, solo que al revés.
    """
    from app.utils.column_mapping import build_column_map

    cols = headers()
    assert len(cols) == 90, f"se esperaban 90 columnas, hay {len(cols)}"
    assert cols[12] == "Observaciones", "M debe ser Observaciones"
    cm = build_column_map(cols)
    assert cm.col("observaciones") == 13
    assert cm.col("norden") == 87
    assert cm.col("avance") == 88
    assert cm.col("vigente") == 89
    assert cm.col("ftweb") == 90


@dataclass(frozen=True)
class LibroSintetico:
    path: Path
    #: Fila (1-indexada, como en Excel) que las pruebas pueden editar. Tiene
    #: texto en Observaciones y fórmulas en CJ/CK/CL.
    fila: int
    modelo: str
    #: Fila cuya celda CJ es el MAESTRO del grupo de fórmula compartida.
    fila_maestra_compartida: int
    total_filas: int


def _fila(indice: int) -> dict:
    """Una fila de datos completa y coherente: nada vacío que no deba estarlo."""
    return {
        "Modelo": f"SINT-{indice:04d}",
        "Sku": f"{900000 + indice}",
        "Descripción Corta": f"PRODUCTO SINTETICO {indice}",
        "Marca": "MARCA",
        "CODIGO FAMILIA": "CF01",
        "FAMILIA": "PRUEBAS",
        "CODIGO SUB-FAMILIA": "CSF01",
        "SUB-FAMILIA": "PRUEBAS",
        "L.NEGOCIO": "MAQUINARIA",
        "ORDEN": str(indice),
        "Aplicación": f"Aplicación del producto {indice}.",
        "Recomendaciones": f"Recomendaciones del producto {indice}.",
        "Observaciones": f"Observaciones del producto {indice}.",
        "Campo1": "Color", "Valor1": "Rojo",
        "Campo2": "Material", "Valor2": "Acero",
        "Carac1": "Accesorios", "Valor.1": "Llave",
        "Carac2": "Medidas", "Valor.2": "10x10x10 cm",
        "Carac3": "Peso", "Valor.3": "2 kg",
        "Carac4": "Empaque", "Valor.4": "Caja",
        "Nº ORDEN": indice,
        "AVANCE": "COMPLETO",
        "VIGENTE": "VIGENTE",
        "FT. WEB": "SI",
    }


def _columna(indice: int) -> str:
    """1 -> A, 27 -> AA, 90 -> CL."""
    letras = ""
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def _inyectar_formulas(sheet_xml: str, filas: range, fila_maestra: int) -> str:
    """Convierte CJ/CK/CL en celdas CON fórmula, conservando el valor cacheado.

    CJ lleva un grupo de fórmula COMPARTIDA (un maestro con `ref` y el resto
    seguidoras con el mismo `si`) porque es la forma en que Excel guardaba de
    verdad esas columnas en el libro heredado, y hay una prueba dedicada a que
    el escritor nunca deje un grupo sin maestro.
    """
    primera, ultima = filas.start, filas.stop - 1

    def cuerpo_cj(fila: int) -> str:
        if fila == fila_maestra:
            return f'<f t="shared" ref="CJ{primera}:CJ{ultima}" si="{SHARED_SI}">IF(A{fila}="","","COMPLETO")</f>'
        return f'<f t="shared" si="{SHARED_SI}"/>'

    formulas = {
        "CJ": cuerpo_cj,
        "CK": lambda fila: f'<f>VLOOKUP(A{fila},TOTAL_ZK,9,FALSE)</f>',
        "CL": lambda fila: f'<f>IF(CJ{fila}="COMPLETO","SI","NO")</f>',
    }

    for fila in filas:
        for col, construir in formulas.items():
            ref = f"{col}{fila}"
            patron = re.compile(rf'(<c r="{ref}"[^>]*>)(.*?)(</c>)', re.DOTALL)
            match = patron.search(sheet_xml)
            if match is None:
                raise AssertionError(f"la celda {ref} no existe en la hoja sintética")
            # La fórmula va ANTES del <v> cacheado, que es el orden que exige
            # el esquema y el que produce Excel.
            sheet_xml = patron.sub(
                lambda m: m.group(1) + construir(fila) + m.group(2) + m.group(3),
                sheet_xml, count=1,
            )
    return sheet_xml


def _refs_con_formula(sheet_xml: str) -> list[str]:
    from app.utils import calc_chain

    return [ref for ref, body in calc_chain.iter_cells(sheet_xml) if re.search(r"<f[\s/>]", body)]


def construir(
    destino: Path, *, filas_de_datos: int = 20, fila_editable: int = 10, con_calcchain: bool = True,
) -> LibroSintetico:
    """Crea un `.xlsm` sintético con la estructura de BD_PRODUCTOS.

    `fila_editable` es 1-indexada como en Excel (la 1 es el encabezado), así
    que con 20 filas de datos el rango válido es 2..21.
    """
    verificar_layout()
    cols = headers()
    primera, ultima = 2, filas_de_datos + 1
    if not primera <= fila_editable <= ultima:
        raise ValueError(f"fila_editable {fila_editable} fuera de 2..{ultima}")
    # El maestro del grupo compartido va en la PRIMERA fila y la editable es
    # una seguidora: es el caso real (quitar CJ de una fila corriente elimina
    # una seguidora, nunca el maestro).
    fila_maestra = primera

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet(SHEET_NAME)
    ws.append(cols)
    for indice in range(1, filas_de_datos + 1):
        datos = _fila(indice)
        ws.append([datos.get(c, None) for c in cols])
    ws.add_table(Table(displayName=TABLE_NAME, ref=f"A1:{_columna(90)}{ultima}"))

    if destino.exists():
        destino.unlink()
    wb.save(destino)
    wb.close()

    # --- Fórmulas y cadena de cálculo, por corte de bytes -------------------
    with zipfile.ZipFile(destino) as z:
        partes = {i.filename: z.read(i.filename) for i in z.infolist()}
        orden = [i.filename for i in z.infolist()]

    hoja = "xl/worksheets/sheet1.xml"
    sheet_xml = _inyectar_formulas(partes[hoja].decode("utf-8"), range(primera, ultima + 1), fila_maestra)
    partes[hoja] = sheet_xml.encode("utf-8")

    if con_calcchain:
        refs = _refs_con_formula(sheet_xml)
        assert refs, "la hoja sintética debe tener celdas con fórmula"
        sheet_id = re.search(r'sheetId="(\d+)"', partes["xl/workbook.xml"].decode("utf-8")).group(1)
        partes[CHAIN_PART] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<calcChain xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            + f'<c r="{refs[0]}" i="{sheet_id}"/>'
            + "".join(f'<c r="{r}"/>' for r in refs[1:])
            + "</calcChain>"
        ).encode("utf-8")
        orden.append(CHAIN_PART)
        partes["[Content_Types].xml"] = (
            partes["[Content_Types].xml"].decode("utf-8").replace("</Types>", CHAIN_CT + "</Types>")
        ).encode("utf-8")
        partes["xl/_rels/workbook.xml.rels"] = (
            partes["xl/_rels/workbook.xml.rels"].decode("utf-8")
            .replace("</Relationships>", CHAIN_REL + "</Relationships>")
        ).encode("utf-8")

    destino.unlink()
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as out:
        for nombre in orden:
            out.writestr(nombre, partes[nombre])

    return LibroSintetico(
        path=destino,
        fila=fila_editable,
        modelo=_fila(fila_editable - 1)["Modelo"],
        fila_maestra_compartida=fila_maestra,
        total_filas=filas_de_datos,
    )
