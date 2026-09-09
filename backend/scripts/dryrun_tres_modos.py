"""Ensayo aislado de los TRES modos de ACTUALIZAR DATA -- seccion 8 del
encargo (fase 2026-08-27).

Cada modo recibe su propio analisis, su propio plan, su propio `operation_id`,
su propia copia descartable y su propio registro en `update_data_dryruns`.
Ninguna copia se reutiliza entre modos: `update_data_dryrun_service.ejecutar()`
copia siempre `settings.EXCEL_PATH` de nuevo.

Solo lectura sobre produccion. No reemplaza nada, no ejecuta commit productivo
y no toca ZK. Verifica al final que XLSM y ZK productivos siguen con el mismo
hash que al empezar.

Uso:
    python scripts/dryrun_tres_modos.py
    python scripts/dryrun_tres_modos.py --modos SOLO_CAMBIOS_SUSTANTIVOS
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import actualizar_data_service as ads  # noqa: E402
from app.services import integrity_service  # noqa: E402
from app.services import update_data_dryrun_service as dryrun_service  # noqa: E402
from app.services import update_data_plan_service as plan_service  # noqa: E402

USUARIO = "fase_2026_08_27_lote"


def _identidad(celda: dict) -> tuple:
    return (
        celda["clave"], celda["modelo"], celda["sku"], celda["excel_row"],
        celda["campo"], celda["valor_actual"], celda["valor_propuesto"],
        celda["clasificacion"],
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modos", nargs="*", default=list(plan_service.MODOS))
    ap.add_argument("--salida-json", type=Path,
                    default=Path(__file__).resolve().parents[2] / "reports" / "dryrun_tres_modos.json")
    args = ap.parse_args()

    settings = get_settings()
    hash_xlsm_inicial = integrity_service.compute_sha256(settings.EXCEL_PATH)
    hash_zk_inicial = integrity_service.compute_sha256(settings.ZK_PATH)
    print(f"XLSM inicial: {hash_xlsm_inicial}")
    print(f"ZK   inicial: {hash_zk_inicial}\n")

    informe: dict = {
        "hash_xlsm_inicial": hash_xlsm_inicial,
        "hash_zk_inicial": hash_zk_inicial,
        "modos": {},
    }
    conjuntos: dict[str, set] = {}

    for modo in args.modos:
        print(f"=== {modo} ===", flush=True)

        t0 = time.perf_counter()
        analisis = ads.analizar(settings)
        t_analisis = time.perf_counter() - t0

        candidatas = plan_service.celdas_candidatas(analisis, modo)
        conjuntos[modo] = {_identidad(c) for c in candidatas}
        print(f"  analisis {t_analisis:.2f}s -- {len(candidatas)} celdas candidatas", flush=True)

        t0 = time.perf_counter()
        plan = plan_service.crear_plan(settings, analisis, usuario=USUARIO, modo=modo)
        t_plan = time.perf_counter() - t0
        print(f"  plan {plan['plan_id']} creado en {t_plan:.2f}s "
              f"({plan['celdas']} celdas, {plan['productos']} productos)", flush=True)

        t0 = time.perf_counter()
        resultado = dryrun_service.ejecutar(settings, plan["plan_id"], usuario=USUARIO)
        t_dryrun = time.perf_counter() - t0

        fallos = list(resultado.invariantes_fallos)
        print(f"  ensayo {resultado.operation_id} -> {resultado.resultado} en {t_dryrun:.1f}s "
              f"({resultado.celdas_escritas} celdas escritas)", flush=True)
        if fallos:
            print(f"  !! invariantes rotas: {fallos}", flush=True)

        informe["modos"][modo] = {
            "analisis_s": round(t_analisis, 2),
            "crear_plan_s": round(t_plan, 2),
            "dryrun_s": round(t_dryrun, 1),
            "plan_id": plan["plan_id"],
            "operation_id": resultado.operation_id,
            "celdas_candidatas": len(candidatas),
            "plan_celdas": plan["celdas"],
            "plan_productos": plan["productos"],
            "celdas_previstas": resultado.celdas_previstas,
            "celdas_escritas": resultado.celdas_escritas,
            "celdas_omitidas": resultado.celdas_omitidas,
            "conflictos": resultado.conflictos,
            "cambios_sustantivos": resultado.cambios_sustantivos,
            "normalizaciones": resultado.normalizaciones,
            "hash_inicial_copia": resultado.hash_inicial,
            "hash_final_copia": resultado.hash_final,
            "resultado": resultado.resultado,
            "invariantes_fallos": fallos,
            "invariantes_falsas": sorted(
                k for k, v in (resultado.invariantes or {}).items() if v is False
            ),
            "duracion_ms_servicio": round(resultado.duracion_ms, 1),
            "memoria_pico_kb": round(resultado.memoria_pico_kb, 1),
        }
        print(flush=True)

    # Particion por identidad de celda (seccion 9), si se corrieron los tres.
    if set(plan_service.MODOS) <= set(conjuntos):
        s = conjuntos["SOLO_CAMBIOS_SUSTANTIVOS"]
        n = conjuntos["SOLO_NORMALIZACIONES"]
        c = conjuntos["CAMBIOS_Y_NORMALIZACIONES"]
        informe["particion"] = {
            "interseccion_vacia": not (s & n),
            "union_exacta": c == (s | n),
            "sustantivo": len(s), "normalizacion": len(n), "combinado": len(c),
            "suma_cardinales_coincide": len(s) + len(n) == len(c),
        }
        print(f"particion: {informe['particion']}", flush=True)

    hash_xlsm_final = integrity_service.compute_sha256(settings.EXCEL_PATH)
    hash_zk_final = integrity_service.compute_sha256(settings.ZK_PATH)
    informe["hash_xlsm_final"] = hash_xlsm_final
    informe["hash_zk_final"] = hash_zk_final
    informe["produccion_intacta"] = (
        hash_xlsm_final == hash_xlsm_inicial and hash_zk_final == hash_zk_inicial
    )
    print(f"\nXLSM final: {hash_xlsm_final}")
    print(f"ZK   final: {hash_zk_final}")
    print(f"produccion intacta: {informe['produccion_intacta']}")

    args.salida_json.parent.mkdir(parents=True, exist_ok=True)
    args.salida_json.write_text(json.dumps(informe, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nInforme: {args.salida_json}")
    return 0 if informe["produccion_intacta"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
