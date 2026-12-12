import pytest

import inspector_conexion as ic


def test_una_falla_suelta_no_es_caida_y_dos_seguidas_si():
    respuestas = iter([(False, "TimeoutError"), (True, "200 300ms")])
    assert ic.con_reintento(lambda: next(respuestas)) == (True, "200 300ms (2º intento; 1º: TimeoutError)")
    assert ic.con_reintento(lambda: (False, "TimeoutError")) == (False, "TimeoutError")


def test_funnel_apagado_no_se_prueba_y_sin_salida_se_senala_la_pc(monkeypatch):
    monkeypatch.setattr(ic, "relays_funnel", lambda: pytest.fail("con TAILSCALE_FUNNEL=false no se consulta"))
    monkeypatch.setattr(ic, "get", lambda url, cabeceras=None: (url.startswith("http://127.0.0.1"), "x"))
    env = {"TAILSCALE_FUNNEL": "false", "SUPABASE_URL": "https://s", "SUPABASE_SERVICE_KEY": "k"}
    estados = {nombre: ok for nombre, ok, _ in ic.ronda(env)}
    assert estados == {"backend": True, "app": False, "netlify": False, "cloudflare": False, "supabase": False, "salida a internet": False}


def test_un_200_con_la_pagina_en_vez_de_la_api_es_falla(monkeypatch):
    class R:
        status = 200
        headers = {"Content-Type": "text/html; charset=utf-8"}
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda *a: None  # noqa: E731
    monkeypatch.setattr(ic.urllib.request, "urlopen", lambda *a, **k: R())
    assert ic.get("https://x/api/health/live") == (False, "200 pero no es la API")
    R.headers = {"Content-Type": "application/json"}
    assert ic.get("https://x/api/health/live")[0] is True
