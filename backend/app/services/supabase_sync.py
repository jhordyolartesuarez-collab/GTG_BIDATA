"""Reflejo de guardados reales en Supabase (fase 4 de docs/MIGRACION_SUPABASE_PLAN.md).

Tras un guardado COMPLETED en el Excel (que sigue siendo la fuente de verdad), copia a Supabase las filas
tocadas tal como quedaron en el libro (incluidas CJ/CK/CL). Mejor esfuerzo, en segundo plano: un fallo aqui
NUNCA afecta el guardado; se registra y la comparacion diaria (scripts/supabase_productos.py comparar) lo
detecta. Solo escribe en Supabase; no toca el Excel. Apagado por defecto (SUPABASE_SYNC=false).
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.utils.normalization import normalize_modelo

logger = get_logger()
_MAPA = Path(__file__).resolve().parents[3] / "supabase" / "mapa_columnas.json"


def _txt(v):
    if v is None:
        return None
    s = v.isoformat() if hasattr(v, "isoformat") else str(v)
    return s if s.strip() != "" else None


def reflejar(settings: Settings, modelos: list[str], usuario: str) -> int:
    """Sincroniza esos modelos desde el libro recien guardado. Devuelve cuantas filas subio."""
    from app.services.excel_reader import get_bd_productos_cache

    mapa: dict[str, str] = json.loads(_MAPA.read_text("utf-8"))
    cache = get_bd_productos_cache(settings, force_reload=True)
    filas = []
    for m in dict.fromkeys(normalize_modelo(x).normalized for x in modelos):
        pos = cache.index_modelo.get(m)
        if m and pos is not None:
            vals = cache.rows[pos].values
            filas.append({"modelo_norm": m, **{col: _txt(vals.get(h)) for h, col in mapa.items()}, "actualizado_por": usuario})
    if not filas:
        return 0
    llave = settings.SUPABASE_SERVICE_KEY
    with httpx.Client(
        base_url=settings.SUPABASE_URL.rstrip("/") + "/rest/v1", timeout=60,
        headers={"apikey": llave, "Authorization": f"Bearer {llave}", "Content-Type": "application/json",
                 "Prefer": "resolution=merge-duplicates,return=minimal"},
    ) as c:
        c.post("/productos?on_conflict=modelo_norm", json=filas).raise_for_status()
    return len(filas)


def reflejar_en_segundo_plano(settings: Settings, modelos: list[str], usuario: str) -> None:
    if not (settings.SUPABASE_SYNC and settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY and modelos):
        return

    def _run() -> None:
        try:
            n = reflejar(settings, modelos, usuario)
            logger.info("Supabase: %s fila(s) reflejadas tras el guardado", n)
        except Exception as exc:  # noqa: BLE001 -- nunca debe afectar al guardado
            logger.warning("Supabase: no se pudo reflejar el guardado (%s: %s)", type(exc).__name__, exc)

    threading.Thread(target=_run, name="supabase-reflejo", daemon=True).start()
