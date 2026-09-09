"""Auditoría de `xl/calcChain.xml` contra las hojas reales del paquete.

`calcChain.xml` es una CACHÉ del orden de cálculo, no datos: Excel la
reconstruye sola al abrir. Pero si una entrada apunta a una celda que ya no
tiene `<f>`, Excel muestra al abrir el libro «Registros quitados: Fórmula de
/xl/calcChain.xml parte» y lo marca como reparado -- que es exactamente lo que
ocurrió el 2026-08-24 (ver docs/CALCCHAIN_INCIDENT_20260824.md).

Este módulo es la comprobación que impide volver a producir esa salida. Se usa
en dos sitios: la verificación del temporal (antes de reemplazar nada) y el
diagnóstico de integridad. Es de SOLO LECTURA sobre el paquete.

Detalle del formato que hay que respetar para no dar falsos positivos:

  - El atributo `i` (índice de hoja) se HEREDA de la entrada anterior cuando se
    omite. Leer cada `<c>` de forma aislada produce una cadena mal interpretada.
  - `i` referencia el `sheetId` declarado en `xl/workbook.xml`, no la posición
    de la hoja.
  - Una celda autocontenida (`<c r="CJ4060" s="10"/>`) no tiene cuerpo. Una
    expresión que busque `...</c>` para delimitarla se traga la celda siguiente
    y la hace desaparecer del recuento (defecto real cometido y corregido al
    escribir esta auditoría).
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

CALCCHAIN_PART = "xl/calcChain.xml"

_ATTR = re.compile(r'([\w:]+)="([^"]*)"')
_CHAIN_ENTRY = re.compile(r"<c\b([^>]*)>")
_CELL_TAG = re.compile(r"<c\b([^>]*)>")
_HAS_FORMULA = re.compile(r"<f[\s/>]")
_SHEET = re.compile(r"<sheet\b([^>]*)>")
_RELATIONSHIP = re.compile(r"<Relationship\b([^>]*)>")


@dataclass
class CalcChainAudit:
    present: bool
    total_entries: int = 0
    valid_entries: int = 0
    #: (referencia, sheetId, motivo) por cada entrada que Excel descartaría.
    invalid_entries: list[tuple[str, Optional[str], str]] = field(default_factory=list)
    duplicated_entries: int = 0
    well_formed: bool = True
    #: Fórmulas presentes en las hojas que la cadena no lista. No es un error
    #: que Excel repare, pero sí una señal de cadena desactualizada.
    formulas_missing_from_chain: int = 0
    orphan_relationship: bool = False
    orphan_content_type: bool = False

    @property
    def consistent(self) -> bool:
        """`True` si el paquete puede abrirse en Excel sin aviso de reparación
        POR CAUSA de la cadena de cálculo. Un paquete sin `calcChain.xml` es
        consistente por definición: no hay caché que contradiga nada."""
        return (
            not self.invalid_entries
            and self.well_formed
            and not self.orphan_relationship
            and not self.orphan_content_type
        )

    def describe(self) -> list[str]:
        """Frases cortas para el manifiesto/verificación. Sin rutas."""
        if not self.present:
            return ["El paquete no contiene cadena de cálculo (Excel la regenera al abrir)."]
        lineas = [
            f"Cadena de cálculo: {self.total_entries} entradas, "
            f"{self.valid_entries} válidas, {len(self.invalid_entries)} obsoletas."
        ]
        for ref, hoja, motivo in self.invalid_entries[:20]:
            lineas.append(f"  entrada obsoleta {ref} (hoja {hoja}): {motivo}")
        if len(self.invalid_entries) > 20:
            lineas.append(f"  … y {len(self.invalid_entries) - 20} más.")
        if not self.well_formed:
            lineas.append("La cadena de cálculo no es XML bien formado.")
        if self.orphan_relationship:
            lineas.append("Existe una relación a la cadena de cálculo que ya no está en el paquete.")
        if self.orphan_content_type:
            lineas.append("Existe una declaración de tipo de contenido de una cadena de cálculo ausente.")
        return lineas


def _attrs(text: str) -> dict[str, str]:
    return dict(_ATTR.findall(text or ""))


def iter_cells(sheet_xml: str):
    """(referencia, cuerpo) de cada `<c>` de una hoja, tratando correctamente
    las celdas autocontenidas."""
    for m in _CELL_TAG.finditer(sheet_xml):
        raw = m.group(1)
        ref = _attrs(raw).get("r")
        if not ref:
            continue
        if raw.rstrip().endswith("/"):
            yield ref, ""
        else:
            fin = sheet_xml.find("</c>", m.end())
            yield ref, (sheet_xml[m.end():fin] if fin != -1 else "")


def _sheet_parts(zf: zipfile.ZipFile) -> dict[str, str]:
    """sheetId -> nombre de la parte de la hoja, resuelto por relación."""
    rels = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    rid_to_target: dict[str, str] = {}
    for m in _RELATIONSHIP.finditer(rels):
        a = _attrs(m.group(1))
        if "Id" not in a:
            continue
        # Un Target de OPC puede venir relativo ("worksheets/sheet1.xml") o
        # ABSOLUTO ("/xl/worksheets/sheet1.xml"). La forma absoluta la escribe
        # openpyxl y es igual de válida. Antes se quitaba la barra inicial pero
        # se anteponía "xl/" de todas formas, produciendo
        # "xl/xl/worksheets/sheet1.xml": ninguna entrada de la cadena resolvía
        # y la auditoría marcaba las 60 como HOJA_NO_PRESENTE_EN_EL_PAQUETE.
        # No era un agujero de seguridad -- `consistent=False` hace que
        # temp_verification rechace el reemplazo, que es el lado seguro del
        # error -- pero sí un falso negativo que habría bloqueado un guardado
        # legítimo. El libro productivo usa la forma relativa, así que el
        # defecto solo aflora con paquetes de otras herramientas.
        target = a.get("Target", "").lstrip("/")
        rid_to_target[a["Id"]] = target if target.startswith("xl/") else "xl/" + target

    wb = zf.read("xl/workbook.xml").decode("utf-8")
    resultado: dict[str, str] = {}
    for m in _SHEET.finditer(wb):
        a = _attrs(m.group(1))
        rid = a.get("r:id")
        if a.get("sheetId") and rid:
            resultado[a["sheetId"]] = rid_to_target.get(rid, "")
    return resultado


def audit(path: Path) -> CalcChainAudit:
    """Valida cada entrada de la cadena contra la hoja a la que apunta."""
    with zipfile.ZipFile(path) as zf:
        nombres = set(zf.namelist())
        rels = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        content_types = zf.read("[Content_Types].xml").decode("utf-8")

        rel_huerfana = CALCCHAIN_PART not in nombres and "calcChain" in rels
        ct_huerfano = CALCCHAIN_PART not in nombres and "calcChain" in content_types

        if CALCCHAIN_PART not in nombres:
            return CalcChainAudit(
                present=False, orphan_relationship=rel_huerfana, orphan_content_type=ct_huerfano,
            )

        raw = zf.read(CALCCHAIN_PART).decode("utf-8")
        partes_por_sheetid = _sheet_parts(zf)
        formulas: dict[str, set[str]] = {}
        celdas: dict[str, set[str]] = {}
        for parte in set(partes_por_sheetid.values()):
            if not parte or parte not in nombres:
                continue
            sheet_xml = zf.read(parte).decode("utf-8")
            f, c = set(), set()
            for ref, body in iter_cells(sheet_xml):
                c.add(ref)
                if _HAS_FORMULA.search(body):
                    f.add(ref)
            formulas[parte], celdas[parte] = f, c

    resultado = CalcChainAudit(present=True)
    resultado.well_formed = raw.rstrip().endswith("</calcChain>")

    vistas: set[tuple[Optional[str], str]] = set()
    en_cadena: dict[str, set[str]] = {}
    i_actual: Optional[str] = None
    for m in _CHAIN_ENTRY.finditer(raw):
        a = _attrs(m.group(1))
        ref = a.get("r")
        if not ref:
            continue
        if "i" in a:
            i_actual = a["i"]  # se hereda hacia adelante mientras no se redefina
        resultado.total_entries += 1

        clave = (i_actual, ref)
        if clave in vistas:
            resultado.duplicated_entries += 1
        vistas.add(clave)

        parte = partes_por_sheetid.get(i_actual or "")
        if parte is None:
            resultado.invalid_entries.append((ref, i_actual, "INDICE_DE_HOJA_INEXISTENTE"))
            continue
        if parte not in formulas:
            resultado.invalid_entries.append((ref, i_actual, "HOJA_NO_PRESENTE_EN_EL_PAQUETE"))
            continue
        if ref not in celdas[parte]:
            resultado.invalid_entries.append((ref, i_actual, "CELDA_INEXISTENTE"))
            continue
        if ref not in formulas[parte]:
            resultado.invalid_entries.append((ref, i_actual, "CELDA_SIN_FORMULA"))
            continue
        resultado.valid_entries += 1
        en_cadena.setdefault(parte, set()).add(ref)

    resultado.formulas_missing_from_chain = sum(
        len(f - en_cadena.get(parte, set())) for parte, f in formulas.items()
    )
    return resultado
