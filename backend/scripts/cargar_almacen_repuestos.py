"""Carga inicial del almacén de repuestos (2026-10-22, docs/ALMACEN_REPUESTOS.md sección 7).

Sin `--aplicar` es un ENSAYO: copia la base auxiliar a un temporal, carga ahí, informa y
borra el temporal (la base real no se toca). Con `--aplicar` carga en la base real, una
sola vez, solo si el ensayo no tiene bloqueantes, y pide escribir CONFIRMAR.

Uso (desde la raíz del proyecto):
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\cargar_almacen_repuestos.py REPUESTOS_MIGRACION
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\cargar_almacen_repuestos.py REPUESTOS_MIGRACION --aplicar
La carpeta debe tener 2026_INVENTARIO_ALMACEN_DE_REPUESTOS.xlsm, I_O_ALDIA.xlsm y
ERRORES_MIGRACION_REPUESTOS.xlsx (o su versión _RESUELTO, que manda si existe). Los Excel solo se leen.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import history_db  # noqa: E402
from app.services import almacen_repuestos_migracion as mig  # noqa: E402


def _errores(carpeta: Path) -> Path:
    """La versión RESUELTO (decisiones + CORRECCIONES) si existe; si no, la generada."""
    resuelto = carpeta / "ERRORES_MIGRACION_REPUESTOS_RESUELTO.xlsx"
    return resuelto if resuelto.exists() else carpeta / "ERRORES_MIGRACION_REPUESTOS.xlsx"


def copiar_base(origen: Path, copia: Path) -> None:
    """Copia consistente aunque el backend esté escribiendo. `with sqlite3.connect()` NO
    cierra la conexión (solo confirma): en Windows el archivo quedaba tomado y no se podía
    borrar el temporal (WinError 32). Se cierran a mano."""
    fuente, destino = sqlite3.connect(origen), sqlite3.connect(copia)
    try:
        fuente.backup(destino)
    finally:
        destino.close()
        fuente.close()


def _ensayar(origen: Path, carpeta: Path, fecha_corte: str) -> tuple[mig.Informe, list[str]]:
    with tempfile.TemporaryDirectory() as tmp:
        copia = Path(tmp) / "ensayo.sqlite3"
        if origen.exists():
            copiar_base(origen, copia)
        conn = history_db.connect(copia)
        try:
            informe = _cargar(conn, carpeta, fecha_corte)
            return informe, mig.contrastar(conn, _errores(carpeta))
        finally:
            conn.close()


def _cargar(conn, carpeta: Path, fecha_corte: str) -> mig.Informe:
    return mig.cargar(conn, carpeta / "2026_INVENTARIO_ALMACEN_DE_REPUESTOS.xlsm", carpeta / "I_O_ALDIA.xlsm",
                      _errores(carpeta), fecha_corte=fecha_corte)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("carpeta", type=Path)
    parser.add_argument("--fecha-corte", default="2026-01-01", help="fecha del INVENTARIO INICIAL (AAAA-MM-DD)")
    parser.add_argument("--aplicar", action="store_true")
    parser.add_argument("--detalle", action="store_true", help="lista cada fila omitida o bloqueante")
    args = parser.parse_args()

    base = get_settings().META_DB_PATH
    informe, diferencias = _ensayar(base, args.carpeta, args.fecha_corte)
    print(f"=== ENSAYO sobre una copia de la base (la real no se tocó) · decisiones: {_errores(args.carpeta).name} ===")
    print(informe.texto() if args.detalle else "\n".join(informe.texto().split("\n")[:5]))
    for titulo, filas in (("Omitidos", informe.omitidos), ("Bloqueantes", informe.bloqueantes)):
        for motivo, n in sorted(mig.agrupar(filas).items(), key=lambda x: -x[1]):
            print(f"  {titulo}: {n} x {motivo}")
    print(f"Diferencias con STOCK_CALCULADO del Excel de errores: {len(diferencias)}")
    for d in diferencias[:30]:
        print("  ", d)

    if not args.aplicar:
        print("\nEnsayo terminado. Para cargar de verdad: agrega --aplicar.")
        return
    if informe.bloqueantes:
        sys.exit("\nNO se carga: hay bloqueantes. Resuélvelos en el Excel de errores y vuelve a correr.")
    if input("\nEscribe CONFIRMAR para cargar en la base real: ").strip() != "CONFIRMAR":
        sys.exit("Cancelado: no se escribió nada.")
    with history_db.session(base) as conn:
        real = _cargar(conn, args.carpeta, args.fecha_corte)
        if real.bloqueantes:  # la base cambió entre el ensayo y ahora: se revierte todo
            raise RuntimeError("Aparecieron bloqueantes al cargar; no se escribió nada.")
    print(f"Cargado: {real.repuestos} repuestos, {sum(real.movimientos.values())} movimientos.")


if __name__ == "__main__":
    main()
