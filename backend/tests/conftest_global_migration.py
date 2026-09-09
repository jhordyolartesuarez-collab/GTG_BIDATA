"""Constructor de libros XLSM sintéticos para las pruebas de la migración
global de CJ/CK/CL.

Se construye el paquete a mano (zipfile + XML de texto) en vez de con openpyxl
porque las pruebas necesitan exactamente lo que openpyxl NO sabe escribir y es
justo lo que la migración tiene que resolver: fórmulas COMPARTIDAS con maestra
y seguidoras, celdas ausentes, `calcChain.xml`, y un `vbaProject.bin` que debe
salir intacto.

El orden de los 90 encabezados es el REAL de BD_PRODUCTOS (volcado del libro
productivo el 2026-08-24), no uno inventado: si la migración dependiera por
accidente de una posición fija, la fixture no lo ocultaría.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import openpyxl

HEADERS: list[str] = (
    ["Modelo", "Sku", "Descripción Corta", "Marca", "CODIGO FAMILIA", "FAMILIA",
     "CODIGO SUB-FAMILIA", "SUB-FAMILIA", "L.NEGOCIO", "ORDEN", "Aplicación",
     "Recomendaciones", "Observaciones"]
    + [h for n in range(1, 32) for h in (f"Campo{n}", f"Valor{n}")]
    + [h for n in range(1, 6) for h in (f"Carac{n}", f"Valor.{n}")]
    + ["Carac6", "Nº ORDEN", "AVANCE", "VIGENTE", "FT. WEB"]
)
assert len(HEADERS) == 90, len(HEADERS)

CALCCHAIN_PART = "xl/calcChain.xml"
_CT_CALCCHAIN = (
    '<Override PartName="/xl/calcChain.xml" ContentType='
    '"application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"/>'
)
_REL_CALCCHAIN = (
    '<Relationship Id="rIdChain" Type="http://schemas.openxmlformats.org/'
    'officeDocument/2006/relationships/calcChain" Target="calcChain.xml"/>'
)


def col_letter(index: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(index)


def col_of(header: str) -> int:
    return HEADERS.index(header) + 1


@dataclass
class FilaSintetica:
    """Una fila de producto de la fixture.

    `avance`/`vigente`/`ftweb` describen CÓMO está la celda hoy, no su valor de
    negocio: `("formula", texto, cache)`, `("shared_master", si, ref, texto,
    cache)`, `("shared_follower", si, cache)`, `("valor", texto)`, `("vacia",)`
    o `("ausente",)`.
    """

    modelo: str
    sku: str
    l_negocio: str = "AUTOPARTES"
    aplicacion: Optional[str] = "aplicación"
    recomendaciones: Optional[str] = "recomendación"
    observaciones: Optional[str] = "observación"
    campos: dict[int, tuple[Optional[str], Optional[str]]] = field(
        default_factory=lambda: {1: ("Campo uno", "Valor uno")}
    )
    caracs: dict[int, Optional[str]] = field(
        default_factory=lambda: {1: "accesorios", 2: "medidas", 3: "peso", 4: "empaque"}
    )
    n_orden: int = 1
    avance: tuple = ("vacia",)
    vigente: tuple = ("valor", "VIGENTE")
    ftweb: tuple = ("valor", "SI")


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _celda_texto(ref: str, valor: Optional[str]) -> str:
    if valor is None or str(valor).strip() == "":
        return f'<c r="{ref}" s="10"/>'
    return f'<c r="{ref}" s="10" t="inlineStr"><is><t xml:space="preserve">{_esc(str(valor))}</t></is></c>'


def _celda_calculada(ref: str, spec: tuple) -> Optional[str]:
    tipo = spec[0]
    if tipo == "ausente":
        return None
    if tipo == "vacia":
        return f'<c r="{ref}" s="10"/>'
    if tipo == "valor":
        return _celda_texto(ref, spec[1])
    if tipo == "formula":
        _, texto, cache = spec
        v = f"<v>{_esc(cache)}</v>" if cache is not None else ""
        return f'<c r="{ref}" s="10" t="str"><f>{_esc(texto)}</f>{v}</c>'
    if tipo == "shared_master":
        _, si, rango, texto, cache = spec
        v = f"<v>{_esc(cache)}</v>" if cache is not None else ""
        return (f'<c r="{ref}" s="10" t="str">'
                f'<f t="shared" ref="{rango}" si="{si}">{_esc(texto)}</f>{v}</c>')
    if tipo == "shared_follower":
        _, si, cache = spec
        v = f"<v>{_esc(cache)}</v>" if cache is not None else "<v/>"
        return f'<c r="{ref}" s="10" t="str"><f t="shared" si="{si}"/>{v}</c>'
    raise ValueError(f"tipo de celda desconocido: {tipo}")


def _fila_xml(numero: int, fila: FilaSintetica) -> str:
    celdas: list[str] = []
    simples = {
        "Modelo": fila.modelo, "Sku": fila.sku, "L.NEGOCIO": fila.l_negocio,
        "Aplicación": fila.aplicacion, "Recomendaciones": fila.recomendaciones,
        "Observaciones": fila.observaciones, "Descripción Corta": f"desc {fila.modelo}",
        "Marca": "MARCA", "CODIGO FAMILIA": "CF", "FAMILIA": "FAM",
        "CODIGO SUB-FAMILIA": "CSF", "SUB-FAMILIA": "SUBFAM", "ORDEN": "1",
    }
    for header, valor in simples.items():
        celdas.append((col_of(header), _celda_texto(f"{col_letter(col_of(header))}{numero}", valor)))
    for n, (campo, valor) in fila.campos.items():
        celdas.append((col_of(f"Campo{n}"), _celda_texto(f"{col_letter(col_of(f'Campo{n}'))}{numero}", campo)))
        celdas.append((col_of(f"Valor{n}"), _celda_texto(f"{col_letter(col_of(f'Valor{n}'))}{numero}", valor)))
    for n, valor in fila.caracs.items():
        celdas.append((col_of(f"Valor.{n}"), _celda_texto(f"{col_letter(col_of(f'Valor.{n}'))}{numero}", valor)))
    celdas.append((col_of("Nº ORDEN"),
                    f'<c r="{col_letter(col_of("Nº ORDEN"))}{numero}" s="10"><v>{fila.n_orden}</v></c>'))
    for header, spec in (("AVANCE", fila.avance), ("VIGENTE", fila.vigente), ("FT. WEB", fila.ftweb)):
        xml = _celda_calculada(f"{col_letter(col_of(header))}{numero}", spec)
        if xml is not None:
            celdas.append((col_of(header), xml))

    celdas.sort(key=lambda item: item[0])
    cuerpo = "".join(c for _, c in celdas)
    return (f'<row r="{numero}" spans="1:90" s="10" customFormat="1" ht="25.5" '
            f'customHeight="1">{cuerpo}</row>')


def build_xlsm(path: Path, filas: list[FilaSintetica], *, con_calcchain: bool = True,
                con_vba: bool = True) -> Path:
    """Escribe un .xlsm sintético completo y coherente en `path`."""
    ultima = len(filas) + 1
    encabezado = "".join(
        _celda_texto(f"{col_letter(i)}1", h) for i, h in enumerate(HEADERS, start=1)
    )
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:CO{ultima}"/><sheetData>'
        f'<row r="1" spans="1:90" s="5" customFormat="1">{encabezado}</row>'
        + "".join(_fila_xml(i, f) for i, f in enumerate(filas, start=2))
        + "</sheetData></worksheet>"
    )

    partes: dict[str, bytes] = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.ms-excel.sheet.macroEnabled.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/tables/table1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            + (_CT_CALCCHAIN if con_calcchain else "")
            + "</Types>"
        ).encode("utf-8"),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ).encode("utf-8"),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="BD_PRODUCTOS" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ).encode("utf-8"),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/vbaProject" Target="vbaProject.bin"/>'
            + (_REL_CALCCHAIN if con_calcchain else "")
            + "</Relationships>"
        ).encode("utf-8"),
        "xl/worksheets/sheet1.xml": sheet.encode("utf-8"),
        "xl/worksheets/_rels/sheet1.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdT1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/table" Target="../tables/table1.xml"/>'
            "</Relationships>"
        ).encode("utf-8"),
        "xl/tables/table1.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            f'<table xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" id="1" '
            f'name="data" displayName="data" ref="A1:CL{ultima}" totalsRowShown="0">'
            f'<tableColumns count="90">'
            + "".join(f'<tableColumn id="{i}" name="{_esc(h)}"/>' for i, h in enumerate(HEADERS, start=1))
            + "</tableColumns></table>"
        ).encode("utf-8"),
        "xl/styles.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>'
        ).encode("utf-8"),
    }
    if con_vba:
        partes["xl/vbaProject.bin"] = b"\x00PROYECTO VBA SINTETICO - DEBE SALIR INTACTO\x00" * 8
    if con_calcchain:
        con_formula = [
            f'<c r="{col_letter(col_of(h))}{i}"/>'
            for i, fila in enumerate(filas, start=2)
            for h, spec in (("AVANCE", fila.avance), ("VIGENTE", fila.vigente), ("FT. WEB", fila.ftweb))
            if spec[0] in ("formula", "shared_master", "shared_follower")
        ]
        cuerpo = "".join(con_formula) or '<c r="A2"/>'
        cuerpo = cuerpo.replace('<c ', '<c i="1" ', 1)
        partes[CALCCHAIN_PART] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            '<calcChain xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            + cuerpo + "</calcChain>"
        ).encode("utf-8")

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in partes.items():
            z.writestr(nombre, datos)
    return path


def build_zk(path: Path, entradas: list[tuple[str, str]]) -> Path:
    """ZK_ORDENAMIENTO sintético: hoja TOTAL_ZK con CODIGO..ESTADO (col. 9)."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("TOTAL_ZK")
    ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA",
                "ORDEN", "ESTADO"])
    for codigo, estado in entradas:
        ws.append([codigo, "", "", "", "", "", "", 1, estado])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    wb.close()
    return path
