"""Optimizaciones de la Fase 2 de rendimiento (docs/RENDIMIENTO_FASE2.md).

Cada prueba fija el comportamiento que hace rápido el sistema SIN cambiar lo
que decide: sesiones y dispositivos se validan igual, las cachés nunca
devuelven nada más viejo que su TTL, las miniaturas salen del mismo tamaño y
la compresión no toca nada que no sea JSON de la API.
"""
from __future__ import annotations

import gzip
import io
import sqlite3
import threading
import time
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.testclient import TestClient
from PIL import Image

from app.core import cache_renovacion
from app.core.compresion_json import CompresionJSONMiddleware
from app.core.config import Settings
from app.services import auth_service, device_service, excel_reader, foto_fuentes_service, history_db
from app.services import lock_service, notification_service
from app.utils.column_mapping import ColumnMap


@pytest.fixture
def settings(tmp_path):
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"contenido sintetico")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"contenido sintetico")
    return Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
                    LOCK_DIR=tmp_path / "locks", SESSION_SECRET="pytest", EXCEL_CACHE_TTL_SECONDS=300)


class _EscrituraLarga:
    """Otra conexión con una transacción de escritura abierta: lo que hace el
    guardado seguro durante todo su recorrido."""

    def __init__(self, db):
        self.db, self.listo, self.soltar = db, threading.Event(), threading.Event()

    def __enter__(self):
        def _tener():
            conn = sqlite3.connect(str(self.db))
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO notifications (id, tipo, mensaje, creado_at) VALUES ('x', 'T', 'm', '2026')")
            self.listo.set()
            self.soltar.wait(10)
            conn.rollback()
            conn.close()
        self.hilo = threading.Thread(target=_tener)
        self.hilo.start()
        assert self.listo.wait(5)
        return self

    def __exit__(self, *exc):
        self.soltar.set()
        self.hilo.join()


# --- history_db: esquema solo cuando cambia la huella ----------------------

def test_la_huella_del_esquema_queda_guardada_y_evita_repetir_el_esquema(tmp_path, monkeypatch):
    db = tmp_path / "m.sqlite3"
    history_db.connect(db).close()
    with sqlite3.connect(str(db)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == history_db.huella_esquema()

    llamadas = {"n": 0}
    original = history_db._ensure_togroup_recovery_columns

    def _contando(conn):
        llamadas["n"] += 1
        original(conn)

    monkeypatch.setattr(history_db, "_ensure_togroup_recovery_columns", _contando)
    with history_db.session(db) as conn:
        conn.execute("SELECT 1 FROM users").fetchall()
    assert llamadas["n"] == 0  # huella igual: no se repite nada

    with sqlite3.connect(str(db)) as c:
        c.execute("PRAGMA user_version = 12345")  # base de otra versión del código / restaurada
    history_db.connect(db).close()
    assert llamadas["n"] == 1
    with sqlite3.connect(str(db)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == history_db.huella_esquema()


def test_una_base_vieja_sin_huella_recibe_tablas_nuevas(tmp_path):
    db = tmp_path / "vieja.sqlite3"
    with sqlite3.connect(str(db)) as c:  # creada "a mano", como una base anterior a esta fase
        c.execute("CREATE TABLE users (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, "
                  "password_salt TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL, "
                  "created_at TEXT NOT NULL, last_login_at TEXT)")
    with history_db.session(db) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'notifications'").fetchone()


def test_escribir_sin_esperar_no_espera_detras_de_otra_escritura(tmp_path):
    db = tmp_path / "m.sqlite3"
    history_db.connect(db).close()
    conn = history_db.connect(db)
    try:
        with _EscrituraLarga(db):
            t = time.perf_counter()
            escrito = history_db.escribir_sin_esperar(conn, "UPDATE users SET active = 1")
            assert not escrito
            assert time.perf_counter() - t < 1.0
        assert history_db.escribir_sin_esperar(conn, "UPDATE users SET active = 1")
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 60000  # se restaura
    finally:
        conn.close()


def test_escribir_sin_esperar_propaga_errores_que_no_son_de_candado(tmp_path):
    conn = history_db.connect(tmp_path / "m.sqlite3")
    try:
        with pytest.raises(sqlite3.OperationalError):
            history_db.escribir_sin_esperar(conn, "UPDATE tabla_que_no_existe SET x = 1")
    finally:
        conn.close()


# --- sesión y dispositivo: validar sin escribir en cada petición -----------

def _sesion_y_dispositivo(settings):
    token_disp = "token-dispositivo"
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="MLUIS", password="clave-segura-1", role="CONTROL_CALIDAD")
        token = auth_service.create_session(conn, username="MLUIS", expire_minutes=60, pepper=settings.SESSION_SECRET)
        conn.execute(
            "INSERT INTO devices (device_id, token_hash, username, estado, es_principal, solicitado_at, expira_at) "
            "VALUES ('d1', ?, 'MLUIS', 'APROBADO', 0, ?, ?)",
            (device_service._hash(token_disp, settings.SESSION_SECRET), datetime.now().isoformat(),
             (datetime.now() + timedelta(days=1)).isoformat()),
        )
    return token, token_disp


def test_una_peticion_no_espera_detras_de_un_guardado(settings):
    token, token_disp = _sesion_y_dispositivo(settings)
    with history_db.session(settings.META_DB_PATH) as conn:  # que toque anotar el acceso: se intenta escribir
        conn.execute("UPDATE sessions SET last_access_at = ?", ((datetime.now() - timedelta(minutes=5)).isoformat(),))
    with _EscrituraLarga(settings.META_DB_PATH):
        t = time.perf_counter()
        fila = auth_service.resolve_session(settings, token)
        with history_db.session(settings.META_DB_PATH) as conn:
            autorizado = device_service.verificar_sesion(conn, token_disp, settings=settings)
        transcurrido = time.perf_counter() - t
    assert fila is not None and fila["username"] == "MLUIS"
    assert autorizado
    assert transcurrido < 1.0  # antes: esperaba hasta que el guardado terminara (busy_timeout 60 s)


def test_el_ultimo_acceso_se_anota_como_mucho_una_vez_por_minuto(settings):
    token, _ = _sesion_y_dispositivo(settings)
    hace_poco = (datetime.now() - timedelta(seconds=5)).isoformat()
    hace_rato = (datetime.now() - timedelta(minutes=5)).isoformat()

    def _ultimo():
        with history_db.session(settings.META_DB_PATH) as conn:
            return conn.execute("SELECT last_access_at FROM sessions").fetchone()[0]

    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE sessions SET last_access_at = ?", (hace_poco,))
    auth_service.resolve_session(settings, token)
    assert _ultimo() == hace_poco

    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE sessions SET last_access_at = ?", (hace_rato,))
    auth_service.resolve_session(settings, token)
    assert _ultimo() > hace_rato


def test_una_sesion_vencida_o_un_dispositivo_vencido_siguen_rechazandose(settings):
    token, token_disp = _sesion_y_dispositivo(settings)
    ayer = (datetime.now() - timedelta(days=1)).isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE sessions SET expires_at = ?", (ayer,))
        conn.execute("UPDATE devices SET expira_at = ?", (ayer,))
    assert auth_service.resolve_session(settings, token) is None
    with history_db.session(settings.META_DB_PATH) as conn:
        assert not device_service.verificar_sesion(conn, token_disp, settings=settings)
        assert conn.execute("SELECT estado FROM devices").fetchone()[0] == "VENCIDO"


def test_caducar_vencidos_sin_nada_vencido_no_abre_una_escritura(settings):
    _sesion_y_dispositivo(settings)
    conn = history_db.connect(settings.META_DB_PATH)
    try:
        assert device_service.caducar_vencidos(conn) == 0
        assert not conn.in_transaction
    finally:
        conn.close()


# --- cachés de Excel: renovar antes de vencer --------------------------------

def test_conviene_renovar_desde_el_75_por_ciento_del_ttl_y_nunca_con_ttl_cero():
    ahora = time.monotonic()
    assert not cache_renovacion.conviene_renovar(ahora - 70, 100)
    assert cache_renovacion.conviene_renovar(ahora - 76, 100)
    assert not cache_renovacion.conviene_renovar(ahora - 1000, 0)


def test_una_sola_renovacion_en_curso_por_clave_y_un_error_libera_la_clave():
    soltar = threading.Event()
    assert cache_renovacion.renovar_en_segundo_plano("prueba", lambda: soltar.wait(5))
    assert not cache_renovacion.renovar_en_segundo_plano("prueba", lambda: None)
    soltar.set()
    for _ in range(100):
        if not cache_renovacion.renovacion_en_curso("prueba"):
            break
        time.sleep(0.02)
    assert cache_renovacion.renovar_en_segundo_plano("prueba", lambda: 1 / 0)  # el error solo se registra
    for _ in range(100):
        if not cache_renovacion.renovacion_en_curso("prueba"):
            break
        time.sleep(0.02)
    assert not cache_renovacion.renovacion_en_curso("prueba")


def test_el_excel_se_renueva_en_segundo_plano_sin_hacer_esperar_ni_servir_algo_vencido(settings, monkeypatch):
    excel_reader.invalidate_cache()
    cargas = {"n": 0}

    def _lenta(path):
        cargas["n"] += 1
        time.sleep(0.5)
        return ColumnMap(headers=["Modelo", "Sku"], single={"modelo": 1, "sku": 2}, campo_valor_pairs=[],
                         carac_pairs=[], total_columns=2), []

    monkeypatch.setattr(excel_reader, "_load_workbook_rows", _lenta)
    monkeypatch.setattr(excel_reader, "_detect_table_name", lambda path: "data")
    try:
        primera = excel_reader.get_bd_productos_cache(settings)
        assert cargas["n"] == 1
        primera.loaded_at -= settings.EXCEL_CACHE_TTL_SECONDS * 0.8  # ya consumió el 80 % de su TTL (sigue válida)

        t = time.perf_counter()
        servida = excel_reader.get_bd_productos_cache(settings)
        assert time.perf_counter() - t < 0.2  # no esperó la recarga
        assert servida is primera

        for _ in range(100):
            if cargas["n"] == 2 and not cache_renovacion.renovacion_en_curso(f"bd_productos:{excel_reader._cache_key(settings.EXCEL_PATH)}"):
                break
            time.sleep(0.05)
        nueva = excel_reader.get_bd_productos_cache(settings)
        assert nueva is not primera and cargas["n"] == 2
    finally:
        excel_reader.invalidate_cache()


def test_una_cache_vencida_se_sigue_recargando_en_linea_como_antes(settings, monkeypatch):
    excel_reader.invalidate_cache()
    cargas = {"n": 0}

    def _rapida(path):
        cargas["n"] += 1
        return ColumnMap(headers=["Modelo", "Sku"], single={"modelo": 1, "sku": 2}, campo_valor_pairs=[],
                         carac_pairs=[], total_columns=2), []

    monkeypatch.setattr(excel_reader, "_load_workbook_rows", _rapida)
    monkeypatch.setattr(excel_reader, "_detect_table_name", lambda path: "data")
    try:
        primera = excel_reader.get_bd_productos_cache(settings)
        primera.loaded_at -= settings.EXCEL_CACHE_TTL_SECONDS + 1  # vencida: jamás se devuelve
        assert excel_reader.get_bd_productos_cache(settings) is not primera
        assert cargas["n"] == 2
    finally:
        excel_reader.invalidate_cache()


def test_tras_un_fallo_la_clave_descansa_y_omitir_si_no_lanza_nada(monkeypatch):
    clave = "prueba-fallo"
    cache_renovacion._ultimo_fallo.pop(clave, None)
    assert cache_renovacion.renovar_en_segundo_plano(clave, lambda: 1 / 0)
    for _ in range(100):
        if not cache_renovacion.renovacion_en_curso(clave):
            break
        time.sleep(0.02)
    # recién falló: no se reintenta en cada petición
    assert not cache_renovacion.renovar_en_segundo_plano(clave, lambda: None)
    monkeypatch.setattr(cache_renovacion, "ESPERA_TRAS_FALLO", 0.0)
    assert not cache_renovacion.renovar_en_segundo_plano(clave, lambda: None, omitir_si=lambda: True)
    assert not cache_renovacion.renovacion_en_curso(clave)
    assert cache_renovacion.renovar_en_segundo_plano(clave, lambda: None)


def test_la_copia_local_es_identica_se_borra_y_detecta_un_cambio(tmp_path):
    ruta = tmp_path / "zk.xlsx"
    ruta.write_bytes(b"contenido original")
    st = ruta.stat()
    with cache_renovacion.copia_local(ruta, (st.st_mtime, st.st_size)) as copia:
        assert copia != ruta and copia.read_bytes() == b"contenido original"
        carpeta = copia.parent
    assert not carpeta.exists()
    with cache_renovacion.copia_local(ruta, (st.st_mtime, st.st_size), activa=False) as misma:
        assert misma == ruta
    with pytest.raises(cache_renovacion.FuenteCambioDuranteLaCopia):
        with cache_renovacion.copia_local(ruta, (st.st_mtime - 10, st.st_size)):
            pass


def test_no_se_renueva_el_excel_mientras_un_guardado_tiene_el_candado(settings, monkeypatch):
    excel_reader.invalidate_cache()
    cargas = {"n": 0}

    def _rapida(path):
        cargas["n"] += 1
        return ColumnMap(headers=["Modelo", "Sku"], single={"modelo": 1, "sku": 2}, campo_valor_pairs=[],
                         carac_pairs=[], total_columns=2), []

    monkeypatch.setattr(excel_reader, "_load_workbook_rows", _rapida)
    monkeypatch.setattr(excel_reader, "_detect_table_name", lambda path: "data")
    settings.LOCK_DIR.mkdir(parents=True, exist_ok=True)
    try:
        primera = excel_reader.get_bd_productos_cache(settings)
        primera.loaded_at -= settings.EXCEL_CACHE_TTL_SECONDS * 0.8
        lock_service.acquire(settings.LOCK_DIR, settings.EXCEL_PATH, operation_id="op-guardando", user="JOLARTE")
        assert excel_reader.get_bd_productos_cache(settings) is primera
        time.sleep(0.3)
        assert cargas["n"] == 1  # con el candado tomado, ninguna lectura en segundo plano
        lock_service.release(settings.LOCK_DIR, settings.EXCEL_PATH, "op-guardando")
        excel_reader.get_bd_productos_cache(settings)
        for _ in range(100):
            if cargas["n"] == 2:
                break
            time.sleep(0.02)
        assert cargas["n"] == 2
    finally:
        excel_reader.invalidate_cache()


# --- miniaturas --------------------------------------------------------------

def _foto(ruta, tamano, formato="JPEG", color=(200, 30, 30)):
    img = Image.effect_noise(tamano, 50).convert("RGB")
    img = Image.blend(img, Image.new("RGB", tamano, color), 0.5)
    img.save(ruta, formato)


@pytest.mark.parametrize("tamano,formato", [((1500, 2000), "JPEG"), ((2000, 1125), "JPEG"), ((800, 600), "PNG"), ((120, 90), "JPEG")])
@pytest.mark.parametrize("lado", [240, 400, 1600])
def test_la_miniatura_sale_del_mismo_tamano_que_antes(tmp_path, tamano, formato, lado):
    ruta = tmp_path / f"f.{formato.lower()}"
    _foto(ruta, tamano, formato)
    esperado = Image.open(ruta).convert("RGB")
    esperado.thumbnail((lado, lado))  # la receta anterior, sin `draft`
    obtenida = Image.open(io.BytesIO(foto_fuentes_service._miniatura_desde(ruta, lado)))
    assert obtenida.format == "JPEG"
    assert obtenida.size == esperado.size


def test_la_miniatura_en_memoria_cambia_cuando_cambia_la_foto(tmp_path):
    ruta = tmp_path / "f.jpg"
    _foto(ruta, (1500, 2000), color=(200, 30, 30))
    roja = foto_fuentes_service._miniatura_desde(ruta, 240)
    assert foto_fuentes_service._miniatura_desde(ruta, 240) is roja  # repetida: de memoria

    time.sleep(0.01)
    _foto(ruta, (1500, 2000), color=(30, 30, 200))  # se reemplaza el archivo (corregida, reorden)
    azul = foto_fuentes_service._miniatura_desde(ruta, 240)
    assert azul != roja
    centro = Image.open(io.BytesIO(azul)).convert("RGB").getpixel((90, 120))
    assert centro[2] > centro[0]


def test_la_miniatura_queda_en_disco_y_sobrevive_a_un_reinicio(tmp_path, monkeypatch):
    ruta, cache = tmp_path / "f.jpg", tmp_path / "cache"
    _foto(ruta, (1080, 1920))
    primera = foto_fuentes_service._miniatura_desde(ruta, 400, cache)
    assert len(list(cache.rglob("*.jpg"))) == 1

    foto_fuentes_service._miniatura_en_memoria.cache_clear()  # como tras reiniciar el backend
    monkeypatch.setattr(foto_fuentes_service, "_generar_miniatura", lambda *a: pytest.fail("debió salir del disco"))
    assert foto_fuentes_service._miniatura_desde(ruta, 400, cache) == primera


# --- compresión de JSON ------------------------------------------------------

def _app_compresion():
    app = FastAPI()
    grande = {"filas": [{"modelo": f"M{i:05d}", "descripcion": "texto repetido " * 3} for i in range(300)]}

    @app.get("/api/listado")
    def listado():
        return grande

    @app.get("/api/chico")
    def chico():
        return {"ok": True}

    @app.get("/api/auth/me")
    def me():
        return grande

    @app.get("/api/imagen")
    def imagen():
        return Response(b"\x89PNG" + b"0" * 5000, media_type="image/png")

    @app.get("/api/parcial")
    def parcial():
        return JSONResponse(grande, status_code=206)

    @app.get("/api/stream")
    def stream():
        return StreamingResponse(iter([b"data: 1\n\n"] * 300), media_type="text/event-stream")

    @app.middleware("http")  # como security_headers: re-emite el cuerpo en varios bloques
    async def _cabeceras(request, call_next):
        return await call_next(request)

    app.add_middleware(CompresionJSONMiddleware)
    return app, grande


def test_el_json_grande_de_la_api_viaja_comprimido_e_intacto():
    app, grande = _app_compresion()
    client = TestClient(app)
    with client.stream("GET", "/api/listado", headers={"Accept-Encoding": "gzip"}) as resp:
        crudo = b"".join(resp.iter_raw())
    assert resp.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in resp.headers["vary"].lower()
    assert int(resp.headers["content-length"]) == len(crudo)
    import json
    assert json.loads(gzip.decompress(crudo)) == grande
    assert len(crudo) < len(json.dumps(grande)) / 5


@pytest.mark.parametrize("ruta", ["/api/chico", "/api/auth/me", "/api/imagen", "/api/parcial", "/api/stream"])
def test_lo_que_no_es_json_grande_de_la_api_no_se_toca(ruta):
    app, _ = _app_compresion()
    resp = TestClient(app).get(ruta, headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in resp.headers
    assert resp.status_code in (200, 206)


def test_sin_accept_encoding_no_se_comprime():
    app, grande = _app_compresion()
    resp = TestClient(app).get("/api/listado", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in resp.headers
    assert resp.json() == grande


def test_la_app_real_comprime_el_json_de_la_api(client):
    with client.stream("GET", "/api/products?page_size=200", headers={"Accept-Encoding": "gzip"}) as resp:
        b"".join(resp.iter_raw())
    if resp.status_code == 200 and int(resp.headers.get("content-length", "0") or 0) >= 1024:
        assert resp.headers.get("content-encoding") == "gzip"


# --- campana -------------------------------------------------------------------

def test_la_campana_devuelve_solo_las_mas_recientes(tmp_path):
    with history_db.session(tmp_path / "m.sqlite3") as conn:
        base = datetime(2026, 10, 1)
        conn.executemany(
            "INSERT INTO notifications (id, tipo, mensaje, creado_at) VALUES (?, 'T', ?, ?)",
            [(f"n{i}", f"m{i}", (base + timedelta(minutes=i)).isoformat()) for i in range(notification_service.MAX_LISTADO + 50)],
        )
        filas = notification_service.listar(conn)
    assert len(filas) == notification_service.MAX_LISTADO
    assert filas[0]["id"] == f"n{notification_service.MAX_LISTADO + 49}"  # la más nueva primero


def test_una_conciliacion_pendiente_vieja_sigue_en_la_campana(tmp_path):
    with history_db.session(tmp_path / "m.sqlite3") as conn:
        conn.execute("INSERT INTO notifications (id, tipo, mensaje, creado_at) "
                     "VALUES ('vieja', 'RECONCILIACION_PENDIENTE', 'pendiente', '2020-01-01T00:00:00')")
        base = datetime(2026, 10, 1)
        conn.executemany(
            "INSERT INTO notifications (id, tipo, mensaje, creado_at) VALUES (?, 'T', ?, ?)",
            [(f"n{i}", f"m{i}", (base + timedelta(minutes=i)).isoformat()) for i in range(notification_service.MAX_LISTADO + 5)],
        )
        ids = [f["id"] for f in notification_service.listar(conn)]
    assert "vieja" in ids
    assert len(ids) == notification_service.MAX_LISTADO + 1
