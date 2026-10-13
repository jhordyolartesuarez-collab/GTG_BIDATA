"""Importar el ZK: validacion y reemplazo atomico con respaldo, sobre un ZK sintetico en tmp_path (nunca el real)."""
from __future__ import annotations

import openpyxl
import pytest

from app.core.config import get_settings
from app.services import xlsx_import_guard, zk_import_service
from app.services.zk_import_service import ZkImportError

_TOTAL = ["CODIGO", "ESTADO", "SKU", "NOMBRE", "MARCA", "FAMILIA", "SUB-FAMILIA", "MAQUINARIA", "ORDEN"]
_SIST = ["modelo", "sku", "Cod_Familia", "CodSub"]


def _zk(ruta, n=10):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TOTAL_ZK"
    ws.append(_TOTAL)
    for i in range(n):
        ws.append([f"M{i}", "VIGENTE", i, "n", "m", "f", "s", "AUTOPARTES", 1])
    ws2 = wb.create_sheet("SISTEMAS")
    ws2.append(_SIST)
    for i in range(n):
        ws2.append([f"M{i}", i, "01", "02"])
    wb.save(ruta)
    return ruta.read_bytes()


@pytest.fixture
def zk(tmp_path, monkeypatch):
    s = get_settings()
    destino = tmp_path / "ZK_ORDENAMIENTO.xlsx"
    _zk(destino, 10)
    monkeypatch.setattr(s, "ZK_PATH", destino)
    return s, destino


def test_importa_reemplaza_y_respalda(zk, tmp_path):
    s, destino = zk
    nuevo = _zk(tmp_path / "nuevo.xlsx", 12)
    r = zk_import_service.importar(s, nuevo, usuario="t")
    assert (r["filas_total_zk"], r["filas_total_zk_anterior"], r["respaldo_creado"]) == (12, 10, True)
    assert destino.read_bytes() == nuevo
    assert len(list((destino.parent / "zk_respaldos").iterdir())) == 1


def test_rechaza_un_xlsx_que_no_es_el_zk_y_no_toca_el_vigente(zk, tmp_path):
    s, destino = zk
    antes = destino.read_bytes()
    wb = openpyxl.Workbook()
    wb.active.title = "OTRA"
    wb.save(tmp_path / "otro.xlsx")
    with pytest.raises(ZkImportError):
        zk_import_service.importar(s, (tmp_path / "otro.xlsx").read_bytes(), usuario="t")
    assert destino.read_bytes() == antes


def test_rechaza_un_zk_mucho_mas_chico(zk, tmp_path):
    s, destino = zk
    antes = destino.read_bytes()
    with pytest.raises(ZkImportError):
        zk_import_service.importar(s, _zk(tmp_path / "chico.xlsx", 2), usuario="t")
    assert destino.read_bytes() == antes


def test_rechaza_basura(zk):
    with pytest.raises(xlsx_import_guard.ImportRejected):
        zk_import_service.importar(zk[0], b"no soy un xlsx", usuario="t")


def test_acepta_formulas_en_el_zk_pero_el_guard_estricto_las_sigue_rechazando(zk, tmp_path):
    s, _ = zk
    ruta = tmp_path / "conformulas.xlsx"
    _zk(ruta, 12)
    wb = openpyxl.load_workbook(ruta)
    wb["TOTAL_ZK"]["Z2"] = "=1+1"
    wb.save(ruta)
    contenido = ruta.read_bytes()
    with pytest.raises(xlsx_import_guard.ImportRejected):
        xlsx_import_guard.validar(contenido)
    assert zk_import_service.importar(s, contenido, usuario="t")["filas_total_zk"] == 12
