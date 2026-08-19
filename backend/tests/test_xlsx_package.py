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


# --------------------------------------------------------------------------
# Coherencia OPC -- regresión del defecto de producción del 2026-08-19
#
# El escritor eliminó `xl/calcChain.xml` del ZIP pero dejó su `<Override>` en
# `[Content_Types].xml` y su `<Relationship>` en `xl/_rels/workbook.xml.rels`.
# Power Query rechazó el libro entero:
#   [DataFormat.Error] No se puede reconocer la entrada como documento de
#   Excel válido.
# Las pruebas de abajo usan partes con nombres genéricos a propósito: la
# invariante es "ninguna referencia colgante", no "calcChain es especial".
# --------------------------------------------------------------------------

_CT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/>'
    '<Override PartName="/xl/principal.xml" ContentType="app/principal"/>'
    '<Override PartName="/xl/accesoria.xml" ContentType="app/accesoria"/>'
    "</Types>"
).encode("utf-8")

_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://x/officeDocument" Target="xl/principal.xml"/>'
    "</Relationships>"
).encode("utf-8")

_PRINCIPAL_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://x/accesoria" Target="accesoria.xml"/>'
    '<Relationship Id="rId2" Type="http://x/vba" Target="vbaProject.bin"/>'
    '<Relationship Id="rId3" Type="http://x/hyperlink" Target="mailto:alguien@ejemplo" TargetMode="External"/>'
    "</Relationships>"
).encode("utf-8")

_VBA = bytes(range(256)) * 4


def _make_opc(path, *, extra: dict[str, bytes] | None = None) -> None:
    entries = {
        "[Content_Types].xml": _CT,
        "_rels/.rels": _ROOT_RELS,
        "xl/principal.xml": b"<principal/>",
        "xl/_rels/principal.xml.rels": _PRINCIPAL_RELS,
        "xl/accesoria.xml": b"<accesoria/>",
        "xl/vbaProject.bin": _VBA,
    }
    entries.update(extra or {})
    _make_zip(path, entries)


def test_referencias_colgantes_detecta_override_y_relationship(tmp_path):
    roto = tmp_path / "roto.xlsm"
    _make_opc(roto)
    # Se elimina la parte a mano, como hacía el escritor defectuoso.
    con_parte = set(pkg.list_entries(roto))
    _make_zip(
        roto,
        {n: pkg.read_entry(roto, n) for n in con_parte if n != "xl/accesoria.xml"},
    )

    fallos = pkg.referencias_colgantes(roto)
    assert any("Override sin parte -> /xl/accesoria.xml" in f for f in fallos)
    assert any("xl/_rels/principal.xml.rels: rId1" in f for f in fallos)
    assert len(fallos) == 2


def test_referencias_colgantes_vacio_en_paquete_coherente(tmp_path):
    sano = tmp_path / "sano.xlsm"
    _make_opc(sano)
    assert pkg.referencias_colgantes(sano) == []


def test_removal_limpia_override_y_relationship_de_cualquier_parte(tmp_path):
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)

    ajustadas = pkg.build_package_with_replacements(
        source, output, {}, removals={"xl/accesoria.xml"}
    )

    assert pkg.referencias_colgantes(output) == []
    assert ajustadas == {"[Content_Types].xml", "xl/_rels/principal.xml.rels"}
    ct = pkg.read_entry(output, "[Content_Types].xml").decode("utf-8")
    assert "/xl/accesoria.xml" not in ct
    assert "/xl/principal.xml" in ct  # la parte que sigue existiendo no se toca
    rels = pkg.read_entry(output, "xl/_rels/principal.xml.rels").decode("utf-8")
    assert "accesoria.xml" not in rels
    assert "vbaProject.bin" in rels


def test_removal_no_toca_las_relaciones_externas(tmp_path):
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)

    pkg.build_package_with_replacements(source, output, {}, removals={"xl/accesoria.xml"})

    rels = pkg.read_entry(output, "xl/_rels/principal.xml.rels").decode("utf-8")
    assert 'Target="mailto:alguien@ejemplo"' in rels
    assert 'TargetMode="External"' in rels


def test_removal_elimina_en_cascada_el_rels_de_la_parte_eliminada(tmp_path):
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)

    ajustadas = pkg.build_package_with_replacements(
        source, output, {}, removals={"xl/principal.xml"}
    )

    entradas = set(pkg.list_entries(output))
    assert "xl/principal.xml" not in entradas
    assert "xl/_rels/principal.xml.rels" not in entradas, "un .rels sin parte de origen es inválido en OPC"
    assert "xl/_rels/principal.xml.rels" in ajustadas
    assert pkg.referencias_colgantes(output) == []


def test_saneo_repara_una_referencia_colgante_heredada_del_origen(tmp_path):
    """Reproduce exactamente el paquete productivo del 2026-08-19: la parte ya
    no está, pero sus dos referencias sí. Reensamblarlo debe dejarlo coherente
    en vez de propagar el defecto."""
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)
    _make_zip(
        source,
        {n: pkg.read_entry(source, n) for n in pkg.list_entries(source) if n != "xl/accesoria.xml"},
    )
    assert pkg.referencias_colgantes(source), "el origen de la prueba debe estar roto"

    ajustadas = pkg.build_package_with_replacements(
        source, output, {"xl/principal.xml": b"<principal editado=1/>"}
    )

    assert pkg.referencias_colgantes(output) == []
    assert ajustadas == {"[Content_Types].xml", "xl/_rels/principal.xml.rels"}


def test_paquete_coherente_no_se_reescribe_ni_un_byte(tmp_path):
    """Byte a byte: si no hay nada colgante, el saneo no debe tocar nada."""
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)

    ajustadas = pkg.build_package_with_replacements(source, output, {})

    assert ajustadas == set()
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(output) as b:
        assert {i.filename: i.CRC for i in a.infolist()} == {i.filename: i.CRC for i in b.infolist()}


def test_vbaproject_se_conserva_byte_a_byte_al_eliminar_partes(tmp_path):
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)

    pkg.build_package_with_replacements(source, output, {}, removals={"xl/accesoria.xml"})

    assert pkg.read_entry(output, "xl/vbaProject.bin") == _VBA
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(output) as b:
        assert a.getinfo("xl/vbaProject.bin").CRC == b.getinfo("xl/vbaProject.bin").CRC


def test_resolve_target_y_rels_part_for():
    assert pkg.rels_part_for("xl/workbook.xml") == "xl/_rels/workbook.xml.rels"
    assert pkg.rels_part_for("[Content_Types].xml") == "_rels/[Content_Types].xml.rels"
    assert pkg.resolve_target("xl/_rels/workbook.xml.rels", "calcChain.xml") == "xl/calcChain.xml"
    assert pkg.resolve_target("xl/_rels/workbook.xml.rels", "../customXml/item1.xml") == "customXml/item1.xml"
    assert pkg.resolve_target("_rels/.rels", "docProps/app.xml") == "docProps/app.xml"
    assert pkg.resolve_target("xl/_rels/workbook.xml.rels", "/xl/styles.xml") == "xl/styles.xml"
