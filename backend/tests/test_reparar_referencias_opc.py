"""Pruebas del script de reparación productiva (`scripts/reparar_referencias_opc.py`).

Todo ocurre sobre una COPIA aislada en `tmp_path` con un `Settings` en
memoria: `EXCEL_PATH`, `BACKUP_DIR`, `TEMP_DIR`, `LOCK_DIR` y `META_DB_PATH`
apuntan a `tmp_path`. El XLSM productivo nunca se abre en modo escritura y el
`.env` real nunca se toca.

Cubre el ciclo que la incidencia del 2026-08-19 dejó al descubierto:
reponer la forma textual de `[Content_Types].xml` y deshacerlo.
"""
from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

import pytest

from app.services import integrity_service
from app.utils import xlsx_package

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import reparar_referencias_opc as rep  # noqa: E402


def _prefijar(path: Path) -> None:
    """Deja `[Content_Types].xml` como `<ns0:Types xmlns:ns0="...">`, la forma
    que ElementTree produjo y que Power Query rechaza."""
    with zipfile.ZipFile(path) as z:
        entradas = {n: z.read(n) for n in z.namelist()}
        infos = {i.filename: i for i in z.infolist()}
    ct = entradas[xlsx_package.CONTENT_TYPES]
    entradas[xlsx_package.CONTENT_TYPES] = (
        ct.replace(b"<Types xmlns=", b"<ns0:Types xmlns:ns0=")
        .replace(b"<Default", b"<ns0:Default")
        .replace(b"<Override", b"<ns0:Override")
        .replace(b"</Types>", b"</ns0:Types>")
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, data in entradas.items():
            info = zipfile.ZipInfo(nombre, date_time=infos[nombre].date_time)
            info.compress_type = infos[nombre].compress_type
            z.writestr(info, data)


@pytest.fixture
def entorno(settings, tmp_path):
    """Copia aislada con la FORMA rota, más una referencia con la forma buena."""
    crudo = tmp_path / "crudo.xlsm"
    referencia = tmp_path / "referencia.xlsm"
    destino = tmp_path / "productivo.xlsm"
    shutil.copy2(settings.EXCEL_PATH, crudo)
    xlsx_package.build_package_with_replacements(crudo, referencia, {})
    assert xlsx_package.incompatibilidades_de_forma(referencia) == []
    shutil.copy2(referencia, destino)
    _prefijar(destino)
    assert xlsx_package.incompatibilidades_de_forma(destino), "el destino debe empezar roto"

    s = settings.model_copy(update={
        "EXCEL_PATH": destino,
        "BACKUP_DIR": tmp_path / "backups", "TEMP_DIR": tmp_path / "temp",
        "LOCK_DIR": tmp_path / "locks", "META_DB_PATH": tmp_path / "meta.sqlite3",
        "WRITE_ENABLED": True, "ALLOW_ORIGINAL_REPLACEMENT": True,
        "PRODUCTION_ROOT": None, "LEGACY_EXCEL_PATH": None,
        "ENFORCE_PRODUCTION_PATH_GUARD": False, "LOCK_EXPIRE_SECONDS": 60,
    })
    for d in (s.BACKUP_DIR, s.TEMP_DIR, s.LOCK_DIR):
        d.mkdir(parents=True, exist_ok=True)
    return s, referencia


def _ultima_operacion(s, modo: str) -> str:
    from app.services import history_db

    with history_db.session(s.META_DB_PATH) as conn:
        fila = conn.execute(
            "select operation_id from operations where modo=? order by inicio desc limit 1", (modo,)
        ).fetchone()
    assert fila is not None, f"no se registró ninguna operación {modo}"
    return fila[0]


def test_reponer_forma_corrige_solo_content_types(entorno):
    s, referencia = entorno
    hash_previo = integrity_service.compute_sha256(s.EXCEL_PATH)

    assert rep.ejecutar(s, "pytest", reponer_forma=True, referencia=referencia) == 0

    assert xlsx_package.incompatibilidades_de_forma(s.EXCEL_PATH) == []
    assert xlsx_package.referencias_colgantes(s.EXCEL_PATH) == []
    respaldo = next(iter(sorted(s.BACKUP_DIR.glob("*.xlsm"))))
    assert integrity_service.compute_sha256(respaldo) == hash_previo
    with zipfile.ZipFile(respaldo) as zb, zipfile.ZipFile(s.EXCEL_PATH) as zc:
        assert set(zb.namelist()) == set(zc.namelist())
        distintas = sorted(n for n in zb.namelist() if zb.read(n) != zc.read(n))
        assert distintas == ["[Content_Types].xml"]
        assert zb.read("xl/vbaProject.bin") == zc.read("xl/vbaProject.bin")
        ct = zc.read("[Content_Types].xml")
        assert b"ns0:" not in ct
        assert b"macroEnabled.main+xml" in ct


def test_reponer_forma_no_hace_nada_si_la_forma_ya_es_buena(entorno):
    s, referencia = entorno
    shutil.copy2(referencia, s.EXCEL_PATH)
    hash_previo = integrity_service.compute_sha256(s.EXCEL_PATH)

    assert rep.ejecutar(s, "pytest", reponer_forma=True, referencia=referencia) == 0

    assert integrity_service.compute_sha256(s.EXCEL_PATH) == hash_previo
    assert list(s.BACKUP_DIR.glob("*.xlsm")) == []


def test_rollback_devuelve_el_archivo_a_su_estado_previo(entorno):
    """Regresión: `rollback()` leía `RollbackResult.new_hash`, que no existe --
    el `AttributeError` saltaba DESPUÉS de restaurar, dejando la operación sin
    registrar en el historial."""
    s, referencia = entorno
    hash_previo = integrity_service.compute_sha256(s.EXCEL_PATH)
    assert rep.ejecutar(s, "pytest", reponer_forma=True, referencia=referencia) == 0
    assert integrity_service.compute_sha256(s.EXCEL_PATH) != hash_previo

    operacion = _ultima_operacion(s, rep.MODO_FORMA)
    assert rep.rollback(s, operacion) == 0

    assert integrity_service.compute_sha256(s.EXCEL_PATH) == hash_previo
    assert xlsx_package.incompatibilidades_de_forma(s.EXCEL_PATH), "vuelve al estado roto previo"
