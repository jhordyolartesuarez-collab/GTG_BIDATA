"""Banco de pruebas del BACKEND con datos sintéticos (Fase 2 de rendimiento,
docs/RENDIMIENTO_FASE2.md). Mide lo mismo antes y después de cada
optimización, en cualquier PC, sin red de por medio.

NUNCA toca el XLSM, el ZK, BIGDATA ni la base auxiliar reales: crea todo en
una carpeta temporal (libro BD_PRODUCTOS de 90 columnas y N filas, ZK, base
SQLite, fotos) y fija esas rutas en las variables de entorno ANTES de importar
la aplicación, así pisan cualquier valor del .env. Al terminar borra la
carpeta.

Qué mide:
  1. Abrir la base auxiliar (history_db.session).
  2. Una petición autenticada liviana (GET /api/auth/me), con sesión y
     dispositivo reales.
  3. La misma petición mientras OTRA conexión mantiene una escritura abierta
     (lo que hace el guardado seguro durante todo su recorrido).
  4. Uso continuo del catálogo mientras vence el TTL de la caché (TTL de
     prueba = 5 cargas en frío como mínimo): peor espera de una consulta
     mientras el Excel/ZK se recarga.
  5. Miniaturas de una foto guardada (1500x2000, el tamaño al que se reduce
     toda foto subida): grilla 240 px y catálogo 400 px, primera vez y
     repetida.
  6. Listado de productos grande (500 filas): bytes que viajan por la red.
  7. Campana de notificaciones con muchas filas guardadas.

Uso (desde la raíz del proyecto):
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\medir_rendimiento.py
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\medir_rendimiento.py --salida medicion.json --filas 7623
"""
from __future__ import annotations

import argparse
import io
import json
import os
import platform
import random
import secrets
import shutil
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]

_SINGLES = ["Modelo", "Sku", "Descripción Corta", "Marca", "CODIGO FAMILIA", "FAMILIA", "CODIGO SUB-FAMILIA",
            "SUB-FAMILIA", "L.NEGOCIO", "ORDEN", "Aplicación", "Recomendaciones", "Observaciones"]
_COLA = ["Nº ORDEN", "AVANCE", "VIGENTE", "FT. WEB"]


def _crear_libros(destino: Path, filas: int) -> None:
    """BD_PRODUCTOS con los 90 encabezados reales (17 únicos + 31 Campo/Valor +
    6 Carac + 5 Valor.N) y un ZK con CONSULTA/SISTEMAS/TOTAL_ZK."""
    from openpyxl import Workbook

    encabezados = list(_SINGLES)
    for i in range(1, 32):
        encabezados += [f"Campo{i}", f"Valor{i}"]
    encabezados += [f"Carac{i}" for i in range(1, 7)] + [f"Valor.{i}" for i in range(1, 6)] + _COLA
    wb = Workbook()
    ws = wb.active
    ws.title = "BD_PRODUCTOS"
    ws.append(encabezados)
    for i in range(filas):
        fila = [f"M{i:05d}", f"S{i:06d}", f"Producto sintetico numero {i} de prueba", f"MARCA{i % 50}",
                f"F{i % 121:03d}", f"FAMILIA {i % 121}", f"SF{i % 687:03d}", f"SUBFAMILIA {i % 687}",
                f"LINEA {i % 5}", str(i), "Uso general", "Ninguna", ""]
        for c in range(1, 32):
            fila += [f"Caracteristica {c}", f"Valor {c} del producto {i}" if c <= 12 else None]
        fila += [f"Carac {c}" for c in range(1, 7)] + [f"{c}.0" for c in range(1, 6)] + [i + 1, "COMPLETO", "VIGENTE", "SI"]
        ws.append(fila)
    wb.save(destino / "bd.xlsm")
    wb.close()

    wb = Workbook()
    ws = wb.active
    ws.title = "CONSULTA"
    ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "CODIGO\nFAMILIA", "FAMILIA", "CODIGO\nSUB-FAM",
               "SUB-FAMILIA", "L.NEGOCIO", "ORDEN"])
    wb.create_sheet("SISTEMAS").append(
        ["modelo", "sku", "Cod_Familia", "Familia", "CodSub", "SubFamilia", "nombre", "Ordenamiento"])
    ws3 = wb.create_sheet("TOTAL_ZK")
    ws3.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
    for i in range(filas):
        ws3.append([f"M{i:05d}", f"S{i:06d}", f"Producto sintetico numero {i}", f"MARCA{i % 50}",
                    f"FAMILIA {i % 121}", f"SUBFAMILIA {i % 687}", f"LINEA {i % 5}", str(i), "VIGENTE"])
    wb.save(destino / "zk.xlsx")
    wb.close()


def _preparar_entorno(tmp: Path, filas: int) -> None:
    for sub in ("data", "logs", "temp", "backups", "locks", "reports", "bigdata"):
        (tmp / sub).mkdir(parents=True, exist_ok=True)
    _crear_libros(tmp, filas)
    os.environ.update({
        "APP_ENV": "test", "AUTH_ENABLED": "true", "PROJECT_ROOT": str(tmp),
        "EXCEL_PATH": str(tmp / "bd.xlsm"), "ZK_PATH": str(tmp / "zk.xlsx"),
        "BACKUP_DIR": str(tmp / "backups"), "TEMP_DIR": str(tmp / "temp"), "LOG_DIR": str(tmp / "logs"),
        "REPORT_DIR": str(tmp / "reports"), "LOCK_DIR": str(tmp / "locks"), "DATA_DIR": str(tmp / "data"),
        "META_DB_PATH": str(tmp / "data" / "meta.sqlite3"), "BIGDATA_DIR": str(tmp / "bigdata"),
        "DRY_RUN_TARGET_PATH": str(tmp / "temp" / "dry.xlsm"),
        "SESSION_SECRET": secrets.token_hex(32), "EXPORT_SIGNING_SECRET": secrets.token_hex(32),
        "VAPID_PUBLIC_KEY": "", "VAPID_PRIVATE_KEY": "",
        "WRITE_ENABLED": "false", "ALLOW_ORIGINAL_REPLACEMENT": "false",
        "ENFORCE_PRODUCTION_PATH_GUARD": "false", "LEGACY_EXCEL_PATH": "",
        "COPILOT_COORDINATOR_ENABLED": "false", "REQUEST_TIMING_LOG": "false",
        "ALLOWED_HOSTS": "testserver,127.0.0.1,localhost",
    })


def _resumen(valores: list[float]) -> dict:
    ordenados = sorted(valores)
    p95 = ordenados[min(len(ordenados) - 1, int(round(0.95 * (len(ordenados) - 1))))]
    return {"mediana_ms": round(statistics.median(valores), 2), "p95_ms": round(p95, 2),
            "max_ms": round(max(valores), 2), "n": len(valores)}


def _cronometrar(funcion, repeticiones: int) -> dict:
    tiempos = []
    for _ in range(repeticiones):
        t = time.perf_counter()
        funcion()
        tiempos.append((time.perf_counter() - t) * 1000)
    return _resumen(tiempos)


def _jpeg_guardado(ruta: Path, semilla: int) -> None:
    """1500x2000 (las fotos subidas se guardan reducidas a 2000 px de lado
    mayor) con textura, no un color plano: el decodificador JPEG trabaja de
    verdad."""
    from PIL import Image, ImageFilter

    rnd = random.Random(semilla)
    base = Image.effect_noise((375, 500), 60).convert("RGB").resize((1500, 2000))
    base = Image.blend(base, Image.new("RGB", base.size, (rnd.randrange(256), 120, 90)), 0.5)
    base.filter(ImageFilter.SMOOTH).save(ruta, "JPEG", quality=90)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--filas", type=int, default=7623, help="Filas del libro sintético (real: 7623)")
    parser.add_argument("--ttl", type=int, default=12, help="TTL de caché (s) para la prueba de uso continuo")
    parser.add_argument("--salida", type=Path, help="Guarda el resultado en este archivo JSON")
    parser.add_argument("--conservar", action="store_true", help="No borrar la carpeta temporal al terminar")
    args = parser.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="gtg_medir_"))
    print(f"Carpeta temporal (datos sintéticos): {tmp}")
    try:
        t = time.perf_counter()
        _preparar_entorno(tmp, args.filas)
        print(f"Libro sintético de {args.filas} filas creado en {time.perf_counter() - t:.1f} s")
        resultado = _medir(tmp, args)
    finally:
        if not args.conservar:
            shutil.rmtree(tmp, ignore_errors=True)

    print("\n" + json.dumps(resultado, ensure_ascii=False, indent=2))
    if args.salida:
        args.salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nResultado guardado en {args.salida}")
    return 0


def _medir(tmp: Path, args) -> dict:
    sys.path.insert(0, str(_BACKEND))
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import app
    from app.services import auth_service, device_service, excel_reader, foto_fuentes_service, history_db
    from app.services import vigente_service, zk_consulta_service

    settings = get_settings()
    db = settings.META_DB_PATH
    r: dict = {"fecha": datetime.now().isoformat(timespec="seconds"), "python": platform.python_version(),
               "sistema": platform.platform(), "filas": args.filas}

    # --- sesión y dispositivo aprobado reales (no un bypass) ----------------
    dispositivo = secrets.token_urlsafe(32)
    with history_db.session(db) as conn:
        auth_service.create_user(conn, username="MEDICION", password=secrets.token_urlsafe(12), role="ADMINISTRADOR")
        sesion = auth_service.create_session(conn, username="MEDICION", expire_minutes=60, pepper=settings.SESSION_SECRET)
        conn.execute(
            "INSERT INTO devices (device_id, token_hash, username, nombre, estado, es_principal, solicitado_at, expira_at) "
            "VALUES (?, ?, 'MEDICION', 'medicion', 'APROBADO', 0, ?, ?)",
            (secrets.token_hex(16), device_service._hash(dispositivo, settings.SESSION_SECRET),
             datetime.now().isoformat(), (datetime.now() + timedelta(days=1)).isoformat()),
        )
    client = TestClient(app)
    client.cookies.set(settings.AUTH_COOKIE_NAME, sesion)
    client.cookies.set(settings.DEVICE_COOKIE_NAME, dispositivo)
    assert client.get("/api/auth/me").status_code == 200, "la sesión de medición no quedó válida"

    # 1. abrir la base auxiliar
    def abrir():
        with history_db.session(db) as conn:
            conn.execute("SELECT 1").fetchone()
    r["1_abrir_base_auxiliar"] = _cronometrar(abrir, 300)

    # 2. petición autenticada liviana, y el piso: una pública sin base ni sesión
    r["2_peticion_autenticada"] = _cronometrar(lambda: client.get("/api/auth/me"), 300)
    anonimo = TestClient(app)  # sin cookies: misma pila de middlewares, sin base ni límite de tasa
    r["2b_peticion_publica_minima"] = _cronometrar(lambda: anonimo.get("/api/auth/status"), 300)

    # 3. la misma petición con una escritura larga abierta en otra conexión
    def escritura_larga(segundos: float, listo: threading.Event):
        conn = sqlite3.connect(str(db))
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT INTO notifications (id, tipo, mensaje, creado_at) VALUES (?, 'MEDICION', 'x', ?)",
                     (secrets.token_hex(8), datetime.now().isoformat()))
        listo.set()
        time.sleep(segundos)
        conn.commit()
        conn.close()

    duracion = 3.0
    listo = threading.Event()
    hilo = threading.Thread(target=escritura_larga, args=(duracion, listo))
    hilo.start()
    listo.wait()
    time.sleep(0.2)
    t = time.perf_counter()
    estado = client.get("/api/auth/me").status_code
    r["3_peticion_durante_escritura_de_3s"] = {"ms": round((time.perf_counter() - t) * 1000, 1), "status": estado}
    hilo.join()

    # 4. uso continuo con el TTL venciendo: una consulta cada 0,25 s
    for nombre, cargar in (
        ("excel_bd_productos", excel_reader.get_bd_productos_cache),
        ("zk_consulta", zk_consulta_service.get_consulta_cache),
        ("zk_vigente", vigente_service.get_zk_cache),
    ):
        t = time.perf_counter()
        cargar(settings, force_reload=True)
        carga_fria = (time.perf_counter() - t) * 1000
        # En producción la recarga (~10-15 s) es <1 % del TTL (1800 s). Aquí se
        # comprime el tiempo pero se mantiene un TTL de al menos 5 cargas en
        # frío; si no, ninguna recarga cabe en su propio TTL.
        ttl = max(args.ttl, int(carga_fria / 1000 * 5) + 1)
        corto = settings.model_copy(update={"EXCEL_CACHE_TTL_SECONDS": ttl})
        cargar(corto, force_reload=True)
        tiempos = []
        fin = time.monotonic() + ttl * 2.5
        while time.monotonic() < fin:
            t = time.perf_counter()
            cargar(corto)
            tiempos.append((time.perf_counter() - t) * 1000)
            time.sleep(0.25)
        r[f"4_uso_continuo_{nombre}"] = {
            "carga_en_frio_ms": round(carga_fria, 0), "ttl_s": ttl,
            "peor_espera_ms": round(max(tiempos), 1),
            "consultas_mas_de_500ms": sum(1 for x in tiempos if x > 500), "consultas": len(tiempos),
        }
        time.sleep(1)  # que una renovación en segundo plano (si la hay) termine antes de la siguiente

    # 5. miniaturas de fotos guardadas
    fotos = []
    for i in range(12):
        ruta = tmp / "bigdata" / f"foto_{i}.jpg"
        _jpeg_guardado(ruta, i)
        fotos.append(ruta)
    miniatura = foto_fuentes_service._miniatura_desde
    for lado, desde in ((240, 0), (400, 6)):
        primera = []
        for ruta in fotos[desde:desde + 6]:
            t = time.perf_counter()
            miniatura(ruta, lado)
            primera.append((time.perf_counter() - t) * 1000)
        r[f"5_miniatura_{lado}px"] = {"primera_vez": _resumen(primera),
                                      "repetida": _cronometrar(lambda: miniatura(fotos[desde], lado), 10),
                                      "kb_foto_guardada": round(fotos[desde].stat().st_size / 1024)}

    # 6. listado grande: bytes que viajan
    with client.stream("GET", "/api/products?page_size=500", headers={"Accept-Encoding": "gzip"}) as resp:
        crudo = b"".join(resp.iter_raw())
        r["6_listado_500_productos"] = {"status": resp.status_code, "kb_por_la_red": round(len(crudo) / 1024, 1),
                                        "gzip": resp.headers.get("content-encoding") == "gzip"}
    r["6_listado_500_productos"].update(_cronometrar(lambda: client.get("/api/products?page_size=500"), 10))

    # 7. campana con muchas notificaciones guardadas
    with history_db.session(db) as conn:
        ahora = datetime.now()
        conn.executemany(
            "INSERT INTO notifications (id, tipo, mensaje, enlace, creado_at) VALUES (?, 'REVISION_CALIDAD_COMPLETA', ?, '/x', ?)",
            [(secrets.token_hex(16), f"Notificación de prueba número {i} con un texto de largo normal",
              (ahora - timedelta(minutes=i)).isoformat()) for i in range(2000)],
        )
    respuesta = client.get("/api/notifications")
    r["7_campana_2000_notificaciones"] = {**_cronometrar(lambda: client.get("/api/notifications"), 20),
                                          "kb": round(len(respuesta.content) / 1024, 1),
                                          "filas_devueltas": len(respuesta.json()["data"]["notificaciones"])}
    return r


if __name__ == "__main__":
    raise SystemExit(main())
