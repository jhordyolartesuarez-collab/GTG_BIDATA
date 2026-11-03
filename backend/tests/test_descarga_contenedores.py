"""Excel DESCARGA CONTENEDORES (2026-11-03): lectura por packing y corrección de GNRL
con nuestros datos. Excel sintético en tmp_path, mismo layout que el real (GNRL con
encabezado en la fila 4, hoja "2026" con encabezado en la 5)."""
from __future__ import annotations

import json
from datetime import datetime

import openpyxl
import pytest
from openpyxl import Workbook

from app.services import descarga_contenedores_service as d
from app.services import foto_fuentes_service as ff
from tests.test_foto_fuentes import cfg  # noqa: F401

GNRL = ["Nª DESC PCK", "EMP", "ID", "CODIGO", "SKU", "DESCRIPCION", "CANT IMP", "UNID", "LARGO (L)", "ANCHO (W)",
        "ALTO (H)", "CxC", "CTNS", "PESO XCTN", "PESO XUND/V", "MARCA", "Nª PCK", "ALM", "PROVEE", "INVOICE",
        "CANT ", "CTN", "NEW", "AÑO", "NOTA"]


def _fila(pck, i, codigo, cant, l=50, a=40, h=30, peso_und=2, desc=None):
    return [f"P2026-{pck}-{i}", "SF", i, codigo, "100", desc or f"VIEJA {codigo}", cant, "PCS", l, a, h, 10,
            cant // 10, 20, peso_und, "TOTAL", pck, "ATEC", "TOTAL", "INV", 1, 40, "NEW", 2026, ""]


@pytest.fixture
def s(cfg, tmp_path, monkeypatch):  # noqa: F811
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    ws.append([]); ws.append([]); ws.append([])
    ws.append([None, *GNRL])
    ws.append([None, *_fila(104, 1, "MOD-A", 60)])
    ws.append([None, *_fila(104, 2, "MOD-A", 40)])   # mismo modelo dos veces: se suman
    ws.append([None, *_fila(104, 3, "MOD-B", 10)])
    ws.append([None, *_fila(105, 1, "MOD-A", 5)])     # otro packing, mismo modelo
    ws["P8"] = "=O8/M8"                               # una celda con fórmula nunca se pisa
    anio = wb.create_sheet("2026")
    for _ in range(4):
        anio.append([])
    anio.append([None, "K", "EMP", "PROVEE", "AG.", "CANT", "CONT", "CALLAO", "B", "FECHA \nDISP", "Nº PACK",
                 "SOBRE ESTADIA", "F. VENC", "O/C OSIS", "FACT. PROVEE.", "ALM", "PRODUCTOS", "DUA",
                 "CANT CAJAS", "CTNS", "PESO KGS", "KGS", "FECHA DESCARGA"])
    anio.append([None, 3, "IE", "STF", "LT", 1, 40, datetime(2026, 10, 26), 3, "NO DISPONIBLE", "26-104", 18,
                 datetime(2026, 11, 11), "I1", "F1", "ATEC", "VARIOS", "D1", 2237, "CTNS", 28498.5, "KGS",
                 datetime(2026, 11, 6)])
    ruta = tmp_path / "DESCARGA CONTENEDORES.xlsx"
    wb.save(ruta)
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({"packings": {
        "source_excel": str(ruta), "sheet": "GNRL", "header_row": 4, "modelo_col": "CODIGO"}}), encoding="utf-8")
    monkeypatch.setattr(d, "_estado", {"estado": "SIN_APLICAR", "at": None, "celdas": 0, "detalle": None,
                                       "firma": None, "intento": 0.0, "indexado": True})
    monkeypatch.setattr(d, "programar_aplicacion", lambda *a, **k: None)  # sin hilos en las pruebas
    monkeypatch.setattr(d, "_descripciones_bd", lambda settings: {"MOD-A": "NUEVA MOD-A"})
    return cfg.model_copy(update={"TOGROUP_PIPELINE_DIR": pipeline_dir,
                                  "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe"})


def _gnrl(s):
    ws = openpyxl.load_workbook(d._config(s)["source_excel"])["GNRL"]
    return {r: [ws[f"{c}{r}"].value for c in "GJKLP"] for r in range(5, 9)}


def test_lectura_por_packing(s):
    modelos = d.por_modelo(s, "P2026-104")
    assert set(modelos) == {"MOD-A", "MOD-B"}
    assert (modelos["MOD-A"]["cantidad"], modelos["MOD-A"]["cajas"], modelos["MOD-A"]["filas"]) == (100, 10, 2)
    assert (modelos["MOD-A"]["largo"], modelos["MOD-A"]["peso_unidad"]) == (50, 2)
    [c] = d.contenedores(s, "P2026-104")
    assert (c["llegada_callao"], c["fecha_descarga"], c["dua"], c["kilos"]) == ("2026-10-26", "2026-11-06", "D1", 28498.5)
    assert d.fechas_por_packing(s)["P2026-104"] == {"llegada_callao": "2026-10-26", "descarga_importaciones": "2026-11-06"}


def test_aplicar_pone_nuestros_datos_respalda_y_es_idempotente(s):
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": 1.25, "medidas": "12 x 8 x 6.5"}, "P2026-104", "MLUIS")

    assert d.aplicar(s)["estado"] == "APLICADO"

    filas = _gnrl(s)
    # MOD-A en todos sus packings: descripción de la base + nuestras medidas; la fórmula de P9 queda.
    assert filas[5] == filas[6] == ["NUEVA MOD-A", 12, 8, 6.5, 1.25]
    assert filas[8][:4] == ["NUEVA MOD-A", 12, 8, 6.5] and filas[8][4] == "=O8/M8"
    assert filas[7] == ["VIEJA MOD-B", 50, 40, 30, 2]  # sin datos nuestros: intacto
    assert len(list((d._config(s)["source_excel"].parent / d.CARPETA_RESPALDOS).iterdir())) == 1
    # Segunda vuelta: nada que cambiar, no escribe ni respalda otra vez.
    assert d.aplicar(s)["celdas"] == 0
    assert len(list((d._config(s)["source_excel"].parent / d.CARPETA_RESPALDOS).iterdir())) == 1


def test_no_escribe_si_esta_abierto(s, monkeypatch):
    ff._registrar_medida_modelo(s, "MOD-B", {"peso_kg": 3, "medidas": None}, "P2026-104", "MLUIS")
    monkeypatch.setattr(d, "_abierto_en_excel", lambda ruta: True)
    antes = d._config(s)["source_excel"].read_bytes()

    assert d.aplicar(s)["estado"] == "ABIERTO"
    assert d._config(s)["source_excel"].read_bytes() == antes


def test_medida_mas_nueva_gana_y_vaciar_solo_borra_la_propia(s):
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": 1, "medidas": None}, "P2026-90", "A", "2026-10-01")
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": 9, "medidas": None}, "P2026-80", "B", "2026-09-01")
    assert ff.medidas_por_modelo(s)["MOD-A"]["peso_kg"] == 1   # la vieja no pisa a la nueva
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": None, "medidas": None}, "P2026-80", "B")
    assert ff.medidas_por_modelo(s)["MOD-A"]["origen"] == "P2026-90"
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": None, "medidas": None}, "P2026-90", "A")
    assert "MOD-A" not in ff.medidas_por_modelo(s)
