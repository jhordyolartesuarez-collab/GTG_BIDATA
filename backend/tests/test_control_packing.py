"""Control Packing UL (2026-10-19): el dashboard junta lo importado del Excel de
control, lo que calcula el sistema y el estado elegido a mano. Fixtures sintéticos
de test_foto_fuentes.py: nada toca los archivos ni la base reales."""
from __future__ import annotations

from datetime import datetime

from openpyxl import Workbook

from app.services import control_packing_service as cp
from app.services import foto_fuentes_service as ff
from tests.test_foto_fuentes import _con_packing_source, _con_zk, cfg, sin_minimo_de_fotos  # noqa: F401


def _excel_control(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "DATOS"
    ws.append(["CONTROL DE PACKING"])
    ws.append(["Nº PACKING / AÑO", "EMP", "PROVEEDOR", "ESTADO CC", "FECHA DESCARGA", "SUP", "AÑO", "PACKING"])
    ws.append(["25-094", "SF", "CHE", "Revisado CC", datetime(2025, 12, 30), "RICARDO", "2025", 94])
    ws.append(["26-001", "IE", "CON", "No llega", None, None, "2026", 1])
    ws.append(["26-001", "IE", "CON", "No llega", None, None, "2026", 1])  # repetida, como en el Excel real
    ruta = tmp_path / "control.xlsx"
    wb.save(ruta)
    return ruta


def test_tablero_junta_importado_sistema_y_estado_a_mano(cfg, tmp_path, sin_minimo_de_fotos):  # noqa: F811
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-A-SP-1", "24002")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-A-SP-1"])
    assert cp.importar_excel(s, _excel_control(tmp_path)) == 2
    (s.BIGDATA_DIR / "PACKING" / "P2026-1" / "MOD-A").mkdir(parents=True, exist_ok=True)
    ff.guardar_veredicto(s, "PACKING", "MOD-A", veredicto="CONFORME", chips=[], texto="", usuario="MLUIS",
                         prefijo="P2026", numero=1)

    filas = {f["packing_id"]: f for f in cp.tablero(s)}

    assert list(filas) == ["P2026-1", "P2025-94"]
    # En el sistema: manda lo calculado (el repuesto no cuenta), no lo importado.
    assert (filas["P2026-1"]["origen"], filas["P2026-1"]["estado"], filas["P2026-1"]["total"]) == ("GTG BIDATA", "Revisado CC", 1)
    assert filas["P2026-1"]["supervisor"] == "MLUIS"
    assert (filas["P2025-94"]["origen"], filas["P2025-94"]["estado"]) == ("Revisión importada", "Revisado CC")
    assert filas["P2025-94"]["fecha_descarga"] == "2025-12-30"

    cp.elegir_estado(s, "P2025-94", "Packing de cliente", "JOLARTE")
    assert {f["packing_id"]: f["estado"] for f in cp.tablero(s)}["P2025-94"] == "Packing de cliente"
    cp.elegir_estado(s, "P2025-94", None, "JOLARTE")
    assert {f["packing_id"]: f["estado"] for f in cp.tablero(s)}["P2025-94"] == "Revisado CC"


def test_post_estado_lo_atiende_la_ruta_de_control_y_no_la_generica():
    # Regresión 2026-11-03: `POST /{modo}/{modelo}/{tipo}` iba antes y se quedaba con
    # este POST ("Modo desconocido 'control'"): el estado a mano nunca se guardaba.
    from starlette.routing import Match

    from app.api.routes.fotos_fuentes import router

    scope = {"type": "http", "method": "POST", "path": "/api/fotos-fuentes/control/P2026-104/estado"}
    primera = next(r for r in router.routes if r.matches(scope)[0] == Match.FULL)
    assert primera.endpoint.__name__ == "elegir_estado_packing"
