"""Ejecuta la migración global CJ/CK/CL contra las rutas PRODUCTIVAS reales.

De solo lectura sobre producción: audita, genera una copia CANDIDATA en la
carpeta local de evidencias del proyecto y la verifica. **Nunca reemplaza el
XLSM productivo** -- no existe código aquí que lo haga, igual que no existe
endpoint que lo haga.

    python scripts/run_global_cjckcl_migration.py --audit-only
    python scripts/run_global_cjckcl_migration.py

Las rutas salen de `.env` vía `get_settings()`; este script no contiene
ninguna ruta literal.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services import global_calculated_columns_migration_service as gm  # noqa: E402
from app.services import integrity_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-only", action="store_true",
                         help="Solo auditar; no generar la copia candidata.")
    parser.add_argument("--usuario", default="JOLARTE")
    args = parser.parse_args()

    settings = get_settings()
    print(f"Origen : {settings.EXCEL_PATH.name}")
    print(f"ZK     : {settings.ZK_PATH.name}")
    print(f"Reglas : {gm.RULES_VERSION}   Código: {gm.code_version()}")

    hash_inicial = integrity_service.compute_sha256(settings.EXCEL_PATH)
    zk_inicial = integrity_service.compute_sha256(settings.ZK_PATH)
    print(f"SHA-256 XLSM (inicio): {hash_inicial}")
    print(f"SHA-256 ZK   (inicio): {zk_inicial}")

    bloqueos = gm.check_blockers(settings)
    print(f"Bloqueos del proyecto: {bloqueos or 'ninguno'}")

    t0 = time.perf_counter()
    operation_id = gm.run_audit_operation(
        settings, usuario=args.usuario, motivo="Migración global CJ/CK/CL, fase 1",
    )
    print(f"\n[AUDITORÍA] operation_id={operation_id}  ({time.perf_counter() - t0:.1f}s)")
    estado = gm.load_state(settings, operation_id)
    resumen = estado["resumen"]
    for clave in ("total_productos", "rango_migrado", "filas_que_cambiaran", "filas_ya_migradas",
                   "filas_bloqueadas", "modelos_no_encontrados_en_zk", "modelos_ambiguos_en_zk",
                   "estructura_problemas", "grupos_compartidos_cruzados"):
        print(f"   {clave:32s} {resumen.get(clave)}")
    print(f"   naturaleza_diferencias           "
          f"{json.dumps(resumen.get('naturaleza_diferencias'), ensure_ascii=False)}")
    print(f"   estado                           {estado['estado']}")

    if estado["estado"] == "BLOCKED":
        print("\nHay bloqueantes: no se genera copia candidata.")
        return 2
    if args.audit_only:
        return 0

    t1 = time.perf_counter()
    resultado = gm.run_candidate_operation(settings, operation_id, usuario=args.usuario)
    print(f"\n[CANDIDATA] {resultado['estado']}  ({time.perf_counter() - t1:.1f}s)")
    print(f"   archivo : {resultado['archivo']}")
    print(f"   carpeta : {gm.candidate_dir(settings)}")
    ver = resultado["verificacion"]
    print(f"   verificación: passed={ver['passed']}  fallos={ver['fallos']}")
    print(f"   celdas      : {json.dumps(ver['comparacion_celdas'], ensure_ascii=False)}")
    print(f"   componentes : {json.dumps(ver['comparacion_componentes'], ensure_ascii=False)}")

    hash_final = integrity_service.compute_sha256(settings.EXCEL_PATH)
    zk_final = integrity_service.compute_sha256(settings.ZK_PATH)
    print(f"\nSHA-256 XLSM (fin): {hash_final}")
    print(f"SHA-256 ZK   (fin): {zk_final}")
    intacto = hash_final == hash_inicial and zk_final == zk_inicial
    print(f"PRODUCCIÓN INTACTA: {intacto}")
    return 0 if intacto else 1


if __name__ == "__main__":
    raise SystemExit(main())
