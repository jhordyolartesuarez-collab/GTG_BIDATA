"""Auditoría de vínculos externos de un paquete XLSX/XLSM.

Un vínculo externo es la razón por la que Microsoft Excel abre el libro y
muestra «Modificar vínculos» (y, si el origen no existe, «Error: no se ha
encontrado el origen»). El aviso no depende de que alguna celda lo use: basta
con que el paquete declare la parte `xl/externalLinks/externalLinkN.xml` y su
`<externalReference>` en `xl/workbook.xml`.

Por eso este módulo responde dos preguntas distintas y no las mezcla:

1. **¿Qué vínculos existen y a qué archivo apuntan?** -- estructura del
   paquete.
2. **¿Quién los usa todavía?** -- barrido de TODAS las partes, no solo de las
   celdas de una columna. Una fórmula de columna calculada de una tabla
   (`<calculatedColumnFormula>`), un nombre definido, una validación de datos o
   un formato condicional referencian el vínculo igual que una celda, y
   sobreviven aunque la hoja ya no tenga ni una fórmula.

Eliminar un vínculo que alguien todavía referencia deja el libro roto (`#REF!`
o referencias a un índice inexistente), así que `build_package_without_link`
se niega a hacerlo salvo que la clasificación sea
`EXTERNAL_LINK_OBSOLETE_AFTER_MIGRATION`.

Este módulo NO abre Excel, NO usa `openpyxl.save()` y NO escribe jamás sobre el
paquete de origen: construye un paquete nuevo con
`xlsx_package.build_package_with_replacements`, que copia byte a byte todo lo
que no cambia.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import unquote

from app.utils import xlsx_package
from app.utils.calc_chain import iter_cells

WORKBOOK = "xl/workbook.xml"
WORKBOOK_RELS = "xl/_rels/workbook.xml.rels"
CONTENT_TYPES = "[Content_Types].xml"

TIPO_EXTERNAL_LINK = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/externalLink"
)

# --- clasificaciones -------------------------------------------------------
STILL_REQUIRED = "EXTERNAL_LINK_STILL_REQUIRED"
OBSOLETE_AFTER_MIGRATION = "EXTERNAL_LINK_OBSOLETE_AFTER_MIGRATION"
PARTIALLY_REFERENCED = "EXTERNAL_LINK_PARTIALLY_REFERENCED"
INDETERMINATE = "EXTERNAL_LINK_INDETERMINATE"

# --- contextos de uso ------------------------------------------------------
CTX_CELDA = "celda"
CTX_COLUMNA_CALCULADA = "columna_calculada"
CTX_NOMBRE_DEFINIDO = "nombre_definido"
CTX_VALIDACION = "validacion_datos"
CTX_FORMATO_CONDICIONAL = "formato_condicional"
CTX_OTRO = "otro"

# Un uso en una CELDA es el único que rompe datos visibles al quitar el
# vínculo. El resto rompe comportamiento futuro (una fila nueva, un nombre que
# deja de resolver), que es igual de real pero se decide aparte.
_CONTEXTOS_BLOQUEANTES = (CTX_CELDA,)

_ATTR = re.compile(r'([\w:.\-]+)\s*=\s*"([^"]*)"')
_RELATIONSHIP = re.compile(r"<Relationship\b([^>]*)/?>")
_EXTERNAL_REFERENCE = re.compile(r'<externalReference\b[^>]*?r:id="([^"]+)"[^>]*/>')
_EXTERNAL_REFERENCES_BLOQUE = re.compile(r"<externalReferences>.*?</externalReferences>", re.S)
_DEFINED_NAME = re.compile(r"<definedName\b([^>]*)>(.*?)</definedName>", re.S)
_TABLE_COLUMN = re.compile(r"<tableColumn\b([^>]*?)(?:/>|>(.*?)</tableColumn>)", re.S)
_FORMULA_TABLA = re.compile(
    r"<(calculatedColumnFormula|totalsRowFormula)\b[^>]*>(.*?)</\1>", re.S
)
_DATA_VALIDATION = re.compile(r"<dataValidation\b([^>]*?)(?:/>|>(.*?)</dataValidation>)", re.S)
_CONDITIONAL = re.compile(
    r"<conditionalFormatting\b([^>]*?)(?:/>|>(.*?)</conditionalFormatting>)", re.S
)
_SHEET = re.compile(r"<sheet\b([^>]*)/?>")


class ExternalLinkError(RuntimeError):
    """Operación sobre vínculos externos que no se puede hacer con seguridad."""


def _attrs(text: str) -> dict[str, str]:
    return dict(_ATTR.findall(text or ""))


@dataclass(frozen=True)
class Referencia:
    """Un uso concreto del vínculo, con dónde está y qué es."""

    parte: str
    contexto: str
    detalle: str

    def describe(self) -> str:
        return f"{self.parte}: {self.detalle}"


@dataclass(frozen=True)
class VinculoExterno:
    indice: int  # el `n` de `[n]` en las fórmulas; 0 si no está referenciado en workbook.xml
    rel_id: Optional[str]
    parte: Optional[str]
    parte_rels: Optional[str]
    destino: Optional[str]  # tal cual está en el .rels
    referencias: tuple[Referencia, ...]
    clasificacion: str
    motivo_indeterminado: Optional[str] = None

    @property
    def destino_legible(self) -> Optional[str]:
        """El destino sin codificación de URL, como lo muestra Excel."""
        if not self.destino:
            return None
        limpio = unquote(self.destino)
        return limpio[len("file:///"):] if limpio.startswith("file:///") else limpio

    @property
    def alias(self) -> Optional[str]:
        """Solo el nombre del archivo externo -- para mostrar sin exponer rutas."""
        legible = self.destino_legible
        return re.split(r"[\\/]", legible)[-1] if legible else None

    @property
    def usado_en_celdas(self) -> bool:
        return any(r.contexto == CTX_CELDA for r in self.referencias)

    def referencias_por_contexto(self) -> dict[str, int]:
        conteo: dict[str, int] = {}
        for r in self.referencias:
            conteo[r.contexto] = conteo.get(r.contexto, 0) + 1
        return conteo


@dataclass(frozen=True)
class AuditoriaVinculos:
    vinculos: tuple[VinculoExterno, ...]
    huerfanos: tuple[str, ...]

    @property
    def total(self) -> int:
        return len(self.vinculos)

    def por_alias(self, alias: str) -> Optional[VinculoExterno]:
        for v in self.vinculos:
            if (v.alias or "").lower() == alias.lower():
                return v
        return None

    def describe(self) -> list[str]:
        lineas = [f"Vínculos externos: {self.total}"]
        for v in self.vinculos:
            lineas.append(
                f"  [{v.indice}] {v.alias} -> {v.clasificacion} "
                f"({len(v.referencias)} referencias: {v.referencias_por_contexto() or 'ninguna'})"
            )
        lineas.extend(f"  huérfano: {h}" for h in self.huerfanos)
        return lineas


# --------------------------------------------------------------------------
# Barrido de referencias
# --------------------------------------------------------------------------

def _referencias_en_hoja(nombre: str, texto: str, token: str) -> list[Referencia]:
    """Usos del token en una hoja: celdas, validaciones y formatos condicionales.

    Las celdas se recorren con `iter_cells`, que trata correctamente las
    autocontenidas (`<c r="CJ9" s="10"/>`): un barrido ingenuo de `<f>` las
    atraviesa y atribuye la fórmula a la celda equivocada.
    """
    encontradas: list[Referencia] = []
    if token not in texto:
        return encontradas

    for ref, cuerpo in iter_cells(texto):
        if token in cuerpo:
            tiene_formula = "<f" in cuerpo
            encontradas.append(
                Referencia(
                    parte=nombre,
                    contexto=CTX_CELDA if tiene_formula else CTX_OTRO,
                    detalle=f"celda {ref}" if tiene_formula else f"celda {ref} (sin <f>)",
                )
            )

    for m in _DATA_VALIDATION.finditer(texto):
        cuerpo = m.group(2) or ""
        if token in cuerpo or token in (m.group(1) or ""):
            sqref = _attrs(m.group(1)).get("sqref", "?")
            encontradas.append(
                Referencia(nombre, CTX_VALIDACION, f"validación de datos en {sqref}")
            )

    for m in _CONDITIONAL.finditer(texto):
        cuerpo = m.group(2) or ""
        if token in cuerpo:
            sqref = _attrs(m.group(1)).get("sqref", "?")
            encontradas.append(
                Referencia(nombre, CTX_FORMATO_CONDICIONAL, f"formato condicional en {sqref}")
            )
    return encontradas


def _referencias_en_tabla(nombre: str, texto: str, token: str) -> list[Referencia]:
    """Usos del token en la definición de una tabla.

    `<calculatedColumnFormula>` es la fórmula que Excel vuelve a escribir en la
    columna cada vez que se agrega una fila a la tabla. Sobrevive a migrar las
    celdas a valor: la hoja puede tener cero fórmulas y la tabla seguir
    dependiendo del vínculo.
    """
    encontradas: list[Referencia] = []
    if token not in texto:
        return encontradas
    for m in _TABLE_COLUMN.finditer(texto):
        cuerpo = m.group(2) or ""
        if token not in cuerpo:
            continue
        col = _attrs(m.group(1)).get("name", "?")
        for f in _FORMULA_TABLA.finditer(cuerpo):
            if token in f.group(2):
                encontradas.append(
                    Referencia(nombre, CTX_COLUMNA_CALCULADA, f'<{f.group(1)}> de la columna "{col}"')
                )
    return encontradas


def _referencias_en_workbook(texto: str, token: str) -> list[Referencia]:
    encontradas: list[Referencia] = []
    for m in _DEFINED_NAME.finditer(texto):
        if token in m.group(2):
            nombre_definido = _attrs(m.group(1)).get("name", "?")
            encontradas.append(
                Referencia(WORKBOOK, CTX_NOMBRE_DEFINIDO, f'nombre definido "{nombre_definido}"')
            )
    return encontradas


def _referencias_genericas(nombre: str, texto: str, token: str) -> list[Referencia]:
    """Cualquier otra parte que nombre el token (conexiones, queryTables, tablas
    dinámicas...). Se informa aunque no se sepa interpretar: un uso que no se
    entiende NO es un uso que no existe."""
    return (
        [Referencia(nombre, CTX_OTRO, f"{texto.count(token)} ocurrencia(s) de {token}")]
        if token in texto
        else []
    )


def _partes_de_hojas(z: zipfile.ZipFile) -> set[str]:
    """Nombres de las partes de hoja, resueltos por relación (nunca por nombre)."""
    try:
        rels = z.read(WORKBOOK_RELS).decode("utf-8", "replace")
        wb = z.read(WORKBOOK).decode("utf-8", "replace")
    except KeyError:
        return set()
    rid_target = {}
    for m in _RELATIONSHIP.finditer(rels):
        a = _attrs(m.group(1))
        if "Id" in a and a.get("TargetMode") != "External":
            rid_target[a["Id"]] = xlsx_package.resolve_target(WORKBOOK_RELS, a.get("Target", ""))
    partes = set()
    for m in _SHEET.finditer(wb):
        rid = _attrs(m.group(1)).get("r:id")
        if rid and rid in rid_target:
            partes.add(rid_target[rid])
    return partes


def _buscar_referencias(z: zipfile.ZipFile, token: str) -> list[Referencia]:
    """Todas las referencias al token en el paquete completo.

    Se excluyen `sharedStrings.xml` (texto de celdas: un `[2]` ahí es literal,
    no una referencia) y las propias partes `externalLinkN.xml` (su contenido
    es la caché del vínculo, no un uso).
    """
    hojas = _partes_de_hojas(z)
    referencias: list[Referencia] = []
    for nombre in sorted(z.namelist()):
        if nombre.endswith("/") or re.match(r"xl/externalLinks/externalLink\d+\.xml$", nombre):
            continue
        if nombre.endswith("sharedStrings.xml"):
            continue
        if nombre.endswith(".bin") or nombre.endswith(".png") or nombre.endswith(".jpeg"):
            continue  # binarios: el token [n] no significa nada ahí
        texto = z.read(nombre).decode("utf-8", "replace")
        if token not in texto:
            continue
        if nombre in hojas:
            referencias.extend(_referencias_en_hoja(nombre, texto, token))
        elif re.match(r"xl/tables/.*\.xml$", nombre):
            referencias.extend(_referencias_en_tabla(nombre, texto, token))
        elif nombre == WORKBOOK:
            referencias.extend(_referencias_en_workbook(texto, token))
        elif nombre.endswith(".rels"):
            continue  # el destino del propio vínculo, no un uso
        else:
            referencias.extend(_referencias_genericas(nombre, texto, token))
    return referencias


def _clasificar(referencias: Iterable[Referencia]) -> str:
    referencias = tuple(referencias)
    if any(r.contexto in _CONTEXTOS_BLOQUEANTES for r in referencias):
        return STILL_REQUIRED
    if referencias:
        return PARTIALLY_REFERENCED
    return OBSOLETE_AFTER_MIGRATION


# --------------------------------------------------------------------------
# Auditoría
# --------------------------------------------------------------------------

def audit(path: Path) -> AuditoriaVinculos:
    """Inventario y clasificación de los vínculos externos. Solo lectura."""
    with zipfile.ZipFile(path) as z:
        nombres = set(z.namelist())
        huerfanos: list[str] = []

        if WORKBOOK not in nombres or WORKBOOK_RELS not in nombres:
            raise ExternalLinkError(
                f"El paquete '{path.name}' no tiene {WORKBOOK} o {WORKBOOK_RELS}."
            )
        wb = z.read(WORKBOOK).decode("utf-8", "replace")
        rels = z.read(WORKBOOK_RELS).decode("utf-8", "replace")
        content_types = z.read(CONTENT_TYPES).decode("utf-8", "replace") if CONTENT_TYPES in nombres else ""

        rel_por_id: dict[str, dict[str, str]] = {}
        for m in _RELATIONSHIP.finditer(rels):
            a = _attrs(m.group(1))
            if "Id" in a:
                rel_por_id[a["Id"]] = a

        vinculos: list[VinculoExterno] = []
        rids_referenciados = _EXTERNAL_REFERENCE.findall(wb)
        for indice, rid in enumerate(rids_referenciados, start=1):
            rel = rel_por_id.get(rid)
            if rel is None:
                huerfanos.append(
                    f"{WORKBOOK}: <externalReference r:id=\"{rid}\"> sin relación en {WORKBOOK_RELS}"
                )
                vinculos.append(
                    VinculoExterno(
                        indice=indice, rel_id=rid, parte=None, parte_rels=None, destino=None,
                        referencias=(), clasificacion=INDETERMINATE,
                        motivo_indeterminado=f"La relación {rid} no existe: no se sabe a qué archivo apunta.",
                    )
                )
                continue

            parte = xlsx_package.resolve_target(WORKBOOK_RELS, rel.get("Target", ""))
            parte_rels = xlsx_package.rels_part_for(parte)
            destino = None
            if parte_rels in nombres:
                externo = [
                    _attrs(m.group(1))
                    for m in _RELATIONSHIP.finditer(z.read(parte_rels).decode("utf-8", "replace"))
                ]
                destinos = [a.get("Target") for a in externo if a.get("TargetMode") == "External"]
                destino = destinos[0] if destinos else None

            if parte not in nombres:
                huerfanos.append(f"{WORKBOOK_RELS}: {rid} -> {parte} (parte inexistente)")
                vinculos.append(
                    VinculoExterno(
                        indice=indice, rel_id=rid, parte=parte, parte_rels=parte_rels,
                        destino=destino, referencias=(), clasificacion=INDETERMINATE,
                        motivo_indeterminado=f"La parte {parte} no está en el paquete.",
                    )
                )
                continue

            referencias = tuple(_buscar_referencias(z, f"[{indice}]"))
            clasificacion = _clasificar(referencias)
            if destino is None:
                clasificacion = INDETERMINATE
            vinculos.append(
                VinculoExterno(
                    indice=indice, rel_id=rid, parte=parte, parte_rels=parte_rels,
                    destino=destino, referencias=referencias, clasificacion=clasificacion,
                    motivo_indeterminado=(
                        None if destino else "El vínculo no declara ningún destino externo."
                    ),
                )
            )

        # Partes de vínculo que existen pero que nadie referencia desde el
        # workbook: el paquete las arrastra sin poder usarlas.
        referenciadas = {v.parte for v in vinculos}
        for nombre in sorted(nombres):
            if re.match(r"xl/externalLinks/externalLink\d+\.xml$", nombre) and nombre not in referenciadas:
                huerfanos.append(f"{nombre}: parte de vínculo sin <externalReference> que la use")
        for rid, a in rel_por_id.items():
            if a.get("Type") == TIPO_EXTERNAL_LINK and rid not in rids_referenciados:
                huerfanos.append(f"{WORKBOOK_RELS}: {rid} es un externalLink sin <externalReference>")
        for m in re.finditer(r'<Override[^>]*PartName="([^"]+)"[^>]*/>', content_types):
            destino = m.group(1).lstrip("/")
            if "externalLink" in destino and destino not in nombres:
                huerfanos.append(f"{CONTENT_TYPES}: Override de {destino}, que no está en el paquete")

    return AuditoriaVinculos(vinculos=tuple(vinculos), huerfanos=tuple(huerfanos))


# --------------------------------------------------------------------------
# Eliminación quirúrgica
# --------------------------------------------------------------------------

def _workbook_sin_referencia(wb: bytes, rel_id: str) -> bytes:
    """Quita `<externalReference r:id="...">` cortando bytes.

    Si era la última, se quita también el contenedor `<externalReferences>`:
    un contenedor vacío es válido para `ElementTree` pero Excel lo trata como
    un libro con vínculos y vuelve a ofrecer «Modificar vínculos».
    """
    texto = wb.decode("utf-8")
    nodo = re.search(r'<externalReference\b[^>]*?r:id="%s"[^>]*/>' % re.escape(rel_id), texto)
    if nodo is None:
        raise ExternalLinkError(f"{WORKBOOK} no contiene <externalReference r:id=\"{rel_id}\">.")
    nuevo = texto[: nodo.start()] + texto[nodo.end():]
    bloque = _EXTERNAL_REFERENCES_BLOQUE.search(nuevo)
    if bloque and bloque.group(0) == "<externalReferences></externalReferences>":
        nuevo = nuevo[: bloque.start()] + nuevo[bloque.end():]
    return nuevo.encode("utf-8")


def quitar_formulas_de_columna_calculada(
    tabla_xml: bytes, columnas: Optional[Iterable[str]] = None
) -> tuple[bytes, list[str]]:
    """Quita `<calculatedColumnFormula>` de las columnas indicadas (todas si es
    `None`), cortando bytes.

    Esa fórmula no es la de las celdas: es la que Excel vuelve a escribir en la
    columna cada vez que se agrega una fila a la tabla. Mientras siga ahí, una
    fila nueva reintroduce la fórmula heredada -- y, si referencia un vínculo
    externo, lo reactiva.

    Devuelve el XML nuevo y los nombres de las columnas afectadas.
    """
    texto = tabla_xml.decode("utf-8")
    objetivo = None if columnas is None else {c.casefold() for c in columnas}
    recortes: list[tuple[int, int]] = []
    afectadas: list[str] = []
    for m in _TABLE_COLUMN.finditer(texto):
        cuerpo = m.group(2)
        if not cuerpo:
            continue
        nombre = _attrs(m.group(1)).get("name", "")
        if objetivo is not None and nombre.casefold() not in objetivo:
            continue
        inicio_cuerpo = m.end(1) + 1  # tras el '>' de la etiqueta de apertura
        for f in re.finditer(
            r"<calculatedColumnFormula\b[^>]*>.*?</calculatedColumnFormula>"
            r"|<calculatedColumnFormula\b[^>]*/>",
            cuerpo,
            re.S,
        ):
            recortes.append((inicio_cuerpo + f.start(), inicio_cuerpo + f.end()))
            afectadas.append(nombre)
    if not recortes:
        return tabla_xml, []
    trozos, anterior = [], 0
    for inicio, fin in recortes:
        trozos.append(texto[anterior:inicio])
        anterior = fin
    trozos.append(texto[anterior:])
    nuevo = "".join(trozos)
    if "<calculatedColumnFormula" in nuevo and objetivo is None:
        raise ExternalLinkError("Quedaron fórmulas de columna calculada sin quitar.")
    ET.fromstring(nuevo)  # el recorte no puede dejar XML mal formado
    return nuevo.encode("utf-8"), afectadas


def quitar_nombre_definido(workbook_xml: bytes, nombre: str) -> bytes:
    """Quita un `<definedName>` concreto, cortando bytes. Si era el último, se
    quita también el contenedor `<definedNames>` vacío."""
    texto = workbook_xml.decode("utf-8")
    encontrado = None
    for m in _DEFINED_NAME.finditer(texto):
        if _attrs(m.group(1)).get("name") == nombre:
            encontrado = m
            break
    if encontrado is None:
        raise ExternalLinkError(f'{WORKBOOK} no contiene un nombre definido "{nombre}".')
    nuevo = texto[: encontrado.start()] + texto[encontrado.end():]
    nuevo = nuevo.replace("<definedNames></definedNames>", "")
    ET.fromstring(nuevo)
    return nuevo.encode("utf-8")


def build_package_without_link(
    source_path: Path,
    output_path: Path,
    vinculo: VinculoExterno,
) -> dict:
    """Escribe en `output_path` una copia de `source_path` sin `vinculo`.

    Se eliminan exactamente cuatro cosas, todas del mismo vínculo: la parte
    `externalLinkN.xml`, su `.rels` (en cascada), su `Override` de
    `[Content_Types].xml` y su `<Relationship>` en `xl/_rels/workbook.xml.rels`
    -- las tres últimas las resuelve `build_package_with_replacements` -- más
    su `<externalReference>` de `xl/workbook.xml`, que es lo único específico
    de un vínculo y por eso se hace aquí.

    **Solo elimina vínculos `EXTERNAL_LINK_OBSOLETE_AFTER_MIGRATION`, sin
    excepción ni parámetro que lo relaje.** `PARTIALLY_REFERENCED` no es "casi
    obsoleto": es un vínculo con usuarios vivos, y borrarlo deja esas
    referencias apuntando a un índice que ya no existe.

    La forma de eliminar un vínculo parcialmente referenciado es **quitar antes
    sus referencias** -- con `quitar_formulas_de_columna_calculada`,
    `quitar_nombre_definido` o lo que corresponda -- y **volver a auditar** el
    paquete resultante. Si esa segunda auditoría lo clasifica como obsoleto, ya
    no queda nadie que lo use y la eliminación es segura; si no, es que quedaba
    un usuario que no se había visto. Esa es toda la diferencia: la
    clasificación se gana resolviendo referencias, nunca declarándola.
    """
    if output_path.exists():
        raise ExternalLinkError(f"'{output_path.name}' ya existe: no se sobrescribe una candidata.")
    if output_path.resolve() == source_path.resolve():
        raise ExternalLinkError("El destino no puede ser el propio origen.")
    if vinculo.parte is None or vinculo.rel_id is None:
        raise ExternalLinkError("El vínculo no tiene parte o relación: no hay nada que eliminar con seguridad.")

    if vinculo.clasificacion != OBSOLETE_AFTER_MIGRATION:
        detalle = "; ".join(r.describe() for r in vinculo.referencias[:5]) or "sin detalle"
        raise ExternalLinkError(
            f"El vínculo [{vinculo.indice}] está clasificado como {vinculo.clasificacion} "
            f"y no se puede eliminar. Referencias pendientes: {detalle}"
        )

    wb = xlsx_package.read_entry(source_path, WORKBOOK)
    ajustadas = xlsx_package.build_package_with_replacements(
        source_path,
        output_path,
        replacements={WORKBOOK: _workbook_sin_referencia(wb, vinculo.rel_id)},
        removals={vinculo.parte},
    )

    posterior = audit(output_path)
    if posterior.huerfanos:
        output_path.unlink(missing_ok=True)
        raise ExternalLinkError(
            "El paquete resultante habría quedado con referencias huérfanas: "
            + "; ".join(posterior.huerfanos)
        )
    if any(v.parte == vinculo.parte for v in posterior.vinculos):
        output_path.unlink(missing_ok=True)
        raise ExternalLinkError("El vínculo sigue presente en el paquete resultante.")

    return {
        "eliminados": sorted({vinculo.parte, vinculo.parte_rels or ""} - {""}),
        "ajustadas": sorted(ajustadas),
        "vinculos_restantes": posterior.total,
    }
