"""Cuentas espejo de solo lectura en Supabase Auth: apagado por defecto y llamadas correctas (sin red)."""
from __future__ import annotations

from app.core.config import get_settings
from app.services import supabase_lectura


class _Resp:
    def __init__(self, cuerpo=None):
        self._cuerpo = cuerpo or {}

    def raise_for_status(self):
        pass

    def json(self):
        return self._cuerpo


class _Cliente:
    usuarios: list = []
    llamadas: list = []

    def __init__(self, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url, params=None):
        return _Resp({"users": _Cliente.usuarios})

    def post(self, url, json):
        _Cliente.llamadas.append(("post", url, json))
        return _Resp()

    def put(self, url, json):
        _Cliente.llamadas.append(("put", url, json))
        return _Resp()

    def delete(self, url):
        _Cliente.llamadas.append(("delete", url, None))
        return _Resp()


def _config(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setattr(s, "SUPABASE_SERVICE_KEY", "k")
    monkeypatch.setattr(supabase_lectura.httpx, "Client", _Cliente)
    _Cliente.llamadas = []
    return s


def test_apagado_no_hace_nada(monkeypatch):
    s = _config(monkeypatch)
    monkeypatch.setattr(s, "SUPABASE_LECTURA_WEB", False)
    monkeypatch.setattr(supabase_lectura.threading, "Thread", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    supabase_lectura.conceder_en_segundo_plano(s, "JOLARTE", "x")
    assert supabase_lectura.revocar_si_activo(s, "JOLARTE") is True and _Cliente.llamadas == []


def test_conceder_crea_o_actualiza_con_la_marca_de_lector(monkeypatch):
    s = _config(monkeypatch)
    _Cliente.usuarios = []
    supabase_lectura.conceder(s, " JOlarte ", "clave-1")
    _Cliente.usuarios = [{"id": "u1", "email": "jolarte@gtg-bidata.invalid"}]
    supabase_lectura.conceder(s, "JOLARTE", "clave-2")
    (m1, u1, d1), (m2, u2, d2) = _Cliente.llamadas
    assert (m1, u1, d1["email"], d1["password"]) == ("post", "/users", "jolarte@gtg-bidata.invalid", "clave-1")
    assert (m2, u2, d2["password"]) == ("put", "/users/u1", "clave-2")
    assert d1["app_metadata"] == d2["app_metadata"] == {"gtg_lector": True} and d1["email_confirm"] is True


def test_revocar_borra_solo_si_existe(monkeypatch):
    s = _config(monkeypatch)
    monkeypatch.setattr(s, "SUPABASE_LECTURA_WEB", True)
    _Cliente.usuarios = [{"id": "u1", "email": "otro@gtg-bidata.invalid"}]
    assert supabase_lectura.revocar_si_activo(s, "JOLARTE") is True and _Cliente.llamadas == []
    _Cliente.usuarios.append({"id": "u2", "email": "jolarte@gtg-bidata.invalid"})
    assert supabase_lectura.revocar_si_activo(s, "jolarte") is True
    assert _Cliente.llamadas == [("delete", "/users/u2", None)]
