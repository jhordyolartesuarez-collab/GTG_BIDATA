"""Carga inicial del almacén de repuestos desde los Excel (2026-10-22, sección 7 del plan,
docs/ALMACEN_REPUESTOS.md). Solo LEE los Excel; escribe únicamente en la base que recibe.

- Catálogo: 2026_INVENTARIO_ALMACEN_DE_REPUESTOS (REPUESTOS_CON_SKU + CONSULTA sin SKU).
  El ID sin SKU del archivo 2026 queda congelado como código definitivo.
- INVENTARIO_INICIAL = STOCK FISICO del archivo 2026, a la fecha de corte.
- Movimientos: SALIDAS y ENTRADAS de I_O_ALDIA (la única data al día). Los IDs sin SKU
  de I_O_ALDIA se traducen con la hoja MAPEO_ID_SIN_SKU de ERRORES_MIGRACION_REPUESTOS.xlsx
  (CONFIRMA = SI, o confianza ALTA si nadie la contradijo); los motivos, con CATALOGO_MOTIVOS.
- El historial se carga tal cual vino (origen MIGRACION): referencia o motivo raros quedan
  en la nota, nunca se inventa un dato. Lo que no se puede ubicar se OMITE y se informa.

Bloquea la carga (nada se escribe) si queda algún saldo negativo o un movimiento sin
destino: eso se resuelve en el Excel de errores y se vuelve a correr.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

import openpyxl
from openpyxl.utils import range_boundaries

from app.services.almacen_repuestos_service import MOTIVOS_SALIDA

USUARIO = "MIGRACION"
_REF = re.compile(r"^(TK|OT|PR)0*(\d{3,6})$")


@dataclass
class Informe:
    repuestos: int = 0
    inventario_inicial: int = 0
    movimientos: Counter = field(default_factory=Counter)
    omitidos: list[str] = field(default_factory=list)
    bloqueantes: list[str] = field(default_factory=list)
    negativos: list[str] = field(default_factory=list)

    def texto(self) -> str:
        lineas = [f"Repuestos: {self.repuestos}", f"INVENTARIO_INICIAL: {self.inventario_inicial}",
                  "Movimientos: " + ", ".join(f"{k}={v}" for k, v in sorted(self.movimientos.items())),
                  f"Omitidos (ver detalle): {len(self.omitidos)}", f"Bloqueantes: {len(self.bloqueantes)}"]
        for titulo, filas in (("OMITIDOS", self.omitidos), ("BLOQUEANTES", self.bloqueantes)):
            if filas:
                lineas += ["", f"--- {titulo} ---", *filas]
        return "\n".join(lineas)


def _norm(valor: Any) -> str:
    texto = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", texto).strip()


def _descripcion(fila: dict) -> str:
    """Como está en el Excel (con tildes y Ñ), solo sin espacios de más y en mayúsculas."""
    texto = re.sub(r"\s+", " ", str(fila.get("DESCRIPCION") or "")).strip().upper()
    return "" if texto in ("#N/A", "0", "NONE") else texto  # BUSCARV fallido o celda en 0: no es descripción


def _tablas(path: Path) -> dict[str, list[dict]]:
    """Tablas de Excel (ListObjects) por nombre, con los valores calculados."""
    formulas = openpyxl.load_workbook(path)  # `tables` no existe en modo solo lectura
    valores = openpyxl.load_workbook(path, data_only=True)
    out = {}
    for ws in formulas.worksheets:
        wv = valores[ws.title]
        for tabla in ws.tables.values():
            c1, r1, c2, r2 = range_boundaries(tabla.ref)
            enc = [_norm(ws.cell(r1, c).value) for c in range(c1, c2 + 1)]
            out[tabla.name] = [
                {"_fila": r, **{enc[i]: wv.cell(r, c).value for i, c in enumerate(range(c1, c2 + 1))}}
                for r in range(r1 + 1, r2 + 1)
            ]
    return out


def _hoja(path: Path, nombre: str) -> list[tuple]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    return list(wb[nombre].iter_rows(min_row=2, values_only=True))


def _fecha(valor: Any) -> Optional[str]:
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})", str(valor or ""))
    return date(int(m[3]), int(m[2]), int(m[1])).isoformat() if m else None


def _mapeo_ids(errores: Path) -> dict[Any, Any]:
    """ID de I_O_ALDIA -> ID 2026, solo los seguros (CONFIRMA=SI, o ALTA sin un NO)."""
    mapa = {}
    for fila in _hoja(errores, "MAPEO_ID_SIN_SKU"):
        id_io, id_26, confianza, confirma = fila[0], fila[3], str(fila[7] or ""), _norm(fila[8])
        if id_26 in (None, "") or confirma.startswith(("NO", "OTRO")):
            continue
        if confirma == "SI" or confianza.startswith("ALTA"):
            mapa[id_io] = id_26
    return mapa


def _mapeo_motivos(errores: Path) -> dict[str, str]:
    mapa = {}
    for texto, _veces, propuesto, correccion in _hoja(errores, "CATALOGO_MOTIVOS"):
        elegido = _norm(correccion) if correccion and _norm(correccion) not in ("OK", "SI") else _norm(propuesto)
        mapa[_norm(texto)] = elegido
    return mapa


def _corregir(tablas: dict[str, list[dict]], errores: Path) -> None:
    """Hoja CORRECCIONES del Excel de errores (TABLA, FILA, CAMPO, VALOR, MOTIVO): corrige
    filas de las tablas leídas SIN tocar los Excel originales. FILA = fila de Excel, o
    "NUEVA:<n>" para agregar una fila; CAMPO "_DESCARTAR" = no cargar la fila;
    "CODIGO_DESTINO" = código final de un movimiento (sin pasar por el mapeo de IDs)."""
    try:
        filas = _hoja(errores, "CORRECCIONES")
    except KeyError:
        return
    nuevas: dict[tuple, dict] = {}
    for tabla, fila, campo, valor, *_ in filas:
        if not tabla:
            continue
        destino = tablas[tabla]
        if str(fila).startswith("NUEVA"):
            if (tabla, fila) not in nuevas:
                nuevas[(tabla, fila)] = {"_fila": str(fila)}
                destino.append(nuevas[(tabla, fila)])
            fila_actual = nuevas[(tabla, fila)]
        else:
            encontradas = [f for f in destino if f["_fila"] == int(fila)]
            if len(encontradas) != 1:
                raise ValueError(f"CORRECCIONES: no existe la fila {fila} en {tabla}.")
            fila_actual = encontradas[0]
        fila_actual[campo if campo.startswith("_") or campo == "CODIGO_DESTINO" else _norm(campo)] = valor


def _referencia(texto: Any, extra: Any) -> tuple[str, Optional[str], Optional[str]]:
    crudo = re.sub(r"\s+", "", str(texto or "")).upper()
    m = _REF.match(crudo)
    notas = [str(x).strip() for x in (None if m else texto, extra) if x not in (None, "")]
    if m:
        return m[1], f"{m[1]}{int(m[2])}", " · ".join(notas) or None
    return "NOTA", None, " · ".join(notas) or "(sin referencia en el Excel)"


def cargar(conn: sqlite3.Connection, inventario: Path, io: Path, errores: Path, *, fecha_corte: str) -> Informe:
    """Escribe en `conn` (sin confirmar: decide quien llama). Nunca en una base con repuestos."""
    if conn.execute("SELECT 1 FROM repuestos LIMIT 1").fetchone():
        raise RuntimeError("La base ya tiene repuestos: la carga inicial se hace una sola vez.")
    inf, ahora = Informe(), datetime.now().isoformat(timespec="seconds")
    t26, tio = _tablas(inventario), _tablas(io)
    _corregir({**{n: t26[n] for n in ("Tabla5", "Tabla6")},
               **{n: tio[n] for n in ("Tabla28", "Tabla2", "Tabla2810", "Tabla29")}}, errores)
    mapa_ids, mapa_mot = _mapeo_ids(errores), _mapeo_motivos(errores)

    def alta(codigo: str, sku: Optional[str], fila: dict, ubicacion: str) -> None:
        conn.execute(
            "INSERT INTO repuestos (codigo, sku, descripcion, estante, fila, creado_por, creado_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (codigo, sku, _descripcion(fila), None if fila.get(ubicacion) in (None, "", 0) else str(fila[ubicacion]),
             None if fila.get("FILA") in (None, "", 0) else str(fila["FILA"]), USUARIO, ahora),
        )
        inf.repuestos += 1
        fisico = fila.get("STOCK FISICO")
        if isinstance(fisico, int) and fisico > 0:
            mover(codigo, "INVENTARIO_INICIAL", fisico, fecha_corte, motivo="INVENTARIO INICIAL",
                  ref=("NOTA", None, "Stock físico de 2026_INVENTARIO_ALMACEN_DE_REPUESTOS"))
            inf.inventario_inicial += 1

    def mover(codigo: str, tipo: str, cantidad: int, fecha: str, *, motivo: str, ref: tuple) -> None:
        conn.execute(
            "INSERT INTO repuesto_movimientos (codigo, tipo, cantidad, fecha, motivo, ref_tipo, ref_numero, nota, "
            "origen, registrado_por, registrado_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'MIGRACION', ?, ?)",
            (codigo, tipo, cantidad, fecha, motivo, *ref, USUARIO, ahora),
        )
        if tipo != "INVENTARIO_INICIAL":
            inf.movimientos[tipo] += 1

    # Catálogo. Una fila con stock físico que no se puede cargar BLOQUEA (se perdería
    # ese stock); sin stock solo se omite y se informa.
    def problema(texto: str, fila: dict, dato: Any) -> None:
        fisico = fila.get("STOCK FISICO")
        destino = inf.bloqueantes if isinstance(fisico, int) and fisico > 0 else inf.omitidos
        destino.append(f"{texto} · {dato!r} fila {fila['_fila']}, físico {fisico!r}")

    vistos: set[str] = set()
    for fila in (f for f in t26["Tabla6"] if not f.get("_DESCARTAR")):
        sku = fila.get("SKU/ID")
        if not isinstance(sku, int):
            problema("REPUESTOS_CON_SKU: SKU no válido", fila, sku)
        elif str(sku) in vistos:
            problema("REPUESTOS_CON_SKU: SKU duplicado (unificar en una fila)", fila, sku)
        else:
            vistos.add(str(sku))
            if not _descripcion(fila):
                fila["DESCRIPCION"] = f"SIN DESCRIPCIÓN EN EL EXCEL (SKU {sku})"
                inf.omitidos.append(f"REPUESTOS_CON_SKU: se carga sin descripción, completarla en el sistema · SKU {sku}")
            alta(str(sku), str(sku), fila, "UBICACION")
    for fila in (f for f in t26["Tabla5"] if not f.get("_DESCARTAR")):
        ident = fila.get("SKU/ID")
        if not isinstance(ident, int) or not _descripcion(fila):
            if ident is not None or _descripcion(fila):
                problema("CONSULTA: ID sin SKU sin descripción o no válido", fila, ident)
            continue
        if str(ident) in vistos:
            problema("CONSULTA: ID sin SKU igual a un SKU", fila, ident)
            continue
        vistos.add(str(ident))
        alta(str(ident), None, fila, "UBI.")

    # Movimientos de I_O_ALDIA
    def movimientos(tabla: str, col: str, tipo: str, sin_sku: bool) -> None:
        for fila in (f for f in tio[tabla] if not f.get("_DESCARTAR")):
            ident, cant = fila.get(col), fila.get("CANT")
            fecha = _fecha(fila.get("FECHA SALIDA", fila.get("FECHA INGRESO")))
            if ident is None and cant is None and not fecha:
                continue
            donde = f"I_O_ALDIA {tabla} fila {fila['_fila']} ({ident})"
            if fila.get("CODIGO_DESTINO"):
                codigo = str(fila["CODIGO_DESTINO"])
            else:
                codigo = str(mapa_ids.get(ident, "")) if sin_sku else str(ident)
            if not codigo or codigo not in vistos:
                inf.bloqueantes.append(f"Movimiento sin repuesto de destino (confirmar MAPEO_ID_SIN_SKU o el código) · {donde}")
                continue
            if not isinstance(cant, int) or cant <= 0:
                inf.omitidos.append(f"Movimiento sin cantidad · {donde}")
                continue
            if not fecha:
                inf.omitidos.append(f"Movimiento sin fecha · {donde}")
                continue
            if tipo == "SALIDA":
                original = fila.get("MOTIVO USO")
                motivo = mapa_mot.get(_norm(original) or "(VACIO)", "")
                ref_tipo, ref_numero, nota = _referencia(fila.get("TK / CASO"), fila.get("OBSERVACION"))
                if motivo not in MOTIVOS_SALIDA:
                    motivo = "SIN MOTIVO"
                    nota = " · ".join(x for x in (f"Motivo en el Excel: {original}" if original else None, nota) if x)
                mover(codigo, "SALIDA", -cant, fecha, motivo=motivo, ref=(ref_tipo, ref_numero, nota))
            else:
                mover(codigo, "INGRESO", cant, fecha, motivo="OTRO",
                      ref=("NOTA", None, f"Ingreso migrado de I_O_ALDIA ({fila.get('UBICACION') or 'sin ubicación'})"))

    movimientos("Tabla28", "SKU", "SALIDA", False)
    movimientos("Tabla2", "SKU", "SALIDA", True)
    movimientos("Tabla2810", "SKU", "INGRESO", False)
    movimientos("Tabla29", "ID", "INGRESO", True)

    for fila in conn.execute(
        "SELECT r.codigo, r.descripcion, SUM(m.cantidad) AS saldo FROM repuestos r "
        "JOIN repuesto_movimientos m ON m.codigo = r.codigo GROUP BY r.codigo HAVING saldo < 0"
    ):
        inf.bloqueantes.append(f"Saldo negativo (recontar o revisar salidas) · {fila['codigo']} {fila['descripcion']} = {fila['saldo']}")
    return inf


def saldos(conn: sqlite3.Connection) -> dict[str, int]:
    return {f[0]: f[1] for f in conn.execute("SELECT codigo, SUM(cantidad) FROM repuesto_movimientos GROUP BY codigo")}


def contrastar(conn: sqlite3.Connection, errores: Path) -> list[str]:
    """Saldo cargado vs. STOCK_CALCULADO del Excel de errores (físico + entradas − salidas):
    debe dar 0 diferencias, salvo los movimientos omitidos o bloqueados a propósito."""
    actuales, diferencias = saldos(conn), []
    for tipo, codigo, _modelo, desc, _fis, _ent, _sal, saldo, _alerta in _hoja(errores, "STOCK_CALCULADO"):
        if codigo is None or str(codigo).startswith("?"):
            continue
        if actuales.get(str(codigo), 0) != saldo:
            diferencias.append(f"{codigo} {desc}: sistema {actuales.get(str(codigo), 0)} vs Excel {saldo}")
    return diferencias


def agrupar(lineas: list[str]) -> dict[str, int]:
    """Resumen corto de omitidos/bloqueantes por motivo (para la consola)."""
    c: dict[str, int] = defaultdict(int)
    for linea in lineas:
        c[linea.split(" · ", 1)[0]] += 1
    return dict(c)
