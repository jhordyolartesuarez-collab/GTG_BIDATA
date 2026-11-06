"""Reimportación XLSX y comparación de tres vías (fase 2026-08-26).

Contra BD_PRODUCTOS REAL en solo lectura y con la base auxiliar aislada en
`tmp_path` (`export_client`): ninguna prueba de este archivo escribe en el
XLSM, en ZK ni en `data/bd_mejorada_meta.sqlite3`.

Cómo se simula "producción cambió después de exportar" sin tocar nada
----------------------------------------------------------------------
El valor **A** de la comparación no sale del archivo: sale de `export_rows`.
Así que para simular que producción se movió basta con cambiar A en la base
AISLADA de la prueba. Es exactamente el mismo camino de código que se ejecuta
en producción y no requiere escribir un solo byte en ningún Excel.
"""
from __future__ import annotations

import io
import json
import zipfile

import openpyxl
import pytest

from app.services import export_service, export_signature, history_db, import_service, xlsx_import_guard
from app.services.xlsx_import_guard import ImportRejected

MEDIA_BINARIO = {"Content-Type": "application/octet-stream"}


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------

def _exportar(tc, **body) -> bytes:
    payload = {"selection_mode": "TODOS_LOS_ENCONTRADOS", "filtros": {"marca": "3D"}}
    payload.update(body)
    r = tc.post("/api/exports/products/xlsx", json=payload)
    assert r.status_code == 200, r.text
    return r.content


def _importar(tc, contenido: bytes):
    return tc.post("/api/exports/import/xlsx", content=contenido, headers=MEDIA_BINARIO)


def _analizar(tc, contenido: bytes) -> dict:
    r = _importar(tc, contenido)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _encabezados(contenido: bytes) -> list[str]:
    wb = openpyxl.load_workbook(io.BytesIO(contenido), read_only=True)
    try:
        return [c.value for c in next(wb["PRODUCTOS"].iter_rows(max_row=1))]
    finally:
        wb.close()


def _editar(contenido: bytes, cambios: dict[tuple[int, str], object]) -> bytes:
    """Edita celdas por (fila, encabezado) y devuelve los bytes del libro.

    Fuerza `data_type = "s"`: sin eso `openpyxl` convertiría en FÓRMULA
    cualquier valor que empiece por `=`, y la prueba estaría midiendo otra cosa.
    """
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    ws = wb["PRODUCTOS"]
    encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    for (fila, header), valor in cambios.items():
        celda = ws.cell(fila, encabezados.index(header) + 1)
        celda.value = valor
        if valor is not None:
            celda.data_type = "s"
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def _reescribir_zip(contenido: bytes, *, agregar: dict[str, bytes] | None = None,
                    reemplazar: dict[str, bytes] | None = None,
                    quitar: set[str] | None = None) -> bytes:
    agregar, reemplazar, quitar = agregar or {}, reemplazar or {}, quitar or set()
    salida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(contenido)) as origen:
        with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as destino:
            for nombre in origen.namelist():
                if nombre in quitar:
                    continue
                destino.writestr(nombre, reemplazar.get(nombre, origen.read(nombre)))
            for nombre, datos in agregar.items():
                destino.writestr(nombre, datos)
    return salida.getvalue()


def _celda(analisis: dict, posicion: int, columna: str) -> dict | None:
    for fila in analisis["filas"]:
        if fila["posicion"] == posicion:
            return next((c for c in fila["celdas"] if c["columna"] == columna), None)
    return None


def _cambiar_valor_exportado(settings, export_id: str, posicion: int, columna: str, valor) -> None:
    """Mueve **A** en la base aislada: simula que producción cambió después de
    exportar, sin tocar ningún Excel."""
    with history_db.session(settings.META_DB_PATH) as conn:
        fila = conn.execute(
            "SELECT valores_json FROM export_rows WHERE export_id = ? AND posicion = ?",
            (export_id, posicion),
        ).fetchone()
        valores = json.loads(fila["valores_json"])
        if valor is None:
            valores.pop(columna, None)
        else:
            valores[columna] = valor
        conn.execute(
            "UPDATE export_rows SET valores_json = ? WHERE export_id = ? AND posicion = ?",
            (json.dumps(valores, ensure_ascii=False, sort_keys=True), export_id, posicion),
        )


def _export_id(contenido: bytes) -> str:
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    try:
        return export_service.leer_manifiesto(wb["GTG_METADATA"])["export_id"]
    finally:
        wb.close()


# --------------------------------------------------------------------------
# 1. La comparación de tres vías -- función pura, la tabla completa
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "a,b,c,esperado,propuesto,bloqueante",
    [
        # A == B == C: nada que hacer.
        ("x", "x", "x", "NO_CHANGE", "x", False),
        # Original vacío + importado vacío = SIN CAMBIO (regla explícita).
        (None, None, None, "NO_CHANGE", None, False),
        # Solo se movió producción; el usuario no tocó la celda -> se conserva.
        ("x", "y", "x", "SOURCE_CHANGED_USER_UNCHANGED", "y", False),
        (None, "y", None, "SOURCE_CHANGED_USER_UNCHANGED", "y", False),
        # Solo se movió el usuario -> se aplica.
        ("x", "x", "z", "USER_CHANGED_SOURCE_UNCHANGED", "z", False),
        (None, None, "z", "USER_CHANGED_SOURCE_UNCHANGED", "z", False),
        # Los dos, al MISMO valor -> no hay nada que aplicar ni que resolver.
        ("x", "z", "z", "USER_CHANGED_SOURCE_CHANGED_SAME_VALUE", "z", False),
        # Los dos, a valores DISTINTOS -> conflicto bloqueante.
        ("x", "y", "z", "USER_CHANGED_SOURCE_CHANGED_DIFFERENT", None, True),
        # Vaciado con la fuente quieta -> borrado propuesto.
        ("x", "x", None, "USER_CLEARED_SOURCE_UNCHANGED", None, False),
        # Vaciado sobre algo que cambió -> conflicto bloqueante.
        ("x", "y", None, "USER_CLEARED_SOURCE_CHANGED", None, True),
    ],
)
def test_tabla_completa_de_clasificacion(a, b, c, esperado, propuesto, bloqueante):
    clasif, prop, _decision, _origen, _requiere, bloq = import_service.clasificar_celda(
        a, b, c, hay_evidencia=True
    )
    assert (clasif, prop, bloq) == (esperado, propuesto, bloqueante)


def test_sin_evidencia_un_vaciado_NO_propone_borrado():
    """Un borrado exige el valor exportado original. Sin él se conserva lo
    productivo y se pide una decisión explícita -- nunca se borra por si acaso."""
    clasif, propuesto, decision, _o, requiere, bloqueante = import_service.clasificar_celda(
        None, "valor productivo", None, hay_evidencia=False
    )
    assert clasif == "USER_CLEARED_SIN_EVIDENCIA"
    assert propuesto == "valor productivo"
    assert decision == "CONSERVAR_PRODUCTIVO"
    assert requiere and not bloqueante


def test_sin_evidencia_un_valor_distinto_queda_pendiente():
    """Sin A no se puede saber quién movió la celda, así que no se aplica sola."""
    clasif, propuesto, decision, _o, requiere, _b = import_service.clasificar_celda(
        None, "b", "c", hay_evidencia=False
    )
    assert (clasif, propuesto, decision, requiere) == ("USER_CHANGED_SIN_EVIDENCIA", None, "PENDIENTE", True)


# --------------------------------------------------------------------------
# 2. Validación defensiva del ZIP
# --------------------------------------------------------------------------

def test_un_txt_renombrado_a_xlsx_se_rechaza():
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(b"Modelo\tSku\nA\tB\n")
    assert exc.value.motivo == "NO_ES_XLSX"


def test_un_archivo_cifrado_se_rechaza():
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512)
    assert exc.value.motivo == "ARCHIVO_CIFRADO"


def test_un_archivo_vacio_se_rechaza():
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(b"")
    assert exc.value.motivo == "ARCHIVO_VACIO"


def test_un_zip_corrupto_se_rechaza():
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(b"PK\x03\x04" + b"basura" * 100)
    assert exc.value.motivo == "ZIP_CORRUPTO"


def test_zip_bomb_por_ratio(export_client):
    tc, _ = export_client
    bomba = _reescribir_zip(_exportar(tc), agregar={"xl/relleno.bin": b"\x00" * (8 * 1024 * 1024)})
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(bomba)
    assert exc.value.motivo == "ZIP_BOMB"


def test_zip_bomb_por_tamano_total(export_client, monkeypatch):
    tc, _ = export_client
    monkeypatch.setattr(xlsx_import_guard, "MAX_DESCOMPRIMIDO", 1024)
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(_exportar(tc))
    assert exc.value.motivo == "ZIP_BOMB"


@pytest.mark.parametrize(
    "nombre,motivo",
    [
        ("../fuera.xml", "PATH_TRAVERSAL"),
        ("xl/../../fuera.xml", "PATH_TRAVERSAL"),
        ("/etc/passwd", "RUTA_ABSOLUTA"),
        ("C:/Windows/system32/x.xml", "RUTA_ABSOLUTA"),
    ],
)
def test_rutas_peligrosas_se_rechazan(export_client, nombre, motivo):
    tc, _ = export_client
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(_reescribir_zip(_exportar(tc), agregar={nombre: b"x"}))
    assert exc.value.motivo == motivo


@pytest.mark.parametrize(
    "nombre,motivo",
    [
        ("xl/vbaProject.bin", "ARCHIVO_CON_MACROS"),
        ("xl/externalLinks/externalLink1.xml", "ARCHIVO_CON_VINCULOS_EXTERNOS"),
        ("xl/connections.xml", "ARCHIVO_CON_CONEXIONES"),
        ("xl/embeddings/oleObject1.bin", "ARCHIVO_CON_OBJETOS_INCRUSTADOS"),
        ("xl/activeX/activeX1.xml", "ARCHIVO_CON_OBJETOS_INCRUSTADOS"),
    ],
)
def test_partes_prohibidas_se_rechazan(export_client, nombre, motivo):
    tc, _ = export_client
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(_reescribir_zip(_exportar(tc), agregar={nombre: b"<x/>"}))
    assert exc.value.motivo == motivo


def test_xml_mal_formado_se_rechaza(export_client):
    tc, _ = export_client
    roto = _reescribir_zip(_exportar(tc), reemplazar={"xl/workbook.xml": b"<workbook><sheets></workbook>"})
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(roto)
    assert exc.value.motivo == "XML_MAL_FORMADO"


def test_un_doctype_se_rechaza_antes_de_parsear(export_client):
    """XXE y 'billion laughs' entran por ahí. Un OOXML legítimo no lleva DTD."""
    tc, _ = export_client
    xxe = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa">]>'
        b"<r xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\">&a;</r>"
    )
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(_reescribir_zip(_exportar(tc), reemplazar={"xl/workbook.xml": xxe}))
    assert exc.value.motivo == "XML_CON_DOCTYPE"


def test_shared_strings_excesivo_se_rechaza(export_client, monkeypatch):
    """El export propio escribe cadenas EN LÍNEA y no lleva `sharedStrings.xml`;
    un archivo guardado por Excel sí, y ahí es donde cabe el texto masivo."""
    tc, _ = export_client
    monkeypatch.setattr(xlsx_import_guard, "MAX_SHARED_STRINGS_BYTES", 16)
    con_cadenas = _reescribir_zip(
        _exportar(tc), agregar={"xl/sharedStrings.xml": b"<sst>" + b"<si><t>x</t></si>" * 20 + b"</sst>"}
    )
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(con_cadenas)
    assert exc.value.motivo == "SHARED_STRINGS_EXCESIVO"


def test_demasiadas_entradas_se_rechaza(export_client, monkeypatch):
    tc, _ = export_client
    monkeypatch.setattr(xlsx_import_guard, "MAX_ENTRADAS", 3)
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(_exportar(tc))
    assert exc.value.motivo == "DEMASIADAS_ENTRADAS"


def test_una_formula_REAL_bloquea_el_archivo(export_client):
    """`<f>` en la hoja: se rechaza. Es la contraparte de la prueba de abajo."""
    tc, _ = export_client
    contenido = _exportar(tc)
    hoja = next(n for n in zipfile.ZipFile(io.BytesIO(contenido)).namelist() if n.startswith("xl/worksheets/"))
    original = zipfile.ZipFile(io.BytesIO(contenido)).read(hoja)
    con_formula = original.replace(b"<c r=\"A2\"", b"<c r=\"A2\"", 1)
    con_formula = con_formula.replace(b"</sheetData>", b"<row r=\"999\"><c r=\"A999\"><f>1+1</f><v>2</v></c></row></sheetData>")
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(_reescribir_zip(contenido, reemplazar={hoja: con_formula}))
    assert exc.value.motivo == "FORMULAS_EN_EL_ARCHIVO"


def test_una_calculatedColumnFormula_bloquea_el_archivo(export_client):
    """Vive en la tabla, no en la hoja, y reinyecta la fórmula heredada en la
    primera fila nueva. Si pasara, la migración CJ/CK/CL dejaría de ser duradera."""
    tc, _ = export_client
    contenido = _exportar(tc)
    tabla = next(n for n in zipfile.ZipFile(io.BytesIO(contenido)).namelist() if n.startswith("xl/tables/"))
    original = zipfile.ZipFile(io.BytesIO(contenido)).read(tabla)
    con_formula = original.replace(
        b"</tableColumns>",
        b"<calculatedColumnFormula>A1</calculatedColumnFormula></tableColumns>",
    )
    with pytest.raises(ImportRejected) as exc:
        xlsx_import_guard.validar(_reescribir_zip(contenido, reemplazar={tabla: con_formula}))
    assert exc.value.motivo == "FORMULAS_EN_EL_ARCHIVO"


def test_un_texto_que_empieza_por_igual_se_importa_como_TEXTO(export_client):
    """`=1+1`, `+A1`, `-2` y `@SUM(A1)` son valores legítimos. No se ejecutan,
    no se rechazan y no se les cambia ni un carácter."""
    tc, _ = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    editado = _editar(contenido, {
        (2, encabezados[2]): "=1+1",
        (3, encabezados[2]): "+A1",
        (4, encabezados[2]): "-2",
        (5, encabezados[2]): "@SUM(A1)",
    })
    xlsx_import_guard.validar(editado)  # no lanza
    analisis = _analizar(tc, editado)
    importados = [c["importado"] for f in analisis["filas"] for c in f["celdas"] if c["columna"] == "descripcion"]
    assert importados == ["=1+1", "+A1", "-2", "@SUM(A1)"]


def test_el_endpoint_traduce_el_rechazo_a_un_codigo_estable(export_client):
    tc, _ = export_client
    r = _importar(tc, b"esto no es un xlsx")
    assert r.status_code == 400
    assert r.json()["errors"][0]["codigo"] == "NO_ES_XLSX"
    assert "\\" not in r.json()["errors"][0]["mensaje"], "un mensaje de error nunca lleva rutas del servidor"


# --------------------------------------------------------------------------
# 3. Manifiesto, firma y metadata manipulada
# --------------------------------------------------------------------------

def test_un_viaje_de_ida_y_vuelta_limpio_no_reporta_ni_un_cambio(export_client):
    tc, _ = export_client
    analisis = _analizar(tc, _exportar(tc))
    assert analisis["manifiesto"]["contexto"] == "EXPORTACION_VERIFICADA"
    assert analisis["manifiesto"]["estado_firma"] == "VALIDA"
    assert analisis["resumen"]["celdas_comparadas"] > 0
    assert analisis["resumen"]["celdas_sin_cambio"] == analisis["resumen"]["celdas_comparadas"]
    assert all(f["celdas"] == [] for f in analisis["filas"])
    assert analisis["resumen"]["puede_continuar"]


def test_una_firma_manipulada_no_impide_comparar_pero_se_denuncia(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    manipulado = _editar(contenido, {})
    wb = openpyxl.load_workbook(io.BytesIO(manipulado))
    ws = wb["GTG_METADATA"]
    for fila in range(2, ws.max_row + 1):
        if ws.cell(fila, 1).value == export_signature.CAMPO_FIRMA:
            ws.cell(fila, 2).value = "v1:" + "0" * 64
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    analisis = _analizar(tc, buffer.getvalue())
    assert analisis["manifiesto"]["estado_firma"] == "INVALIDA"
    # La AUTORIDAD es la tabla `exports`: sigue habiendo comparación de tres vías.
    assert analisis["manifiesto"]["contexto"] == "EXPORTACION_REGISTRADA"
    assert analisis["manifiesto"]["export_encontrado"]
    assert any("modificada" in a for a in analisis["advertencias"])


def test_metadata_manipulada_se_detecta_contra_el_registro(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    ws = wb["GTG_METADATA"]
    for fila in range(2, ws.max_row + 1):
        if ws.cell(fila, 1).value == "source_hash":
            ws.cell(fila, 2).value = "0" * 64
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    analisis = _analizar(tc, buffer.getvalue())
    assert analisis["manifiesto"]["metadata_discrepante"]
    assert analisis["manifiesto"]["detalles_discrepancia"]
    assert all("0" * 32 not in d for d in analisis["manifiesto"]["detalles_discrepancia"]), (
        "un detalle de discrepancia nunca muestra el hash completo"
    )


def test_sin_hoja_de_metadata_se_importa_como_tabla_generica(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    del wb["GTG_METADATA"]
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    analisis = _analizar(tc, buffer.getvalue())
    assert analisis["manifiesto"]["contexto"] == "SIN_EXPORTACION"
    assert analisis["manifiesto"]["estado_firma"] == "AUSENTE"
    assert not analisis["manifiesto"]["export_encontrado"]


def test_un_export_id_inventado_no_da_evidencia(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    ws = wb["GTG_METADATA"]
    for fila in range(2, ws.max_row + 1):
        if ws.cell(fila, 1).value == "export_id":
            ws.cell(fila, 2).value = "no" * 16
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    analisis = _analizar(tc, buffer.getvalue())
    assert not analisis["manifiesto"]["export_encontrado"]
    assert analisis["manifiesto"]["contexto"] == "SIN_EXPORTACION"
    assert any("no existe en el registro" in a for a in analisis["advertencias"])


def test_una_exportacion_anulada_no_se_puede_reimportar(export_client):
    tc, settings = export_client
    contenido = _exportar(tc)
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE exports SET estado = 'INVALIDATED'")
    r = _importar(tc, contenido)
    assert r.status_code == 400
    assert r.json()["errors"][0]["codigo"] == "EXPORTACION_INVALIDADA"


def test_una_exportacion_de_otro_usuario_no_aporta_valores_originales(export_client):
    tc, settings = export_client
    contenido = _exportar(tc)
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE exports SET usuario = 'otra-persona'")
    analisis = _analizar(tc, contenido)
    assert analisis["manifiesto"]["contexto"] == "SIN_EXPORTACION"
    assert any("otro usuario" in a for a in analisis["advertencias"])


# --------------------------------------------------------------------------
# 4. Fuente obsoleta y procedencia
# --------------------------------------------------------------------------

def test_un_hash_distinto_informa_pero_NO_bloquea(export_client):
    """El hash del XLSM cambia con cada guardado normal. Bloquear por eso haría
    inservible la reimportación; lo que protege es la comparación celda a celda."""
    tc, settings = export_client
    contenido = _exportar(tc)
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE exports SET source_hash = ?", ("f" * 64,))
    analisis = _analizar(tc, contenido)
    assert analisis["manifiesto"]["fuente_obsoleta"]
    assert analisis["resumen"]["puede_continuar"], "un cambio de hash global no puede bloquear la importación"


def test_la_procedencia_se_reconstruye_con_source_hash_after(export_client, settings):
    tc, export_settings = export_client
    contenido = _exportar(tc)
    export_id = _export_id(contenido)
    with history_db.session(export_settings.META_DB_PATH) as conn:
        registro = history_db.get_export(conn, export_id)
        conn.execute("UPDATE exports SET source_hash = ?", ("a" * 64,))
        history_db.create_operation(
            conn, operation_id="op-1", usuario="alguien", modo="EDIT",
            inicio="2026-08-26T10:00:00", fin="2026-08-26T10:00:05", estado="COMPLETED",
            source_path=str(export_settings.EXCEL_PATH), source_hash_before="a" * 64,
            source_hash_after=registro["source_hash"], replacement_performed=1,
            celdas_modificadas=3, celdas_borradas=1,
        )
    analisis = _analizar(tc, contenido)
    assert analisis["manifiesto"]["fuente_obsoleta"]
    assert analisis["manifiesto"]["procedencia_reconstruida"]
    assert [o["operation_id"] for o in analisis["manifiesto"]["operaciones_desde_la_exportacion"]] == ["op-1"]
    assert analisis["manifiesto"]["operaciones_desde_la_exportacion"][0]["usuario"] == "alguien"


def test_una_procedencia_que_el_historial_no_explica_se_dice(export_client):
    tc, settings = export_client
    contenido = _exportar(tc)
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE exports SET source_hash = ?", ("b" * 64,))
        history_db.create_operation(
            conn, operation_id="op-x", usuario="alguien", modo="EDIT",
            inicio="2026-08-26T10:00:00", estado="COMPLETED",
            source_path=str(settings.EXCEL_PATH), source_hash_before="c" * 64,
            source_hash_after="d" * 64, replacement_performed=1,
        )
    analisis = _analizar(tc, contenido)
    assert not analisis["manifiesto"]["procedencia_reconstruida"]
    assert any("no explica" in a for a in analisis["advertencias"])


# --------------------------------------------------------------------------
# 5. Tres vías de punta a punta
# --------------------------------------------------------------------------

def test_un_cambio_del_usuario_sobre_una_fuente_quieta_se_aplica(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    analisis = _analizar(tc, _editar(contenido, {(2, encabezados[2]): "NUEVA DESCRIPCION"}))
    celda = _celda(analisis, 2, "descripcion")
    assert celda["clasificacion"] == "USER_CHANGED_SOURCE_UNCHANGED"
    assert celda["decision"] == "ACEPTAR_IMPORTADO"
    assert celda["propuesto_final"] == "NUEVA DESCRIPCION"
    assert celda["origen"] == "IMPORTADO"
    assert analisis["resumen"]["puede_continuar"]


def test_un_vaciado_con_evidencia_propone_borrado(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    analisis = _analizar(tc, _editar(contenido, {(2, encabezados[2]): None}))
    celda = _celda(analisis, 2, "descripcion")
    assert celda["clasificacion"] == "USER_CLEARED_SOURCE_UNCHANGED"
    assert celda["decision"] == "CONFIRMAR_BORRADO"
    assert celda["propuesto_final"] is None
    assert celda["exportado_original"], "un borrado siempre muestra la evidencia del valor exportado"


def test_la_misma_celda_cambiada_de_forma_distinta_es_un_conflicto_bloqueante(export_client):
    tc, settings = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    _cambiar_valor_exportado(settings, _export_id(contenido), 2, "descripcion", "LO QUE HABIA AL EXPORTAR")

    analisis = _analizar(tc, _editar(contenido, {(2, encabezados[2]): "LO QUE ESCRIBIO EL USUARIO"}))
    celda = _celda(analisis, 2, "descripcion")
    assert celda["clasificacion"] == "USER_CHANGED_SOURCE_CHANGED_DIFFERENT"
    assert celda["bloqueante"] and celda["decision"] == "PENDIENTE"
    assert not analisis["resumen"]["puede_continuar"]
    assert analisis["resumen"]["celdas_conflicto"] == 1


def test_un_cambio_solo_en_produccion_conserva_lo_productivo(export_client):
    tc, settings = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    # El usuario NO tocó la celda: su archivo sigue trayendo lo que se exportó
    # (C == A). Lo que se movió es producción, así que A deja de coincidir con B.
    _cambiar_valor_exportado(settings, _export_id(contenido), 2, "descripcion", "VALOR VIEJO")
    analisis = _analizar(tc, _editar(contenido, {(2, encabezados[2]): "VALOR VIEJO"}))
    celda = _celda(analisis, 2, "descripcion")
    assert celda["clasificacion"] == "SOURCE_CHANGED_USER_UNCHANGED"
    assert celda["origen"] == "PRODUCTIVO"
    assert celda["propuesto_final"] == celda["productivo_actual"]
    assert analisis["resumen"]["puede_continuar"], "un cambio productivo ajeno no bloquea"


def test_un_conflicto_en_una_celda_no_bloquea_los_cambios_seguros_de_las_otras(export_client):
    tc, settings = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    _cambiar_valor_exportado(settings, _export_id(contenido), 2, "descripcion", "VALOR VIEJO")
    analisis = _analizar(tc, _editar(contenido, {
        (2, encabezados[2]): "CONFLICTO",
        (3, encabezados[2]): "CAMBIO SEGURO",
    }))
    assert _celda(analisis, 2, "descripcion")["bloqueante"]
    segura = _celda(analisis, 3, "descripcion")
    assert segura["decision"] == "ACEPTAR_IMPORTADO" and not segura["bloqueante"]


def test_una_columna_ausente_no_se_modifica(export_client):
    """Quitar una columna del archivo no puede leerse como 'vaciar esa columna'."""
    tc, _ = export_client
    contenido = _exportar(tc)
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    ws = wb["PRODUCTOS"]
    encabezados = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    indice = encabezados.index("Observaciones") + 1
    ws.delete_cols(indice)
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    analisis = _analizar(tc, buffer.getvalue())
    assert all(c["columna"] != "observaciones" for f in analisis["filas"] for c in f["celdas"])
    fila = analisis["filas"][0]
    assert fila["fila_propuesta"]["observaciones"], (
        "la columna ausente conserva su valor productivo en la fila propuesta"
    )


def test_una_identidad_cambiada_bloquea_y_no_se_reasigna_sola(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    analisis = _analizar(tc, _editar(contenido, {(2, encabezados[0]): "MODELO-QUE-NO-EXISTE-JAMAS"}))
    fila = next(f for f in analisis["filas"] if f["posicion"] == 2)
    assert fila["clasificacion"] == "IDENTITY_CHANGED"
    assert fila["bloqueante"] and fila["requiere_resolucion"] == "IDENTIDAD"
    assert fila["modelo_exportado"] and fila["modelo"] == "MODELO-QUE-NO-EXISTE-JAMAS"
    assert not analisis["resumen"]["puede_continuar"]
    # El resto de la fila se compara contra la identidad EXPORTADA, para que
    # "conservar la identidad y aplicar el resto" tenga algo que aplicar. Lo
    # que NUNCA ocurre solo es adoptar la identidad nueva.
    assert fila["fila_propuesta"]["modelo"] == fila["modelo_exportado"]
    assert fila["fila_propuesta"]["sku"] == fila["sku_exportado"]


def test_un_producto_que_ya_no_existe_se_marca_SOURCE_PRODUCT_MISSING(export_client):
    """Se simula moviendo la identidad del REGISTRO, no del libro: el producto
    exportado deja de encontrarse en producción."""
    tc, settings = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    export_id = _export_id(contenido)
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute(
            "UPDATE export_rows SET modelo = ?, sku = ? WHERE export_id = ? AND posicion = 2",
            ("FANTASMA-1", "FANTASMA-1", export_id),
        )
    editado = _editar(contenido, {(2, encabezados[0]): "FANTASMA-1", (2, encabezados[1]): "FANTASMA-1"})
    fila = next(f for f in _analizar(tc, editado)["filas"] if f["posicion"] == 2)
    assert fila["clasificacion"] == "SOURCE_PRODUCT_MISSING"
    assert fila["bloqueante"]


def test_una_fila_movida_se_localiza_por_modelo_y_sku(export_client):
    """El número de fila es una referencia; la identidad manda."""
    tc, settings = export_client
    contenido = _exportar(tc)
    with history_db.session(settings.META_DB_PATH) as conn:
        conn.execute("UPDATE export_rows SET excel_row = excel_row + 500 WHERE posicion = 2")
    fila = next(f for f in _analizar(tc, contenido)["filas"] if f["posicion"] == 2)
    assert fila["clasificacion"] == "ROW_MOVED"
    assert not fila["bloqueante"], "que la fila se haya movido no es un error"
    assert fila["excel_row"] != fila["excel_row_exportada"]


def test_reordenar_filas_en_el_archivo_no_rompe_la_comparacion(export_client):
    """Identidad y huella sobre el número de fila: si el usuario ordena la
    tabla en Excel, cada fila sigue comparándose contra lo suyo."""
    tc, _ = export_client
    contenido = _exportar(tc)
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    ws = wb["PRODUCTOS"]
    ancho = ws.max_column
    fila2 = [ws.cell(2, c).value for c in range(1, ancho + 1)]
    fila3 = [ws.cell(3, c).value for c in range(1, ancho + 1)]
    for c in range(1, ancho + 1):
        ws.cell(2, c).value, ws.cell(3, c).value = fila3[c - 1], fila2[c - 1]
        ws.cell(2, c).data_type = ws.cell(3, c).data_type = "s"
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    analisis = _analizar(tc, buffer.getvalue())
    assert all(f["clasificacion"] in ("EXISTENTE", "ROW_MOVED") for f in analisis["filas"])
    assert analisis["resumen"]["celdas_comparadas"] == analisis["resumen"]["celdas_sin_cambio"]


# --------------------------------------------------------------------------
# 6. CI:CL -- calculadas, jamás importadas
# --------------------------------------------------------------------------

def test_las_columnas_calculadas_importadas_se_ignoran_y_se_muestran(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    analisis = _analizar(tc, _editar(contenido, {
        (2, "Nº ORDEN"): "999999", (2, "AVANCE"): "COMPLETO",
        (2, "VIGENTE"): "INVENTADO", (2, "FT. WEB"): "TAMBIEN INVENTADO",
    }))
    calculadas = {c["columna"]: c for f in analisis["filas"] for c in f["celdas"] if c["calculada"]}
    assert set(calculadas) == {"norden", "avance", "vigente", "ftweb"}
    for celda in calculadas.values():
        assert celda["clasificacion"] == "CALCULADAS_IGNORADAS"
        assert celda["propuesto_final"] == celda["valor_confiable"]
        assert celda["importado"] != celda["valor_confiable"]


def test_ninguna_columna_calculada_llega_a_la_fila_propuesta(export_client):
    """Lo que se manda al pipeline no lleva CI:CL: nunca se envía al escritor."""
    tc, _ = export_client
    contenido = _exportar(tc)
    analisis = _analizar(tc, _editar(contenido, {(2, "AVANCE"): "COMPLETO", (2, "Nº ORDEN"): "12345"}))
    for fila in analisis["filas"]:
        assert not ({"norden", "avance", "vigente", "ftweb"} & set(fila["fila_propuesta"]))


# --------------------------------------------------------------------------
# 7. Límites y volumen
# --------------------------------------------------------------------------

def _libro_sintetico(encabezados: list[str], filas: int) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "PRODUCTOS"
    for indice, header in enumerate(encabezados, start=1):
        ws.cell(1, indice).value = header
    for numero in range(filas):
        ws.cell(numero + 2, 1).value = f"SINTETICO-{numero}"
        ws.cell(numero + 2, 2).value = f"SKU-SINTETICO-{numero}"
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def test_pasar_el_limite_de_productos_se_rechaza(export_client):
    tc, ajustes = export_client
    r = _importar(tc, _libro_sintetico(_encabezados(_exportar(tc)), ajustes.MAX_BULK_SEARCH_ITEMS + 1))
    assert r.status_code == 400
    assert r.json()["errors"][0]["codigo"] == "DEMASIADOS_PRODUCTOS"


def test_un_archivo_sin_modelo_ni_sku_se_rechaza(export_client):
    tc, _ = export_client
    r = _importar(tc, _libro_sintetico(["Marca", "FAMILIA"], 3))
    assert r.status_code == 400
    assert r.json()["errors"][0]["codigo"] == "FALTAN_COLUMNAS_CRITICAS"


def test_un_archivo_sin_encabezados_se_rechaza(export_client):
    tc, _ = export_client
    r = _importar(tc, _libro_sintetico(["", "", ""], 2))
    assert r.status_code == 400
    assert r.json()["errors"][0]["codigo"] == "SIN_ENCABEZADOS"


# --------------------------------------------------------------------------
# 8. El pipeline es el mismo, y no escribe nada
# --------------------------------------------------------------------------

def test_las_filas_propuestas_entran_por_el_pipeline_comun(export_client):
    """Sin endpoint nuevo: las filas resueltas van a `/api/audit/preview-hybrid`,
    el mismo que usa el texto pegado."""
    tc, _ = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    analisis = _analizar(tc, _editar(contenido, {(2, encabezados[2]): "DESCRIPCION NUEVA"}))

    filas = [f["fila_propuesta"] for f in analisis["filas"] if f["fila_propuesta"]]
    r = tc.post("/api/audit/preview-hybrid", json={"filas": filas, "usuario": "test-suite"})
    assert r.status_code == 200, r.text
    preview = r.json()["data"]
    assert preview["resumen"]["total_recibidos"] == len(filas)
    cambios = [c for d in preview["detalle"] for c in d["cambios"]]
    assert [(c["columna"], c["tipo_cambio"]) for c in cambios] == [("descripcion", "MODIFICADO")]
    assert preview["detalle"][0]["avance_propuesto"], "CJ lo recalcula avance_service en el pipeline"
    assert preview["detalle"][0]["vigente_propuesto"], "CK lo consulta vigente_service contra ZK"


def test_un_borrado_confirmado_llega_al_pipeline_como_BORRADO(export_client):
    tc, _ = export_client
    contenido = _exportar(tc)
    encabezados = _encabezados(contenido)
    analisis = _analizar(tc, _editar(contenido, {(2, encabezados[2]): None}))
    filas = [f["fila_propuesta"] for f in analisis["filas"] if f["fila_propuesta"]]
    preview = tc.post("/api/audit/preview-hybrid", json={"filas": filas, "usuario": "t"}).json()["data"]
    borrados = [c for d in preview["detalle"] for c in d["cambios"] if c["tipo_cambio"] == "BORRADO"]
    assert [c["columna"] for c in borrados] == ["descripcion"]


def test_el_analisis_no_escribe_absolutamente_nada(export_client, settings):
    tc, export_settings = export_client
    from app.services import integrity_service

    contenido = _exportar(tc)
    antes_excel = integrity_service.compute_sha256(settings.EXCEL_PATH)
    antes_zk = integrity_service.compute_sha256(settings.ZK_PATH)
    with history_db.session(export_settings.META_DB_PATH) as conn:
        antes = {
            t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]
            for t in ("operations", "exports", "export_rows", "previews")
        }
        estado_antes = conn.execute("SELECT estado, reimported_at FROM exports").fetchone()

    _analizar(tc, contenido)

    assert integrity_service.compute_sha256(settings.EXCEL_PATH) == antes_excel
    assert integrity_service.compute_sha256(settings.ZK_PATH) == antes_zk
    with history_db.session(export_settings.META_DB_PATH) as conn:
        despues = {
            t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]
            for t in ("operations", "exports", "export_rows", "previews")
        }
        estado_despues = conn.execute("SELECT estado, reimported_at FROM exports").fetchone()
    assert despues == antes
    assert tuple(estado_despues) == tuple(estado_antes), (
        "ni siquiera se marca la exportación como reimportada: eso solo sería cierto si el guardado ocurre"
    )


def test_no_existe_ningun_endpoint_de_escritura_nuevo(export_client):
    tc, _ = export_client
    rutas = tc.get("/openapi.json").json()["paths"]
    importacion = {p for p in rutas if "import" in p}
    # 2026-11-06: las demás rutas con "import" son de otros módulos, ajenos a la
    # reimportación XLSX (ZK con palabra IMPORTAR; copia del Excel de importaciones de
    # packings). Se declaran una a una: cualquier otra nueva sigue haciendo fallar esto.
    assert importacion == {
        "/api/exports/import/xlsx",
        "/api/admin/zk/importar",
        "/api/fotos-fuentes/packing/{prefijo}/{numero}/importacion",
        "/api/fotos-fuentes/importaciones/excel",
        "/api/fotos-fuentes/importaciones/gnrl-corregido",
    }
    assert set(rutas["/api/exports/import/xlsx"]) == {"post"}
    assert not any(
        clave in p for p in rutas for clave in ("commit-import", "aplicar-import", "import/commit", "import/save")
    )


def test_insertar_una_fila_nueva_en_medio_no_parece_un_cambio_de_identidad(export_client):
    """Insertar desplaza las posiciones. Si se mirara solo el número de fila,
    cada fila desplazada parecería renombrada; lo que decide es que el producto
    exportado en esa posición siga o no dentro del archivo."""
    tc, _ = export_client
    contenido = _exportar(tc)
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    ws = wb["PRODUCTOS"]
    ws.insert_rows(2)
    ws.cell(2, 1).value = "PRODUCTO-NUEVO-INSERTADO"
    ws.cell(2, 2).value = "SKU-NUEVO-INSERTADO"
    ws.cell(2, 1).data_type = ws.cell(2, 2).data_type = "s"
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    analisis = _analizar(tc, buffer.getvalue())
    clasificaciones = {f["posicion"]: f["clasificacion"] for f in analisis["filas"]}
    assert clasificaciones[2] == "NUEVO"
    assert all(c in ("EXISTENTE", "ROW_MOVED") for p, c in clasificaciones.items() if p != 2)
    assert "IDENTITY_CHANGED" not in clasificaciones.values()
