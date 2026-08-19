"""CLI de la publicación selectiva de los dos Excel oficiales hacia la carpeta
productiva (sección 16 del encargo del 2026-08-07). Reutiliza
`app.services.source_publication_service` -- ninguna lógica duplicada aquí.

Por defecto SOLO ANALIZA (no copia nada). Publicar exige `--publicar`, que es
la única forma de que este script escriba en la red.

Uso:
    backend/.venv/Scripts/python.exe scripts/publicar_fuentes_productivas.py
    backend/.venv/Scripts/python.exe scripts/publicar_fuentes_productivas.py --publicar --usuario NOMBRE
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.services import source_publication_service as sps  # noqa: E402


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(errors="replace")  # el log/consola de Windows no es UTF-8
    publicar = "--publicar" in argv
    usuario = "operador"
    if "--usuario" in argv:
        usuario = argv[argv.index("--usuario") + 1]

    settings = get_settings()
    plan = sps.plan(settings)

    print("=" * 78)
    print("PUBLICACION SELECTIVA DE FUENTES OFICIALES -> CARPETA PRODUCTIVA")
    print("=" * 78)
    print(f"Carpeta productiva : {settings.PRODUCTION_ROOT}")
    print(f"Generado           : {plan.generado_en}")
    print()
    for a in plan.archivos:
        print(f"  {a.nombre}")
        print(f"    estado        : {a.estado}")
        print(f"    motivo        : {a.motivo}")
        print(f"    hash local    : {(a.hash_origen or 'NO EXISTE')[:32]}")
        print(f"    hash productivo: {(a.hash_destino or 'NO EXISTE')[:32]}")
        if a.operacion_administrada:
            print(f"    operacion GTG : {a.operacion_administrada}")
        print()

    print("-" * 78)
    print(f"RESUMEN: {plan.resumen}")
    print("-" * 78)

    if plan.bloqueados:
        print()
        print("No se publica nada: hay archivos BLOQUEADOS (ver motivo arriba).")
        print("Una divergencia administrada requiere decision explicita del usuario:")
        print("publicar el local encima descartaria lo que GTG.BIDATA ya guardo.")
        return 2

    if not plan.a_publicar:
        return 0

    if not publicar:
        print()
        print("Modo analisis. Para publicar de verdad: --publicar --usuario <nombre>")
        return 0

    result = sps.publish(settings, plan, usuario=usuario)
    print()
    print(f"RESULTADO: {result.mensaje}")
    for nombre, h in result.hashes_finales.items():
        print(f"  {nombre}: hash productivo = {h}")
    for nombre, b in result.backups.items():
        print(f"  respaldo {nombre}: {b}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
