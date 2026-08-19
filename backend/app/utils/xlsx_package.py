"""Manipulación de bajo nivel del paquete ZIP de un .xlsm/.xlsx.

Principio de preservación binaria (Etapa 4): un XLSM es un ZIP de archivos
XML/binarios. Para no perder VBA, botones, gráficos, customXml,
printerSettings, calcChain ni vínculos externos -- todo lo que el round-trip
de openpyxl perdió en la Etapa 3 (ver docs/ROUNDTRIP_XLSM.md) -- este módulo
NUNCA reconstruye el paquete completo: copia cada entrada ZIP tal cual
(bytes idénticos) salvo las que aparecen explícitamente en `replacements`,
y omite únicamente las que aparecen en `removals`.

Coherencia OPC (corrección del 2026-08-19): eliminar una parte del ZIP no
basta. Un paquete OPC referencia sus partes desde dos sitios y AMBOS deben
quedar limpios, o un lector OPC estricto rechaza el libro entero -- Power
Query con `[DataFormat.Error] No se puede reconocer la entrada como
documento de Excel válido`:

1. el `<Override PartName="/ruta"/>` de `[Content_Types].xml`;
2. la `<Relationship Target="ruta"/>` del `.rels` que la apunta.

La regla es general y se expresa una sola vez: tras aplicar `replacements` y
`removals`, NINGÚN Override ni relación interna puede apuntar fuera del
conjunto final de partes. No hay caso especial de `calcChain.xml` -- fue
solo la primera parte en manifestarlo. Además, la propia parte de
relaciones de una parte eliminada (`<dir>/_rels/<nombre>.rels`) se elimina
en cascada, porque una parte de relaciones sin parte de origen es inválida
en OPC.

Como la regla mira el resultado y no la operación, también sanea las
referencias colgantes que YA vinieran en el paquete origen, en vez de
propagarlas. `build_package_with_replacements()` verifica el resultado
antes de darlo por bueno: si quedara cualquier referencia colgante, falla
en vez de publicar un paquete corrupto.

openpyxl no se usa aquí en absoluto -- ni para leer ni para escribir.
"""
from __future__ import annotations

import posixpath
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

CONTENT_TYPES = "[Content_Types].xml"
_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_XML_DECL = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'

ET.register_namespace("", _CT_NS)
ET.register_namespace("", _REL_NS)


class PackageError(RuntimeError):
    """Error de dominio de manipulación del paquete ZIP. Mensaje en español."""


# --------------------------------------------------------------------------
# Rutas OPC
# --------------------------------------------------------------------------

def rels_part_for(part_name: str) -> str:
    """`xl/workbook.xml` -> `xl/_rels/workbook.xml.rels`; `x.xml` -> `_rels/x.xml.rels`."""
    carpeta, nombre = posixpath.split(part_name)
    return posixpath.join(carpeta, "_rels", nombre + ".rels") if carpeta else f"_rels/{nombre}.rels"


def _rels_owner_dir(rels_name: str) -> str:
    """Carpeta base de los Target de un `.rels`.

    `xl/_rels/workbook.xml.rels` -> `xl`; `_rels/.rels` -> `` (raíz).
    """
    return posixpath.dirname(posixpath.dirname(rels_name))


def resolve_target(rels_name: str, target: str) -> str:
    """Nombre de entrada ZIP al que apunta un Target interno de `rels_name`."""
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(_rels_owner_dir(rels_name), target))


# --------------------------------------------------------------------------
# Limpieza de referencias a partes eliminadas
# --------------------------------------------------------------------------

def _serializar(root: ET.Element) -> bytes:
    return _XML_DECL + ET.tostring(root, encoding="utf-8", xml_declaration=False)


def _limpiar_content_types(data: bytes, partes_finales: set[str]) -> bytes:
    """Quita los `<Override>` cuyo PartName no está en el paquete final."""
    root = ET.fromstring(data)
    sobran = [
        e
        for e in root
        if e.tag == f"{{{_CT_NS}}}Override"
        and (e.get("PartName") or "").lstrip("/") not in partes_finales
    ]
    if not sobran:
        return data
    for e in sobran:
        root.remove(e)
    return _serializar(root)


def _limpiar_relaciones(data: bytes, rels_name: str, partes_finales: set[str]) -> bytes:
    """Quita las `<Relationship>` internas cuyo destino no está en el paquete final.

    Las relaciones `TargetMode="External"` (hipervínculos, vínculos a otros
    libros) no apuntan a partes del paquete y nunca se tocan.
    """
    root = ET.fromstring(data)
    sobran = [
        e
        for e in root
        if e.get("TargetMode") != "External"
        and resolve_target(rels_name, e.get("Target") or "") not in partes_finales
    ]
    if not sobran:
        return data
    for e in sobran:
        root.remove(e)
    return _serializar(root)


def referencias_colgantes(path: Path) -> list[str]:
    """Overrides y relaciones internas que apuntan a partes inexistentes.

    Lista vacía == el paquete es coherente para un lector OPC (Excel, Power
    Query, System.IO.Packaging). Es exactamente la comprobación que el
    paquete productivo del 2026-08-19 no superaba.
    """
    fallos: list[str] = []
    with zipfile.ZipFile(path) as z:
        partes = set(z.namelist())
        if CONTENT_TYPES in partes:
            for e in ET.fromstring(z.read(CONTENT_TYPES)):
                if e.tag != f"{{{_CT_NS}}}Override":
                    continue
                destino = (e.get("PartName") or "").lstrip("/")
                if destino not in partes:
                    fallos.append(f"{CONTENT_TYPES}: Override sin parte -> /{destino}")
        for nombre in sorted(partes):
            if not nombre.endswith(".rels"):
                continue
            for r in ET.fromstring(z.read(nombre)):
                if r.get("TargetMode") == "External":
                    continue
                destino = resolve_target(nombre, r.get("Target") or "")
                if destino not in partes:
                    fallos.append(f"{nombre}: {r.get('Id')} -> {destino} (inexistente)")
    return fallos


# --------------------------------------------------------------------------
# API pública
# --------------------------------------------------------------------------

def read_entry(path: Path, entry_name: str) -> bytes:
    with zipfile.ZipFile(path) as z:
        if entry_name not in z.namelist():
            raise PackageError(f"El paquete '{path}' no contiene la entrada '{entry_name}'.")
        return z.read(entry_name)


def list_entries(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        return z.namelist()


def build_package_with_replacements(
    source_path: Path,
    output_path: Path,
    replacements: dict[str, bytes],
    removals: set[str] | None = None,
) -> set[str]:
    """Construye `output_path` a partir de `source_path`, sustituyendo solo
    las entradas listadas en `replacements` (nombre de entrada -> bytes
    nuevos) y omitiendo las de `removals`. Todas las demás entradas se
    copian byte a byte, conservando su ZipInfo original (fecha, método de
    compresión, atributos) en la medida en que `zipfile` lo permite.

    Además mantiene la coherencia OPC del RESULTADO: ningún `<Override>` ni
    `<Relationship>` interna puede apuntar a una parte que no esté en el
    paquete final, venga esa referencia de `removals` o ya del origen. La
    parte de relaciones propia de cada parte eliminada se elimina en
    cascada. Devuelve el conjunto de entradas ajustadas por ese saneo
    (reescritas o eliminadas en cascada), para que el llamador pueda
    reflejarlo en su manifiesto.

    `output_path` nunca debe ser igual a `source_path` -- se valida en la
    capa de servicio (xlsm_xml_writer.py), no aquí, para mantener esta
    utilidad genérica y sin conocimiento de reglas de negocio.
    """
    removals = set(removals or ())
    with zipfile.ZipFile(source_path) as src:
        names_in_source = set(src.namelist())
        missing = set(replacements) - names_in_source
        if missing:
            raise PackageError(
                f"Se intentó reemplazar entradas que no existen en el paquete origen: {sorted(missing)}."
            )
        # Cascada: una parte de relaciones cuya parte de origen desaparece es
        # inválida en OPC, así que se va con ella (salvo que se esté reemplazando).
        cascada = ({rels_part_for(n) for n in removals} & names_in_source) - set(replacements) - removals
        removals |= cascada
        partes_finales = (names_in_source - removals) | set(replacements)

        ajustadas: set[str] = set(cascada)
        applied: set[str] = set()
        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                if info.filename in removals:
                    continue
                if info.filename in replacements:
                    data = replacements[info.filename]
                    applied.add(info.filename)
                else:
                    data = src.read(info.filename)
                if info.filename == CONTENT_TYPES:
                    limpio = _limpiar_content_types(data, partes_finales)
                elif info.filename.endswith(".rels"):
                    limpio = _limpiar_relaciones(data, info.filename, partes_finales)
                else:
                    limpio = data
                if limpio != data:
                    data = limpio
                    ajustadas.add(info.filename)
                # Se reutiliza el ZipInfo original (fecha, compresión, atributos
                # externos) para que la entrada quede lo mas parecida posible a
                # la original incluso cuando su contenido cambio.
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = info.compress_type
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                dst.writestr(new_info, data)
        not_applied = set(replacements) - applied
        if not_applied:
            raise PackageError(f"No se pudieron aplicar reemplazos para: {sorted(not_applied)}.")

    colgantes = referencias_colgantes(output_path)
    if colgantes:
        raise PackageError(
            "El paquete generado dejaría referencias colgantes (Power Query lo rechazaría): "
            + "; ".join(colgantes)
        )
    return ajustadas


def verify_is_zip(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            header = fh.read(4)
        return header[:2] == b"PK"
    except OSError:
        return False
