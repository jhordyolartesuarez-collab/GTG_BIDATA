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
propagarlas.

La limpieza se hace **cortando bytes**, nunca reserializando. Reserializar
con `ElementTree` produce XML válido pero de otra FORMA: mueve la raíz a un
prefijo (`<ns0:Types xmlns:ns0="...">` en vez de `<Types xmlns="...">`).
Power Query lo rechaza con "No se encuentra la etiqueta Types requerida,
línea 2, posición 2", aunque `ElementTree` y `System.IO.Packaging` lo
acepten sin queja. Esa fue la segunda incidencia del 2026-08-19.

`build_package_with_replacements()` verifica el resultado antes de darlo
por bueno, en los dos ejes: `referencias_colgantes()` (coherencia) e
`incompatibilidades_de_forma()` (forma textual que Power Query exige). Si
falla cualquiera de los dos, no publica el paquete.

openpyxl no se usa aquí en absoluto -- ni para leer ni para escribir.
"""
from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

CONTENT_TYPES = "[Content_Types].xml"
_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

# Nodos vacíos `<Override .../>` y `<Relationship .../>`, con prefijo opcional
# y valores de atributo entrecomillados (que pueden contener `>`).
_NODO = re.compile(
    rb"<(?:[A-Za-z_][\w.\-]*:)?(?P<tag>Override|Relationship)"
    rb"(?P<attrs>(?:\s+[A-Za-z_][\w.\-:]*\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)"
    rb"\s*/>"
)
_ATRIBUTO = re.compile(rb"([A-Za-z_][\w.\-:]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")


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

def _atributos(attrs: bytes) -> dict[str, str]:
    return {
        m.group(1).decode("utf-8"):
            (m.group(2) if m.group(2) is not None else m.group(3)).decode("utf-8")
        for m in _ATRIBUTO.finditer(attrs)
    }


def _quitar_nodos(data: bytes, tag: bytes, sobra) -> bytes:
    """Elimina nodos `tag` CORTANDO BYTES, sin reserializar el documento.

    Reserializar con `ElementTree` produce XML válido pero de otra FORMA:
    mueve la raíz a un prefijo (`<ns0:Types xmlns:ns0="...">`). Power Query
    lo rechaza con "No se encuentra la etiqueta Types requerida, línea 2,
    posición 2" aunque `ElementTree` y `System.IO.Packaging` lo acepten.
    Ver docs/XML_WRITER_PROTOTYPE.md sección 14. Por eso aquí solo se
    recortan los tramos de bytes de los nodos que sobran: todo lo demás --
    declaración XML, saltos de línea, raíz, namespace por defecto, orden y
    comillas de los atributos -- sale idéntico al origen.

    `sobra(attrs) -> bool` decide, sobre los atributos ya parseados.
    """
    recortes = [
        (m.start(), m.end())
        for m in _NODO.finditer(data)
        if m.group("tag") == tag and sobra(_atributos(m.group("attrs")))
    ]
    if not recortes:
        return data
    trozos, anterior = [], 0
    for inicio, fin in recortes:
        trozos.append(data[anterior:inicio])
        anterior = fin
    trozos.append(data[anterior:])
    nuevo = b"".join(trozos)
    ET.fromstring(nuevo)  # el recorte no puede dejar XML mal formado
    return nuevo


def _limpiar_content_types(data: bytes, partes_finales: set[str]) -> bytes:
    """Quita los `<Override>` cuyo PartName no está en el paquete final."""
    return _quitar_nodos(
        data, b"Override",
        lambda a: a.get("PartName", "").lstrip("/") not in partes_finales,
    )


def _limpiar_relaciones(data: bytes, rels_name: str, partes_finales: set[str]) -> bytes:
    """Quita las `<Relationship>` internas cuyo destino no está en el paquete final.

    Las relaciones `TargetMode="External"` (hipervínculos, vínculos a otros
    libros) no apuntan a partes del paquete y nunca se tocan.
    """
    return _quitar_nodos(
        data, b"Relationship",
        lambda a: a.get("TargetMode") != "External"
        and resolve_target(rels_name, a.get("Target", "")) not in partes_finales,
    )


def _quitar_prefijo_opc(data: bytes, ns: str) -> bytes:
    """Devuelve el documento con el namespace OPC como namespace POR DEFECTO.

    Sanea la forma `<ns0:Types xmlns:ns0="...">` -- XML válido, aceptado por
    `ElementTree` y por `System.IO.Packaging`, pero rechazado por Power Query
    con "No se encuentra la etiqueta Types requerida". Es una traducción
    textual del prefijo: no reserializa nada más.
    """
    ns_b = ns.encode("utf-8")
    m = re.search(rb'xmlns:([A-Za-z_][\w.\-]*)\s*=\s*"' + re.escape(ns_b) + rb'"', data)
    if m is None:
        return data
    prefijo = m.group(1)
    nuevo = (
        data.replace(m.group(0), b'xmlns="' + ns_b + b'"')
        .replace(b"<" + prefijo + b":", b"<")
        .replace(b"</" + prefijo + b":", b"</")
    )
    # El cambio de prefijo no puede alterar el arbol: ambas formas normalizan igual.
    if ET.tostring(ET.fromstring(nuevo)) != ET.tostring(ET.fromstring(data)):
        raise PackageError(
            f"Quitar el prefijo del namespace {ns} habria cambiado el contenido -- se aborta."
        )
    return nuevo


def incompatibilidades_de_forma(path: Path) -> list[str]:
    """Formas que Power Query rechaza aunque el XML sea válido y el paquete
    coherente.

    Power Query exige la raíz de `[Content_Types].xml` literalmente como
    `<Types xmlns="...content-types">` y la de cada `.rels` como
    `<Relationships xmlns="...relationships">`. Con la raíz en un prefijo
    falla con "No se encuentra la etiqueta Types requerida". Ni
    `ElementTree` ni `System.IO.Packaging` detectan esto: ambos aceptan la
    forma con prefijo. Por eso la comprobación es TEXTUAL, sobre los bytes.
    """
    fallos: list[str] = []
    esperado = {CONTENT_TYPES: (b"<Types", _CT_NS)}
    with zipfile.ZipFile(path) as z:
        nombres = z.namelist()
        for nombre in nombres:
            if nombre == CONTENT_TYPES:
                raiz, ns = esperado[CONTENT_TYPES]
            elif nombre.endswith(".rels"):
                raiz, ns = b"<Relationships", _REL_NS
            else:
                continue
            data = z.read(nombre)
            # La declaracion XML es OPCIONAL. Antes se hacia
            # `data[data.find(b"?>") + 2:]` sin comprobar que existiera: sin
            # declaracion, `find` devuelve -1 y el corte quedaba en `data[1:]`,
            # que se come el `<` inicial y hacia fallar la comprobacion contra
            # un paquete perfectamente valido (falso positivo). openpyxl
            # escribe los `.rels` y `[Content_Types].xml` sin declaracion.
            cuerpo = data.lstrip()
            if cuerpo.startswith(b"<?xml"):
                cuerpo = cuerpo[cuerpo.find(b"?>") + 2:].lstrip()
            if not cuerpo.startswith(raiz):
                fallos.append(
                    f"{nombre}: la raiz debe empezar por {raiz.decode()}, empieza por "
                    f"{cuerpo[:40].decode('utf-8', 'replace')!r}"
                )
                continue
            etiqueta = cuerpo[: cuerpo.find(b">") + 1]
            if f'xmlns="{ns}"'.encode("utf-8") not in etiqueta:
                fallos.append(f"{nombre}: la raiz no declara el namespace OPC por defecto: {etiqueta[:120]!r}")
    return fallos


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
                    limpio = _quitar_prefijo_opc(_limpiar_content_types(data, partes_finales), _CT_NS)
                elif info.filename.endswith(".rels"):
                    limpio = _quitar_prefijo_opc(
                        _limpiar_relaciones(data, info.filename, partes_finales), _REL_NS
                    )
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
    de_forma = incompatibilidades_de_forma(output_path)
    if de_forma:
        raise PackageError(
            "El paquete generado tiene una forma que Power Query rechaza: " + "; ".join(de_forma)
        )
    return ajustadas


def verify_is_zip(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            header = fh.read(4)
        return header[:2] == b"PK"
    except OSError:
        return False
