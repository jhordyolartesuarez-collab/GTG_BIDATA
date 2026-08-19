"""Pruebas del manipulador de bajo nivel del paquete ZIP (Etapa 4). Usa
paquetes ZIP sintéticos pequeños creados en `tmp_path` -- nunca toca los
Excel reales."""
from __future__ import annotations

import zipfile

import pytest

from app.utils import xlsx_package as pkg


def _make_zip(path, entries: dict[str, bytes]):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)


def test_build_package_with_replacements_sustituye_solo_lo_pedido(tmp_path):
    source = tmp_path / "origen.zip"
    output = tmp_path / "salida.zip"
    _make_zip(source, {"a.xml": b"AAA", "b.xml": b"BBB", "c.bin": b"\x00\x01\x02"})

    pkg.build_package_with_replacements(source, output, {"b.xml": b"BBB_NUEVO"})

    with zipfile.ZipFile(output) as z:
        assert z.read("a.xml") == b"AAA"
        assert z.read("b.xml") == b"BBB_NUEVO"
        assert z.read("c.bin") == b"\x00\x01\x02"
        assert set(z.namelist()) == {"a.xml", "b.xml", "c.bin"}


def test_build_package_with_replacements_respeta_removals(tmp_path):
    source = tmp_path / "origen.zip"
    output = tmp_path / "salida.zip"
    _make_zip(source, {"a.xml": b"AAA", "calcChain.xml": b"CADENA"})

    pkg.build_package_with_replacements(source, output, {}, removals={"calcChain.xml"})

    with zipfile.ZipFile(output) as z:
        assert set(z.namelist()) == {"a.xml"}


def test_build_package_with_replacements_rechaza_entrada_inexistente(tmp_path):
    source = tmp_path / "origen.zip"
    output = tmp_path / "salida.zip"
    _make_zip(source, {"a.xml": b"AAA"})

    with pytest.raises(pkg.PackageError):
        pkg.build_package_with_replacements(source, output, {"no_existe.xml": b"X"})


def test_read_entry_y_list_entries(tmp_path):
    source = tmp_path / "origen.zip"
    _make_zip(source, {"a.xml": b"AAA", "b.xml": b"BBB"})
    assert pkg.read_entry(source, "a.xml") == b"AAA"
    assert set(pkg.list_entries(source)) == {"a.xml", "b.xml"}


def test_read_entry_falla_si_no_existe(tmp_path):
    source = tmp_path / "origen.zip"
    _make_zip(source, {"a.xml": b"AAA"})
    with pytest.raises(pkg.PackageError):
        pkg.read_entry(source, "no_existe.xml")


def test_verify_is_zip(tmp_path):
    zip_path = tmp_path / "x.zip"
    _make_zip(zip_path, {"a.xml": b"AAA"})
    assert pkg.verify_is_zip(zip_path) is True

    not_zip = tmp_path / "no.txt"
    not_zip.write_text("esto no es un zip")
    assert pkg.verify_is_zip(not_zip) is False
