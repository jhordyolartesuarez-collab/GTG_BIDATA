"""Resume `LOG_DIR/tiempos_peticiones.log` (Fase 2 de rendimiento,
docs/RENDIMIENTO_FASE2.md): por cada ruta, cuántas peticiones hubo, mediana,
p95 y máximo del tiempo de SERVIDOR hasta el primer byte, y bytes medios.
Ordena por impacto = tiempo total acumulado (lo que más hizo esperar a la
gente en conjunto). Solo lee el log; no necesita el backend encendido.

Uso (desde la raíz del proyecto):
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\resumir_tiempos.py
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\resumir_tiempos.py --desde "2026-10-07 08:00" --top 25
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\resumir_tiempos.py --log ruta\\tiempos_peticiones.log
"""
from __future__ import annotations

import argparse
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

_LINEA = re.compile(
    r"^(?P<fecha>\S+ \S+) (?P<metodo>\S+) (?P<ruta>\S+) (?P<status>\d+) "
    r"inicio=(?P<inicio>[0-9.]+|-)ms total=(?P<total>[0-9.]+)ms bytes=(?P<bytes>\d+)$"
)


def _p95(valores: list[float]) -> float:
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(round(0.95 * (len(ordenados) - 1))))]


def leer(archivos: list[Path], desde: str | None) -> dict[tuple[str, str], list[tuple[float, int, int]]]:
    grupos: dict[tuple[str, str], list[tuple[float, int, int]]] = defaultdict(list)
    for archivo in archivos:
        with archivo.open(encoding="utf-8", errors="replace") as fh:
            for linea in fh:
                m = _LINEA.match(linea.strip())
                if not m or (desde and m["fecha"] < desde):
                    continue
                # Un stream SSE dura minutos a propósito: para él cuenta lo
                # que tardó en abrirse (inicio), no cuánto quedó abierto.
                inicio = float(m["inicio"]) if m["inicio"] != "-" else float(m["total"])
                grupos[(m["metodo"], m["ruta"])].append((inicio, int(m["status"]), int(m["bytes"])))
    return grupos


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", type=Path, help="Archivo de log (por defecto LOG_DIR/tiempos_peticiones.log del .env)")
    parser.add_argument("--desde", help='Solo líneas desde esta fecha/hora, p. ej. "2026-10-07 08:00"')
    parser.add_argument("--top", type=int, default=30)
    args = parser.parse_args()

    if args.log is None:
        from app.core.config import get_settings
        args.log = get_settings().LOG_DIR / "tiempos_peticiones.log"
    archivos = sorted(args.log.parent.glob(args.log.name + "*"), reverse=True)  # .log.3 ... .log
    if not archivos:
        print(f"No existe {args.log}: el backend todavía no registró peticiones.", file=sys.stderr)
        return 1

    grupos = leer(archivos, args.desde)
    total_peticiones = sum(len(v) for v in grupos.values())
    if not total_peticiones:
        print("No hay líneas en el rango pedido.", file=sys.stderr)
        return 1

    filas = []
    for (metodo, ruta), datos in grupos.items():
        tiempos = [d[0] for d in datos]
        errores = sum(1 for d in datos if d[1] >= 500)
        filas.append((sum(tiempos), metodo, ruta, len(datos), statistics.median(tiempos), _p95(tiempos),
                      max(tiempos), statistics.mean(d[2] for d in datos), errores))
    filas.sort(reverse=True)

    print(f"{total_peticiones} peticiones en {len(grupos)} rutas. Tiempo de SERVIDOR hasta el primer byte (ms).")
    print(f"{'acumulado s':>11} {'n':>6} {'mediana':>8} {'p95':>8} {'max':>8} {'KB medio':>9} {'5xx':>4}  ruta")
    for acum, metodo, ruta, n, med, p95, mx, kb, err in filas[: args.top]:
        print(f"{acum / 1000:>11.1f} {n:>6} {med:>8.1f} {p95:>8.1f} {mx:>8.1f} {kb / 1024:>9.1f} {err:>4}  {metodo} {ruta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
