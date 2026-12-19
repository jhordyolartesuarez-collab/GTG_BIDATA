"""Excel DESCARGA CONTENEDORES (2026-11-03): lectura por packing, importación desde la
web (el sistema lee su copia, el archivo de importaciones no se toca) y GNRL corregido
con nuestros datos. Excel sintético en tmp_path, mismo layout que el real (GNRL con
encabezado en la fila 4, hoja "2026" con encabezado en la 5)."""
from __future__ import annotations

import io
import json
from datetime import datetime

import openpyxl
import pytest
from openpyxl import Workbook

from app.services import descarga_contenedores_service as d
from app.services import foto_fuentes_service as ff
from app.services.foto_fuentes_service import FotoFuenteError
from tests.test_foto_fuentes import cfg  # noqa: F401

GNRL = ["Nª DESC PCK", "EMP", "ID", "CODIGO", "SKU", "DESCRIPCION", "CANT IMP", "UNID", "LARGO (L)", "ANCHO (W)",
        "ALTO (H)", "CxC", "CTNS", "PESO XCTN", "PESO XUND/V", "MARCA", "Nª PCK", "ALM", "PROVEE", "INVOICE",
        "CANT ", "CTN", "NEW", "AÑO", "NOTA"]


def _fila(pck, i, codigo, cant):
    return [None, f"P2026-{pck}-{i}", "SF", i, codigo, "100", f"VIEJA {codigo}", cant, "PCS", 50, 40, 30, 10,
            cant // 10, 20, 2, "TOTAL", pck, "ATEC", "TOTAL", "INV", 1, 40, "NEW", 2026, ""]


def _excel(filas, titulo_new="NEW") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "GNRL"
    ws.append([]); ws.append([]); ws.append([])
    ws.append([None, *(titulo_new if h == "NEW" else h for h in GNRL)])
    for f in filas:
        ws.append(f)
    anio = wb.create_sheet("2026")
    for _ in range(4):
        anio.append([])
    anio.append([None, "K", "EMP", "PROVEE", "AG.", "CANT", "CONT", "CALLAO", "B", "FECHA \nDISP", "Nº PACK",
                 "SOBRE ESTADIA", "F. VENC", "O/C OSIS", "FACT. PROVEE.", "ALM", "PRODUCTOS", "DUA",
                 "CANT CAJAS", "CTNS", "PESO KGS", "KGS", "FECHA DESCARGA"])
    anio.append([None, 3, "IE", "STF", "LT", 1, 40, datetime(2026, 10, 26), 3, "NO DISPONIBLE", "26-104", 18,
                 datetime(2026, 11, 11), "I1", "F1", "ATEC", "VARIOS", "D1", 2237, "CTNS", 28498.5, "KGS",
                 datetime(2026, 11, 6)])
    # La hoja "2026" trae también filas de años anteriores: "25-104" es del 2025, no del P2026-104.
    anio.append([None, 3, "SF", "TOT", "OR", 1, 20, datetime(2025, 3, 1), 3, datetime(2025, 3, 4), "25-104", 18,
                 datetime(2025, 3, 17), "I0", "F0", "CG", "VARIOS", "D0", 500, "CTNS", 9000, "KGS", datetime(2025, 3, 8)])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


ORIGINAL = [_fila(104, 1, "MOD-A", 60), _fila(104, 2, "MOD-A", 40), _fila(104, 3, "MOD-B", 10), _fila(105, 1, "MOD-A", 5)]


@pytest.fixture
def s(cfg, tmp_path, monkeypatch):  # noqa: F811
    ruta = tmp_path / "importaciones_pc" / "DESCARGA CONTENEDORES.xlsx"
    ruta.parent.mkdir()
    ruta.write_bytes(_excel(ORIGINAL))
    pipeline_dir = tmp_path / "pipeline"
    pipeline_dir.mkdir()
    (pipeline_dir / "config.json").write_text(json.dumps({"packings": {
        "source_excel": str(ruta), "sheet": "GNRL", "header_row": 4, "modelo_col": "CODIGO"}}), encoding="utf-8")
    monkeypatch.setattr(ff, "_indexado", {str(cfg.META_DB_PATH)})  # sin hilo de indexado en las pruebas
    monkeypatch.setattr(d, "_descripciones_bd", lambda settings: {"MOD-A": "NUEVA MOD-A"})
    return cfg.model_copy(update={"TOGROUP_PIPELINE_DIR": pipeline_dir,
                                  "TOGROUP_PIPELINE_VENV_PYTHON": pipeline_dir / "venv_python.exe"})


def test_lectura_por_packing(s):
    modelos = d.por_modelo(s, "P2026-104")
    assert set(modelos) == {"MOD-A", "MOD-B"}
    assert (modelos["MOD-A"]["cantidad"], modelos["MOD-A"]["cajas"], modelos["MOD-A"]["filas"]) == (100, 10, 2)
    assert (modelos["MOD-A"]["largo"], modelos["MOD-A"]["peso_unidad"]) == (50, 2)
    [c] = d.contenedores(s, "P2026-104")
    assert (c["llegada_callao"], c["fecha_descarga"], c["dua"], c["kilos"]) == ("2026-10-26", "2026-11-06", "D1", 28498.5)
    assert d.fechas_por_packing(s)["P2026-104"] == {"llegada_callao": "2026-10-26", "descarga_importaciones": "2026-11-06"}
    assert [c["dua"] for c in d.contenedores(s, "P2025-104")] == ["D0"]


def test_importar_deja_vigente_la_copia_del_sistema_y_registra_los_cambios(s):
    original = d._config(s)["source_excel"]
    antes = original.read_bytes()
    nueva = [_fila(104, 1, "MOD-A", 70), _fila(104, 2, "MOD-C", 5), _fila(105, 1, "MOD-A", 5)]  # MOD-B sale, MOD-C entra

    # Como lo manda importaciones: la columna NEW sin título. El sistema la reconoce igual, no hay que escribirlo.
    resultado = d.importar(s, _excel(nueva, titulo_new=" "), "JOLARTE")

    assert resultado["nuevos"] == 3
    assert (resultado["importado_por"], resultado["filas"], resultado["packings"]) == ("JOLARTE", 3, 2)
    assert resultado["cambios"] == {"P2026-104": {"entran": ["MOD-C"], "salen": ["MOD-B"], "cantidad": ["MOD-A"]}}
    vigente = d._config(s)["source_excel"]
    assert vigente.parent == s.DATA_DIR / "importaciones" and vigente != original
    assert original.read_bytes() == antes  # el archivo de importaciones no se toca
    # Todo lo que lee packings usa ya la copia: la lista de modelos del visor también.
    assert [m for m, _new in ff.listar_modelos_packing_con_new(s, "P2026", 104, solo_new=False)] == ["MOD-A", "MOD-C"]
    assert d.ultima_importacion(s)["cambios"] == resultado["cambios"]


def test_reconoce_la_columna_new_aunque_venga_sin_titulo():
    encabezados = [None, "CODIGO", " ", "NOTA"]
    filas = [(None, "A", "NEW", "NEW"), (None, "B", "new ", None), (None, "C", None, "x")]
    assert d.columna_new(encabezados, filas) == 2
    assert d.columna_new([None, "CODIGO", "X", "NEW"], filas) == 3  # con título, manda el título
    assert d.columna_new([None, "CODIGO", "X", "NOTA"], filas) is None  # no hay columna sin título
    assert d.columna_new(encabezados, [("NEW", "A", "NEW", None)]) is None  # dos iguales: no se adivina
    assert d.columna_new(encabezados, [(None, "A", "NEW", None), (None, "B", "ver nota", None)]) is None


def test_importar_rechaza_lo_que_no_es_el_excel(s):
    with pytest.raises(FotoFuenteError):
        d.importar(s, b"no es un excel", "JOLARTE")
    wb = Workbook()
    wb.active.title = "OTRA"
    buffer = io.BytesIO()
    wb.save(buffer)
    with pytest.raises(Exception):  # sin hoja GNRL: el lector de packings lo rechaza
        d.importar(s, buffer.getvalue(), "JOLARTE")
    assert d.ultima_importacion(s) is None
    assert not list((s.DATA_DIR / "importaciones").glob("*.xlsx"))


def test_gnrl_corregido_pone_nuestros_datos_encima(s):
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": 1.25, "medidas": "12 x 8 x 6.5"}, "P2026-90", "MLUIS")

    ws = openpyxl.load_workbook(io.BytesIO(d.gnrl_corregido(s, "P2026-104")))["GNRL"]
    filas = [list(r) for r in ws.iter_rows(min_row=2, values_only=True)]

    assert len(filas) == 3
    assert filas[0][3:] == ["NUEVA MOD-A", 60, "PCS", 12, 8, 6.5, 10, 6, 20, 1.25, "P2026-90", "MLUIS"]
    assert filas[2][3:] == ["VIEJA MOD-B", 10, "PCS", 50, 40, 30, 10, 1, 20, 2, None, None]  # sin datos nuestros


def test_medida_mas_nueva_gana_y_vaciar_solo_borra_la_propia(s):
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": 1, "medidas": None}, "P2026-90", "A", "2026-10-01")
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": 9, "medidas": None}, "P2026-80", "B", "2026-09-01")
    assert ff.medidas_por_modelo(s)["MOD-A"]["peso_kg"] == 1   # la vieja no pisa a la nueva
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": None, "medidas": None}, "P2026-80", "B")
    assert ff.medidas_por_modelo(s)["MOD-A"]["origen"] == "P2026-90"
    ff._registrar_medida_modelo(s, "MOD-A", {"peso_kg": None, "medidas": None}, "P2026-90", "A")
    assert "MOD-A" not in ff.medidas_por_modelo(s)
