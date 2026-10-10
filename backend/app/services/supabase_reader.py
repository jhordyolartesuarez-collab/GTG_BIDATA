"""Lectura de BD_PRODUCTOS desde Supabase (fase 3 de docs/MIGRACION_SUPABASE_PLAN.md). Solo lectura.

Devuelve lo mismo que `excel_reader._load_workbook_rows`: (ColumnMap, [ProductRow]) con los valores keyed por el
encabezado real del Excel. Todo llega como texto (la tabla guarda text), vacios como None.
Activo solo con DATA_SOURCE=supabase; el Excel sigue siendo la fuente por defecto.
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx

from app.core.config import Settings
from app.core.exceptions import ExcelReadError
from app.utils.column_mapping import ColumnMap, build_column_map

# parents: services -> app -> backend -> raiz del repo
_MAPA = Path(__file__).resolve().parents[3] / "supabase" / "mapa_columnas.json"
_PAGINA = 1000


def cargar_filas(settings: Settings) -> tuple[ColumnMap, list]:
    from app.services.excel_reader import ProductRow  # import local: evita un ciclo

    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_KEY:
        raise ExcelReadError("DATA_SOURCE=supabase pero faltan SUPABASE_URL / SUPABASE_SERVICE_KEY en .env.")
    mapa: dict[str, str] = json.loads(_MAPA.read_text("utf-8"))  # encabezado Excel -> columna SQL, en orden A..CL
    headers = list(mapa)
    llave = settings.SUPABASE_SERVICE_KEY
    filas: list[ProductRow] = []
    try:
        with httpx.Client(
            base_url=settings.SUPABASE_URL.rstrip("/") + "/rest/v1", timeout=60,
            headers={"apikey": llave, "Authorization": f"Bearer {llave}"},
        ) as c:
            desde = 0
            while True:
                r = c.get("/productos?select=*&order=id", headers={"Range": f"{desde}-{desde + _PAGINA - 1}"})
                r.raise_for_status()
                lote = r.json()
                for f in lote:
                    filas.append(ProductRow(
                        excel_row=len(filas) + 2,  # solo orden; no hay fila de Excel real
                        values={h: f.get(col) for h, col in mapa.items()},
                    ))
                if len(lote) < _PAGINA:
                    break
                desde += _PAGINA
    except httpx.HTTPError as exc:
        raise ExcelReadError(f"No se pudo leer BD_PRODUCTOS desde Supabase: {type(exc).__name__}") from exc
    return build_column_map(headers), filas
