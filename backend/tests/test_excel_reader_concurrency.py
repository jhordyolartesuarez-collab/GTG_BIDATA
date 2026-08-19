"""Categoría de concurrencia (Etapa 6): corrige el mismo riesgo que
`vigente_service` ya resolvió en la Etapa 5 (ver test_vigente_service_concurrency.py),
pero para la caché de BD_PRODUCTOS -- detectado ejercitando el dashboard real
desde el frontend: 4 llamadas concurrentes con la caché fría disparaban 8
recargas completas del mismo libro en paralelo (contienda real de CPU/E-S).

Usa un `_load_workbook_rows` monkeypatcheado (lento a propósito) para poder
probar la sección crítica sin construir un `.xlsm` sintético de 90 columnas
-- lo que se prueba es el LOCK, no el parseo real (ya cubierto en
test_excel_reader.py y en la auditoría contra el Excel real)."""
from __future__ import annotations

import threading
import time

import pytest

from app.core.config import Settings
from app.services import excel_reader
from app.utils.column_mapping import ColumnMap


@pytest.fixture(autouse=True)
def _clean_cache():
    excel_reader.invalidate_cache()
    yield
    excel_reader.invalidate_cache()


@pytest.fixture
def settings(tmp_path):
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"contenido sintetico")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"contenido sintetico")
    return Settings(EXCEL_PATH=excel, ZK_PATH=zk, EXCEL_CACHE_TTL_SECONDS=300)


def _fake_column_map() -> ColumnMap:
    return ColumnMap(headers=["Modelo", "Sku"], single={"modelo": 1, "sku": 2}, campo_valor_pairs=[], carac_pairs=[], total_columns=2)


def test_recargas_concurrentes_con_cache_fria_solo_cargan_una_vez(settings, monkeypatch):
    contador_llamadas = {"n": 0}
    lock_contador = threading.Lock()

    def _lenta(path):
        with lock_contador:
            contador_llamadas["n"] += 1
        time.sleep(0.2)  # simula E/S lenta -- suficiente para exponer una condición de carrera real
        return _fake_column_map(), []

    monkeypatch.setattr(excel_reader, "_load_workbook_rows", _lenta)
    monkeypatch.setattr(excel_reader, "_detect_table_name", lambda path: "data")

    errores: list[Exception] = []

    def _cargar():
        try:
            excel_reader.get_bd_productos_cache(settings)
        except Exception as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=_cargar) for _ in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert not errores
    assert contador_llamadas["n"] == 1, (
        f"Se esperaba UNA sola recarga real bajo concurrencia; ocurrieron {contador_llamadas['n']} "
        "(el lock de doble verificación no está evitando la contienda)."
    )


def test_cache_valida_no_adquiere_el_lock_en_cada_lectura(settings, monkeypatch):
    """Una vez poblada la caché, lecturas repetidas no deben volver a llamar
    a `_load_workbook_rows` -- el camino rápido (sin lock) debe bastar."""
    llamadas = {"n": 0}
    monkeypatch.setattr(excel_reader, "_load_workbook_rows", lambda path: (llamadas.__setitem__("n", llamadas["n"] + 1), (_fake_column_map(), []))[1])
    monkeypatch.setattr(excel_reader, "_detect_table_name", lambda path: "data")

    for _ in range(5):
        excel_reader.get_bd_productos_cache(settings)

    assert llamadas["n"] == 1


def test_dos_rutas_distintas_no_se_contaminan(tmp_path, monkeypatch):
    """Regresión (fase de prueba SMB, 2026-08-06): antes de esta corrección
    `_cache` era un único slot global -- llamar a `get_bd_productos_cache`
    con un `settings.EXCEL_PATH` distinto al ya cacheado podía devolver
    silenciosamente los datos de la ruta ANTERIOR (si esa ruta seguía
    existiendo con el mismo mtime/tamaño) o lanzar un error confuso (si dejó
    de existir), en vez de cargar la ruta realmente pedida. Reproducido en
    vivo encadenando varias copias de prueba aisladas con rutas distintas en
    el mismo proceso. Mismo defecto que `vigente_service` ya había corregido
    en la Etapa 5 (ver test_vigente_service_concurrency.py::test_dos_fuentes_distintas_no_se_contaminan)."""
    excel_a = tmp_path / "a.xlsm"
    excel_a.write_bytes(b"contenido a")
    excel_b = tmp_path / "b.xlsm"
    excel_b.write_bytes(b"contenido b")
    settings_a = Settings(EXCEL_PATH=excel_a, ZK_PATH=excel_a)
    settings_b = Settings(EXCEL_PATH=excel_b, ZK_PATH=excel_b)

    def _fake_load(path):
        cm = _fake_column_map()
        if path == excel_a:
            return cm, [excel_reader.ProductRow(excel_row=2, values={"Modelo": "MODELO-A", "Sku": "1"})]
        return cm, [excel_reader.ProductRow(excel_row=2, values={"Modelo": "MODELO-B", "Sku": "2"})]

    monkeypatch.setattr(excel_reader, "_load_workbook_rows", _fake_load)
    monkeypatch.setattr(excel_reader, "_detect_table_name", lambda path: "data")

    cache_a = excel_reader.get_bd_productos_cache(settings_a)
    cache_b = excel_reader.get_bd_productos_cache(settings_b)
    assert "MODELO-A" in cache_a.index_modelo
    assert "MODELO-B" in cache_b.index_modelo

    # Releer A después de haber cargado B -- si compartieran slot, A se
    # habría "perdido" o devuelto el índice de B.
    cache_a_otra_vez = excel_reader.get_bd_productos_cache(settings_a)
    assert "MODELO-A" in cache_a_otra_vez.index_modelo
    assert "MODELO-B" not in cache_a_otra_vez.index_modelo

    assert excel_reader.is_cache_loaded(excel_a)
    assert excel_reader.is_cache_loaded(excel_b)
    excel_reader.invalidate_cache(excel_a)
    assert not excel_reader.is_cache_loaded(excel_a)
    assert excel_reader.is_cache_loaded(excel_b)  # B sigue intacta
