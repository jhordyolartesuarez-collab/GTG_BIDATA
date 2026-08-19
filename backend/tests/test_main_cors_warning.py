"""Regresión del defecto reportado 2026-08-05 (ver docs/AUTHENTICATION.md):
`_warn_if_cors_origins_mix_hosts` debe detectar la mezcla hostname/IP
literal que rompió el login real en desarrollo (cookie SameSite=lax guardada
pero nunca reenviada al dashboard)."""
from __future__ import annotations

import logging
from types import SimpleNamespace

from app.main import _warn_if_cors_origins_mix_hosts


def _settings(origins: list[str], samesite="lax", auth_enabled=True):
    return SimpleNamespace(
        AUTH_ENABLED=auth_enabled, AUTH_COOKIE_SAMESITE=samesite, cors_origins_list=origins,
    )


def test_advierte_si_mezcla_localhost_e_ip_literal(caplog):
    settings = _settings(["http://localhost:5173", "http://127.0.0.1:5173"])
    with caplog.at_level(logging.WARNING):
        _warn_if_cors_origins_mix_hosts(settings, logging.getLogger("test"))
    assert any("sitios distintos" in r.message for r in caplog.records)


def test_no_advierte_si_todos_los_origenes_son_ip_literal(caplog):
    settings = _settings(["http://127.0.0.1:5173"])
    with caplog.at_level(logging.WARNING):
        _warn_if_cors_origins_mix_hosts(settings, logging.getLogger("test"))
    assert caplog.records == []


def test_no_advierte_si_auth_deshabilitado(caplog):
    settings = _settings(["http://localhost:5173", "http://127.0.0.1:5173"], auth_enabled=False)
    with caplog.at_level(logging.WARNING):
        _warn_if_cors_origins_mix_hosts(settings, logging.getLogger("test"))
    assert caplog.records == []
