"""Copia de solo lectura de BD_PRODUCTOS para el area de diseno, en una ruta fija de la red.

Tras un guardado COMPLETED copia el libro productivo (que sigue siendo la fuente de verdad) a un .xlsx SIN macros
en DESIGN_COPY_PATH. Se escribe a un temporal en la misma carpeta y se reemplaza de una vez (os.replace), asi diseno
ve siempre el archivo viejo completo o el nuevo completo. Si el destino esta abierto (WinError 5/32) queda pendiente y
reintenta; mientras tanto solo cuenta la ultima version. Mejor esfuerzo: nunca afecta al guardado. Apagado por
defecto (DESIGN_COPY_PATH vacio).
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.table import Table, TableColumn

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger()
_lock = threading.Lock()
_pendiente = False
_hilo: threading.Thread | None = None
NOMBRE_TABLA = "BD_PRODUCTOS"  # Power Query de diseno la lee por este nombre; no cambiarlo
REINTENTOS = 30  # ponytail: ~30 min con 60 s; si el destino sigue ocupado se avisa en el log y espera al proximo guardado


def _nombres_unicos(headers: list[str]) -> list[str]:
    """Excel exige encabezados de tabla unicos y no vacios (si no, 'repara' el libro)."""
    vistos: set[str] = set()
    out = []
    for i, h in enumerate(headers, 1):
        n, k = h or f"Columna{i}", 1
        while n.casefold() in vistos:
            k += 1
            n = f"{h or f'Columna{i}'}_{k}"
        vistos.add(n.casefold())
        out.append(n)
    return out


def escribir(settings: Settings) -> int:
    """Genera la copia completa y reemplaza el destino. Devuelve cuantas filas escribio."""
    from app.services.excel_reader import get_bd_productos_cache

    destino = Path(settings.DESIGN_COPY_PATH)
    cache = get_bd_productos_cache(settings, force_reload=True)
    headers = [str(h).strip() for h in cache.column_map.headers if h is not None]
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("BD_PRODUCTOS")
    ws.append(_nombres_unicos(headers))
    for r in cache.rows:
        ws.append([r.values.get(h) for h in headers])
    if cache.rows:
        # Tabla fija: diseno la usa como origen (Obtener datos > Desde libro > BD_PRODUCTOS) y no debe perderse al regenerar.
        ref = f"A1:{get_column_letter(len(headers))}{len(cache.rows) + 1}"
        tabla = Table(displayName=NOMBRE_TABLA, name=NOMBRE_TABLA, ref=ref, autoFilter=AutoFilter(ref=ref))
        tabla.tableColumns = [TableColumn(id=i, name=n) for i, n in enumerate(_nombres_unicos(headers), 1)]
        ws.add_table(tabla)
    tmp = destino.with_name("." + destino.name + ".tmp")
    try:
        wb.save(tmp)
        os.replace(tmp, destino)
    finally:
        tmp.unlink(missing_ok=True)
    return len(cache.rows)


def _run(settings: Settings, espera: float) -> None:
    global _pendiente, _hilo
    fallos = 0
    while True:
        with _lock:
            if not _pendiente:
                _hilo = None
                return
            _pendiente = False
        try:
            n = escribir(settings)
            fallos = 0
            logger.info("Copia diseno: %s fila(s) escritas", n)
        except Exception as exc:  # noqa: BLE001 -- nunca debe afectar al guardado
            fallos += 1
            logger.warning("Copia diseno: no se pudo escribir (%s: %s), intento %s", type(exc).__name__, exc, fallos)
            if fallos >= REINTENTOS:
                logger.error("Copia diseno: destino ocupado, se rinde hasta el proximo guardado")
                with _lock:
                    _hilo = None
                return
            with _lock:
                _pendiente = True
            time.sleep(espera)


def copiar_en_segundo_plano(settings: Settings, espera: float = 60) -> None:
    global _pendiente, _hilo
    if not settings.DESIGN_COPY_PATH:
        return
    with _lock:
        _pendiente = True
        if _hilo is not None:
            return
        _hilo = threading.Thread(target=_run, args=(settings, espera), name="copia-diseno", daemon=True)
        _hilo.start()
