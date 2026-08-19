"""Mapeo de columnas de BD_PRODUCTOS localizado por ENCABEZADO real, no por letra fija.

Si el libro cambia de estructura (columna crítica renombrada/movida, o el número
de parejas Campo/Valor deja de ser 31), esto debe fallar de forma explícita con
IncompatibleHeadersError -- nunca continuar en silencio con un mapeo parcial.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from app.core.exceptions import IncompatibleHeadersError

_CAMPO_RE = re.compile(r"^Campo(\d+)$")
_VALOR_RE = re.compile(r"^Valor(\d+)$")
_CARAC_RE = re.compile(r"^Carac(\d+)$")
_VALORPUNTO_RE = re.compile(r"^Valor\.(\d+)$")

EXPECTED_CAMPO_VALOR_PAIRS = 31
EXPECTED_CARAC_COUNT = 6
EXPECTED_VALORPUNTO_COUNT = 5

# nombre lógico -> encabezados aceptados como equivalentes (orden = prioridad)
CRITICAL_SINGLE_HEADERS: dict[str, tuple[str, ...]] = {
    "modelo": ("Modelo",),
    "sku": ("Sku", "SKU"),
    "descripcion": ("Descripción Corta", "Descripcion Corta"),
    "marca": ("Marca",),
    "codigo_familia": ("CODIGO FAMILIA",),
    "familia": ("FAMILIA",),
    "codigo_subfamilia": ("CODIGO SUB-FAMILIA",),
    "subfamilia": ("SUB-FAMILIA",),
    "lnegocio": ("L.NEGOCIO",),
    "orden": ("ORDEN",),
    "aplicacion": ("Aplicación", "Aplicacion"),
    "recomendaciones": ("Recomendaciones",),
    "observaciones": ("Observaciones",),
    "norden": ("Nº ORDEN", "N° ORDEN", "N ORDEN"),
    "avance": ("AVANCE",),
    "vigente": ("VIGENTE",),
    "ftweb": ("FT. WEB", "FT.WEB", "FT WEB"),
}


@dataclass(frozen=True)
class CampoValorPair:
    numero: int
    campo_col: int
    valor_col: int
    campo_header: str
    valor_header: str


@dataclass(frozen=True)
class CaracPair:
    numero: int
    carac_col: int
    carac_header: str
    valor_col: Optional[int]   # None para Carac6 (no tiene Valor.6, confirmado en auditoría)
    valor_header: Optional[str]


@dataclass(frozen=True)
class ColumnMap:
    headers: list                          # 1-indexado: headers[0] = columna A
    single: dict[str, int]                  # nombre lógico -> índice de columna (1-indexado)
    campo_valor_pairs: list[CampoValorPair]   # 31 parejas, ordenadas 1..31
    carac_pairs: list[CaracPair]               # 6 elementos, ordenados 1..6
    total_columns: int

    def col(self, nombre: str) -> int:
        return self.single[nombre]


def _find_single(headers_by_text: dict[str, int], logical_name: str, candidates: tuple[str, ...]) -> int:
    for candidate in candidates:
        if candidate in headers_by_text:
            return headers_by_text[candidate]
    raise IncompatibleHeadersError(
        f"No se encontró la columna crítica '{logical_name}' "
        f"(se buscó por encabezado: {', '.join(candidates)}). "
        "El libro no es compatible con la estructura esperada de BD_PRODUCTOS."
    )


def build_column_map(headers: list) -> ColumnMap:
    """headers[i] = encabezado real de la columna (i+1) en la fila 1 de BD_PRODUCTOS."""
    headers_by_text: dict[str, int] = {}
    campos: dict[int, int] = {}
    valores: dict[int, int] = {}
    caracs: dict[int, int] = {}
    valorpuntos: dict[int, int] = {}

    for idx, h in enumerate(headers, start=1):
        if h is None:
            continue
        text = str(h).strip()
        headers_by_text.setdefault(text, idx)

        if m := _CAMPO_RE.match(text):
            campos[int(m.group(1))] = idx
        elif m := _VALOR_RE.match(text):
            valores[int(m.group(1))] = idx
        elif m := _CARAC_RE.match(text):
            caracs[int(m.group(1))] = idx
        elif m := _VALORPUNTO_RE.match(text):
            valorpuntos[int(m.group(1))] = idx

    single = {
        name: _find_single(headers_by_text, name, candidates)
        for name, candidates in CRITICAL_SINGLE_HEADERS.items()
    }

    if len(campos) != EXPECTED_CAMPO_VALOR_PAIRS or len(valores) != EXPECTED_CAMPO_VALOR_PAIRS:
        raise IncompatibleHeadersError(
            f"Se esperaban {EXPECTED_CAMPO_VALOR_PAIRS} parejas Campo/Valor; "
            f"se encontraron {len(campos)} columnas Campo y {len(valores)} columnas Valor."
        )

    campo_valor_pairs: list[CampoValorPair] = []
    for n in range(1, EXPECTED_CAMPO_VALOR_PAIRS + 1):
        if n not in campos or n not in valores:
            raise IncompatibleHeadersError(f"Falta la pareja Campo{n}/Valor{n} en BD_PRODUCTOS.")
        campo_col, valor_col = campos[n], valores[n]
        if valor_col != campo_col + 1:
            raise IncompatibleHeadersError(
                f"Campo{n} (col. {campo_col}) y Valor{n} (col. {valor_col}) no son adyacentes; "
                "el emparejamiento esperado no se cumple."
            )
        campo_valor_pairs.append(CampoValorPair(n, campo_col, valor_col, f"Campo{n}", f"Valor{n}"))

    if set(caracs) != set(range(1, EXPECTED_CARAC_COUNT + 1)):
        raise IncompatibleHeadersError(f"Se esperaban Carac1..Carac6; se encontraron: {sorted(caracs)}.")
    if set(valorpuntos) != set(range(1, EXPECTED_VALORPUNTO_COUNT + 1)):
        raise IncompatibleHeadersError(f"Se esperaban Valor.1..Valor.5; se encontraron: {sorted(valorpuntos)}.")

    carac_pairs: list[CaracPair] = []
    for n in range(1, EXPECTED_CARAC_COUNT + 1):
        carac_col = caracs[n]
        if n <= EXPECTED_VALORPUNTO_COUNT:
            carac_pairs.append(CaracPair(n, carac_col, f"Carac{n}", valorpuntos[n], f"Valor.{n}"))
        else:
            carac_pairs.append(CaracPair(n, carac_col, f"Carac{n}", None, None))

    return ColumnMap(
        headers=headers,
        single=single,
        campo_valor_pairs=campo_valor_pairs,
        carac_pairs=carac_pairs,
        total_columns=len(headers),
    )
