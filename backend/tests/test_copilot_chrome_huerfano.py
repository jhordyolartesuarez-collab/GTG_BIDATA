"""Pedido 2026-10-28: antes de lanzar Chrome se cierra cualquier Chrome
principal que haya quedado vivo con el MISMO perfil dedicado -- y ningún
otro (perfil de otro worker, procesos hijos, el Chrome personal)."""
import json
import os
import subprocess

import pytest

from app.services import copilot_selenium_driver as drv


@pytest.mark.skipif(os.name != "nt", reason="solo Windows")
def test_cierra_solo_el_chrome_principal_del_perfil_exacto(tmp_path, monkeypatch):
    perfil = tmp_path / "copilot_chrome_profile"
    otro_worker = tmp_path / "copilot_chrome_profile_w1"
    procesos = [
        {"ProcessId": 10, "CommandLine": f'"chrome.exe" --remote-debugging-port=0 --user-data-dir="{perfil}" data:,'},
        {"ProcessId": 11, "CommandLine": f'"chrome.exe" --type=renderer --user-data-dir="{perfil}"'},
        {"ProcessId": 20, "CommandLine": f"chrome.exe --user-data-dir={otro_worker} data:,"},
        {"ProcessId": 30, "CommandLine": '"chrome.exe" --no-startup-window'},
        {"ProcessId": 40, "CommandLine": None},
    ]
    llamadas = []

    def run(cmd, **kwargs):
        llamadas.append(cmd)
        salida = json.dumps(procesos) if cmd[0] == "powershell" else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=salida, stderr="")

    tomado = iter([True, False])
    monkeypatch.setattr(drv, "_perfil_tomado", lambda p: next(tomado))
    monkeypatch.setattr(drv.subprocess, "run", run)

    assert drv.cerrar_chrome_huerfano(str(perfil)) == [10]
    assert [c for c in llamadas if c[0] == "taskkill"] == [["taskkill", "/PID", "10", "/T", "/F"]]


def test_perfil_libre_no_busca_procesos(tmp_path, monkeypatch):
    monkeypatch.setattr(drv.subprocess, "run", lambda *a, **k: pytest.fail("no debe buscar procesos"))
    assert drv.cerrar_chrome_huerfano(str(tmp_path)) == []
