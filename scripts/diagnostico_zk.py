"""Diagnóstico de integridad de TOTAL_ZK — SOLO LECTURA.

`CODIGO` es la clave de negocio con la que se determina VIGENTE y debe ser
única. Este diagnóstico la comprueba sobre el archivo REAL configurado en
`.env`, y es explícito a propósito: la suite unitaria usa fixtures y no
depende del contenido de un archivo que mantiene otro equipo y que puede
cambiar en cualquier momento.

No modifica ningún Excel. No escribe nada salvo el informe local que se pida
con `--informe`, que queda ignorado por Git.

Uso
---
    python scripts/diagnostico_zk.py                 # resumen en consola
    python scripts/diagnostico_zk.py --json          # salida estructurada
    python scripts/diagnostico_zk.py --informe reports/zk_integridad.json
    python scripts/diagnostico_zk.py --sin-productos # no abre BD_PRODUCTOS

Código de salida
----------------
    0 OK           sin duplicados
    1 ADVERTENCIA  duplicados idénticos, sin producto vinculado
    2 RIESGO       duplicados que describen artículos distintos, sin producto
    3 BLOQUEANTE   hay productos afectados, o ESTADO contradictorio
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.services import zk_integrity_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Integridad de TOTAL_ZK (solo lectura).")
    parser.add_argument("--json", action="store_true", help="Salida estructurada por stdout.")
    parser.add_argument("--informe", metavar="RUTA", help="Guarda el informe completo en un archivo local.")
    parser.add_argument("--sin-productos", action="store_true",
                        help="No abre BD_PRODUCTOS (más rápido; no calcula productos vinculados).")
    args = parser.parse_args()

    settings = get_settings()
    diag = zk_integrity_service.diagnosticar(settings, incluir_productos=not args.sin_productos)

    payload = asdict(diag)
    payload["codigo_salida"] = diag.codigo_salida

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(zk_integrity_service.formato_resumen(diag))
        if diag.severidad != "OK":
            print("\n  El sistema NUNCA elige una de las filas duplicadas ni resuelve el")
            print("  conflicto por el orden físico: un producto que use un CODIGO duplicado")
            print("  queda AMBIGUO y su edición se bloquea. La corrección corresponde al")
            print("  responsable del archivo ZK. Ver docs/ZK_INTEGRIDAD.md.")

    if args.informe:
        destino = Path(args.informe)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nInforme local escrito en {destino} (ignorado por Git).")

    return diag.codigo_salida


if __name__ == "__main__":
    raise SystemExit(main())
