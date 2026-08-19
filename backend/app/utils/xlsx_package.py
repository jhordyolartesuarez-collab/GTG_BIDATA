"""Manipulación de bajo nivel del paquete ZIP de un .xlsm/.xlsx.

Principio de preservación binaria (Etapa 4): un XLSM es un ZIP de archivos
XML/binarios. Para no perder VBA, botones, gráficos, customXml,
printerSettings, calcChain ni vínculos externos -- todo lo que el round-trip
de openpyxl perdió en la Etapa 3 (ver docs/ROUNDTRIP_XLSM.md) -- este módulo
NUNCA reconstruye el paquete completo: copia cada entrada ZIP tal cual
(bytes idénticos) salvo las que aparecen explícitamente en `replacements`,
y omite únicamente las que aparecen en `removals`.

openpyxl no se usa aquí en absoluto -- ni para leer ni para escribir.
"""
from __future__ import annotations

import zipfile
from pathlib import Path


class PackageError(RuntimeError):
    """Error de dominio de manipulación del paquete ZIP. Mensaje en español."""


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
) -> None:
    """Construye `output_path` a partir de `source_path`, sustituyendo solo
    las entradas listadas en `replacements` (nombre de entrada -> bytes
    nuevos) y omitiendo las de `removals`. Todas las demás entradas se
    copian byte a byte, conservando su ZipInfo original (fecha, método de
    compresión, atributos) en la medida en que `zipfile` lo permite.

    `output_path` nunca debe ser igual a `source_path` -- se valida en la
    capa de servicio (xlsm_xml_writer.py), no aquí, para mantener esta
    utilidad genérica y sin conocimiento de reglas de negocio.
    """
    removals = removals or set()
    unknown_replacements = set(replacements) - set(removals)  # solo para mensaje de error si faltan
    with zipfile.ZipFile(source_path) as src:
        names_in_source = set(src.namelist())
        missing = set(replacements) - names_in_source
        if missing:
            raise PackageError(
                f"Se intentó reemplazar entradas que no existen en el paquete origen: {sorted(missing)}."
            )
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


def verify_is_zip(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            header = fh.read(4)
        return header[:2] == b"PK"
    except OSError:
        return False
