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


# --------------------------------------------------------------------------
# FORMA textual del paquete -- segunda incidencia del 2026-08-19
#
# El saneo reserializaba `[Content_Types].xml` con ElementTree. El XML salía
# válido y sin referencias colgantes, pero con la raíz en un prefijo:
#     <ns0:Types xmlns:ns0="...content-types">
# en vez de
#     <Types xmlns="...content-types">
# Power Query rechazó el libro con "No se encuentra la etiqueta Types
# requerida, línea 2, posición 2". Ni ElementTree ni System.IO.Packaging
# detectan la diferencia: ambos aceptan las dos formas. Por eso estas
# comprobaciones son TEXTUALES, sobre los bytes, no sobre el árbol.
# --------------------------------------------------------------------------

def _raiz(data: bytes) -> bytes:
    cuerpo = data[data.find(b"?>") + 2:].lstrip()
    return cuerpo[: cuerpo.find(b">") + 1]


def test_saneo_conserva_la_raiz_types_sin_prefijo(tmp_path):
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)

    pkg.build_package_with_replacements(source, output, {}, removals={"xl/accesoria.xml"})

    ct = pkg.read_entry(output, "[Content_Types].xml")
    assert _raiz(ct).startswith(b"<Types")
    assert b'xmlns="http://schemas.openxmlformats.org/package/2006/content-types"' in _raiz(ct)
    assert b"ns0:" not in ct
    assert b"<ns0:Types" not in ct
    assert b"xmlns:ns0=" not in ct


def test_saneo_conserva_la_raiz_relationships_sin_prefijo(tmp_path):
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)

    pkg.build_package_with_replacements(source, output, {}, removals={"xl/accesoria.xml"})

    rels = pkg.read_entry(output, "xl/_rels/principal.xml.rels")
    assert _raiz(rels).startswith(b"<Relationships")
    assert b'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"' in _raiz(rels)
    assert b"ns0:" not in rels


def test_saneo_recorta_bytes_y_no_reserializa(tmp_path):
    """La parte saneada debe ser el ORIGEN MENOS el tramo exacto del nodo que
    sobra -- byte a byte. Es la técnica con la que se construyó la sonda que
    Power Query aceptó."""
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)
    antes = pkg.read_entry(source, "[Content_Types].xml")
    nodo = b'<Override PartName="/xl/accesoria.xml" ContentType="app/accesoria"/>'
    assert nodo in antes

    pkg.build_package_with_replacements(source, output, {}, removals={"xl/accesoria.xml"})

    despues = pkg.read_entry(output, "[Content_Types].xml")
    assert despues == antes.replace(nodo, b"")
    assert len(antes) - len(despues) == len(nodo)


def test_incompatibilidades_de_forma_detecta_la_raiz_con_prefijo(tmp_path):
    roto = tmp_path / "prefijado.xlsm"
    _make_opc(roto)
    ct = pkg.read_entry(roto, "[Content_Types].xml")
    prefijado = (
        ct.replace(b"<Types xmlns=", b"<ns0:Types xmlns:ns0=")
        .replace(b"<Default", b"<ns0:Default")
        .replace(b"<Override", b"<ns0:Override")
        .replace(b"</Types>", b"</ns0:Types>")
    )
    _make_zip(roto, {**{n: pkg.read_entry(roto, n) for n in pkg.list_entries(roto)},
                     "[Content_Types].xml": prefijado})

    fallos = pkg.incompatibilidades_de_forma(roto)
    assert any("[Content_Types].xml" in f and "Types" in f for f in fallos)
    # El paquete es XML válido y no tiene referencias colgantes: solo falla la FORMA.
    assert pkg.referencias_colgantes(roto) == []


def test_incompatibilidades_de_forma_vacio_en_paquete_normal(tmp_path):
    sano = tmp_path / "sano.xlsm"
    _make_opc(sano)
    assert pkg.incompatibilidades_de_forma(sano) == []


def _prefijar_content_types(path) -> None:
    """Deja `[Content_Types].xml` en la forma `<ns0:Types>` que quedó en el
    XLSM productivo el 2026-08-19."""
    ct = pkg.read_entry(path, "[Content_Types].xml")
    prefijado = (
        ct.replace(b"<Types xmlns=", b"<ns0:Types xmlns:ns0=")
        .replace(b"<Default", b"<ns0:Default")
        .replace(b"<Override", b"<ns0:Override")
        .replace(b"</Types>", b"</ns0:Types>")
    )
    _make_zip(path, {**{n: pkg.read_entry(path, n) for n in pkg.list_entries(path)},
                     "[Content_Types].xml": prefijado})


def test_saneo_repara_un_origen_ya_prefijado(tmp_path):
    """El XLSM productivo quedó con `<ns0:Types>`. Reensamblarlo debe devolver
    el namespace OPC a la forma por defecto, además de quitar lo que cuelga."""
    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)
    _prefijar_content_types(source)
    assert b"<ns0:Types" in pkg.read_entry(source, "[Content_Types].xml")
    assert pkg.incompatibilidades_de_forma(source), "el origen de la prueba debe tener mala forma"

    ajustadas = pkg.build_package_with_replacements(
        source, output, {}, removals={"xl/accesoria.xml"}
    )

    ct = pkg.read_entry(output, "[Content_Types].xml")
    assert b"ns0:" not in ct
    assert _raiz(ct).startswith(b"<Types")
    assert b'xmlns="http://schemas.openxmlformats.org/package/2006/content-types"' in _raiz(ct)
    assert pkg.incompatibilidades_de_forma(output) == []
    assert pkg.referencias_colgantes(output) == []
    assert "[Content_Types].xml" in ajustadas


def test_saneo_de_forma_no_altera_el_contenido(tmp_path):
    """Quitar el prefijo es una traducción textual: el árbol debe ser el mismo."""
    import xml.etree.ElementTree as ET

    source, output = tmp_path / "origen.xlsm", tmp_path / "salida.xlsm"
    _make_opc(source)
    _prefijar_content_types(source)
    antes = ET.fromstring(pkg.read_entry(source, "[Content_Types].xml"))

    pkg.build_package_with_replacements(source, output, {})

    despues = ET.fromstring(pkg.read_entry(output, "[Content_Types].xml"))
    assert antes.tag == despues.tag
    assert [(e.tag, e.attrib) for e in antes] == [(e.tag, e.attrib) for e in despues]


def test_resolve_target_y_rels_part_for():
    assert pkg.rels_part_for("xl/workbook.xml") == "xl/_rels/workbook.xml.rels"
    assert pkg.rels_part_for("[Content_Types].xml") == "_rels/[Content_Types].xml.rels"
    assert pkg.resolve_target("xl/_rels/workbook.xml.rels", "calcChain.xml") == "xl/calcChain.xml"
    assert pkg.resolve_target("xl/_rels/workbook.xml.rels", "../customXml/item1.xml") == "customXml/item1.xml"
    assert pkg.resolve_target("_rels/.rels", "docProps/app.xml") == "docProps/app.xml"
    assert pkg.resolve_target("xl/_rels/workbook.xml.rels", "/xl/styles.xml") == "xl/styles.xml"


# --------------------------------------------------------------------------
# Regresión (2026-08-25): partes SIN declaración XML.
#
# La declaración `<?xml ...?>` es opcional. `incompatibilidades_de_forma`
# hacía `data[data.find(b"?>") + 2:]` sin comprobar que existiera: sin
# declaración `find` devuelve -1 y el corte quedaba en `data[1:]`, que se
# come el `<` inicial. El resultado era un fallo inventado contra un paquete
# perfectamente válido ("la raiz debe empezar por <Relationships, empieza por
# 'Relationships xmlns=...'"), y el escritor rechazaba su propia salida.
#
# openpyxl escribe los `.rels` y `[Content_Types].xml` sin declaración, así
# que cualquier paquete generado con él lo disparaba.
# --------------------------------------------------------------------------

_CT_OK = (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    "</Types>"
)
_RELS_OK = (
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type=".../worksheet" Target="worksheets/sheet1.xml"/>'
    "</Relationships>"
)


def test_forma_valida_sin_declaracion_xml_no_es_una_incompatibilidad(tmp_path):
    ruta = tmp_path / "sin_declaracion.xlsx"
    _make_zip(ruta, {
        "[Content_Types].xml": _CT_OK.encode("utf-8"),
        "xl/_rels/workbook.xml.rels": _RELS_OK.encode("utf-8"),
    })
    assert pkg.incompatibilidades_de_forma(ruta) == []


def test_con_declaracion_xml_sigue_dando_el_mismo_resultado(tmp_path):
    declaracion = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    ruta = tmp_path / "con_declaracion.xlsx"
    _make_zip(ruta, {
        "[Content_Types].xml": (declaracion + _CT_OK).encode("utf-8"),
        "xl/_rels/workbook.xml.rels": (declaracion + _RELS_OK).encode("utf-8"),
    })
    assert pkg.incompatibilidades_de_forma(ruta) == []


def test_la_raiz_con_prefijo_de_namespace_se_sigue_rechazando(tmp_path):
    """El defecto real que esta comprobación existe para atrapar (Power Query
    2026-08-19) debe seguir detectándose, con y sin declaración."""
    con_prefijo = (
        '<ct:Types xmlns:ct="http://schemas.openxmlformats.org/package/2006/content-types"/>'
    )
    ruta = tmp_path / "con_prefijo.xlsx"
    _make_zip(ruta, {"[Content_Types].xml": con_prefijo.encode("utf-8")})
    fallos = pkg.incompatibilidades_de_forma(ruta)
    assert len(fallos) == 1 and "[Content_Types].xml" in fallos[0]
