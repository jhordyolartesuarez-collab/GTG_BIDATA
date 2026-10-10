"""Equivalencia Excel <-> Supabase (fase 3). Se omite sin SUPABASE_URL/SUPABASE_SERVICE_KEY en el entorno."""
from __future__ import annotations

import os

import pytest

from app.core.config import get_settings
from app.services import excel_reader, supabase_reader

pytestmark = pytest.mark.skipif(
    not (os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_KEY")), reason="sin credenciales de Supabase",
)


def _t(v):
    return None if v is None or str(v).strip() == "" else (v.isoformat() if hasattr(v, "isoformat") else str(v))


def test_supabase_devuelve_lo_mismo_que_el_excel(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "SUPABASE_URL", os.environ["SUPABASE_URL"])
    monkeypatch.setattr(s, "SUPABASE_SERVICE_KEY", os.environ["SUPABASE_SERVICE_KEY"])
    excel = excel_reader.get_bd_productos_cache(s)
    cm, filas = supabase_reader.cargar_filas(s)
    assert cm.headers == excel.column_map.headers[: len(cm.headers)]
    assert len(filas) == len(excel.rows)
    por_modelo = {str(r.values["Modelo"]): r for r in filas}
    for r in excel.rows:
        rs = por_modelo[str(r.values["Modelo"])]
        for h, v in rs.values.items():
            assert _t(v) == _t(r.values.get(h)), (r.values["Modelo"], h)
