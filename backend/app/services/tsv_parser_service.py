"""Pipeline COMUN de filas: de una matriz de texto a filas logicas.

No escribe nada -- solo interpreta y reporta. Mapea SIEMPRE por encabezado
real, nunca por posicion fija de columna (seccion 23 del encargo).

Dos entradas, un solo camino (fase 2026-08-26)
----------------------------------------------
`parse_tsv` (texto pegado desde Excel) y la reimportacion XLSX
(`import_service`) llegan las dos a `parse_matriz`. Antes de esa fase el
parser solo sabia partir por tabuladores, y la tentacion al anadir el XLSX era
escribir un segundo parser "parecido": dos sitios donde se decide que es un
encabezado desconocido, que es una fila vacia y que es una columna calculada
recibida. Aqui se decide una vez.

Lo unico que cada formato aporta es la MATRIZ (encabezados + celdas). El
tabulador es cosa del TSV; las celdas de la hoja son cosa de `openpyxl`.
"""
from __future__ import annotations

import re
from typing import Optional, Sequence

from app.core.config import Settings
from app.models.audit import TsvParseResult
from app.services.excel_reader import get_bd_productos_cache
from app.utils.editable_columns import CALCULATED_LOGICAL_NAMES, build_header_index

_LINE_SPLIT_RE = re.compile(r"\r\n|\r|\n")

_CALCULATED_DISPLAY = {"norden": "Nº ORDEN", "avance": "AVANCE", "vigente": "VIGENTE", "ftweb": "FT. WEB"}


def parse_matriz(
    settings: Settings,
    encabezados: Sequence[Optional[str]],
    filas: Sequence[Sequence[Optional[str]]],
) -> TsvParseResult:
    """Matriz de texto -> filas logicas `{nombre_logico: valor|None}`.

    `encabezados` son los encabezados REALES de Excel (fila 1). `filas` son las
    celdas ya en texto: quien llama decide como las obtuvo (partir por
    tabuladores, leer una hoja) y este modulo decide que significan.
    """
    cache = get_bd_productos_cache(settings)
    header_index = build_header_index(cache.column_map)

    limpios = [("" if h is None else str(h).strip()) for h in encabezados]
    conteo: dict[str, int] = {}
    for h in limpios:
        if h:
            conteo[h] = conteo.get(h, 0) + 1
    duplicados = sorted(h for h, n in conteo.items() if n > 1)

    reconocidos: list[str] = []
    desconocidos: list[str] = []
    calculadas_recibidas: list[str] = []
    logical_by_position: list[Optional[str]] = []

    for h in limpios:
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

    resultado_filas: list[dict] = []
    filas_vacias = 0
    for celdas in filas:
        textos = ["" if c is None else str(c) for c in celdas]
        if all(t.strip() == "" for t in textos):
            filas_vacias += 1
            continue
        row: dict = {}
        for idx, logical in enumerate(logical_by_position):
            if logical is None:
                continue
            value = textos[idx].strip() if idx < len(textos) else ""
            row[logical] = value if value != "" else None
        resultado_filas.append(row)

    errores_estructura: list[str] = []
    if not any(logical_by_position):
        errores_estructura.append("Ninguno de los encabezados de la primera línea fue reconocido.")

    return TsvParseResult(
        encabezados_reconocidos=reconocidos,
        encabezados_desconocidos=desconocidos,
        encabezados_duplicados=duplicados,
        encabezados_criticos_faltantes=criticos_faltantes,
        cantidad_filas=len(resultado_filas),
        filas_vacias=filas_vacias,
        columnas_calculadas_recibidas=calculadas_recibidas,
        errores_estructura=errores_estructura,
        filas=resultado_filas,
    )


def parse_tsv(settings: Settings, texto: str) -> TsvParseResult:
    lines = [ln for ln in _LINE_SPLIT_RE.split(texto or "") if ln != ""]
    if not lines:
        return TsvParseResult(
            encabezados_reconocidos=[], encabezados_desconocidos=[], encabezados_duplicados=[],
            encabezados_criticos_faltantes=["Modelo", "Sku"], cantidad_filas=0, filas_vacias=0,
            columnas_calculadas_recibidas=[], errores_estructura=["El texto pegado está vacío."], filas=[],
        )
    return parse_matriz(settings, lines[0].split("\t"), [ln.split("\t") for ln in lines[1:]])
