"""Categoría C (Etapa 5): corrección del riesgo de estado global de
`vigente_service` (Etapa 4, ver docs/XML_WRITER_PROTOTYPE.md sección 20).
Confirma que dos fuentes ZK distintas (una fixture y el ZK real) conviven en
cachés separadas SIN contaminarse, y que dos hilos consultando la MISMA
fuente no interfieren entre sí."""
from __future__ import annotations

import threading

import openpyxl
import pytest

from app.core.config import Settings
from app.services import vigente_service


def _build_zk_fixture(path, modelo: str, estado: str):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("TOTAL_ZK")
    ws.append(["CODIGO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN", "ESTADO"])
    ws.append([modelo, "1", "x", "x", "x", "x", "", 1, estado])
    wb.save(path)
    wb.close()
    return path


@pytest.fixture(autouse=True)
def _clean_cache():
    vigente_service.invalidate_cache()
    yield
    vigente_service.invalidate_cache()


def test_dos_fuentes_distintas_no_se_contaminan(tmp_path):
    zk_a = _build_zk_fixture(tmp_path / "zk_a.xlsx", "MODELO-A", "VIGENTE")
    zk_b = _build_zk_fixture(tmp_path / "zk_b.xlsx", "MODELO-B", "DESCONTINUADO")
    settings_a = Settings(EXCEL_PATH=zk_a, ZK_PATH=zk_a)
    settings_b = Settings(EXCEL_PATH=zk_b, ZK_PATH=zk_b)

    res_a = vigente_service.consultar_vigente(settings_a, "MODELO-A")
    res_b = vigente_service.consultar_vigente(settings_b, "MODELO-B")

    assert res_a.estado == "VIGENTE"
    assert res_b.estado == "DESCONTINUADO"

    # Releer A después de haber cargado B -- si compartieran slot, A se
    # habría "perdido" o devuelto el índice de B.
    res_a_otra_vez = vigente_service.consultar_vigente(settings_a, "MODELO-A")
    assert res_a_otra_vez.estado == "VIGENTE"
    res_b_cruzado = vigente_service.consultar_vigente(settings_a, "MODELO-B")
    assert res_b_cruzado.estado == "NO_ENCONTRADO"  # MODELO-B no existe en la fuente A


def test_invalidar_una_ruta_no_afecta_a_otra(tmp_path):
    zk_a = _build_zk_fixture(tmp_path / "zk_a.xlsx", "MODELO-A", "VIGENTE")
    zk_b = _build_zk_fixture(tmp_path / "zk_b.xlsx", "MODELO-B", "VIGENTE")
    settings_a = Settings(EXCEL_PATH=zk_a, ZK_PATH=zk_a)
    settings_b = Settings(EXCEL_PATH=zk_b, ZK_PATH=zk_b)

    vigente_service.get_zk_cache(settings_a)
    vigente_service.get_zk_cache(settings_b)
    assert vigente_service.is_cache_loaded(zk_a)
    assert vigente_service.is_cache_loaded(zk_b)

    vigente_service.invalidate_cache(zk_a)
    assert not vigente_service.is_cache_loaded(zk_a)
    assert vigente_service.is_cache_loaded(zk_b)  # B sigue intacta


def test_invalidacion_por_cambio_de_mtime_tamano(tmp_path):
    zk = _build_zk_fixture(tmp_path / "zk.xlsx", "MODELO-A", "VIGENTE")
    settings = Settings(EXCEL_PATH=zk, ZK_PATH=zk, EXCEL_CACHE_TTL_SECONDS=300)
    res1 = vigente_service.consultar_vigente(settings, "MODELO-A")
    assert res1.estado == "VIGENTE"

    _build_zk_fixture(zk, "MODELO-A", "DESCONTINUADO")  # reescribe el mismo archivo
    res2 = vigente_service.consultar_vigente(settings, "MODELO-A")
    assert res2.estado == "DESCONTINUADO"  # detectó el cambio de mtime/tamaño, no sirvió caché vieja


def test_dos_hilos_consultando_la_misma_fuente_no_interfieren(tmp_path):
    zk = _build_zk_fixture(tmp_path / "zk.xlsx", "MODELO-A", "VIGENTE")
    settings = Settings(EXCEL_PATH=zk, ZK_PATH=zk)
    resultados: list[str] = []
    errores: list[Exception] = []

    def _consultar():
        try:
            r = vigente_service.consultar_vigente(settings, "MODELO-A")
            resultados.append(r.estado)
        except Exception as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=_consultar) for _ in range(20)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert not errores
    assert resultados == ["VIGENTE"] * 20


def test_recargas_concurrentes_con_cache_fria_solo_cargan_una_vez(tmp_path, monkeypatch):
    """Etapa 6: regresión del problema real encontrado ejercitando el
    dashboard desde el frontend -- 4 requests concurrentes con la caché de
    ZK fría disparaban 8 recargas completas en paralelo (contienda de E/S)
    porque la lectura ocurría fuera del lock. Con el lock envolviendo
    también la recarga, N hilos con la caché vencida solo deben producir UNA
    recarga real."""
    zk = _build_zk_fixture(tmp_path / "zk.xlsx", "MODELO-A", "VIGENTE")
    settings = Settings(EXCEL_PATH=zk, ZK_PATH=zk)

    contador = {"n": 0}
    lock_contador = threading.Lock()
    original = vigente_service._load_zk

    def _lenta(path):
        with lock_contador:
            contador["n"] += 1
        import time as _time
        _time.sleep(0.15)
        return original(path)

    monkeypatch.setattr(vigente_service, "_load_zk", _lenta)

    errores: list[Exception] = []

    def _consultar():
        try:
            vigente_service.get_zk_cache(settings)
        except Exception as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=_consultar) for _ in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert not errores
    assert contador["n"] == 1, f"Se esperaba UNA sola recarga bajo concurrencia; ocurrieron {contador['n']}."


def test_fixture_y_real_conviven_sin_contaminarse(settings, tmp_path):
    """`settings` (fixture de sesión) apunta al ZK real. Una fixture de
    prueba con un Modelo inventado no debe alterar lo que el ZK real
    responde para un Modelo real conocido (241208, ver auditoría Etapa 1)."""
    real_antes = vigente_service.consultar_vigente(settings, "241208")
    assert real_antes.estado in ("VIGENTE", "DESCONTINUADO")

    zk_fixture = _build_zk_fixture(tmp_path / "zk_fixture.xlsx", "ZZZ-FICTICIO", "VIGENTE")
    settings_fixture = Settings(EXCEL_PATH=zk_fixture, ZK_PATH=zk_fixture)
    res_fixture = vigente_service.consultar_vigente(settings_fixture, "ZZZ-FICTICIO")
    assert res_fixture.estado == "VIGENTE"

    real_despues = vigente_service.consultar_vigente(settings, "241208")
    assert real_despues.estado == real_antes.estado  # sin contaminación
