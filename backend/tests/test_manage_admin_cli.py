"""Pruebas del CLI de gestión del administrador (Etapa 7, scripts/create_admin.py).

Importa el script como módulo (no es parte del paquete `app`) y monkeypatchea
`getpass.getpass` para no depender de una TTY real. Usa un `settings` LOCAL
aislado en tmp_path (mismo patrón que test_auth_service.py) -- nunca toca
data/bd_mejorada_meta.sqlite3 real ni crea usuarios ahí.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.core.config import Settings
from app.services import auth_service, history_db

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "create_admin.py"


@pytest.fixture
def settings(tmp_path):
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"x")
    zk = tmp_path / "zk.xlsx"
    zk.write_bytes(b"x")
    return Settings(EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3", SESSION_SECRET="pytest-pepper")


@pytest.fixture
def cli():
    spec = importlib.util.spec_from_file_location("manage_admin_cli", _SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_passwords(monkeypatch, cli, *passwords):
    it = iter(passwords)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(it))


def test_create_administrador_nuevo(settings, cli, monkeypatch):
    _fake_passwords(monkeypatch, cli, "ContraseñaTemp123", "ContraseñaTemp123")
    assert cli.cmd_create(settings, "qa_cli_create") == 0
    with history_db.session(settings.META_DB_PATH) as conn:
        row = auth_service.get_user(conn, "qa_cli_create")
    assert row is not None
    assert row["role"] == "ADMINISTRADOR"
    assert row["active"] == 1
    assert row["password_hash"] != "ContraseñaTemp123"


def test_create_rechaza_usuario_duplicado(settings, cli, monkeypatch):
    _fake_passwords(monkeypatch, cli, "ContraseñaTemp123", "ContraseñaTemp123")
    assert cli.cmd_create(settings, "qa_cli_dup") == 0
    assert cli.cmd_create(settings, "qa_cli_dup") == 1  # segunda vez: rechazado, no se pide contraseña de nuevo


def test_create_rechaza_contrasena_corta(settings, cli, monkeypatch):
    _fake_passwords(monkeypatch, cli, "corta1")
    with pytest.raises(SystemExit):
        cli.cmd_create(settings, "qa_cli_corta")
    with history_db.session(settings.META_DB_PATH) as conn:
        assert auth_service.get_user(conn, "qa_cli_corta") is None


def test_create_rechaza_confirmacion_no_coincide(settings, cli, monkeypatch):
    _fake_passwords(monkeypatch, cli, "ClaveValida123", "OtraClaveValida123")
    with pytest.raises(SystemExit):
        cli.cmd_create(settings, "qa_cli_nomatch")


def test_reset_password_requiere_usuario_existente(settings, cli, monkeypatch):
    _fake_passwords(monkeypatch, cli, "NuevaClave123", "NuevaClave123")
    assert cli.cmd_reset_password(settings, "qa_cli_no_existe") == 1


def test_reset_password_cambia_hash(settings, cli, monkeypatch):
    _fake_passwords(monkeypatch, cli, "Primera1234", "Primera1234")
    cli.cmd_create(settings, "qa_cli_reset")
    with history_db.session(settings.META_DB_PATH) as conn:
        before = auth_service.get_user(conn, "qa_cli_reset")["password_hash"]

    _fake_passwords(monkeypatch, cli, "Segunda5678", "Segunda5678")
    assert cli.cmd_reset_password(settings, "qa_cli_reset") == 0
    with history_db.session(settings.META_DB_PATH) as conn:
        after = auth_service.get_user(conn, "qa_cli_reset")["password_hash"]
    assert before != after


def test_deactivate_activate(settings, cli, monkeypatch):
    _fake_passwords(monkeypatch, cli, "Clave12345", "Clave12345")
    cli.cmd_create(settings, "qa_cli_toggle")

    assert cli.cmd_set_active(settings, "qa_cli_toggle", False) == 0
    with history_db.session(settings.META_DB_PATH) as conn:
        assert auth_service.get_user(conn, "qa_cli_toggle")["active"] == 0

    assert cli.cmd_set_active(settings, "qa_cli_toggle", True) == 0
    with history_db.session(settings.META_DB_PATH) as conn:
        assert auth_service.get_user(conn, "qa_cli_toggle")["active"] == 1


def test_set_active_usuario_inexistente(settings, cli):
    assert cli.cmd_set_active(settings, "qa_cli_no_existe", False) == 1
    assert cli.cmd_set_active(settings, "qa_cli_no_existe", True) == 1


def test_status_no_expone_hash_ni_salt(settings, cli, monkeypatch, capsys):
    with history_db.session(settings.META_DB_PATH) as conn:
        auth_service.create_user(conn, username="qa_cli_status", password="Clave12345", role="ADMINISTRADOR")
        real_hash = auth_service.get_user(conn, "qa_cli_status")["password_hash"]
        real_salt = auth_service.get_user(conn, "qa_cli_status")["password_salt"]

    assert cli.cmd_status(settings, "qa_cli_status") == 0
    out = capsys.readouterr().out
    assert "qa_cli_status" in out
    assert "ADMINISTRADOR" in out
    assert "Clave12345" not in out
    assert real_hash not in out
    assert real_salt not in out


def test_status_usuario_inexistente(settings, cli, capsys):
    assert cli.cmd_status(settings, "qa_cli_no_existe") == 1
    out = capsys.readouterr().out
    assert "No existe" in out
