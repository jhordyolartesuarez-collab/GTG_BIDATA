"""Migración del XLSM a UNA SOLA hoja: BD_PRODUCTOS.

Arquitectura objetivo final ya documentada (CLAUDE.md, docs/ARQUITECTURA_PROPUESTA.md
sección 21): las otras ocho hojas tienen equivalente en GTG.BIDATA y dejan de
vivir dentro del Excel.

Mismo principio de preservación binaria del escritor quirúrgico de la Etapa 4:
NUNCA se reconstruye el paquete ni se usa `openpyxl.save()`. Se reutiliza
`xlsx_package.build_package_with_replacements`, que copia cada entrada ZIP byte
a byte salvo las que se sustituyen o se omiten explícitamente. Así
`vbaProject.bin`, `sharedStrings.xml`, `styles.xml`, los vínculos externos,
`customXml` y la tabla `data` llegan intactos al resultado.

Qué se elimina se DEDUCE del paquete (recorriendo las relaciones reales de cada
hoja), nunca de una lista fija de nombres de parte: si el libro cambia de
estructura, la migración se adapta o falla explícitamente, jamás borra a ciegas.

No ejecuta macros, no usa COM, no convierte a XLSX: el resultado sigue siendo
un .xlsm con su `vbaProject.bin`.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from app.utils import xlsx_package

SHEET_TO_KEEP = "BD_PRODUCTOS"
SHEETS_TO_REMOVE = (
    "Hoja1", "FILTRO_PK", "LOG_GESTION", "AUX_DASHBOARD",
    "RESUMEN_DASH", "DASHBOARD", "INSTRUCCIONES_DASH", "COMPLETITUD",
)

_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


class SheetMigrationError(RuntimeError):
    """Error de dominio de la migración. Mensaje en español."""


@dataclass
class SheetInfo:
    name: str
    sheet_id: str
    rel_id: str
    part: str
    code_name: str | None


@dataclass
class MigrationAudit:
    sheets: list[SheetInfo]
    parts_to_remove: set[str] = field(default_factory=set)
    rel_ids_to_remove: set[str] = field(default_factory=set)
    defined_names_to_remove: list[str] = field(default_factory=list)
    cross_sheet_references_into_kept: dict[str, int] = field(default_factory=dict)
    vba_document_modules: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _abs_part(base_part: str, target: str) -> str:
    """Resuelve un Target de relación (relativo a la carpeta de `base_part`)
    a un nombre de entrada del ZIP, sin barra inicial."""
    if target.startswith("/"):
        return target.lstrip("/")
    base_dir = base_part.rsplit("/", 1)[0]
    partes = base_dir.split("/") if base_dir else []
    for pieza in target.split("/"):
        if pieza == "..":
            if partes:
                partes.pop()
        elif pieza not in ("", "."):
            partes.append(pieza)
    return "/".join(partes)


def _rels_part_for(part: str) -> str:
    carpeta, nombre = part.rsplit("/", 1)
    return f"{carpeta}/_rels/{nombre}.rels"


def _parse_rels(zf: zipfile.ZipFile, rels_part: str) -> list[tuple[str, str, str]]:
    """[(Id, Type, Target)] -- se parsea con expresión regular a propósito: el
    .rels es un XML plano y así no se depende del orden de atributos ni se
    reserializa nada (esta función solo LEE)."""
    if rels_part not in zf.namelist():
        return []
    texto = zf.read(rels_part).decode("utf-8")
    salida = []
    for m in re.finditer(r"<Relationship\b([^>]*)/?>", texto):
        attrs = m.group(1)
        rid = re.search(r'Id="([^"]+)"', attrs)
        tipo = re.search(r'Type="([^"]+)"', attrs)
        target = re.search(r'Target="([^"]+)"', attrs)
        if rid and tipo and target:
            salida.append((rid.group(1), tipo.group(1), target.group(1)))
    return salida


def audit(source_path: Path) -> MigrationAudit:
    """Auditoría de SOLO LECTURA: qué hojas hay, qué partes dependen de las que
    se eliminarían y qué impediría hacerlo. No modifica nada."""
    with zipfile.ZipFile(source_path) as zf:
        nombres = set(zf.namelist())
        wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
        wb_rels = _parse_rels(zf, "xl/_rels/workbook.xml.rels")
        rel_target = {rid: tgt for rid, _tipo, tgt in wb_rels}

        sheets: list[SheetInfo] = []
        for m in re.finditer(r"<sheet\b([^>]*)/?>", wb_xml):
            attrs = m.group(1)
            nombre = re.search(r'name="([^"]*)"', attrs)
            sid = re.search(r'sheetId="([^"]*)"', attrs)
            rid = re.search(r'r:id="([^"]*)"', attrs)
            if not (nombre and sid and rid):
                continue
            part = _abs_part("xl/workbook.xml", rel_target.get(rid.group(1), ""))
            code_name = None
            if part in nombres:
                cabecera = zf.read(part)[:2048].decode("utf-8", errors="replace")
                cm = re.search(r'<sheetPr[^>]*codeName="([^"]+)"', cabecera)
                code_name = cm.group(1) if cm else None
            sheets.append(SheetInfo(nombre.group(1), sid.group(1), rid.group(1), part, code_name))

        resultado = MigrationAudit(sheets=sheets)
        nombres_libro = {s.name for s in sheets}

        if SHEET_TO_KEEP not in nombres_libro:
            resultado.blockers.append(
                f"El libro no contiene la hoja '{SHEET_TO_KEEP}': la migración no puede continuar."
            )
            return resultado

        faltantes = [n for n in SHEETS_TO_REMOVE if n not in nombres_libro]
        if faltantes:
            resultado.warnings.append(
                f"Hojas previstas para eliminación que ya no existen (se ignoran): {faltantes}."
            )
        sobrantes = nombres_libro - {SHEET_TO_KEEP} - set(SHEETS_TO_REMOVE)
        if sobrantes:
            resultado.blockers.append(
                f"El libro contiene hojas no previstas por esta migración: {sorted(sobrantes)}. "
                "No se elimina ninguna hoja que no esté autorizada explícitamente."
            )

        a_eliminar = [s for s in sheets if s.name in SHEETS_TO_REMOVE]
        conservada = next(s for s in sheets if s.name == SHEET_TO_KEEP)

        # Partes que dependen EXCLUSIVAMENTE de las hojas eliminadas, deducidas
        # recorriendo las relaciones reales (tablas, dibujos, gráficos,
        # printerSettings), nunca por una lista fija de nombres de archivo.
        def recolectar(part: str, acumulador: set[str]) -> None:
            acumulador.add(part)
            rels_part = _rels_part_for(part)
            if rels_part in nombres:
                acumulador.add(rels_part)
                for _rid, _tipo, target in _parse_rels(zf, rels_part):
                    if target.startswith(("http://", "https://", "mailto:", "file:")):
                        continue
                    hijo = _abs_part(part, target)
                    if hijo in nombres and hijo not in acumulador:
                        recolectar(hijo, acumulador)

        eliminables: set[str] = set()
        for s in a_eliminar:
            recolectar(s.part, eliminables)
            resultado.rel_ids_to_remove.add(s.rel_id)

        conservables: set[str] = set()
        recolectar(conservada.part, conservables)
        compartidas = eliminables & conservables
        if compartidas:
            resultado.blockers.append(
                f"Estas partes son usadas a la vez por {SHEET_TO_KEEP} y por hojas a eliminar: "
                f"{sorted(compartidas)}. Eliminarlas afectaría a BD_PRODUCTOS."
            )
        resultado.parts_to_remove = eliminables - conservables

        # calcChain: se elimina completo. Contiene entradas de TODAS las hojas y
        # no puede filtrarse con seguridad (el atributo `i` se hereda de la
        # entrada anterior cuando se omite). Excel lo reconstruye al abrir; ya
        # está confirmado benigno en docs/XML_WRITER_PROTOTYPE.md sección 14.
        if "xl/calcChain.xml" in nombres:
            resultado.parts_to_remove.add("xl/calcChain.xml")
            for rid, tipo, _t in wb_rels:
                if tipo.endswith("/calcChain"):
                    resultado.rel_ids_to_remove.add(rid)

        # ¿La hoja conservada depende de alguna de las eliminadas?
        sheet_xml = zf.read(conservada.part).decode("utf-8", errors="replace")
        formulas = re.findall(r"<f[^>]*>(.*?)</f>", sheet_xml, re.S)
        for s in a_eliminar:
            patron = re.compile(r"(?<![A-Za-z0-9_])'?" + re.escape(s.name) + r"'?!")
            n = sum(1 for f in formulas if patron.search(f))
            if n:
                resultado.cross_sheet_references_into_kept[s.name] = n
        if resultado.cross_sheet_references_into_kept:
            resultado.blockers.append(
                f"{SHEET_TO_KEEP} tiene fórmulas que referencian hojas a eliminar: "
                f"{resultado.cross_sheet_references_into_kept}. Se detiene la migración."
            )

        # Nombres definidos ligados por índice a una hoja eliminada.
        indices_eliminados = {i for i, s in enumerate(sheets) if s.name in SHEETS_TO_REMOVE}
        for m in re.finditer(r"<definedName\b([^>]*)>(.*?)</definedName>", wb_xml, re.S):
            attrs, valor = m.group(1), m.group(2)
            nombre_dn = re.search(r'name="([^"]+)"', attrs)
            local = re.search(r'localSheetId="(\d+)"', attrs)
            if local and int(local.group(1)) in indices_eliminados:
                resultado.defined_names_to_remove.append(f"{nombre_dn.group(1) if nombre_dn else '?'} -> {valor}")
            elif not local:
                for s in a_eliminar:
                    # Solo cuenta como dependencia si apunta a la hoja LOCAL; un
                    # `[1]Hoja1!...` apunta a un libro externo, no a esta hoja.
                    if re.search(r"(?<!\])(?<![A-Za-z0-9_])'?" + re.escape(s.name) + r"'?!", valor):
                        resultado.warnings.append(
                            f"Nombre definido global '{nombre_dn.group(1) if nombre_dn else '?'}' "
                            f"referencia la hoja eliminada {s.name}: {valor}"
                        )

        # Módulos de documento del proyecto VBA (información para el operador:
        # este servicio NUNCA modifica vbaProject.bin).
        if "xl/vbaProject.bin" in nombres:
            crudo = zf.read("xl/vbaProject.bin").decode("utf-16-le", errors="ignore")
            resultado.vba_document_modules = sorted(
                {c for c in re.findall(r"[A-Za-z_\xc0-\xff][A-Za-z0-9_\xc0-\xff]{2,40}", crudo)
                 if re.fullmatch(r"Hoja\d+|ThisWorkbook", c) or c in nombres_libro}
            )

    return resultado


def _rewrite_workbook_xml(wb_xml: str, audit_result: MigrationAudit) -> str:
    a_eliminar = {s.name for s in audit_result.sheets if s.name in SHEETS_TO_REMOVE}
    indices_eliminados = {i for i, s in enumerate(audit_result.sheets) if s.name in a_eliminar}

    def quitar_sheet(m: re.Match) -> str:
        nombre = re.search(r'name="([^"]*)"', m.group(0))
        return "" if nombre and nombre.group(1) in a_eliminar else m.group(0)

    salida = re.sub(r"<sheet\b[^>]*/>", quitar_sheet, wb_xml)

    def quitar_dn(m: re.Match) -> str:
        local = re.search(r'localSheetId="(\d+)"', m.group(0))
        return "" if local and int(local.group(1)) in indices_eliminados else m.group(0)

    salida = re.sub(r"<definedName\b[^>]*>.*?</definedName>", quitar_dn, salida, flags=re.S)
    salida = re.sub(r"<definedNames>\s*</definedNames>", "", salida)

    # `localSheetId` es el ÍNDICE de la hoja en <sheets>: al quedar una sola,
    # cualquier nombre definido local que sobreviva debe apuntar al índice 0.
    salida = re.sub(r'(<definedName\b[^>]*?)localSheetId="\d+"', r'\1localSheetId="0"', salida)
    return salida


def _rewrite_workbook_rels(rels_xml: str, rel_ids: set[str]) -> str:
    def quitar(m: re.Match) -> str:
        rid = re.search(r'Id="([^"]+)"', m.group(0))
        return "" if rid and rid.group(1) in rel_ids else m.group(0)

    return re.sub(r"<Relationship\b[^>]*/>", quitar, rels_xml)


def _rewrite_content_types(ct_xml: str, partes: set[str]) -> str:
    objetivo = {"/" + p for p in partes}

    def quitar(m: re.Match) -> str:
        pn = re.search(r'PartName="([^"]+)"', m.group(0))
        return "" if pn and pn.group(1) in objetivo else m.group(0)

    return re.sub(r"<Override\b[^>]*/>", quitar, ct_xml)


def _rewrite_app_xml(app_xml: str) -> str:
    """Deja `TitlesOfParts` con la única hoja que queda. Excel regenera esta
    parte, pero se actualiza igual para no dejar el paquete auto-contradictorio."""
    nuevo_titulos = (
        '<TitlesOfParts><vt:vector size="1" baseType="lpstr">'
        f"<vt:lpstr>{SHEET_TO_KEEP}</vt:lpstr>"
        "</vt:vector></TitlesOfParts>"
    )
    app_xml = re.sub(r"<TitlesOfParts>.*?</TitlesOfParts>", lambda _m: nuevo_titulos, app_xml, flags=re.S)
    # El contador de "Hojas de cálculo" dentro de HeadingPairs debe coincidir.
    return re.sub(
        r"<vt:i4>\d+</vt:i4>(</vt:variant></vt:vector></HeadingPairs>)",
        lambda m: "<vt:i4>1</vt:i4>" + m.group(1),
        app_xml,
    )


def migrate_to_single_sheet(
    source_path: Path, output_path: Path, *, remove_vba: bool = False,
    heal_shared_formulas: bool = False,
) -> MigrationAudit:
    """Escribe en `output_path` una copia de `source_path` que conserva
    exclusivamente la hoja BD_PRODUCTOS. `source_path` nunca se modifica.

    `remove_vba` elimina además el proyecto VBA completo. Es OPCIONAL y viene
    apagado a propósito: quitar el VBA es una decisión de negocio, no un
    detalle técnico de esta migración.

    Por qué existe la opción (verificado abriendo el resultado en Excel el
    2026-08-07, no supuesto): `vbaProject.bin` contiene un módulo de documento
    por cada hoja del libro original. Al quedar una sola hoja, ocho de esos
    módulos se quedan sin hoja anfitriona y Excel pide REPARAR el archivo al
    abrirlo -- la reparación devuelve los datos completos, pero descarta el
    proyecto VBA de todos modos. Como las dos únicas macros con código
    (`FiltrarMasivo`, `FiltrarMasivoExacto`) operan sobre `FILTRO_PK`, que deja
    de existir, quedan en código muerto: quitarlas de forma controlada es
    preferible a que Excel las descarte mediante una reparación.

    El resultado sigue siendo un .xlsm: el content type del libro se mantiene
    en `macroEnabled.main+xml`. Un libro habilitado para macros SIN macros es
    perfectamente válido; nunca se convierte a .xlsx.
    """
    if source_path.resolve() == output_path.resolve():
        raise SheetMigrationError("El destino de la migración no puede ser el archivo de origen.")

    resultado = audit(source_path)
    if resultado.blockers:
        raise SheetMigrationError(
            "La migración está bloqueada por la auditoría de dependencias:\n- " + "\n- ".join(resultado.blockers)
        )

    with zipfile.ZipFile(source_path) as zf:
        nombres = set(zf.namelist())
        wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
        rels_xml = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        ct_xml = zf.read("[Content_Types].xml").decode("utf-8")
        app_xml = zf.read("docProps/app.xml").decode("utf-8") if "docProps/app.xml" in nombres else None
        if remove_vba:
            for rid, tipo, _t in _parse_rels(zf, "xl/_rels/workbook.xml.rels"):
                if tipo.endswith("/vbaProject"):
                    resultado.rel_ids_to_remove.add(rid)
            resultado.parts_to_remove |= {n for n in nombres if n.startswith("xl/vbaProject")}
            # `codeName="ThisWorkbook"` sólo tiene sentido con proyecto VBA.
            wb_xml = re.sub(r'\s*codeName="ThisWorkbook"', "", wb_xml)

    if heal_shared_formulas:
        # Opción explícita y apagada por defecto: sanea los grupos de fórmula
        # compartida que un guardado ANTERIOR dejó sin celda maestra. Sin esto,
        # Excel pide reparar el libro al abrirlo y descarta esas fórmulas por
        # su cuenta. No altera ningún valor visible. Ver
        # `xlsm_xml_writer.heal_orphan_shared_formulas`.
        from app.services import xlsm_xml_writer
        from app.utils import shared_strings

        conservada = next(s for s in resultado.sheets if s.name == SHEET_TO_KEEP)
        tabla = shared_strings.parse_shared_strings(source_path)
        with zipfile.ZipFile(source_path) as zf:
            hoja_xml = zf.read(conservada.part).decode("utf-8")
        hoja_xml, saneadas = xlsm_xml_writer.heal_orphan_shared_formulas(hoja_xml, tabla)
        if saneadas:
            resultado.warnings.append(
                f"Se sanearon {saneadas} celdas seguidoras de fórmula compartida que habían quedado "
                f"sin celda maestra (su valor cacheado se conserva tal cual)."
            )
            replacements_extra = {conservada.part: hoja_xml.encode("utf-8")}
        else:
            replacements_extra = {}
    else:
        replacements_extra = {}

    replacements = {
        **replacements_extra,
        "xl/workbook.xml": _rewrite_workbook_xml(wb_xml, resultado).encode("utf-8"),
        "xl/_rels/workbook.xml.rels": _rewrite_workbook_rels(rels_xml, resultado.rel_ids_to_remove).encode("utf-8"),
        "[Content_Types].xml": _rewrite_content_types(ct_xml, resultado.parts_to_remove).encode("utf-8"),
    }
    if app_xml is not None:
        replacements["docProps/app.xml"] = _rewrite_app_xml(app_xml).encode("utf-8")

    xlsx_package.build_package_with_replacements(
        source_path, output_path, replacements, removals=resultado.parts_to_remove,
    )
    return resultado
