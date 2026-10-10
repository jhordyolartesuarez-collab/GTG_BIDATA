"""Reflejo de guardados en Supabase: apagado por defecto y payload correcto (sin red)."""
from __future__ import annotations

from app.core.config import get_settings
from app.services import supabase_sync
from app.services.excel_reader import get_bd_productos_cache


class _Resp:
    def raise_for_status(self):
        pass


class _Cliente:
    enviados: list = []

    def __init__(self, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, json):
        _Cliente.enviados.append((url, json))
        return _Resp()


def test_apagado_no_hace_nada(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "SUPABASE_SYNC", False)
    monkeypatch.setattr(supabase_sync.threading, "Thread", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    supabase_sync.reflejar_en_segundo_plano(s, ["X"], "u")


def test_reflejar_sube_la_fila_con_las_90_columnas(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setattr(s, "SUPABASE_SERVICE_KEY", "k")
    monkeypatch.setattr(supabase_sync.httpx, "Client", _Cliente)
    modelo = str(get_bd_productos_cache(s).rows[0].values["Modelo"])
    assert supabase_sync.reflejar(s, [modelo, "NO-EXISTE-XYZ"], "tester") == 1
    url, filas = _Cliente.enviados[-1]
    assert url.startswith("/productos?on_conflict=modelo_norm") and len(filas) == 1
    assert filas[0]["modelo"] == modelo and filas[0]["actualizado_por"] == "tester" and "ft_web" in filas[0]
