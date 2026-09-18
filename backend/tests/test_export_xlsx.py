"""Exportación de productos a XLSX (fase 2026-08-25).

Contra BD_PRODUCTOS REAL en solo lectura y con la base auxiliar aislada en
`tmp_path` (`export_client`): ninguna prueba de este archivo escribe en el
XLSM, en ZK ni en `data/bd_mejorada_meta.sqlite3`.
"""
from __future__ import annotations

import io
import json
import re
import zipfile

import openpyxl
import pytest

from app.services import export_service, export_signature, history_db

MEDIA_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _exportar(tc, **body):
    payload = {"selection_mode": "TODOS_LOS_ENCONTRADOS", "filtros": {"marca": "3D"}}
    payload.update(body)
    return tc.post("/api/exports/products/xlsx", json=payload)


def _libro(respuesta) -> openpyxl.Workbook:
    return openpyxl.load_workbook(io.BytesIO(respuesta.content))


# --------------------------------------------------------------------------
# 1. El archivo
# --------------------------------------------------------------------------

def test_exporta_un_xlsx_con_las_tres_hojas(export_client):
    tc, _ = export_client
    r = _exportar(tc)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MEDIA_XLSX
    wb = _libro(r)
    assert wb.sheetnames == ["PRODUCTOS", "INSTRUCCIONES", "GTG_METADATA"]
    wb.close()


def test_la_hoja_productos_lleva_las_90_columnas_en_orden_A_CL(export_client, settings):
    """Las 90 de la tabla `data`, no las 93 que declara la dimensión de la
    hoja: esa llega hasta CO y trae tres columnas sin nombre al final."""
    tc, _ = export_client
    from app.services.excel_reader import get_bd_productos_cache

    esperados = export_service.encabezados_de_tabla(get_bd_productos_cache(settings).column_map)
    assert len(esperados) == 90

    wb = _libro(_exportar(tc))
    ws = wb["PRODUCTOS"]
    assert ws.max_column == 90
    assert [ws.cell(1, c).value for c in range(1, 91)] == esperados
    assert [ws.cell(1, c).value for c in range(87, 91)] == ["Nº ORDEN", "AVANCE", "VIGENTE", "FT. WEB"]
    wb.close()


def test_no_contiene_formulas_macros_vinculos_ni_calcchain(export_client):
    tc, _ = export_client
    contenido = _exportar(tc).content
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        nombres = z.namelist()
        for prohibido in ("vbaProject", "externalLink", "calcChain", "connections"):
            assert not any(prohibido in n for n in nombres), prohibido
        for nombre in nombres:
            if nombre.startswith("xl/worksheets/"):
                assert not re.search(rb"<f[\s/>]", z.read(nombre)), f"fórmula en {nombre}"


def test_un_valor_que_empieza_por_igual_se_escribe_como_TEXTO(tmp_path):
    """openpyxl convierte `"=1+1"` en fórmula por su cuenta. `_texto()` fuerza
    `data_type="s"`; sin eso, un Modelo o una descripción que empiece por `=`
    metería una fórmula en el archivo."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for fila, valor in enumerate(["=1+1", "+A1", "-2", "@SUM(A1)", "=cmd|calc"], start=1):
        celda = export_service._texto(ws, fila, 1, valor)
        assert celda.data_type == "s"
        assert celda.value == valor

    destino = tmp_path / "sin_formulas.xlsx"
    wb.save(destino)
    wb.close()
    with zipfile.ZipFile(destino) as z:
        assert not re.search(rb"<f[\s/>]", z.read("xl/worksheets/sheet1.xml"))


def test_modelo_y_sku_conservan_formato_de_texto(export_client):
    tc, _ = export_client
    wb = _libro(_exportar(tc))
    ws = wb["PRODUCTOS"]
    for columna in (1, 2):  # Modelo, Sku
        assert ws.cell(1, columna).value in ("Modelo", "Sku")
        assert ws.cell(2, columna).number_format == "@", "sin formato Texto, 0099 se vuelve 99"
        assert isinstance(ws.cell(2, columna).value, str)
    wb.close()


def test_ci_cl_van_protegidas_y_el_resto_editable(export_client):
    tc, _ = export_client
    wb = _libro(_exportar(tc))
    ws = wb["PRODUCTOS"]
    assert ws.protection.sheet is True
    for columna in range(87, 91):  # CI:CL
        assert ws.cell(2, columna).protection.locked is True
    assert ws.cell(2, 13).protection.locked is False  # Observaciones, editable
    wb.close()


def test_fila_de_encabezados_congelada_y_tabla_con_filtros(export_client):
    tc, _ = export_client
    wb = _libro(_exportar(tc))
    ws = wb["PRODUCTOS"]
    assert ws.freeze_panes == "A2"
    assert "PRODUCTOS_EDICION" in ws.tables
    wb.close()


def test_las_instrucciones_dicen_lo_que_tienen_que_decir(export_client):
    tc, _ = export_client
    wb = _libro(_exportar(tc))
    ws = wb["INSTRUCCIONES"]
    texto = " ".join(
        str(ws.cell(f, c).value or "") for f in range(1, ws.max_row + 1) for c in (1, 2)
    ).lower()
    for concepto in ("encabezado", "modelo", "fórmula", "macro", "vacía", "borrar",
                     "calculado por gtg.bidata", "se ignoran", ".xlsx", "híbrido"):
        assert concepto in texto, f"las instrucciones no mencionan: {concepto}"
    assert "192.168." not in texto and "c:\\" not in texto, "no deben aparecer rutas internas"


def test_el_nombre_del_archivo_sigue_el_formato_acordado(export_client):
    tc, _ = export_client
    r = _exportar(tc)
    disposicion = r.headers["content-disposition"]
    assert re.search(r'filename="GTG_BIDATA_EDICION_\d{8}_\d{6}\.xlsx"', disposicion), disposicion
    assert "\r" not in disposicion and "\n" not in disposicion


def test_la_respuesta_no_se_cachea(export_client):
    tc, _ = export_client
    assert "no-store" in _exportar(tc).headers["cache-control"]


# --------------------------------------------------------------------------
# 2. La firma
# --------------------------------------------------------------------------

def test_la_metadata_va_firmada_y_verifica(export_client):
    tc, ajustes = export_client
    wb = _libro(_exportar(tc))
    manifiesto = export_service.leer_manifiesto(wb["GTG_METADATA"])
    wb.close()

    firma = manifiesto[export_signature.CAMPO_FIRMA]
    assert firma.startswith("v1:")
    assert export_signature.verificar(ajustes.EXPORT_SIGNING_SECRET, manifiesto, firma)


@pytest.mark.parametrize("campo", ["source_hash", "export_id", "total_rows", "rules_version"])
def test_manipular_cualquier_campo_invalida_la_firma(export_client, campo):
    tc, ajustes = export_client
    wb = _libro(_exportar(tc))
    manifiesto = export_service.leer_manifiesto(wb["GTG_METADATA"])
    wb.close()

    firma = manifiesto[export_signature.CAMPO_FIRMA]
    alterado = dict(manifiesto)
    alterado[campo] = "valor-falsificado"
    assert not export_signature.verificar(ajustes.EXPORT_SIGNING_SECRET, alterado, firma)


def test_otro_secreto_no_verifica(export_client):
    tc, ajustes = export_client
    wb = _libro(_exportar(tc))
    manifiesto = export_service.leer_manifiesto(wb["GTG_METADATA"])
    wb.close()
    firma = manifiesto[export_signature.CAMPO_FIRMA]
    assert export_signature.verificar(ajustes.EXPORT_SIGNING_SECRET, manifiesto, firma)
    assert not export_signature.verificar("otro-secreto-cualquiera", manifiesto, firma)


@pytest.mark.parametrize("firma", [None, "", "sin-dos-puntos", "v9:abc", "v1:", "v1:no-es-hex"])
def test_una_firma_ausente_o_mal_formada_es_no_verificada_no_un_error(export_client, firma):
    tc, ajustes = export_client
    wb = _libro(_exportar(tc))
    manifiesto = export_service.leer_manifiesto(wb["GTG_METADATA"])
    wb.close()
    assert export_signature.verificar(ajustes.EXPORT_SIGNING_SECRET, manifiesto, firma) is False


def test_la_metadata_no_expone_rutas_ni_secretos(export_client):
    tc, ajustes = export_client
    wb = _libro(_exportar(tc))
    manifiesto = export_service.leer_manifiesto(wb["GTG_METADATA"])
    wb.close()
    texto = json.dumps(manifiesto, ensure_ascii=False)
    for prohibido in ("192.168.", "C:\\", "\\\\", ".xlsm", ajustes.EXPORT_SIGNING_SECRET, "tail"):
        assert prohibido not in texto, prohibido


def test_el_manifiesto_sobrevive_la_ida_y_vuelta_por_la_hoja(export_client):
    """Una celda vacía vuelve de openpyxl como `None`, no como `""`. Si el
    lector no lo normaliza, la firma NUNCA verifica -- es el fallo que tuvo la
    primera versión con `workspace_id` vacío."""
    tc, ajustes = export_client
    r = _exportar(tc, workspace_id=None)
    wb = _libro(r)
    manifiesto = export_service.leer_manifiesto(wb["GTG_METADATA"])
    wb.close()
    assert manifiesto["workspace_id"] == ""
    assert all(isinstance(v, str) for v in manifiesto.values())
    assert export_signature.verificar(
        ajustes.EXPORT_SIGNING_SECRET, manifiesto, manifiesto[export_signature.CAMPO_FIRMA]
    )


def test_header_fingerprint_no_colisiona_por_concatenacion():
    assert export_signature.header_fingerprint(["ab", "c"]) != export_signature.header_fingerprint(["a", "bc"])


# --------------------------------------------------------------------------
# 3. Selección y límites
# --------------------------------------------------------------------------

def test_exportar_seleccionados_devuelve_exactamente_esos_modelos(export_client):
    tc, _ = export_client
    wb = _libro(_exportar(tc))
    ws = wb["PRODUCTOS"]
    modelos = [ws.cell(f, 1).value for f in range(2, ws.max_row + 1)]
    wb.close()
    elegidos = modelos[:2]

    wb2 = _libro(_exportar(tc, selection_mode="SELECCIONADOS", identificadores=elegidos, filtros={}))
    ws2 = wb2["PRODUCTOS"]
    assert [ws2.cell(f, 1).value for f in range(2, ws2.max_row + 1)] == elegidos
    wb2.close()


def test_un_modelo_inexistente_es_error_explicito_y_no_exporta_los_demas(export_client):
    tc, _ = export_client
    r = _exportar(tc, selection_mode="SELECCIONADOS",
                  identificadores=["NO-EXISTE-JAMAS-1", "NO-EXISTE-JAMAS-2"], filtros={})
    assert r.status_code == 404
    assert "NO-EXISTE-JAMAS-1" in r.text


def test_sin_seleccion_no_se_exporta_nada(export_client):
    tc, _ = export_client
    r = _exportar(tc, selection_mode="SELECCIONADOS", identificadores=[], filtros={})
    assert r.status_code == 400


def test_superar_el_limite_se_rechaza_sin_truncar(export_client, total_productos):
    """El límite se sube por encima del catálogo real a propósito (para poder
    exportarlo entero); esta prueba lo baja por debajo de `total_productos`
    para seguir comprobando que superarlo es un rechazo explícito, nunca un
    archivo con las primeras filas."""
    from app.api.deps import get_settings

    tc, ajustes = export_client
    from app.main import app as fastapi_app

    ajustado = ajustes.model_copy(update={"MAX_BULK_SEARCH_ITEMS": total_productos - 1})
    anterior = fastapi_app.dependency_overrides[get_settings]
    fastapi_app.dependency_overrides[get_settings] = lambda: ajustado
    try:
        r = _exportar(tc, filtros={})
    finally:
        fastapi_app.dependency_overrides[get_settings] = anterior
    assert r.status_code == 400
    assert str(ajustado.MAX_BULK_SEARCH_ITEMS) in r.text
    assert str(total_productos) in r.text


def test_el_limite_de_seleccionados_cuenta_los_identificadores(export_client):
    tc, ajustes = export_client
    de_mas = [f"M-{i}" for i in range(ajustes.MAX_BULK_SEARCH_ITEMS + 1)]
    r = _exportar(tc, selection_mode="SELECCIONADOS", identificadores=de_mas, filtros={})
    assert r.status_code == 400
    assert "límite" in r.text.lower() or "limite" in r.text.lower()


def test_un_filtro_sin_resultados_no_genera_un_archivo_vacio(export_client):
    tc, _ = export_client
    r = _exportar(tc, filtros={"marca": "MARCA-QUE-NO-EXISTE"})
    assert r.status_code == 400


def test_un_modo_de_seleccion_desconocido_se_rechaza(export_client):
    tc, _ = export_client
    r = _exportar(tc, selection_mode="LO_QUE_SEA")
    assert r.status_code == 422


# --------------------------------------------------------------------------
# 4. Registro en SQLite
# --------------------------------------------------------------------------

def test_la_exportacion_queda_registrada_con_sus_filas(export_client):
    tc, ajustes = export_client
    r = _exportar(tc)
    export_id = r.headers["X-GTG-Export-Id"]

    with history_db.session(ajustes.META_DB_PATH) as conn:
        registro = history_db.get_export(conn, export_id)
        filas = history_db.get_export_rows(conn, export_id)

    assert registro["estado"] == "CREATED"
    assert registro["usuario"] == "test-suite"
    assert registro["total_rows"] == len(filas) == int(r.headers["X-GTG-Export-Rows"])
    assert len(registro["source_hash"]) == 64


def test_se_guardan_los_valores_exportados_de_las_columnas_editables(export_client):
    """Sin ellos la comparación de TRES vías es imposible: el valor exportado
    no se puede reconstruir desde una huella ni leer del archivo, porque el
    archivo es justo lo que el usuario editó."""
    tc, ajustes = export_client
    export_id = _exportar(tc).headers["X-GTG-Export-Id"]

    with history_db.session(ajustes.META_DB_PATH) as conn:
        filas = history_db.get_export_rows(conn, export_id)

    valores = json.loads(filas[0]["valores_json"])
    assert valores, "una fila real tiene celdas con contenido"
    assert "modelo" in valores and "sku" in valores
    # Las 4 calculadas NUNCA se guardan: no se comparan jamás.
    for calculada in ("norden", "avance", "vigente", "ftweb"):
        assert calculada not in valores, calculada
    # Solo celdas NO vacías.
    assert all(v.strip() for v in valores.values())


def test_la_huella_de_fila_cambia_si_cambia_un_valor():
    a = {"modelo": "M-1", "descripcion": "UNO"}
    b = {"modelo": "M-1", "descripcion": "DOS"}
    assert export_signature.row_fingerprint(a) != export_signature.row_fingerprint(b)
    assert export_signature.row_fingerprint(a) == export_signature.row_fingerprint(dict(a))


def test_el_listado_de_exportaciones_no_expone_el_hash_completo(export_client):
    tc, _ = export_client
    _exportar(tc)
    r = tc.get("/api/exports")
    assert r.status_code == 200
    datos = r.json()["data"]
    assert len(datos) == 1
    assert len(datos[0]["source_fingerprint"]) == 12
    assert "source_hash" not in datos[0]
    assert "valores_json" not in r.text


def test_el_archivo_no_se_guarda_en_sqlite(export_client):
    """Sección 28: el rastro sí, el archivo no."""
    tc, ajustes = export_client
    _exportar(tc)
    with history_db.session(ajustes.META_DB_PATH) as conn:
        columnas = {c[1] for c in conn.execute("PRAGMA table_info(exports)")}
    assert not columnas & {"contenido", "archivo", "blob", "bytes"}
