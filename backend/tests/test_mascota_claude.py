"""Modo Claude de la mascota (fase 3A, docs/MASCOTA.md). La API de Claude se
reemplaza por un doble: aquí se prueba lo nuestro (permiso, contraseña, el bucle
de herramientas, qué se puede proponer), nunca una llamada real que cuesta."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, verify_device
from app.core.config import Settings, get_settings
from app.main import app as fastapi_app
from app.models.search import SingleSearchResult
from app.services import auth_service, history_db, permisos_service
from app.services import mascota_claude_service as claude

pytest.importorskip("anthropic")  # el SDK entra con requirements.txt; sin él el modo Claude dice que falta


def _settings(tmp_path, **extra) -> Settings:
    excel, zk = tmp_path / "excel.xlsm", tmp_path / "zk.xlsx"
    excel.write_bytes(b"x")
    zk.write_bytes(b"x")
    s = Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3", LOG_DIR=tmp_path / "logs",
                 SESSION_SECRET="pytest", AUTH_ENABLED=True, **extra)
    with history_db.session(s.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="JOLARTE", password="Clave-Larga-1", role="ADMINISTRADOR")
        auth_service.create_user(conn, username="OTRO", password="Clave-Larga-1", role="ADMINISTRADOR")
        permisos_service.otorgar(conn, "JOLARTE", "MASCOTA_CLAUDE", por="pytest")
    return s


@pytest.fixture
def s(tmp_path) -> Settings:
    return _settings(tmp_path, MASCOTA_CLAUDE=True, ANTHROPIC_API_KEY="sk-prueba")


def _uso(id_: str, nombre: str, entrada: dict) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", id=id_, name=nombre, input=entrada)


def _resp(contenido: list, stop: str) -> SimpleNamespace:
    return SimpleNamespace(content=contenido, stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=100, output_tokens=20, cache_read_input_tokens=80))


class ClaudeFalso:
    """Devuelve las respuestas en orden y guarda lo que se le pidió."""

    def __init__(self, respuestas: list) -> None:
        self.respuestas = list(respuestas)
        self.pedidos: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._crear))

    def _crear(self, **kw):
        self.pedidos.append({**kw, "messages": list(kw["messages"])})
        return self.respuestas.pop(0)


@pytest.fixture
def catalogo(monkeypatch, make_product):
    producto = make_product(modelo="TEST-1")
    producto.caracteristicas[2].valor = ""  # Valor.3 (peso) vacío

    def buscar(_settings, modelo):
        encontrado = modelo == "TEST-1"
        return SingleSearchResult(encontrado=encontrado, producto=producto if encontrado else None,
                                  valor_original=modelo, valor_normalizado=modelo)

    item = SimpleNamespace(modelo="TEST-1", sku="1000", descripcion="Producto de prueba", marca="MARCA",
                           familia="FAMILIA", avance_actual=None, vigente_actual="VIGENTE", ft_web_actual="SI",
                           banderas=["peso"])
    monkeypatch.setattr(claude.search_service, "buscar_por_modelo", buscar)
    monkeypatch.setattr(claude.listing_service, "listar_productos",
                        lambda _s, **_kw: SimpleNamespace(items=[item], total_items=1, page=1, total_pages=1))
    return producto


def test_apagado_por_defecto(tmp_path):
    s = _settings(tmp_path)
    assert s.MASCOTA_CLAUDE is False
    assert claude.estado(s) == {"disponible": False, "motivo": "El modo Claude está apagado en el servidor."}
    with pytest.raises(claude.MascotaClaudeNoDisponibleError):
        claude.turno(s, "JOLARTE", None, "hola", lambda _t: None)


def test_contrasena_y_sesion(s):
    with pytest.raises(claude.MascotaClaudeSesionError):
        claude.abrir_sesion(s, "JOLARTE", "otra")
    token, segundos = claude.abrir_sesion(s, "JOLARTE", "Clave-Larga-1")
    assert segundos == 30 * 60
    claude.validar_sesion(s, token, "JOLARTE")
    with pytest.raises(claude.MascotaClaudeSesionError):
        claude.validar_sesion(s, token, "OTRO")  # el token es de quien lo pidió
    with pytest.raises(claude.MascotaClaudeSesionError):
        claude.validar_sesion(s, "inventado", "JOLARTE")


def test_turno_lee_y_propone_sin_guardar_nada(s, catalogo, monkeypatch):
    falso = ClaudeFalso([
        _resp([_uso("u1", "buscar_producto", {"modelo": "TEST-1"})], "tool_use"),
        _resp([_uso("u2", "proponer_edicion", {"modelo": "TEST-1", "motivo": "Falta el peso.",
                                                "cambios": [{"campo": "valorpunto3", "valor": "2.5 kg"}]})], "tool_use"),
        _resp([SimpleNamespace(type="text", text="Te dejé una propuesta para el peso.")], "end_turn"),
    ])
    monkeypatch.setattr(claude, "_cliente", lambda _s: falso)
    pasos: list[str] = []

    r = claude.turno(s, "JOLARTE", None, "¿Qué le falta a TEST-1?", pasos.append)

    assert r["respuesta"] == "Te dejé una propuesta para el peso."
    assert r["propuestas"] == [{"id": "P1", "modelo": "TEST-1", "motivo": "Falta el peso.", "cambios": [
        {"campo": "valorpunto3", "etiqueta": "Valor.3", "antes": "", "despues": "2.5 kg"}]}]
    assert "Buscando TEST-1…" in pasos
    # Lo que leyó Claude: el producto con sus pendientes, sin columnas internas.
    resultado = falso.pedidos[1]["messages"][-1]["content"][0]
    assert resultado["is_error"] is False and '"pendientes": ["peso"]' in resultado["content"]
    assert "columnas_originales" not in resultado["content"]
    # Mismo sistema y herramientas en cada llamada (la caché depende de eso) y respaldo del servidor activo.
    assert len({p["system"] for p in falso.pedidos}) == 1
    assert falso.pedidos[0]["fallbacks"] == "default"
    assert (s.LOG_DIR / "mascota_claude.jsonl").read_text(encoding="utf-8").count('"P1"') == 1


@pytest.mark.parametrize("campo", ["modelo", "sku", "avance", "vigente", "ftweb", "norden", "valorpunto6", "campo99"])
def test_no_se_propone_identidad_ni_calculado(s, catalogo, campo):
    conv = {"propuestas": [], "propuestas_turno": []}
    with pytest.raises(claude.MascotaClaudeError, match="no se puede proponer"):
        claude._proponer_edicion(s, {"modelo": "TEST-1", "motivo": "x", "cambios": [{"campo": campo, "valor": "1"}]}, conv)
    # Y si Claude lo intenta, le vuelve como error para que corrija, sin tumbar el turno.
    uso = _uso("u9", "proponer_edicion", {"modelo": "TEST-1", "motivo": "x", "cambios": [{"campo": campo, "valor": "1"}]})
    assert claude._ejecutar(s, uso, conv)["is_error"] is True
    assert conv["propuestas"] == []


def test_por_http_permiso_contrasena_y_segundo_plano(s, catalogo, monkeypatch):
    monkeypatch.setattr(claude, "_cliente", lambda _s: ClaudeFalso(
        [_resp([SimpleNamespace(type="text", text="Hola, JOLARTE.")], "end_turn")]))
    quien = {"nombre": "JOLARTE"}
    previos = dict(fastapi_app.dependency_overrides)
    fastapi_app.dependency_overrides[get_settings] = lambda: s
    fastapi_app.dependency_overrides[verify_device] = lambda: None
    fastapi_app.dependency_overrides[get_current_user] = lambda: {"username": quien["nombre"], "role": "ADMINISTRADOR"}
    try:
        c = TestClient(fastapi_app, base_url="http://127.0.0.1")
        quien["nombre"] = "OTRO"
        assert c.get("/api/mascota/claude/estado").status_code == 403  # sin el permiso
        quien["nombre"] = "JOLARTE"
        assert c.get("/api/mascota/claude/estado").json()["data"] == {"disponible": True, "motivo": None}

        sin_sesion = c.post("/api/mascota/claude/turno", json={"sesion": "x", "mensaje": "hola"})
        assert sin_sesion.json()["errors"][0]["codigo"] == "MASCOTA_CLAUDE_SESION"
        sesion = c.post("/api/mascota/claude/sesion", json={"password": "Clave-Larga-1"}).json()["data"]["sesion"]

        r = c.post("/api/mascota/claude/turno", json={"sesion": sesion, "mensaje": "hola"},
                   headers={"X-En-Segundo-Plano": "1"})
        assert r.status_code == 202
        consulta = r.json()["data"]["consulta"]
        for _ in range(50):
            r = c.get(consulta)
            if r.status_code != 202:
                break
            time.sleep(0.05)
        assert r.status_code == 200 and r.json()["data"]["respuesta"] == "Hola, JOLARTE."
    finally:
        fastapi_app.dependency_overrides.clear()
        fastapi_app.dependency_overrides.update(previos)


def test_lleva_a_la_pantalla_y_ve_lo_que_ve_el_usuario(s, catalogo, monkeypatch):
    """"Llévame al control packing del 88": navega con los filtros en la URL; la pantalla viaja como datos."""
    falso = ClaudeFalso([
        _resp([_uso("u1", "navegar", {"ruta": "/fotos-fuentes?modo=packing&prefijo=P2026&numero=88"}),
               _uso("u2", "senalar", {"texto": "Buscar modelos", "explicacion": "Aquí abres otro packing."})], "tool_use"),
        _resp([SimpleNamespace(type="text", text="Listo, te llevé al packing P2026-88.")], "end_turn"),
    ])
    monkeypatch.setattr(claude, "_cliente", lambda _s: falso)
    pantalla = {"ruta": "/", "titulo": "Dashboard", "avisos": ["Hay una operación pendiente de revisión"],
                "botones": ["Reintentar"], "campos": []}

    r = claude.turno(s, "JOLARTE", None, "llévame al control packing del 88", lambda _t: None, pantalla)

    assert r["acciones"] == [
        {"tipo": "navegar", "ruta": "/fotos-fuentes?modo=packing&prefijo=P2026&numero=88"},
        {"tipo": "senalar", "texto": "Buscar modelos", "explicacion": "Aquí abres otro packing."},
    ]
    pregunta = falso.pedidos[0]["messages"][0]["content"]
    assert pregunta.startswith("<pantalla>\nruta: /\ntítulo: Dashboard") and pregunta.endswith("llévame al control packing del 88")
    assert "/fotos-fuentes" in falso.pedidos[0]["system"]  # conoce el catálogo de pantallas


@pytest.mark.parametrize("ruta", ["//otro.sitio", "https://otro.sitio", "/no-existe", "javascript:alert(1)", "/historial/../x"])
def test_solo_navega_a_pantallas_de_la_app(s, ruta):
    conv = {"acciones_turno": []}
    uso = _uso("u1", "navegar", {"ruta": ruta})
    assert claude._ejecutar(s, uso, conv)["is_error"] is True
    assert conv["acciones_turno"] == []


def test_archivos_del_proyecto_solo_lectura_y_solo_versionados(tmp_path):
    s = _settings(tmp_path)
    hallado = claude._buscar_en_proyecto(s, {"texto": "Reglas inmutables", "ruta_contiene": "CLAUDE.md"}, {})
    assert any(c.startswith("CLAUDE.md:") for c in hallado["coincidencias"])
    leido = claude._leer_archivo_proyecto(s, {"ruta": "CLAUDE.md", "desde": 1, "hasta": 5}, {})
    assert leido["desde"] == 1 and leido["hasta"] == 5 and "GTG.BIDATA" in leido["texto"]
    assert not any(r.split("/")[-1].lower().startswith(".env") for r in claude._archivos_proyecto())
    for prohibida in (".env", "../.env", "data/bd_mejorada_meta.sqlite3", "C:/Windows/win.ini"):
        with pytest.raises(claude.MascotaClaudeError):
            claude._leer_archivo_proyecto(s, {"ruta": prohibida}, {})
