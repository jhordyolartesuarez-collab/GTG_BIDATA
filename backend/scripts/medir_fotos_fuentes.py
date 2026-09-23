"""Mide la fluidez de captura de fuentes (Fase 6, docs/CAPTURA_FUENTES_EQUIPO.md):
catálogo de packing (frío/caliente, con la caché de
`resolver_modelos_packing_con_new`) y `agregar` con fotos realistas de
3000x4000 (~1.76MB, mismo tamaño que midió la orquestadora contra fotos
reales del celular).

Solo lectura sobre produccion: NUNCA toca `settings.BIGDATA_DIR` real --
todo corre sobre una copia temporal
(`settings.model_copy(update={"BIGDATA_DIR": tmp})`) y un Excel de
packings + ZK SINTÉTICOS, descartados al salir.

Uso:
    python scripts/medir_fotos_fuentes.py
    python scripts/medir_fotos_fuentes.py --modelos 3000 --fotos 40
"""
from __future__ import annotations

import argparse
import io
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook  # noqa: E402
from PIL import Image  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.services import foto_fuentes_service as fotos  # noqa: E402
from app.services import zk_consulta_service  # noqa: E402

TOTAL_ZK_HEADERS = ["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"]


def _build_zk(path: Path, modelos: list[str]) -> None:
    """Mismo layout mínimo que build_zk en tests/test_zk_consulta_service.py
    -- reimplementado acá (no importado) para que el script no dependa de
    tests/."""
    wb = Workbook()
    ws = wb.active
    ws.title = "CONSULTA"
    ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "CODIGO\nFAMILIA", "FAMILIA",
               "CODIGO\nSUB-FAM", "SUB-FAMILIA", "L.NEGOCIO", "ORDEN"])
    wb.create_sheet("SISTEMAS").append(
        ["modelo", "sku", "Cod_Familia", "Familia", "CodSub", "SubFamilia", "nombre", "Ordenamiento"]
    )
    ws3 = wb.create_sheet("TOTAL_ZK")
    ws3.append(TOTAL_ZK_HEADERS)
    for i, modelo in enumerate(modelos):
        ws3.append([modelo, f"SKU-{i}", f"Producto {modelo}", "MARCA", "FAM", "SUB", "MAQUINARIA", str(i), "VIGENTE"])
    wb.save(path)
    wb.close()


def _build_packing_source(path: Path, prefijo: str, numero: int, modelos: list[str]) -> None:
    """Mismo layout exacto que el archivo real DESCARGA CONTENEDORES.xlsx
    (ver resolver_modelos_packing_con_new): 3 filas libres, encabezado en
    la 4."""
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    ws.append([]); ws.append([]); ws.append([])
    ws.append(["Item", "CODIGO", "X", "Y", "Nª PCK", "Nª DESC PCK", "Descripcion", "NEW"])
    for i, modelo in enumerate(modelos, start=1):
        ws.append([i, modelo, None, None, numero, f"{prefijo}-{numero}-{i:03d}", f"desc {modelo}", "NEW"])
    wb.save(path)
    wb.close()


def _jpg_realista() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (3000, 4000), "red").save(buf, "JPEG", quality=90)
    return buf.getvalue()


def medir_catalogo(settings, prefijo: str, numero: int, n_modelos: int) -> None:
    print(f"\n--- Catálogo: {n_modelos} modelos en el Excel de packings ---")
    zk_consulta_service.invalidate_cache()
    t0 = time.perf_counter()
    tarjetas = fotos.catalogo_packing(settings, prefijo, numero)
    frio_ms = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter()
    fotos.catalogo_packing(settings, prefijo, numero)
    caliente_ms = (time.perf_counter() - t0) * 1000
    print(f"  frío:     {frio_ms:8.1f} ms")
    print(f"  caliente: {caliente_ms:8.1f} ms  ({len(tarjetas)} tarjetas)")


def medir_agregar(settings, prefijo: str, numero: int, modelo: str, n_fotos: int) -> None:
    jpg = _jpg_realista()
    print(f"\n--- agregar: {n_fotos} fotos de {len(jpg) / 1024:.0f} KB (3000x4000) ---")
    tiempos = []
    for _ in range(n_fotos):
        t0 = time.perf_counter()
        fotos.agregar(settings, "PACKING", modelo, "MAN", jpg, prefijo=prefijo, numero=numero)
        tiempos.append((time.perf_counter() - t0) * 1000)
    for i in sorted({0, min(19, n_fotos - 1), n_fotos - 1}):
        print(f"  foto {i + 1:>3}: {tiempos[i]:8.1f} ms")
    print(f"  total {n_fotos} fotos: {sum(tiempos) / 1000:.2f} s")

    # Sanity funcional -- no solo velocidad: el PDF diferido tiene que armar
    # las N páginas cuando alguien lo pide de verdad (resolver_fuentes_bigdata).
    t0 = time.perf_counter()
    fuentes = fotos.resolver_fuentes_bigdata(settings, modelo)
    armado_ms = (time.perf_counter() - t0) * 1000
    n_paginas = len(PdfReader(fuentes["archivos"]["MAN"]).pages)
    estado = "OK" if n_paginas == n_fotos else f"FALLA (esperaba {n_fotos})"
    print(f"  resolver_fuentes_bigdata (arma el PDF diferido): {armado_ms:8.1f} ms -- {n_paginas} páginas [{estado}]")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--modelos", type=int, default=3000, help="modelos sintéticos en el Excel de packings/ZK")
    ap.add_argument("--fotos", type=int, default=40, help="fotos a subir con agregar")
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="medir_fotos_fuentes_"))
    try:
        modelos = [f"MOD-{i:05d}" for i in range(args.modelos)]
        pipeline_dir = tmp / "pipeline"
        pipeline_dir.mkdir()
        contenedores = tmp / "contenedores.xlsx"
        _build_packing_source(contenedores, "P2026", 1, modelos)
        (pipeline_dir / "config.json").write_text(json.dumps({
            "packings": {"source_excel": str(contenedores), "sheet": "GNRL", "header_row": 4, "modelo_col": "CODIGO"},
        }), encoding="utf-8")

        zk_path = tmp / "zk.xlsx"
        _build_zk(zk_path, modelos)

        settings = get_settings().model_copy(update={
            "BIGDATA_DIR": tmp / "BIGDATA",
            "META_DB_PATH": tmp / "meta.sqlite3",
            "ZK_PATH": zk_path,
            "TOGROUP_PIPELINE_DIR": pipeline_dir,
            "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe",
        })

        medir_catalogo(settings, "P2026", 1, args.modelos)
        medir_agregar(settings, "P2026", 1, modelos[0], args.fotos)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
