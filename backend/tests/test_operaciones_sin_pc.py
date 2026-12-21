"""Operaciones con la PC apagada (docs/OPERACIONES.md, «Sin PC»): lo que llega por el buzón se aplica una sola vez, sin
pisar a nadie, y la copia sube solo lo que cambió. Sin red: `Nube` hace de Supabase."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from app.services import auth_service, history_db, notification_service
from app.services import operaciones_service as op
from app.services import operaciones_sin_pc as sin_pc
from app.services import supabase_buzon as buzon
from tests.test_descarga_contenedores import s  # noqa: F401
from tests.test_foto_fuentes import cfg  # noqa: F401

#: Los mismos casos que `frontend/src/api/operacionesSinPc.test.ts`: lo que se ve sin PC es lo que después guarda la PC.
CASOS = json.loads((Path(__file__).parents[2] / "frontend/src/api/operacionesSinPc.casos.json").read_text(encoding="utf-8"))


@pytest.fixture
def ops(s, monkeypatch):  # noqa: F811
    monkeypatch.setattr(op, "_ahora", lambda: datetime(2026, 12, 26, 8, 30))
    monkeypatch.setattr(sin_pc, "_firma", None)
    monkeypatch.setattr(sin_pc, "_subido", {})
    with history_db.session(s.META_DB_PATH) as conn:
        for nombre, rol, temporal in (("JCORTEZ", "OPERACIONES", False), ("JEFE", "ADMINISTRADOR", False),
                                      ("NUEVO", "OPERACIONES", True), ("CALI", "CONTROL_CALIDAD", False)):
            if auth_service.get_user(conn, nombre) is None:
                auth_service.create_user(conn, username=nombre, password="clave-segura-1", role=rol, debe_cambiar_password=temporal)
    return s


def _envio(id_, payload, usuario="jcortez", creado="2026-12-26T07:00:00.5+00:00", packing="P2026-104"):
    return {"id": id_, "usuario": usuario, "tipo": "DESCARGA", "creado_at": creado, "estado": "PENDIENTE",
            "payload": {"packing_id": packing, **payload}}


def _reg(cfg_, packing="P2026-104"):
    return op._registros(cfg_).get(packing) or {}


@pytest.mark.parametrize("caso", CASOS, ids=[c["nombre"] for c in CASOS])
def test_la_pc_guarda_lo_mismo_que_se_vio_sin_ella(ops, caso):
    if caso["registro"]:
        with history_db.session(ops.META_DB_PATH) as conn:
            op._escribir(conn, "P2026-104", caso["registro"], "OPS1", None)
    for e in caso["envios"]:
        assert buzon._resolver(ops, {**_envio(e["id"], e["payload"]), "creado_at": e["creado_at"]}) == ("APLICADO", None)
    reg = _reg(ops)
    assert {k: reg[k] for k in caso["esperado"]} == caso["esperado"] and reg["actualizado_por"] == "JCORTEZ"
    imp = caso["importaciones"]
    estado = op._estado(reg, reg["fecha_programada"] or (imp or {}).get("fecha_descarga"), imp, caso["fecha_calidad"], caso["hoy"])
    assert {k: estado[k] for k in caso["estado"]} == caso["estado"]


def test_aplicarlo_dos_veces_no_cambia_nada(ops):
    toques = [_envio(1, {"accion": "iniciar"}), _envio(2, {"accion": "terminar"}, creado="2026-12-26T09:00:00.5+00:00")]
    for fila in [*toques, *toques]:  # la PC se apagó antes de borrarlas de Supabase
        assert buzon._resolver(ops, fila) == ("APLICADO", None)
    assert (_reg(ops)["hora_inicio"], _reg(ops)["hora_fin"]) == ("02:00", "04:00")


def test_no_pisa_el_dato_que_otro_cambio_en_la_pc_pero_si_junta_los_distintos(ops):
    op.guardar(ops, "P2026-104", {"personas": 5, "precinto": "A1"}, "JEFE")
    estado, motivo = buzon._resolver(ops, _envio(1, {"campos": {"personas": 3}, "antes": {"personas": None}}))
    assert estado == "RECHAZADO" and "JEFE" in motivo and "personas" in motivo
    assert buzon._resolver(ops, _envio(2, {"campos": {"cajas_contadas": 80}, "antes": {"cajas_contadas": None}}))[0] == "APLICADO"
    r = _reg(ops)
    assert (r["personas"], r["precinto"], r["cajas_contadas"]) == (5, "A1", 80)


@pytest.mark.parametrize("fila, texto", [
    (_envio(1, {"accion": "iniciar"}, usuario="cali"), "registrar descargas"),
    (_envio(1, {"accion": "iniciar"}, usuario="nuevo"), "contraseña temporal"),
    (_envio(1, {"accion": "terminar"}), "no está en curso"),
    (_envio(1, {"accion": "borrar"}), "no válida"),
    (_envio(1, {"accion": "iniciar"}, packing="../x"), "no válido"),
    (_envio(1, {"campos": {"actualizado_por": "X"}, "antes": {}}), "incompleta"),
    (_envio(1, {"campos": {"personas": -1}, "antes": {}}), "enteros"),
])
def test_rechaza_con_motivo_sin_tocar_nada(ops, fila, texto):
    estado, motivo = buzon._resolver(ops, fila)
    assert estado == "RECHAZADO" and texto in motivo and _reg(ops) == {}


class Nube:
    """Lo justo de PostgREST: tablas en memoria, `eq.`, `in.()` y `not.in.()`."""
    CLAVES = {"buzon": "id", "operaciones_copia": "clave", "lectores_operaciones": "usuario"}

    def __init__(self, buzon_=()):
        self.t = {"buzon": {f["id"]: f for f in buzon_}, "operaciones_copia": {}, "lectores_operaciones": {}}
        self.pasos: list[str] = []

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def raise_for_status(self): pass
    def json(self): return self._cuerpo

    def _filas(self, url, params):
        tabla = url.rsplit("/", 1)[1]
        def pasa(f):
            for k, v in params.items():
                if k in ("order", "limit", "select"):
                    continue
                op_, _, valor = v.partition(".")
                lista = re.findall(r'[^",()]+', valor.replace("in.", "", 1) if op_ == "not" else valor)
                ok = {"eq": str(f.get(k)) == valor, "neq": str(f.get(k)) != valor, "in": str(f.get(k)) in lista,
                      "not": str(f.get(k)) not in lista, "lt": f.get(k) is not None and str(f[k]) < valor}[op_]
                if not ok:
                    return False
            return True
        return tabla, [f for f in self.t[tabla].values() if pasa(f)]

    def get(self, url, params=None):
        self._cuerpo = [dict(f) for f in self._filas(url, params or {})[1]]
        return self

    def post(self, url, json=None, headers=None, params=None):
        tabla = url.rsplit("/", 1)[1]
        for f in json:
            self.t[tabla][f[self.CLAVES[tabla]]] = f
        self.pasos.append(f"sube {tabla} {len(json)}")
        return self

    def patch(self, url, params=None, json=None):
        for f in self._filas(url, params)[1]:
            f.update(json)
        return self

    def delete(self, url, params=None):
        tabla, filas = self._filas(url, params)
        for f in filas:
            del self.t[tabla][f[self.CLAVES[tabla]]]
        if filas:
            self.pasos.append(f"borra {tabla} {len(filas)}")
        return self


def test_al_encender_aplica_en_orden_actualiza_la_copia_vacia_el_buzon_y_avisa_lo_rechazado(ops, monkeypatch):
    nube = Nube([_envio(1, {"accion": "iniciar"}), _envio(2, {"accion": "terminar"}, creado="2026-12-26T09:00:00.5+00:00"),
                 _envio(3, {"accion": "iniciar"}, creado="2026-12-26T09:01:00.5+00:00"),
                 {**_envio(4, {}), "payload": "basura"},  # no puede trabar la cola
                 {**_envio(5, {}), "tipo": "FOTO"}])  # calidad ya no registra sin PC: no se toca
    monkeypatch.setattr(buzon, "_cliente", lambda _s: nube)
    assert buzon.procesar_pendientes(ops) == 4
    assert _reg(ops)["hora_fin"] == "04:00"
    # Lo aplicado ya no está en Supabase; lo rechazado sigue ahí con su motivo, para no perder lo escrito.
    assert [(f["id"], f["estado"]) for f in nube.t["buzon"].values()] == [
        (3, "RECHAZADO"), (4, "RECHAZADO"), (5, "PENDIENTE")]
    assert nube.pasos[-1] == "borra buzon 2"  # la copia nueva ya había subido
    [p] = [x for x in nube.t["operaciones_copia"]["tablero"]["datos"]["packings"] if x["packing_id"] == "P2026-104"]
    assert p["estado"] == "DESCARGADO" and "contenido" in nube.t["operaciones_copia"]["P2026-104"]["datos"]
    assert set(nube.t["lectores_operaciones"]) == {"jcortez", "jefe"}
    with history_db.session(ops.META_DB_PATH) as conn:
        [aviso] = notification_service.listar(conn, usuario="JCORTEZ", rol="OPERACIONES")
    assert "ya terminó" in aviso["mensaje"] and "iniciar" in aviso["mensaje"]


def test_la_copia_sube_solo_lo_que_cambio_y_corta_a_quien_pierde_el_acceso(ops):
    nube = Nube()
    op.guardar(ops, "P2026-104", {"fecha_programada": "2026-12-28"}, "JEFE")  # en la agenda: con su contenido
    assert sin_pc.copiar(ops, nube) == 2 and sin_pc.copiar(ops, nube) == 0
    op.guardar(ops, "P2026-104", {"personas": 5}, "JEFE")
    assert sin_pc.copiar(ops, nube) == 1  # solo el tablero: el contenido del packing es el mismo
    with history_db.session(ops.META_DB_PATH) as conn:
        auth_service.set_active(conn, "JCORTEZ", False)
    sin_pc.copiar(ops, nube)
    assert set(nube.t["lectores_operaciones"]) == {"jefe"}


def test_con_la_base_ocupada_espera_en_vez_de_rechazar(ops, monkeypatch):
    nube = Nube([_envio(1, {"accion": "iniciar"})])
    monkeypatch.setattr(buzon, "_cliente", lambda _s: nube)
    def ocupada(*a, **k): raise sqlite3.OperationalError("database is locked")
    with monkeypatch.context() as m:
        m.setattr(op, "aplicar_envio", ocupada)
        buzon.procesar_pendientes(ops)
    assert nube.t["buzon"][1]["estado"] == "PENDIENTE"
    buzon.procesar_pendientes(ops)
    assert nube.t["buzon"] == {} and _reg(ops)["hora_inicio"] == "02:00"
