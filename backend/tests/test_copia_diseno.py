"""Copia para diseno: apagada por defecto, escribe todo, y si el destino esta ocupado reintenta sin perder la version."""
from __future__ import annotations

from types import SimpleNamespace

import openpyxl

from app.services import copia_diseno


def _cache():
    filas = [SimpleNamespace(values={"Modelo": "A1", "Descripción": "ñandú"}),
             SimpleNamespace(values={"Modelo": "B2", "Descripción": None})]
    return SimpleNamespace(column_map=SimpleNamespace(headers=["Modelo", None, "Descripción"]), rows=filas)


def test_apagada_no_crea_hilo(monkeypatch):
    monkeypatch.setattr(copia_diseno.threading, "Thread", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    copia_diseno.copiar_en_segundo_plano(SimpleNamespace(DESIGN_COPY_PATH=""))


def test_escribe_y_reintenta_si_esta_ocupado(monkeypatch, tmp_path):
    monkeypatch.setattr("app.services.excel_reader.get_bd_productos_cache", lambda *a, **k: _cache())
    s = SimpleNamespace(DESIGN_COPY_PATH=str(tmp_path / "BD_para_diseno.xlsx"))
    assert copia_diseno.escribir(s) == 2
    ws = openpyxl.load_workbook(s.DESIGN_COPY_PATH).active
    assert [c.value for c in ws[1]] == ["Modelo", "Descripción"]
    assert [c.value for c in ws[2]] == ["A1", "ñandú"]
    assert list(tmp_path.iterdir()) == [tmp_path / "BD_para_diseno.xlsx"]  # sin temporales
    tabla = openpyxl.load_workbook(s.DESIGN_COPY_PATH)["BD_PRODUCTOS"].tables["BD_PRODUCTOS"]
    assert tabla.ref == "A1:B3" and [c.name for c in tabla.tableColumns] == ["Modelo", "Descripción"]

    real = copia_diseno.os.replace
    llamadas = []

    def ocupado(a, b):
        llamadas.append(1)
        if len(llamadas) < 3:
            raise PermissionError(5, "abierto")
        return real(a, b)

    monkeypatch.setattr(copia_diseno.os, "replace", ocupado)
    copia_diseno.copiar_en_segundo_plano(s, espera=0.01)
    hilo = copia_diseno._hilo
    hilo.join(10)
    assert len(llamadas) == 3 and copia_diseno._hilo is None
    assert list(tmp_path.iterdir()) == [tmp_path / "BD_para_diseno.xlsx"]


def test_nombres_unicos_para_la_tabla():
    assert copia_diseno._nombres_unicos(["A", "a", "", "A"]) == ["A", "a_2", "Columna3", "A_3"]
