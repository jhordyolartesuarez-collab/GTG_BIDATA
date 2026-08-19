"""Parser de texto TSV pegado desde Excel. No escribe nada -- solo interpreta
y reporta. Mapea SIEMPRE por encabezado real, nunca por posición fija de
columna (sección 23 del encargo)."""
from __future__ import annotations

import re

from app.core.config import Settings
from app.models.audit import TsvParseResult
from app.services.excel_reader import get_bd_productos_cache
from app.utils.editable_columns import CALCULATED_LOGICAL_NAMES, build_header_index

_LINE_SPLIT_RE = re.compile(r"\r\n|\r|\n")

_CALCULATED_DISPLAY = {"norden": "Nº ORDEN", "avance": "AVANCE", "vigente": "VIGENTE", "ftweb": "FT. WEB"}


def parse_tsv(settings: Settings, texto: str) -> TsvParseResult:
    cache = get_bd_productos_cache(settings)
    header_index = build_header_index(cache.column_map)

    lines = [ln for ln in _LINE_SPLIT_RE.split(texto or "") if ln != ""]
    if not lines:
        return TsvParseResult(
            encabezados_reconocidos=[], encabezados_desconocidos=[], encabezados_duplicados=[],
            encabezados_criticos_faltantes=["Modelo", "Sku"], cantidad_filas=0, filas_vacias=0,
            columnas_calculadas_recibidas=[], errores_estructura=["El texto pegado está vacío."], filas=[],
        )

    raw_headers = [h.strip() for h in lines[0].split("\t")]
    conteo: dict[str, int] = {}
    for h in raw_headers:
        if h:
            conteo[h] = conteo.get(h, 0) + 1
    duplicados = sorted(h for h, n in conteo.items() if n > 1)

    reconocidos: list[str] = []
    desconocidos: list[str] = []
    calculadas_recibidas: list[str] = []
    logical_by_position: list[str | None] = []

    for h in raw_headers:
        logical = header_index.get(h) if h else None
        logical_by_position.append(logical)
        if h == "":
            continue
        if logical is None:
            desconocidos.append(h)
        else:
            reconocidos.append(h)
            if logical in CALCULATED_LOGICAL_NAMES:
                calculadas_recibidas.append(_CALCULATED_DISPLAY.get(logical, h))

    criticos_faltantes = []
    if "modelo" not in logical_by_position:
        criticos_faltantes.append("Modelo")
    if "sku" not in logical_by_position:
        criticos_faltantes.append("Sku")

    filas: list[dict] = []
    filas_vacias = 0
    for line in lines[1:]:
        cells = line.split("\t")
        if all(c.strip() == "" for c in cells):
            filas_vacias += 1
            continue
        row: dict = {}
        for idx, logical in enumerate(logical_by_position):
            if logical is None:
                continue
            value = cells[idx].strip() if idx < len(cells) else ""
            row[logical] = value if value != "" else None
        filas.append(row)

    errores_estructura: list[str] = []
    if not any(logical_by_position):
        errores_estructura.append("Ninguno de los encabezados de la primera línea fue reconocido.")

    return TsvParseResult(
        encabezados_reconocidos=reconocidos,
        encabezados_desconocidos=desconocidos,
        encabezados_duplicados=duplicados,
        encabezados_criticos_faltantes=criticos_faltantes,
        cantidad_filas=len(filas),
        filas_vacias=filas_vacias,
        columnas_calculadas_recibidas=calculadas_recibidas,
        errores_estructura=errores_estructura,
        filas=filas,
    )
