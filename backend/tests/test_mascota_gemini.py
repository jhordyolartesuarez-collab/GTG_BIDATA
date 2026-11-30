"""Cerebro Gemini de la mascota (fase 5): apagado sin clave, archivos solo de código/docs, y la conversación
vuelve tal cual (firmas de pensamiento incluidas)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.services import mascota_gemini_service as cerebro


def _settings(tmp_path, clave=None):
    return SimpleNamespace(PROJECT_ROOT=tmp_path, MASCOTA_GEMINI_API_KEY=SecretStr(clave) if clave else None,
                           MASCOTA_GEMINI_MODEL="m", MASCOTA_GEMINI_TIMEOUT_SECONDS=5)


def test_sin_clave_queda_apagado(tmp_path):
    with pytest.raises(cerebro.MascotaIaApagadaError):
        cerebro.pensar(_settings(tmp_path), "U", "ADMINISTRADOR", [{"role": "user", "parts": [{"text": "hola"}]}],
                       [], "/", "", False)


def test_solo_lee_codigo_y_documentacion(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "MASCOTA.md").write_text("# Mascota\nla tecla |", encoding="utf-8")
    (tmp_path / ".env").write_text("MASCOTA_GEMINI_API_KEY=secreta", encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "x.md").write_text("dato", encoding="utf-8")
    s = _settings(tmp_path)
    assert cerebro.leer_archivo(s, "docs/MASCOTA.md").startswith("# Mascota")
    for ruta in (".env", "docs/../.env", "data/x.md", "/etc/passwd", "..\\..\\.env"):
        assert cerebro.leer_archivo(s, ruta).startswith("No puedo leer")
    assert cerebro.buscar_en_codigo(s, "TECLA") == ["docs/MASCOTA.md:2: la tecla |"]
    assert cerebro.buscar_en_codigo(s, "secreta") == []


def test_devuelve_el_content_tal_cual_y_archivos_solo_con_permiso(tmp_path, monkeypatch):
    enviados = []
    content = {"role": "model", "parts": [{"functionCall": {"name": "buscar_repuestos", "args": {"texto": "bomba"}},
                                           "thoughtSignature": "firma"}]}

    def falso_post(url, headers, json, timeout):
        enviados.append(json)
        return SimpleNamespace(status_code=200, json=lambda: {"candidates": [{"content": content}]})

    monkeypatch.setattr(cerebro.httpx, "post", falso_post)
    s = _settings(tmp_path, "clave")
    conversa = [{"role": "user", "parts": [{"text": "repuestos de bomba"}]}]
    assert cerebro.pensar(s, "U", "SOLICITANTE", conversa, [{"ruta": "/almacen", "nombre": "Almacén"}], "/", "", False) == content
    nombres = {f["name"] for f in enviados[0]["tools"][0]["functionDeclarations"]}
    assert "buscar_repuestos" in nombres and "leer_archivo" not in nombres
    ofrecer = next(f for f in enviados[0]["tools"][0]["functionDeclarations"] if f["name"] == "ofrecer_pantalla")
    assert ofrecer["parameters"]["required"] == ["ruta"]  # la etiqueta es opcional
    assert "/almacen = Almacén" in enviados[0]["systemInstruction"]["parts"][0]["text"]
    assert "empaque = Pendientes de Empaque" in enviados[0]["systemInstruction"]["parts"][0]["text"]
    cerebro.pensar(s, "U", "ADMINISTRADOR", conversa, [], "/", "", True)
    assert "leer_archivo" in {f["name"] for f in enviados[1]["tools"][0]["functionDeclarations"]}


def test_sin_cuota_lo_dice(tmp_path, monkeypatch):
    monkeypatch.setattr(cerebro.httpx, "post", lambda *a, **k: SimpleNamespace(status_code=429, json=dict))
    with pytest.raises(cerebro.MascotaIaError, match="cuota"):
        cerebro.pensar(_settings(tmp_path, "clave"), "U", "R", [{"role": "user", "parts": [{"text": "x"}]}], [], "/", "", False)


def test_la_ruta_lee_el_rol_de_una_fila_de_sqlite(client, monkeypatch):
    """Incidente 2026-11-27: en producción el usuario es un `sqlite3.Row` (sin `.get`) y /pensar daba 500."""
    import sqlite3

    from app.api.routes import mascota
    from app.main import app

    fila = sqlite3.connect(":memory:")
    fila.row_factory = sqlite3.Row
    usuario = fila.execute("SELECT 'JOLARTE' AS username, 'ADMINISTRADOR' AS role").fetchone()
    monkeypatch.setitem(app.dependency_overrides, mascota._mascota, lambda: usuario)
    monkeypatch.setattr(mascota, "_con_archivos", lambda _s, _u: False)
    monkeypatch.setattr(cerebro, "pensar", lambda _s, u, rol, *_: {"role": "model", "parts": [{"text": f"{u} {rol}"}]})
    r = client.post("/api/mascota/pensar", json={"contents": [{"role": "user", "parts": [{"text": "hola"}]}]})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["content"]["parts"][0]["text"] == "JOLARTE ADMINISTRADOR"


def test_catalogo_de_lecturas_sin_flujos_archivos_ni_conciliacion():
    from app.main import app

    catalogo = cerebro.catalogo_lecturas(app.openapi())
    rutas = [linea.split("?")[0].split(":")[0] for linea in catalogo.splitlines()]
    assert "/api/products" in rutas and "/api/almacen/solicitudes" in rutas and "/api/casos" in rutas
    assert any(linea.startswith("/api/products?page,page_size,") for linea in catalogo.splitlines())
    prohibidas = [r for r in rutas if r.endswith(("/stream", "/image", "/miniatura", "/original", "/informe"))
                  or r.startswith(("/api/admin/reconciliation", "/api/mascota"))]
    assert prohibidas == []
    # Ninguna escritura: el catálogo sale solo de los GET.
    assert all(not linea.startswith("/api/mascota") for linea in catalogo.splitlines())
