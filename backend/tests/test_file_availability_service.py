"""Precheck de disponibilidad (sección 22 del encargo).

La DECISIÓN que puede estar mal es la traducción `OSError -> estado`, así que
se prueba directamente con los códigos reales de Windows en vez de intentar
reproducir un bloqueo de Excel dentro de pytest (que exigiría abrir el archivo
con un modo de compartición que la biblioteca estándar de Python no expone, y
solo funcionaría en Windows).

Los caminos que SÍ se pueden ejercitar de verdad -- archivo disponible,
archivo inexistente, carpeta inexistente -- se prueban contra el sistema de
archivos real, sin simulacros.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services import file_availability_service as fas


def _oserror(winerror: int, errno: int = 13) -> OSError:
    exc = OSError(errno, "simulado")
    exc.winerror = winerror  # type: ignore[attr-defined]
    return exc


@pytest.mark.parametrize(
    "winerror, esperado",
    [
        (32, "LOCKED_BY_OTHER_PROCESS"),   # ERROR_SHARING_VIOLATION: abierto en Excel
        (33, "LOCKED_BY_OTHER_PROCESS"),   # ERROR_LOCK_VIOLATION
        (5, "PERMISSION_DENIED"),          # ERROR_ACCESS_DENIED: NTFS/SMB
        (2, "SOURCE_UNAVAILABLE"),         # ERROR_FILE_NOT_FOUND
        (3, "NETWORK_PATH_UNAVAILABLE"),   # ERROR_PATH_NOT_FOUND (share caído)
        (53, "NETWORK_PATH_UNAVAILABLE"),  # ERROR_BAD_NETPATH
        (67, "NETWORK_PATH_UNAVAILABLE"),  # ERROR_BAD_NET_NAME
        (1234, "INDETERMINATE"),           # desconocido -> nunca se inventa una causa
    ],
)
def test_cada_codigo_de_windows_se_traduce_a_su_estado(winerror, esperado):
    estado, detalle = fas._classify_oserror(_oserror(winerror))
    assert estado == esperado
    assert str(winerror) in detalle


def test_winerror_5_no_se_confunde_con_archivo_abierto():
    """El incidente del 2026-08-24: `os.replace()` sobre un destino abierto en
    Excel devuelve ACCESS_DENIED (5), que PARECE falta de permisos. El precheck
    debe distinguirlos, y por eso sonda la APERTURA (que da 32) en vez de
    deducir la causa del error del reemplazo."""
    assert fas._classify_oserror(_oserror(5))[0] == "PERMISSION_DENIED"
    assert fas._classify_oserror(_oserror(32))[0] == "LOCKED_BY_OTHER_PROCESS"


def test_archivo_normal_esta_disponible(tmp_path):
    ruta = tmp_path / "libro.xlsm"
    ruta.write_bytes(b"contenido")
    r = fas.check_availability(ruta)
    assert r.status == "AVAILABLE"
    assert r.can_proceed and r.exists and r.readable and r.writable
    assert r.alias == "libro.xlsm"
    assert r.size_bytes == len(b"contenido")


def test_el_precheck_no_modifica_el_archivo(tmp_path):
    """La sonda abre para escritura pero no escribe: ni contenido ni mtime."""
    ruta = tmp_path / "libro.xlsm"
    ruta.write_bytes(b"exactamente estos bytes")
    antes = ruta.read_bytes(), ruta.stat().st_mtime_ns
    fas.check_availability(ruta)
    assert (ruta.read_bytes(), ruta.stat().st_mtime_ns) == antes


def test_archivo_inexistente(tmp_path):
    r = fas.check_availability(tmp_path / "no_existe.xlsm")
    assert r.status == "SOURCE_UNAVAILABLE"
    assert not r.can_proceed and not r.exists


def test_carpeta_inexistente_se_reporta_como_red_no_disponible(tmp_path):
    """Windows distingue "no existe el archivo" (2) de "no existe la ruta" (3);
    en el caso real esa segunda es el recurso de red que no responde. En Linux
    ambas son ENOENT, así que ahí el resultado honesto es SOURCE_UNAVAILABLE."""
    r = fas.check_availability(tmp_path / "carpeta_ausente" / "libro.xlsm")
    assert r.status in ("NETWORK_PATH_UNAVAILABLE", "SOURCE_UNAVAILABLE")
    assert not r.can_proceed


def test_bloqueo_de_escritura_se_detecta_aunque_la_lectura_funcione(tmp_path, monkeypatch):
    """El corazón del incidente: leer funcionaba y por eso el pipeline avanzó
    entero. La sonda debe fallar solo en la apertura de ESCRITURA."""
    ruta = tmp_path / "libro.xlsm"
    ruta.write_bytes(b"contenido")
    real_open = os.open

    def fake_open(path, flags, *a, **kw):
        if flags & os.O_RDWR:
            raise _oserror(32)
        return real_open(path, flags, *a, **kw)

    monkeypatch.setattr(os, "open", fake_open)
    r = fas.check_availability(ruta)
    assert r.status == "LOCKED_BY_OTHER_PROCESS"
    assert r.readable is True and r.writable is False
    assert not r.can_proceed


def test_marcador_de_office_afina_el_mensaje_a_abierto_en_excel(tmp_path, monkeypatch):
    ruta = tmp_path / "libro.xlsm"
    ruta.write_bytes(b"contenido")
    (tmp_path / "~$libro.xlsm").write_bytes(b"marcador de Office")
    real_open = os.open

    def fake_open(path, flags, *a, **kw):
        if flags & os.O_RDWR and Path(path).name == "libro.xlsm":
            raise _oserror(32)
        return real_open(path, flags, *a, **kw)

    monkeypatch.setattr(os, "open", fake_open)
    r = fas.check_availability(ruta)
    assert r.status == "OPEN_IN_EXCEL"
    assert r.office_lock_marker is True


def test_marcador_de_office_sin_bloqueo_no_impide_guardar(tmp_path):
    """Un `~$` huérfano (Excel cerró mal) NO debe bloquear: lo que decide es la
    sonda de escritura, no el marcador."""
    ruta = tmp_path / "libro.xlsm"
    ruta.write_bytes(b"contenido")
    (tmp_path / "~$libro.xlsm").write_bytes(b"huerfano")
    r = fas.check_availability(ruta)
    assert r.status == "AVAILABLE" and r.can_proceed


def test_indeterminate_no_permite_continuar(tmp_path, monkeypatch):
    """Conservador por diseño: cualquier estado que no sea AVAILABLE detiene el
    guardado, INDETERMINATE incluido."""
    ruta = tmp_path / "libro.xlsm"
    ruta.write_bytes(b"contenido")
    real_open = os.open
    monkeypatch.setattr(
        os, "open",
        lambda p, f, *a, **kw: (_ for _ in ()).throw(_oserror(9999)) if f & os.O_RDWR else real_open(p, f, *a, **kw),
    )
    r = fas.check_availability(ruta)
    assert r.status == "INDETERMINATE"
    assert not r.can_proceed
