"""Carga y comparacion de BD_PRODUCTOS contra Supabase (fases 1-2 de docs/MIGRACION_SUPABASE_PLAN.md).

Lee el XLSM SOLO LECTURA (misma cache del backend); nunca escribe en el. Escribe unicamente en la tabla
`productos` de Supabase via REST. Variables de entorno: SUPABASE_URL, SUPABASE_SERVICE_KEY.

  python scripts/supabase_productos.py cargar     # upsert de todas las filas por modelo_norm
  python scripts/supabase_productos.py comparar   # 0 diferencias = criterio de salida de la fase 2
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402
from app.services.excel_reader import get_bd_productos_cache  # noqa: E402
from app.utils.normalization import normalize_modelo  # noqa: E402

MAPA = json.loads((Path(__file__).resolve().parents[2] / "supabase" / "mapa_columnas.json").read_text("utf-8"))
LOTE = 500


def _txt(v):
    if v is None:
        return None
    s = v.isoformat() if hasattr(v, "isoformat") else str(v)
    return s if s.strip() != "" else None


def filas_excel() -> dict[str, dict]:
    cache = get_bd_productos_cache(get_settings())
    out: dict[str, dict] = {}
    for r in cache.rows:
        clave = normalize_modelo(r.values.get("Modelo")).normalized
        if not clave:
            continue
        if clave in out:
            raise SystemExit(f"Modelo duplicado en el Excel: {clave}")
        out[clave] = {col: _txt(r.values.get(h)) for h, col in MAPA.items()}
    return out


def _cli() -> httpx.Client:
    url, key = os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_SERVICE_KEY"]
    return httpx.Client(
        base_url=f"{url}/rest/v1", timeout=120,
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )


def cargar() -> None:
    datos = filas_excel()
    filas = [{"modelo_norm": k, **v, "actualizado_por": "carga_inicial"} for k, v in datos.items()]
    with _cli() as c:
        for i in range(0, len(filas), LOTE):
            r = c.post("/productos?on_conflict=modelo_norm", json=filas[i:i + LOTE],
                       headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
            r.raise_for_status()
            print(f"{min(i + LOTE, len(filas))}/{len(filas)}")


def comparar() -> int:
    datos = filas_excel()
    remoto: dict[str, dict] = {}
    with _cli() as c:
        desde = 0
        while True:
            r = c.get("/productos?select=*&order=id", headers={"Range": f"{desde}-{desde + 999}"})
            r.raise_for_status()
            lote = r.json()
            for f in lote:
                remoto[f["modelo_norm"]] = f
            if len(lote) < 1000:
                break
            desde += 1000
    dif = [f"solo en Excel: {k}" for k in datos.keys() - remoto.keys()]
    dif += [f"solo en Supabase: {k}" for k in remoto.keys() - datos.keys()]
    for k in datos.keys() & remoto.keys():
        for col, v in datos[k].items():
            if v != remoto[k].get(col):
                dif.append(f"{k}.{col}: excel={v!r} supabase={remoto[k].get(col)!r}")
    print(f"Excel={len(datos)} Supabase={len(remoto)} diferencias={len(dif)}")
    print("\n".join(dif[:30]))
    return 1 if dif else 0


if __name__ == "__main__":
    accion = sys.argv[1] if len(sys.argv) > 1 else ""
    if accion == "cargar":
        cargar()
    elif accion == "comparar":
        sys.exit(comparar())
    else:
        raise SystemExit(__doc__)
