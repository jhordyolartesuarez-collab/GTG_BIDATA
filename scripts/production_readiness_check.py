"""CLI de solo lectura para el precheck productivo (fase de endurecimiento
previo a producción SMB, 2026-08-06, sección 6/7 del encargo). Reutiliza
`app.services.production_readiness_service.check_readiness` -- la MISMA
lógica que usa `GET /api/status/production-readiness`, ninguna duplicada.
Nunca escribe Excel, nunca cambia `.env`, nunca habilita interruptores.

Uso: backend/.venv/Scripts/python.exe scripts/production_readiness_check.py [--json]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.services.production_readiness_service import check_readiness  # noqa: E402


def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    settings = get_settings()
    report = check_readiness(settings)

    if as_json:
        print(report.model_dump_json(indent=2))
    else:
        print("=== PRECHECK PRODUCTIVO GTG.BIDATA (solo lectura) ===")
        print(f"Generado: {report.generado_en}")
        print(f"ENTORNO EVALUADO: {report.entorno}")
        print()
        for c in report.checks:
            marca = "OK  " if c.ok else ("!!  " if c.critico else "adv ")
            print(f"[{marca}] {c.nombre}: {c.detalle}")
        print()
        print(f"NIVEL: {report.nivel}")
        print(report.resumen)

    return 0 if report.nivel != "BLOQUEADO" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
