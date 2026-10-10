"""Lectura de solo lectura para el Excel de diseño (token Bearer propio)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services.excel_reader import get_bd_productos_cache

URL = "/api/lectura/productos"


@pytest.fixture
def tc(monkeypatch):
    monkeypatch.setattr(get_settings(), "LECTURA_DISENO_TOKEN", "t-prueba")
    return TestClient(app, base_url="http://127.0.0.1")


def _h(token="t-prueba"):
    return {"Authorization": f"Bearer {token}"}


def test_sin_token_o_token_malo_no_entra(tc):
    assert tc.post(URL, json={}).status_code == 401
    assert tc.post(URL, json={}, headers=_h("otro")).status_code == 401


def test_desactivado_si_no_hay_token_configurado(monkeypatch):
    monkeypatch.setattr(get_settings(), "LECTURA_DISENO_TOKEN", "")
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.post(URL, json={}, headers=_h("")).status_code == 404


def test_devuelve_modelos_pedidos_en_orden_y_reporta_faltantes(tc, settings):
    modelos = [r.values["Modelo"] for r in get_bd_productos_cache(settings).rows[:3]]
    pedido = [str(modelos[2]), "NO-EXISTE-XYZ", str(modelos[0])]
    d = tc.post(URL, json={"modelos": pedido}, headers=_h()).json()
    assert [str(f["Modelo"]) for f in d["filas"]] == [str(modelos[2]), str(modelos[0])]
    assert d["no_encontrados"] == ["NO-EXISTE-XYZ"]
    assert "AVANCE" in d["filas"][0] and "FT. WEB" in d["filas"][0]


def test_sin_modelos_devuelve_toda_la_base_y_solo_vigente_filtra(tc, settings):
    todos = tc.post(URL, json={}, headers=_h()).json()
    assert todos["total"] == len(get_bd_productos_cache(settings).rows)
    vig = tc.post(URL, json={"solo_vigente": True}, headers=_h()).json()
    assert 0 < vig["total"] <= todos["total"]
    assert all(str(f["VIGENTE"]).strip().upper() == "VIGENTE" for f in vig["filas"])
