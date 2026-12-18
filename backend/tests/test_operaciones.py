"""Operaciones (2026-12-18, docs/OPERACIONES.md): lo de importaciones se lee del Excel (sintético, el de
test_descarga_contenedores); lo de operaciones va a la base auxiliar aislada en tmp_path."""
from __future__ import annotations

from datetime import datetime

import pytest

from app.services import operaciones_service as op
from tests.test_descarga_contenedores import s  # noqa: F401
from tests.test_foto_fuentes import cfg  # noqa: F401


@pytest.fixture(autouse=True)
def hoy(monkeypatch):
    monkeypatch.setattr(op, "_ahora", lambda: datetime(2026, 11, 8, 10, 0))


def test_tablero_cruza_importaciones_gnrl_y_registro(s):  # noqa: F811
    [p] = [x for x in op.tablero(s, 2026)["packings"] if x["packing_id"] == "P2026-104"]
    assert (p["estado"], p["fecha_descarga"], p["sobre_estadia"]) == ("SIN_REGISTRO", "2026-11-06", False)
    assert p["gnrl"]["cajas"] == 11 and p["gnrl"]["marcas"] == {"TOTAL": 220}
    # 2237 cajas en la hoja del año y 11 en GNRL: no cuadra.
    assert "CAJAS_NO_CUADRAN" in {a["codigo"] for a in p["alertas"]}

    op.guardar(s, "P2026-104", {"fecha_programada": "2026-11-05", "fecha_real": "2026-11-06", "hora_inicio": "23:00",
                                "hora_fin": "01:00", "pausa_min": 30, "personas": 3, "cajas_contadas": 2237}, "OPS1", base="")
    p = op.detalle(s, "P2026-104")
    assert (p["estado"], p["puntualidad"], p["dias_vs_programada"]) == ("DESCARGADO", "TARDE", 1)
    # Pasada la medianoche, menos la pausa: 1,5 h efectivas.
    assert (p["productividad"]["horas"], p["productividad"]["cajas_persona_hora"]) == (1.5, 497.1)


def test_guardar_no_pisa_lo_que_otro_guardo_y_valida(s):  # noqa: F811
    r = op.guardar(s, "P2026-104", {"personas": 4}, "OPS1", base="")
    with pytest.raises(op.ConflictoError):
        op.guardar(s, "P2026-104", {"personas": 5}, "OPS2", base="")  # vio la descarga antes de que OPS1 guardara
    op.guardar(s, "P2026-104", {"personas": 5}, "OPS2", base=r["actualizado_at"])
    with pytest.raises(op.OperacionesError):
        op.guardar(s, "P2026-104", {"cajas_contadas": 2, "cajas_danadas": 3}, "OPS1")
    with pytest.raises(op.OperacionesError):
        op.guardar(s, "P2026-104", {"fecha_real": "2026-12-01"}, "OPS1")  # futura


def test_reloj_cuenta_las_pausas(s, monkeypatch):  # noqa: F811
    for hora, accion in (("09:00", "iniciar"), ("10:00", "pausar"), ("10:20", "reanudar"), ("11:30", "terminar")):
        monkeypatch.setattr(op, "_ahora", lambda h=hora: datetime(2026, 11, 8, *map(int, h.split(":"))))
        r = op.reloj(s, "P2026-105", accion, "OPS1")
    assert (r["hora_inicio"], r["hora_fin"], r["pausa_min"], r["pausa_desde"]) == ("09:00", "11:30", 20, None)
    with pytest.raises(op.OperacionesError):
        op.reloj(s, "P2026-105", "iniciar", "OPS1")  # ya terminó
