"""Middleware de tiempos por petición (Fase 2 de rendimiento, docs/RENDIMIENTO_FASE2.md)."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.core import request_timing
from app.core.request_timing import RequestTimingMiddleware


def _app(log_dir):
    app = FastAPI()

    @app.get("/api/productos/{modelo}")
    def producto(modelo: str):
        return {"modelo": modelo}

    @app.get("/api/stream")
    def stream():
        return StreamingResponse(iter([b"data: 1\n\n", b"data: 2\n\n"]), media_type="text/event-stream")

    app.add_middleware(RequestTimingMiddleware, log_dir=log_dir)
    return app


def _limpiar_logger():
    logger = logging.getLogger(request_timing._LOGGER_NAME)
    for h in list(logger.handlers):
        h.close()
        logger.removeHandler(h)


def test_toda_respuesta_lleva_server_timing(tmp_path):
    client = TestClient(_app(tmp_path))
    resp = client.get("/api/productos/ABC-1")
    assert resp.status_code == 200
    assert resp.headers["server-timing"].startswith("app;dur=")
    assert float(resp.headers["server-timing"].split("=")[1]) >= 0


def test_registra_la_plantilla_de_ruta_nunca_el_valor(tmp_path):
    _limpiar_logger()
    try:
        client = TestClient(_app(tmp_path), client=("192.168.1.20", 50000))
        client.get("/api/productos/MODELO-SECRETO?token=xyz")
        client.get("/api/stream")
        texto = (tmp_path / "tiempos_peticiones.log").read_text(encoding="utf-8")
    finally:
        _limpiar_logger()
    assert "GET /api/productos/{modelo} 200 inicio=" in texto
    assert "MODELO-SECRETO" not in texto and "token" not in texto
    # el stream pasa entero (no se acumula) y se registra con sus bytes
    assert "GET /api/stream 200" in texto and "bytes=18" in texto


def test_las_peticiones_de_la_suite_no_ensucian_el_log(tmp_path):
    _limpiar_logger()
    try:
        TestClient(_app(tmp_path)).get("/api/productos/X")
    finally:
        _limpiar_logger()
    assert not (tmp_path / "tiempos_peticiones.log").exists()


def test_sin_carpeta_de_log_solo_pone_la_cabecera(tmp_path):
    resp = TestClient(_app(None), client=("192.168.1.20", 50000)).get("/api/productos/X")
    assert "server-timing" in resp.headers
    assert list(tmp_path.iterdir()) == []


def test_la_app_real_envia_server_timing(client):
    assert "server-timing" in client.get("/api/health/live").headers


def test_el_login_no_lleva_server_timing(client):
    resp = client.post("/api/auth/login", json={"username": "no-existe", "password": "x"})
    assert "server-timing" not in resp.headers


def test_la_referencia_de_soporte_de_un_error_interno_queda_en_el_log(caplog):
    """El usuario ve "Referencia para soporte: <id>"; ese mismo id tiene que
    estar en backend.log junto a la traza para poder encontrar el error."""
    import asyncio
    import json

    from starlette.requests import Request

    from app.main import unhandled_exception_handler

    request = Request({"type": "http", "method": "GET", "path": "/api/algo", "headers": [], "query_string": b""})
    with caplog.at_level(logging.ERROR, logger="bd_mejorada"):
        resp = asyncio.run(unhandled_exception_handler(request, RuntimeError("falla de prueba")))
    cuerpo = json.loads(resp.body)
    assert resp.status_code == 500
    assert cuerpo["errors"][0]["codigo"] == "ERROR_INTERNO"
    referencia = cuerpo["request_id"]
    assert f"[referencia {referencia}]" in caplog.text
    assert "falla de prueba" not in cuerpo["errors"][0]["mensaje"]  # la excepción nunca llega al usuario
