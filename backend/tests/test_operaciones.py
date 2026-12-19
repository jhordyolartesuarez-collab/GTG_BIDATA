"""Operaciones (2026-12-18, docs/OPERACIONES.md): lo de importaciones se lee del Excel (sintético, el de
test_descarga_contenedores); lo de operaciones va a la base auxiliar aislada en tmp_path."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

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


def test_retirar_deja_solo_la_fecha_programada(s):  # noqa: F811
    """El botón «Retirar» manda solo la programada: todo lo demás se vacía y vuelve a estar sin registrar."""
    r = op.guardar(s, "P2026-104", {"fecha_programada": "2026-11-05", "fecha_real": "2026-11-06", "hora_inicio": "08:00",
                                    "personas": 3, "cajas_contadas": 9, "observaciones": "x"}, "OPS1", base="")
    op.guardar(s, "P2026-104", {"fecha_programada": "2026-11-05"}, "OPS1", base=r["actualizado_at"])
    p = op.detalle(s, "P2026-104")
    assert p["estado"] == "SIN_REGISTRO" and p["productividad"] is None
    assert {k: v for k, v in p["registro"].items() if v and not k.startswith("actualizado") and k != "packing_id"} == {
        "fecha_programada": "2026-11-05"}


def test_operaciones_agrega_un_packing_que_falta_en_el_excel_y_lo_quita(s):  # noqa: F811
    en = lambda clave: [(p["packing_id"], p["estado"]) for p in op.tablero(s)[clave]]  # noqa: E731
    antes = len(en("packings"))
    r = op.guardar(s, "P2026-900", {"fecha_programada": "2026-11-20"}, "OPS1", base="")
    op.guardar(s, "P2027-1", {"fecha_programada": "2027-01-05"}, "OPS1", base="")
    assert ("P2026-900", "PENDIENTE") in en("packings") and len(en("packings")) == antes + 1
    # El del año que viene también está en la agenda; en enero, los de este año tampoco desaparecen.
    assert ("P2027-1", "PENDIENTE") in en("otros")
    assert ("P2026-900", "PENDIENTE") in [(p["packing_id"], p["estado"]) for p in op.tablero(s, 2027)["otros"]]
    op.guardar(s, "P2026-900", {}, "OPS1", base=r["actualizado_at"])  # «Quitar»: todo vacío
    assert "P2026-900" not in dict(en("packings")) and "P2026-900" not in op.fechas_descarga(s)


def test_reloj_cuenta_las_pausas(s, monkeypatch):  # noqa: F811
    for hora, accion in (("09:00", "iniciar"), ("10:00", "pausar"), ("10:20", "reanudar"), ("11:30", "terminar")):
        monkeypatch.setattr(op, "_ahora", lambda h=hora: datetime(2026, 11, 8, *map(int, h.split(":"))))
        r = op.reloj(s, "P2026-105", accion, "OPS1")
    assert (r["hora_inicio"], r["hora_fin"], r["pausa_min"], r["pausa_desde"]) == ("09:00", "11:30", 20, None)
    with pytest.raises(op.OperacionesError):
        op.reloj(s, "P2026-105", "iniciar", "OPS1")  # ya terminó


def test_calidad_dice_que_ya_se_descargo(s, monkeypatch):  # noqa: F811
    """P2026-125: importaciones lo tenía para el 21 y Calidad ya lo había fotografiado el 16."""
    fila = lambda reg=None, prevista="2026-11-12", calidad=None: op._fila(  # noqa: E731
        "P2026-1", {"fecha_descarga": prevista, "vencimiento": "2026-11-20", "cajas": None, "kilos": None, "_crudas": []},
        None, reg, calidad, "2026-11-08")
    assert fila()["estado"] == "PENDIENTE"
    p = fila(calidad="2026-11-07")
    assert (p["estado"], p["fecha_descarga"]) == ("SIN_REGISTRO", "2026-11-07")
    assert "FECHA_ATRASADA" in {a["codigo"] for a in p["alertas"]}
    # Calidad revisa después de descargar: una fecha suya posterior no cambia la de importaciones.
    p = fila(prevista="2026-11-05", calidad="2026-11-07")
    assert p["fecha_descarga"] == "2026-11-05" and "FECHA_ATRASADA" not in {a["codigo"] for a in p["alertas"]}
    # Pasó la fecha y no se descargó: reprogramarlo lo devuelve a pendiente.
    assert fila({"fecha_programada": "2026-11-10"}, prevista="2026-11-05")["estado"] == "PENDIENTE"
    # Confirmar con la fecha de importaciones no cuenta como «a tiempo».
    p = fila({"fecha_real": "2026-11-05"}, prevista="2026-11-05")
    assert (p["estado"], p["puntualidad"]) == ("DESCARGADO", None)


def test_fecha_calidad_sale_de_las_fotos_del_producto(s):  # noqa: F811
    assert op._fecha_calidad(["2026-10-23"], 49) is None  # una foto suelta de 49 modelos
    assert op._fecha_calidad(["2026-11-18"] * 14 + ["2026-10-23"], 135) == "2026-11-18"

    codigos = {f.codigo for f in op.dc.libro(s).filas if f.packing_id == "P2026-104"}
    raiz = s.BIGDATA_DIR / "PACKING" / "P2026-104"
    for c in codigos:
        (raiz / c).mkdir(parents=True)  # abiertos, sin fotos
    assert op._leer_calidad(raiz, len(codigos)) is None
    for c in codigos:
        (raiz / c / "ALLI").mkdir()
    assert op._fechas_calidad(s, op.dc.libro(s), "2026-11-08") == {"P2026-104": datetime.now().date().isoformat()}


def test_cifras_del_excel_de_operaciones():
    """P2026-98 en su Excel: 57 SKUs, 1308 cajas, de 11:41 a 14:30 con 5 personas = 464,4 cajas por hora."""
    linea = lambda codigo, nuevo, ctns: SimpleNamespace(packing_id="P2026-98", codigo=codigo, valores={  # noqa: E731
        "nuevo": nuevo, "ctns": ctns, "peso_ctn": 10, "cant": ctns * 2, "marca": "JADEVER"})
    lineas = [linea("A", " ", 308), linea("B", "NEW", 1000)]
    g = op._gnrl(lineas)["P2026-98"]
    assert (g["lineas"], g["nuevos"], g["cajas"]) == (2, 1, 1308)
    p = op._fila("P2026-98", None, g, {"hora_inicio": "11:41", "hora_fin": "14:30", "personas": 5}, None, "2026-11-08")
    assert p["productividad"] == {"horas": 2.8167, "cajas_hora": 464.4, "unidades_hora": 929, "kilos_hora": 4644,
                                  "cajas_persona_hora": 92.9, "unidades_persona_hora": 186, "kilos_persona_hora": 929}
    # Sin la columna NEW (encabezado vacío en el Excel) no se inventa un 0; kilos imposibles: los de la hoja del año.
    del lineas[0].valores["nuevo"], lineas[1].valores["nuevo"]
    assert op._gnrl(lineas)["P2026-98"]["nuevos"] is None
    imp = {"contenedores": 1, "kilos": 14505, "cajas": None, "_crudas": []}
    assert op._fila("P2026-98", imp, {**g, "kilos": 253_000}, None, None, "2026-11-08")["kilos"] == 14505
    lineas[1].valores["nuevo"] = "NEW"
    assert [(x["codigo"], x["nuevo"], x["kilos"]) for x in op._contenido(lineas)] == [("B", True, 10000), ("A", False, 3080)]
