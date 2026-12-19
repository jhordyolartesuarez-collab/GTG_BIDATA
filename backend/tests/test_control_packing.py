"""Control Packing UL (2026-10-19): el dashboard junta lo importado del Excel de
control, lo que calcula el sistema y el estado elegido a mano. Fixtures sintéticos
de test_foto_fuentes.py: nada toca los archivos ni la base reales."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from openpyxl import Workbook

from app.services import control_packing_service as cp
from app.services import excel_reader, history_db
from app.services import foto_fuentes_service as ff
from app.services import operaciones_service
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


def test_fichas_que_faltan_fin_de_revision_y_cuando_se_descargo(cfg, tmp_path, sin_minimo_de_fotos, monkeypatch):  # noqa: F811
    s = _con_zk(cfg, tmp_path, [("MOD-A", "24001"), ("MOD-B", "24002"), ("MOD-A-SP-1", "24003")])
    s = _con_packing_source(s, tmp_path, "P2026", 1, ["MOD-A", "MOD-B", "MOD-A-SP-1"])
    monkeypatch.setattr(excel_reader, "get_bd_productos_cache",
                        lambda settings: SimpleNamespace(index_modelo={}, rows=[], column_map=None))
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(conn, batch_id="b1", usuario="J", estado="LISTO", modo="modelos", codigos_json="[]",
                                        paso_actual="", creado_at="1", actualizado_at="1")
        history_db.insert_togroup_batch_items(conn, "b1", [
            {"codigo_ingresado": "MOD-B", "modelo_resuelto": "MOD-B", "estado": "LISTO", "actualizado_at": "1"}])
    for m in ("MOD-A", "MOD-B"):
        (s.BIGDATA_DIR / "PACKING" / "P2026-1" / m).mkdir(parents=True, exist_ok=True)
    poner = lambda m: ff.guardar_veredicto(s, "PACKING", m, veredicto="CONFORME", chips=[], texto="", usuario="MLUIS",  # noqa: E731
                                           prefijo="P2026", numero=1)
    ff._RED.clear()
    poner("MOD-A")

    [f] = cp.tablero(s)
    hoy = datetime.now().date().isoformat()
    # El repuesto no necesita ficha; la generada que no se guardó en la base sigue faltando, pero se sabe.
    assert f["fichas"]["total"] == 2
    assert [(x["modelo"], x["estado"], x["batch_id"]) for x in f["fichas"]["faltan"]] == [
        ("MOD-A", "FALTA", None), ("MOD-B", "LISTA", "b1")]
    assert (f["revisados"], f["inicio_revision"], f["fin_revision"]) == (1, hoy, None)
    poner("MOD-B")
    monkeypatch.setattr(operaciones_service, "fechas_descarga", lambda settings: {
        "P2026-1": {"fecha": "2026-12-16", "prevista": None, "confirmada": False}})
    [f] = cp.tablero(s)
    assert (f["fin_revision"], f["fecha_descarga"], f["descarga_confirmada"]) == (hoy, "2026-12-16", True)  # ya revisado
    cp.elegir_estado(s, "P2026-1", "No llega", "J")
    assert cp.tablero(s)[0]["fecha_descarga"] is None

    def sin_base(settings):
        raise OSError("red caída")
    monkeypatch.setattr(excel_reader, "get_bd_productos_cache", sin_base)
    assert cp.tablero(s)[0]["fichas"] is None  # no se sabe: nunca «completas»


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
