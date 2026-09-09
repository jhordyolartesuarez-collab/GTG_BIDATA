"""Pruebas de la auditoría y eliminación de vínculos externos.

El caso real que las motiva: la primera copia candidata de la migración global
CJ/CK/CL abrió en Excel con «Modificar vínculos → Error: no se ha encontrado el
origen». La hoja tenía CERO fórmulas, así que "no quedan fórmulas en CJ:CL" no
era prueba suficiente de que el vínculo a ZK ya no se usara: seguía
referenciado por la fórmula de columna calculada de la tabla `data`.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.services import external_links_service as els
from app.utils import xlsx_package

REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOC_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

VBA_SINTETICO = b"\x00PROYECTO VBA SINTETICO - DEBE SALIR INTACTO\x00" * 4


def _external_link_xml(hojas: tuple[str, ...]) -> bytes:
    nombres = "".join(f'<sheetName val="{h}"/>' for h in hojas)
    datos = "".join(f'<sheetData sheetId="{i}"/>' for i in range(len(hojas)))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<externalLink xmlns="{MAIN_NS}">'
        f'<externalBook xmlns:r="{DOC_REL}" r:id="rId1">'
        f"<sheetNames>{nombres}</sheetNames><sheetDataSet>{datos}</sheetDataSet>"
        "</externalBook></externalLink>"
    ).encode("utf-8")


def _external_link_rels(destino: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<Relationships xmlns="{REL_NS}">'
        f'<Relationship Id="rId1" Type="{DOC_REL}/externalLinkPath" '
        f'Target="{destino}" TargetMode="External"/></Relationships>'
    ).encode("utf-8")


def build_libro(
    path: Path,
    *,
    vinculos: tuple[str, ...] = (),
    formula_celda: tuple[str, str] | None = None,
    formula_columna: str | None = None,
    nombre_definido: str | None = None,
    validacion: str | None = None,
    override_huerfano: bool = False,
    rel_externa_huerfana: bool = False,
    referencia_sin_relacion: bool = False,
) -> Path:
    """XLSM sintético mínimo pero coherente en OPC.

    `vinculos` son los archivos externos, en orden: el primero es `[1]`.
    `formula_celda` es (referencia, fórmula) y `formula_columna` la fórmula de
    columna calculada de la tabla -- los dos usos que hay que distinguir.
    """
    partes: dict[str, bytes] = {}

    overrides = [
        f'<Override PartName="/xl/workbook.xml" ContentType="application/vnd.ms-excel.sheet.macroEnabled.main+xml"/>',
        f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>',
        f'<Override PartName="/xl/tables/table1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"/>',
        f'<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        f'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>',
    ]
    rels_wb = [
        f'<Relationship Id="rId1" Type="{DOC_REL}/worksheet" Target="worksheets/sheet1.xml"/>',
        f'<Relationship Id="rId2" Type="{DOC_REL}/styles" Target="styles.xml"/>',
        f'<Relationship Id="rId3" Type="{DOC_REL}/sharedStrings" Target="sharedStrings.xml"/>',
        f'<Relationship Id="rId4" Type="http://schemas.microsoft.com/office/2006/relationships/vbaProject" Target="vbaProject.bin"/>',
    ]
    referencias = []
    for i, destino in enumerate(vinculos, start=1):
        parte = f"xl/externalLinks/externalLink{i}.xml"
        partes[parte] = _external_link_xml(("Hoja1", "TOTAL_ZK"))
        partes[f"xl/externalLinks/_rels/externalLink{i}.xml.rels"] = _external_link_rels(destino)
        overrides.append(
            f'<Override PartName="/{parte}" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.externalLink+xml"/>'
        )
        rid = f"rIdExt{i}"
        rels_wb.append(f'<Relationship Id="{rid}" Type="{els.TIPO_EXTERNAL_LINK}" Target="externalLinks/externalLink{i}.xml"/>')
        if not (rel_externa_huerfana and i == len(vinculos)):
            referencias.append(f'<externalReference r:id="{rid}"/>')
    if referencia_sin_relacion:
        referencias.append('<externalReference r:id="rIdFantasma"/>')
    if override_huerfano:
        overrides.append(
            '<Override PartName="/xl/externalLinks/externalLink99.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.externalLink+xml"/>'
        )

    bloque_ref = f"<externalReferences>{''.join(referencias)}</externalReferences>" if referencias else ""
    nombres_def = (
        f'<definedNames><definedName name="Tabla1">{nombre_definido}</definedName></definedNames>'
        if nombre_definido
        else ""
    )
    partes["xl/workbook.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<workbook xmlns="{MAIN_NS}" xmlns:r="{DOC_REL}">'
        '<sheets><sheet name="BD_PRODUCTOS" sheetId="1" r:id="rId1"/></sheets>'
        f"{bloque_ref}{nombres_def}</workbook>"
    ).encode("utf-8")

    celdas = '<c r="A2" t="str"><v>MODELO-1</v></c>'
    if formula_celda:
        ref, formula = formula_celda
        celdas += f'<c r="{ref}"><f>{formula}</f><v>VIGENTE</v></c>'
    else:
        celdas += '<c r="CK2" t="str"><v>VIGENTE</v></c>'
    bloque_validacion = (
        f'<dataValidations count="1"><dataValidation type="list" sqref="D2:D9">'
        f"<formula1>{validacion}</formula1></dataValidation></dataValidations>"
        if validacion
        else ""
    )
    partes["xl/worksheets/sheet1.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<worksheet xmlns="{MAIN_NS}"><dimension ref="A1:CL2"/><sheetData>'
        '<row r="1"><c r="A1" t="str"><v>Modelo</v></c><c r="CK1" t="str"><v>VIGENTE</v></c></row>'
        f'<row r="2">{celdas}</row>'
        f"</sheetData>{bloque_validacion}</worksheet>"
    ).encode("utf-8")
    partes["xl/worksheets/_rels/sheet1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<Relationships xmlns="{REL_NS}">'
        f'<Relationship Id="rIdT1" Type="{DOC_REL}/table" Target="../tables/table1.xml"/>'
        "</Relationships>"
    ).encode("utf-8")

    col_calculada = (
        f"<calculatedColumnFormula>{formula_columna}</calculatedColumnFormula>"
        if formula_columna
        else ""
    )
    partes["xl/tables/table1.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<table xmlns="{MAIN_NS}" id="1" name="data" displayName="data" ref="A1:CL2" totalsRowShown="0">'
        '<tableColumns count="2"><tableColumn id="1" name="Modelo"/>'
        f'<tableColumn id="2" name="VIGENTE">{col_calculada}</tableColumn>'
        "</tableColumns></table>"
    ).encode("utf-8")
    partes["xl/styles.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<styleSheet xmlns="{MAIN_NS}"/>'
    ).encode("utf-8")
    # Un texto de celda que contiene "[2]" literal: NO es una referencia.
    partes["xl/sharedStrings.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<sst xmlns="{MAIN_NS}" count="1" uniqueCount="1"><si><t>Repuesto [2] de la serie</t></si></sst>'
    ).encode("utf-8")
    partes["xl/vbaProject.bin"] = VBA_SINTETICO
    partes["xl/_rels/workbook.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<Relationships xmlns="{REL_NS}">{"".join(rels_wb)}</Relationships>'
    ).encode("utf-8")
    partes["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<Types xmlns="{CT_NS}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/>'
        f'{"".join(overrides)}</Types>'
    ).encode("utf-8")
    partes["_rels/.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<Relationships xmlns="{REL_NS}">'
        f'<Relationship Id="rId1" Type="{DOC_REL}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    ).encode("utf-8")

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in partes.items():
            z.writestr(nombre, datos)
    return path


ZK = "file:///C:\\datos\\ZK_ORDENAMIENTO.xlsx"
PRECIOS = "file:///C:\\datos\\LISTA%20DE%20PRECIOS.xlsx"
VLOOKUP_ZK = 'IFERROR(VLOOKUP(A2,[1]TOTAL_ZK!$A:$I,9,0),VLOOKUP(TEXT(A2,"0"),[1]TOTAL_ZK!$A:$I,9,0))'


# --------------------------------------------------------------------------
# Clasificación
# --------------------------------------------------------------------------

def test_vinculo_todavia_utilizado_por_una_celda(tmp_path):
    libro = build_libro(tmp_path / "usado.xlsm", vinculos=(ZK,), formula_celda=("CK2", VLOOKUP_ZK))
    v = els.audit(libro).vinculos[0]
    assert v.clasificacion == els.STILL_REQUIRED
    assert v.usado_en_celdas
    assert any(r.contexto == els.CTX_CELDA and "CK2" in r.detalle for r in v.referencias)


def test_vinculo_obsoleto_tras_migrar_las_celdas_a_valor(tmp_path):
    libro = build_libro(tmp_path / "obsoleto.xlsm", vinculos=(ZK,))
    v = els.audit(libro).vinculos[0]
    assert v.clasificacion == els.OBSOLETE_AFTER_MIGRATION
    assert v.referencias == ()


def test_vinculo_parcialmente_referenciado_por_la_columna_calculada(tmp_path):
    """El caso real de la candidata 1: cero fórmulas en la hoja y aun así el
    vínculo sigue vivo en la definición de la tabla."""
    libro = build_libro(
        tmp_path / "parcial.xlsm", vinculos=(ZK,), formula_columna=VLOOKUP_ZK
    )
    v = els.audit(libro).vinculos[0]
    assert v.clasificacion == els.PARTIALLY_REFERENCED
    assert not v.usado_en_celdas
    assert v.referencias[0].contexto == els.CTX_COLUMNA_CALCULADA
    assert 'columna "VIGENTE"' in v.referencias[0].detalle


def test_libro_sin_ningun_vinculo_externo(tmp_path):
    libro = build_libro(tmp_path / "sin_vinculos.xlsm")
    auditoria = els.audit(libro)
    assert auditoria.total == 0
    assert auditoria.huerfanos == ()


def test_varias_relaciones_externas_conservan_su_indice(tmp_path):
    libro = build_libro(
        tmp_path / "dos.xlsm",
        vinculos=(PRECIOS, ZK),
        formula_celda=("CK2", 'VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0)'),
        nombre_definido="[1]Hoja1!$C$5:$E$48",
    )
    auditoria = els.audit(libro)
    assert auditoria.total == 2
    uno, dos = auditoria.vinculos
    assert (uno.indice, uno.alias) == (1, "LISTA DE PRECIOS.xlsx")
    assert (dos.indice, dos.alias) == (2, "ZK_ORDENAMIENTO.xlsx")
    assert uno.clasificacion == els.PARTIALLY_REFERENCED  # solo el nombre definido
    assert dos.clasificacion == els.STILL_REQUIRED  # una celda real


def test_nombre_definido_con_referencia_externa_cuenta_como_uso(tmp_path):
    libro = build_libro(
        tmp_path / "definido.xlsm", vinculos=(ZK,), nombre_definido="[1]Hoja1!$C$5:$E$48"
    )
    v = els.audit(libro).vinculos[0]
    assert v.clasificacion == els.PARTIALLY_REFERENCED
    assert v.referencias[0].contexto == els.CTX_NOMBRE_DEFINIDO
    assert 'Tabla1' in v.referencias[0].detalle


def test_formula_fuera_del_rango_migrado_tambien_bloquea(tmp_path):
    """La auditoría no se limita a CJ:CL: una fórmula en cualquier columna
    mantiene el vínculo en uso."""
    libro = build_libro(
        tmp_path / "fuera.xlsm", vinculos=(ZK,), formula_celda=("B2", "[1]TOTAL_ZK!$A$1")
    )
    v = els.audit(libro).vinculos[0]
    assert v.clasificacion == els.STILL_REQUIRED
    assert any("B2" in r.detalle for r in v.referencias)


def test_validacion_de_datos_con_referencia_externa_cuenta_como_uso(tmp_path):
    libro = build_libro(tmp_path / "validacion.xlsm", vinculos=(ZK,), validacion="[1]Hoja1!$A$1:$A$9")
    v = els.audit(libro).vinculos[0]
    assert v.clasificacion == els.PARTIALLY_REFERENCED
    assert v.referencias[0].contexto == els.CTX_VALIDACION


def test_texto_de_celda_con_corchetes_no_es_una_referencia(tmp_path):
    """`sharedStrings` trae el literal "Repuesto [2] de la serie": es texto."""
    libro = build_libro(tmp_path / "texto.xlsm", vinculos=(PRECIOS, ZK))
    for v in els.audit(libro).vinculos:
        assert v.clasificacion == els.OBSOLETE_AFTER_MIGRATION


# --------------------------------------------------------------------------
# Huérfanos
# --------------------------------------------------------------------------

def test_content_type_huerfano_se_reporta(tmp_path):
    libro = build_libro(tmp_path / "ct.xlsm", vinculos=(ZK,), override_huerfano=True)
    huerfanos = els.audit(libro).huerfanos
    assert any("externalLink99.xml" in h and "[Content_Types].xml" in h for h in huerfanos)


def test_relacion_externa_sin_referencia_se_reporta_como_huerfana(tmp_path):
    libro = build_libro(tmp_path / "rel.xlsm", vinculos=(ZK,), rel_externa_huerfana=True)
    auditoria = els.audit(libro)
    assert auditoria.total == 0
    assert any("sin <externalReference>" in h for h in auditoria.huerfanos)


def test_referencia_sin_relacion_queda_indeterminada(tmp_path):
    libro = build_libro(tmp_path / "fantasma.xlsm", vinculos=(), referencia_sin_relacion=True)
    v = els.audit(libro).vinculos[0]
    assert v.clasificacion == els.INDETERMINATE
    assert v.motivo_indeterminado


# --------------------------------------------------------------------------
# Eliminación
# --------------------------------------------------------------------------

def test_eliminacion_segura_despues_de_migrar(tmp_path):
    libro = build_libro(tmp_path / "origen.xlsm", vinculos=(ZK,))
    salida = tmp_path / "sin_zk.xlsm"
    vinculo = els.audit(libro).vinculos[0]

    resultado = els.build_package_without_link(libro, salida, vinculo)

    assert resultado["vinculos_restantes"] == 0
    assert "xl/externalLinks/externalLink1.xml" in resultado["eliminados"]
    entradas = set(xlsx_package.list_entries(salida))
    assert not [e for e in entradas if "externalLink" in e]
    assert xlsx_package.referencias_colgantes(salida) == []


def test_lo_que_provoca_el_aviso_de_vinculos_desaparece(tmp_path):
    """Las cuatro huellas del vínculo: parte, .rels, Override y relación, más
    el `<externalReference>` del workbook."""
    libro = build_libro(tmp_path / "origen.xlsm", vinculos=(ZK,))
    salida = tmp_path / "limpio.xlsm"
    els.build_package_without_link(libro, salida, els.audit(libro).vinculos[0])

    with zipfile.ZipFile(salida) as z:
        entradas = z.namelist()
        wb = z.read("xl/workbook.xml").decode("utf-8")
        rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        ct = z.read("[Content_Types].xml").decode("utf-8")
    assert not [e for e in entradas if "externalLink" in e]
    assert "externalReference" not in wb
    assert "externalLink" not in rels
    assert "externalLink" not in ct


def test_no_se_elimina_un_vinculo_todavia_utilizado(tmp_path):
    libro = build_libro(tmp_path / "usado.xlsm", vinculos=(ZK,), formula_celda=("CK2", VLOOKUP_ZK))
    vinculo = els.audit(libro).vinculos[0]
    with pytest.raises(els.ExternalLinkError, match="STILL_REQUIRED"):
        els.build_package_without_link(libro, tmp_path / "no.xlsm", vinculo)
    assert not (tmp_path / "no.xlsm").exists()


def test_no_se_elimina_un_vinculo_parcialmente_referenciado(tmp_path):
    """El caso exacto de la candidata 1: se niega y dice qué falta resolver."""
    libro = build_libro(tmp_path / "parcial.xlsm", vinculos=(ZK,), formula_columna=VLOOKUP_ZK)
    vinculo = els.audit(libro).vinculos[0]
    with pytest.raises(els.ExternalLinkError, match="calculatedColumnFormula"):
        els.build_package_without_link(libro, tmp_path / "no.xlsm", vinculo)
    assert not (tmp_path / "no.xlsm").exists()


def test_se_preservan_los_componentes_no_relacionados(tmp_path):
    libro = build_libro(tmp_path / "origen.xlsm", vinculos=(PRECIOS, ZK), nombre_definido="[1]Hoja1!$C$5:$E$48")
    salida = tmp_path / "sin_zk.xlsm"
    zk = els.audit(libro).vinculos[1]
    assert zk.alias == "ZK_ORDENAMIENTO.xlsx"

    els.build_package_without_link(libro, salida, zk)

    intactas = [
        "xl/vbaProject.bin", "xl/tables/table1.xml", "xl/styles.xml",
        "xl/sharedStrings.xml", "xl/worksheets/sheet1.xml",
        "xl/externalLinks/externalLink1.xml",  # el otro vínculo NO se toca
        "xl/externalLinks/_rels/externalLink1.xml.rels",
    ]
    for parte in intactas:
        assert xlsx_package.read_entry(libro, parte) == xlsx_package.read_entry(salida, parte), parte

    posterior = els.audit(salida)
    assert posterior.total == 1
    assert posterior.vinculos[0].alias == "LISTA DE PRECIOS.xlsx"
    assert posterior.vinculos[0].indice == 1  # el índice del que queda no cambia
    assert 'name="Tabla1"' in xlsx_package.read_entry(salida, "xl/workbook.xml").decode("utf-8")


def test_no_se_sobrescribe_una_candidata_existente(tmp_path):
    libro = build_libro(tmp_path / "origen.xlsm", vinculos=(ZK,))
    salida = tmp_path / "ya_existe.xlsm"
    salida.write_bytes(b"evidencia previa")
    with pytest.raises(els.ExternalLinkError, match="ya existe"):
        els.build_package_without_link(libro, salida, els.audit(libro).vinculos[0])
    assert salida.read_bytes() == b"evidencia previa"


def test_el_origen_nunca_se_modifica(tmp_path):
    libro = build_libro(tmp_path / "origen.xlsm", vinculos=(ZK,))
    antes = libro.read_bytes()
    els.build_package_without_link(libro, tmp_path / "salida.xlsm", els.audit(libro).vinculos[0])
    assert libro.read_bytes() == antes


# --------------------------------------------------------------------------
# Recortes que desbloquean la eliminación
# --------------------------------------------------------------------------

def test_quitar_la_formula_de_columna_calculada_vuelve_obsoleto_el_vinculo(tmp_path):
    libro = build_libro(tmp_path / "parcial.xlsm", vinculos=(ZK,), formula_columna=VLOOKUP_ZK)
    assert els.audit(libro).vinculos[0].clasificacion == els.PARTIALLY_REFERENCED

    tabla = xlsx_package.read_entry(libro, "xl/tables/table1.xml")
    nueva, afectadas = els.quitar_formulas_de_columna_calculada(tabla, ["VIGENTE"])
    assert afectadas == ["VIGENTE"]
    assert b"calculatedColumnFormula" not in nueva
    assert b'name="VIGENTE"' in nueva  # la columna sigue existiendo

    sin_formula = tmp_path / "sin_formula.xlsm"
    xlsx_package.build_package_with_replacements(
        libro, sin_formula, {"xl/tables/table1.xml": nueva}
    )
    assert els.audit(sin_formula).vinculos[0].clasificacion == els.OBSOLETE_AFTER_MIGRATION


def test_quitar_formula_de_columna_calculada_respeta_las_demas_columnas(tmp_path):
    libro = build_libro(tmp_path / "t.xlsm", vinculos=(ZK,), formula_columna=VLOOKUP_ZK)
    tabla = xlsx_package.read_entry(libro, "xl/tables/table1.xml")
    nueva, afectadas = els.quitar_formulas_de_columna_calculada(tabla, ["OTRA COLUMNA"])
    assert afectadas == []
    assert nueva == tabla


def test_quitar_nombre_definido_vuelve_obsoleto_el_vinculo(tmp_path):
    libro = build_libro(tmp_path / "n.xlsm", vinculos=(ZK,), nombre_definido="[1]Hoja1!$C$5:$E$48")
    wb = xlsx_package.read_entry(libro, "xl/workbook.xml")
    nuevo = els.quitar_nombre_definido(wb, "Tabla1")
    assert b"Tabla1" not in nuevo

    sin_nombre = tmp_path / "sin_nombre.xlsm"
    xlsx_package.build_package_with_replacements(libro, sin_nombre, {"xl/workbook.xml": nuevo})
    v = els.audit(sin_nombre).vinculos[0]
    assert v.clasificacion == els.OBSOLETE_AFTER_MIGRATION
    els.build_package_without_link(sin_nombre, tmp_path / "final.xlsm", v)
    assert els.audit(tmp_path / "final.xlsm").total == 0


def test_quitar_un_nombre_definido_inexistente_falla(tmp_path):
    libro = build_libro(tmp_path / "n.xlsm", vinculos=(ZK,))
    with pytest.raises(els.ExternalLinkError, match="no contiene un nombre definido"):
        els.quitar_nombre_definido(xlsx_package.read_entry(libro, "xl/workbook.xml"), "NoExiste")


def test_no_existe_ninguna_forma_de_eliminar_un_vinculo_no_obsoleto():
    """La regla no puede tener puerta trasera.

    Hubo una versión con un parámetro `permitir_parcial` que ampliaba las
    clasificaciones aceptadas. Contradecía la regla que documenta el propio
    módulo ("solo obsoletos") y convertía una garantía en una bandera. Se
    eliminó: la única manera de que un vínculo pase a obsoleto es que se le
    quiten sus referencias y una NUEVA auditoría lo confirme.
    """
    import inspect

    firma = inspect.signature(els.build_package_without_link)
    assert list(firma.parameters) == ["source_path", "output_path", "vinculo"]
    fuente = inspect.getsource(els.build_package_without_link)
    cuerpo = fuente.split('"""')[2]  # el código, sin el docstring
    assert "permitir" not in fuente
    assert "OBSOLETE_AFTER_MIGRATION" in cuerpo
    assert "PARTIALLY_REFERENCED" not in cuerpo


def test_el_camino_para_eliminar_un_vinculo_en_uso_es_quitar_sus_referencias(tmp_path):
    """El caso real de la candidata 2, de punta a punta."""
    libro = build_libro(
        tmp_path / "real.xlsm",
        vinculos=(PRECIOS, ZK),
        formula_columna='IFERROR(VLOOKUP(A2,[2]TOTAL_ZK!$A:$I,9,0),"")',
        nombre_definido="[1]Hoja1!$C$5:$E$48",
    )
    inicial = els.audit(libro)
    assert [v.clasificacion for v in inicial.vinculos] == [els.PARTIALLY_REFERENCED] * 2

    # 1. Eliminar directamente está prohibido, para los dos.
    for vinculo in inicial.vinculos:
        with pytest.raises(els.ExternalLinkError, match=els.PARTIALLY_REFERENCED):
            els.build_package_without_link(libro, tmp_path / f"no{vinculo.indice}.xlsm", vinculo)

    # 2. Se quitan las referencias y se vuelve a auditar.
    tabla, _ = els.quitar_formulas_de_columna_calculada(
        xlsx_package.read_entry(libro, "xl/tables/table1.xml"), ["VIGENTE"]
    )
    wb = els.quitar_nombre_definido(xlsx_package.read_entry(libro, "xl/workbook.xml"), "Tabla1")
    sin_referencias = tmp_path / "sin_referencias.xlsm"
    xlsx_package.build_package_with_replacements(
        libro, sin_referencias, {"xl/tables/table1.xml": tabla, "xl/workbook.xml": wb}
    )
    reauditado = els.audit(sin_referencias)
    assert [v.clasificacion for v in reauditado.vinculos] == [els.OBSOLETE_AFTER_MIGRATION] * 2

    # 3. Ahora sí, uno por uno, del índice mayor al menor.
    actual = sin_referencias
    for i, vinculo in enumerate(reversed(reauditado.vinculos)):
        siguiente = tmp_path / f"paso{i}.xlsm"
        vivo = els.audit(actual).por_alias(vinculo.alias)
        els.build_package_without_link(actual, siguiente, vivo)
        actual = siguiente

    final = els.audit(actual)
    assert final.total == 0
    assert final.huerfanos == ()
    assert xlsx_package.referencias_colgantes(actual) == []
    assert xlsx_package.read_entry(actual, "xl/vbaProject.bin") == VBA_SINTETICO
