"""Compara el escritor celda a celda (`write_plan`) con el escritor por lote
(`write_plan_batch`) sobre el libro REAL, en condiciones identicas.

Solo lectura sobre produccion: copia `settings.EXCEL_PATH` a un directorio
local descartable y escribe siempre archivos NUEVOS ahi. Nunca reemplaza nada,
nunca abre lock ni respaldo, nunca toca ZK.

Uso:
    python scripts/benchmark_escritores.py --celdas 491 --escritor ambos
    python scripts/benchmark_escritores.py --celdas 14143 --escritor lote

`--escritor celda` con muchas celdas tarda HORAS a proposito: es justamente
la medicion que motiva esta fase. No se ejecuta salvo que se pida.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import tracemalloc
import uuid
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.models.xml_write_plan import CellChange, XmlWritePlan  # noqa: E402
from app.services import integrity_service  # noqa: E402
from app.services.xlsm_xml_writer import write_plan, write_plan_batch  # noqa: E402
from app.utils import shared_strings, worksheet_xml  # noqa: E402

# Columnas de texto libre, editables y no calculadas: seguras para un ensayo.
COLUMNAS = [("M", "Observaciones"), ("L", "Recomendaciones"), ("K", "Aplicación")]


def construir_cambios(origen: Path, n_celdas: int) -> list[CellChange]:
    """Toma las primeras `n_celdas` celdas reales de las columnas de prueba y
    propone un valor nuevo, conservando el valor actual como
    `expected_old_value` (el escritor lo exige)."""
    with zipfile.ZipFile(origen) as z:
        hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    compartidas = shared_strings.parse_shared_strings(origen)
    max_fila = worksheet_xml.get_max_row_number(hoja)

    cambios: list[CellChange] = []
    fila = 2
    while len(cambios) < n_celdas and fila <= max_fila:
        for letra, encabezado in COLUMNAS:
            if len(cambios) >= n_celdas:
                break
            celda = worksheet_xml.get_cell(hoja, f"{letra}{fila}")
            actual = (
                shared_strings.resolve_cell_text(celda.t, celda.value, celda.inline_text, compartidas)
                if celda else None
            )
            cambios.append(CellChange(
                row_number=fila, column_header=encabezado, column_letter=letra,
                expected_old_value=actual,
                new_value=f"BENCH {len(cambios)} {(actual or '')[:40]}".strip(),
                change_type="UPDATE", editable=True, calculated=False, source="USER",
            ))
        fila += 1
    if len(cambios) < n_celdas:
        raise SystemExit(f"Solo se pudieron construir {len(cambios)} celdas de las {n_celdas} pedidas.")
    return cambios


def medir(escritor, nombre: str, origen: Path, salida: Path, cambios: list[CellChange], zk: Path,
          medir_memoria: bool = False) -> dict:
    """Mide UN escritor. `tracemalloc` queda APAGADO por defecto: instrumenta
    cada asignacion y multiplica el tiempo de un escritor que asigna millones
    de cadenas, que es justamente lo que aqui se compara. La memoria se mide en
    una pasada aparte (`--memoria`) para no contaminar el cronometro."""
    plan = XmlWritePlan(
        operation_id=uuid.uuid4().hex, source_path=origen,
        source_hash_expected=integrity_service.compute_sha256(origen),
        output_path=salida, mode="UPDATE_CELLS", changes=cambios,
        reason=f"benchmark {nombre}",
    )
    if medir_memoria:
        tracemalloc.start()
    t0 = time.perf_counter()
    resultado = escritor(plan, allowed_output_dir=salida.parent, zk_path=zk)
    segundos = time.perf_counter() - t0
    pico = None
    if medir_memoria:
        _, pico = tracemalloc.get_traced_memory()
        tracemalloc.stop()

    medicion = {
        "escritor": nombre,
        "celdas": len(cambios),
        "filas_tocadas": len({c.row_number for c in cambios}),
        "segundos": round(segundos, 2),
        "celdas_por_segundo": round(len(cambios) / segundos, 2),
        "memoria_medida": bool(medir_memoria),
        "salida_bytes": salida.stat().st_size,
        "manifiesto": {
            "rows_updated": resultado.manifest.rows_updated,
            "cells_updated": resultado.manifest.cells_updated,
            "components_modified": resultado.manifest.components_modified,
        },
    }
    if pico is not None:
        medicion["memoria_pico_mb"] = round(pico / 1024 / 1024, 1)
        medicion["memoria_mb_por_1000_celdas"] = round((pico / 1024 / 1024) / (len(cambios) / 1000), 2)
    return medicion


def fases_del_lote(origen: Path) -> dict:
    """Desglose por fase del camino por lote (seccion 16 del encargo)."""
    from app.services.xlsm_xml_writer import _BatchSheet

    t0 = time.perf_counter()
    with zipfile.ZipFile(origen) as z:
        hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    t_carga = time.perf_counter() - t0

    t0 = time.perf_counter()
    sheet = _BatchSheet(hoja)
    t_indice = time.perf_counter() - t0

    t0 = time.perf_counter()
    sheet.serialize()
    t_serial = time.perf_counter() - t0

    return {
        "carga_xml_s": round(t_carga, 3),
        "construccion_indice_s": round(t_indice, 3),
        "serializacion_s": round(t_serial, 3),
        "tamano_hoja_mb": round(len(hoja.encode("utf-8")) / 1024 / 1024, 1),
        "filas_indexadas": sheet.max_row_number(),
    }


def comparar_paquetes(a: Path, b: Path) -> dict:
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        na, nb = sorted(za.namelist()), sorted(zb.namelist())
        if na != nb:
            return {"equivalentes": False, "motivo": "listas de entradas distintas"}
        distintas = [n for n in na if za.read(n) != zb.read(n)]
    return {"equivalentes": not distintas, "entradas_distintas": distintas}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--celdas", type=int, default=491)
    ap.add_argument("--escritor", choices=["ambos", "lote", "celda"], default="ambos")
    ap.add_argument("--salida-json", type=Path, default=None)
    ap.add_argument("--memoria", action="store_true",
                    help="pasada extra del escritor por lote con tracemalloc (distorsiona el tiempo)")
    args = ap.parse_args()

    settings = get_settings()
    banco = Path(__file__).resolve().parents[2] / "temp" / f"bench_{uuid.uuid4().hex[:8]}"
    banco.mkdir(parents=True, exist_ok=True)
    origen = banco / "origen.xlsm"

    print(f"Copiando el libro productivo (solo lectura) a {banco} ...", flush=True)
    shutil.copy2(settings.EXCEL_PATH, origen)
    hash_origen = integrity_service.compute_sha256(origen)
    print(f"  origen: {hash_origen}  ({origen.stat().st_size} bytes)", flush=True)

    cambios = construir_cambios(origen, args.celdas)
    print(f"  plan: {len(cambios)} celdas sobre {len({c.row_number for c in cambios})} filas", flush=True)

    informe: dict = {
        "hash_origen_copia": hash_origen,
        "celdas": len(cambios),
        "filas": len({c.row_number for c in cambios}),
        "fases_lote": fases_del_lote(origen),
        "mediciones": [],
    }
    print(f"  fases: {informe['fases_lote']}", flush=True)

    salida_lote = salida_celda = None
    if args.escritor in ("ambos", "lote"):
        salida_lote = banco / "salida_lote.xlsm"
        print("Midiendo write_plan_batch ...", flush=True)
        m = medir(write_plan_batch, "write_plan_batch", origen, salida_lote, cambios, settings.ZK_PATH)
        informe["mediciones"].append(m)
        print(f"  -> {m['segundos']} s, {m['celdas_por_segundo']} celdas/s", flush=True)

    if args.escritor in ("ambos", "celda"):
        salida_celda = banco / "salida_celda.xlsm"
        print("Midiendo write_plan (celda a celda) -- puede tardar mucho ...", flush=True)
        m = medir(write_plan, "write_plan", origen, salida_celda, cambios, settings.ZK_PATH)
        informe["mediciones"].append(m)
        print(f"  -> {m['segundos']} s, {m['celdas_por_segundo']} celdas/s", flush=True)

    if salida_lote and salida_celda:
        informe["equivalencia"] = comparar_paquetes(salida_celda, salida_lote)
        print(f"  equivalencia: {informe['equivalencia']}", flush=True)
        por_nombre = {m["escritor"]: m for m in informe["mediciones"]}
        lento, rapido = por_nombre["write_plan"]["segundos"], por_nombre["write_plan_batch"]["segundos"]
        informe["aceleracion"] = {
            "segundos_ahorrados": round(lento - rapido, 2),
            "factor": round(lento / rapido, 1) if rapido else None,
        }
        print(f"  aceleracion: {informe['aceleracion']}", flush=True)

    if args.memoria and args.escritor in ("ambos", "lote"):
        salida_mem = banco / "salida_lote_memoria.xlsm"
        print("Pasada extra de memoria (write_plan_batch con tracemalloc) ...", flush=True)
        informe["memoria_lote"] = medir(
            write_plan_batch, "write_plan_batch(memoria)", origen, salida_mem, cambios,
            settings.ZK_PATH, medir_memoria=True,
        )
        print(f"  -> pico {informe['memoria_lote']['memoria_pico_mb']} MB", flush=True)

    # El origen productivo debe seguir intacto (nunca se abrio en escritura).
    informe["xlsm_productivo_intacto"] = (
        integrity_service.compute_sha256(settings.EXCEL_PATH) == hash_origen
    )

    destino = args.salida_json or (banco / "informe.json")
    destino.write_text(json.dumps(informe, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nInforme: {destino}", flush=True)
    print(json.dumps(informe, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
