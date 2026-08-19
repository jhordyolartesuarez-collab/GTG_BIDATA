"""Diagnóstico de integridad de TOTAL_ZK — CODIGO como clave única.

`CODIGO` es la clave de negocio con la que se determina VIGENTE. Debe ser
única en TOTAL_ZK. Cuando no lo es, `vigente_service.consultar_vigente`
devuelve `AMBIGUO` para cualquier producto que use ese código, y esa
ambigüedad **bloquea** su edición: el sistema nunca elige en silencio una de
las filas ni resuelve el conflicto por el orden físico.

Este módulo NO es parte de la suite unitaria. Es un diagnóstico explícito
sobre el archivo real, que se ejecuta cuando alguien lo invoca
(`scripts/diagnostico_zk.py` o `GET`/CLI equivalente), en modo lectura y sin
tocar ningún Excel. La suite reproducible usa fixtures controlados, para no
depender del contenido mutable de un archivo que mantiene otro equipo.

La severidad se CALCULA a partir de lo encontrado; no hay ningún caso
codificado para un archivo concreto.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import openpyxl

from app.core.config import Settings
from app.core.exceptions import SheetNotFoundError
from app.services import excel_reader, vigente_service
from app.services.product_service import row_to_product
from app.utils.normalization import normalize_modelo

#: Severidades, de menor a mayor. El código de salida del diagnóstico es el
#: índice de la severidad en esta tupla, para que un runner externo pueda
#: decidir con un simple entero.
SEVERIDADES = ("OK", "ADVERTENCIA", "RIESGO", "BLOQUEANTE")

#: Columnas de TOTAL_ZK que, si difieren entre dos filas del mismo CODIGO,
#: significan que no es la misma fila repetida sino dos artículos distintos
#: compartiendo clave. `ESTADO` se trata aparte: es la única que usa la regla
#: de VIGENTE, así que una diferencia ahí es más grave.
_COLUMNAS_IDENTIDAD = ("SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN")


@dataclass
class DuplicadoZK:
    codigo: str
    filas: list[int]
    repeticiones: int
    columnas_distintas: list[str]
    estados: list[str]
    productos_vinculados: int = 0

    @property
    def identico(self) -> bool:
        return not self.columnas_distintas and len(set(self.estados)) <= 1

    @property
    def estado_contradictorio(self) -> bool:
        """Difieren en la única columna que decide VIGENTE."""
        return len(set(self.estados)) > 1


@dataclass
class DiagnosticoZK:
    severidad: str
    codigos_duplicados: int
    filas_afectadas: int
    productos_vinculados: int
    productos_ambiguos: int
    total_filas: int
    total_codigos: int
    total_productos: int
    duplicados: list[DuplicadoZK] = field(default_factory=list)
    generado_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def codigo_salida(self) -> int:
        return SEVERIDADES.index(self.severidad)


def _calcular_severidad(duplicados: list[DuplicadoZK], productos_ambiguos: int) -> str:
    """Se deriva de lo encontrado, nunca del archivo concreto.

    BLOQUEANTE  hay productos reales afectados, o alguna pareja discrepa en
                ESTADO (la regla de VIGENTE no puede decidir).
    RIESGO      duplicados que describen artículos distintos (difieren en
                SKU/NOMBRE/…), todavía sin producto vinculado: en cuanto se
                dé de alta uno con ese código, quedará AMBIGUO.
    ADVERTENCIA duplicados idénticos, sin producto vinculado: la fila está
                repetida pero no hay conflicto de identidad.
    OK          sin duplicados.
    """
    if not duplicados:
        return "OK"
    if productos_ambiguos or any(d.productos_vinculados for d in duplicados):
        return "BLOQUEANTE"
    if any(d.estado_contradictorio for d in duplicados):
        return "BLOQUEANTE"
    if any(not d.identico for d in duplicados):
        return "RIESGO"
    return "ADVERTENCIA"


def _leer_duplicados(zk_path: Path) -> tuple[list[DuplicadoZK], int, int]:
    wb = openpyxl.load_workbook(zk_path, read_only=True, data_only=True)
    try:
        if vigente_service.SHEET_NAME not in wb.sheetnames:
            raise SheetNotFoundError(
                f"La hoja '{vigente_service.SHEET_NAME}' no existe en el ZK indicado."
            )
        ws = wb[vigente_service.SHEET_NAME]
        it = ws.iter_rows(values_only=True)
        encabezados = [str(c).strip() if c is not None else "" for c in (next(it, ()) or ())]
        if vigente_service.CODIGO_HEADER not in encabezados:
            raise SheetNotFoundError(
                f"La hoja '{vigente_service.SHEET_NAME}' no tiene la columna "
                f"'{vigente_service.CODIGO_HEADER}'."
            )
        i_cod = encabezados.index(vigente_service.CODIGO_HEADER)
        i_estado = (
            encabezados.index(vigente_service.ESTADO_HEADER)
            if vigente_service.ESTADO_HEADER in encabezados else None
        )
        indices_identidad = [
            (nombre, encabezados.index(nombre)) for nombre in _COLUMNAS_IDENTIDAD if nombre in encabezados
        ]

        apariciones: dict[str, list[tuple[int, tuple]]] = defaultdict(list)
        total_filas = 0
        n = 1  # la fila 1 es el encabezado
        for fila in it:
            n += 1
            if fila is None or i_cod >= len(fila) or fila[i_cod] is None:
                continue
            clave = normalize_modelo(fila[i_cod]).normalized
            if not clave:
                continue
            total_filas += 1
            apariciones[clave].append((n, fila))

        duplicados: list[DuplicadoZK] = []
        for clave, filas in sorted(apariciones.items()):
            if len(filas) < 2:
                continue
            distintas = []
            for nombre, idx in indices_identidad:
                valores = {
                    "" if idx >= len(f) or f[idx] is None else str(f[idx]).strip() for _, f in filas
                }
                if len(valores) > 1:
                    distintas.append(nombre)
            estados = [
                "" if i_estado is None or i_estado >= len(f) or f[i_estado] is None
                else str(f[i_estado]).strip()
                for _, f in filas
            ]
            duplicados.append(DuplicadoZK(
                codigo=clave, filas=[n for n, _ in filas], repeticiones=len(filas),
                columnas_distintas=distintas, estados=estados,
            ))
        return duplicados, total_filas, len(apariciones)
    finally:
        wb.close()


def diagnosticar(settings: Settings, *, incluir_productos: bool = True) -> DiagnosticoZK:
    """Lee el ZK (y opcionalmente BD_PRODUCTOS) y devuelve el diagnóstico.

    No escribe en ningún Excel ni en ninguna caché de la aplicación.
    """
    duplicados, total_filas, total_codigos = _leer_duplicados(settings.ZK_PATH)
    claves = {d.codigo for d in duplicados}

    total_productos = 0
    productos_ambiguos = 0
    if incluir_productos and claves:
        bd = excel_reader.get_bd_productos_cache(settings)
        zk = vigente_service.get_zk_cache(settings)
        total_productos = len(bd.rows)
        vinculados: dict[str, int] = defaultdict(int)
        for row in bd.rows:
            producto = row_to_product(row, bd.column_map)
            clave = normalize_modelo(producto.modelo).normalized
            if clave in claves:
                vinculados[clave] += 1
            if vigente_service.consultar_vigente(settings, producto.modelo, cache=zk).estado == "AMBIGUO":
                productos_ambiguos += 1
        for d in duplicados:
            d.productos_vinculados = vinculados.get(d.codigo, 0)
    elif incluir_productos:
        total_productos = len(excel_reader.get_bd_productos_cache(settings).rows)

    return DiagnosticoZK(
        severidad=_calcular_severidad(duplicados, productos_ambiguos),
        codigos_duplicados=len(duplicados),
        filas_afectadas=sum(d.repeticiones for d in duplicados),
        productos_vinculados=sum(d.productos_vinculados for d in duplicados),
        productos_ambiguos=productos_ambiguos,
        total_filas=total_filas,
        total_codigos=total_codigos,
        total_productos=total_productos,
        duplicados=duplicados,
    )


def formato_resumen(d: DiagnosticoZK) -> str:
    """Resumen sin datos comerciales: códigos y números, nunca nombres ni
    descripciones. Apto para consola y para un log."""
    lineas = [
        f"[{d.severidad}] integridad de TOTAL_ZK",
        f"  filas con CODIGO      : {d.total_filas}",
        f"  codigos unicos        : {d.total_codigos}",
        f"  codigos duplicados    : {d.codigos_duplicados}",
        f"  filas afectadas       : {d.filas_afectadas}",
        f"  productos vinculados  : {d.productos_vinculados}",
        f"  productos AMBIGUO     : {d.productos_ambiguos}",
    ]
    for dup in d.duplicados:
        clase = (
            "ESTADO contradictorio" if dup.estado_contradictorio
            else "identico" if dup.identico
            else "articulos distintos"
        )
        lineas.append(
            f"    {dup.codigo}: x{dup.repeticiones} filas={dup.filas} "
            f"({clase}; difieren: {', '.join(dup.columnas_distintas) or 'ninguna'}) "
            f"productos={dup.productos_vinculados}"
        )
    return "\n".join(lineas)
