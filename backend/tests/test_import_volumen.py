"""Volumen y coste de la reimportación XLSX (fase 2026-08-26).

Mide con productos REALES en solo lectura, cada tamaño en su propia base
auxiliar aislada. Además de comprobar los límites, deja las cifras en
`reports/importacion_volumen.json` para que el informe no las invente.

Qué se mide y qué NO
-------------------
Aquí se mide lo que ocurre en el servidor: generar el archivo, validarlo,
parsearlo, compararlo y el pico de memoria del análisis. El **render** es del
navegador y se mide en Playwright (`frontend/e2e/export-import.spec.ts`), no
aquí -- una cifra de render inventada en Python no significaría nada.

Los umbrales son generosos a propósito
--------------------------------------
Son un detector de regresiones de ORDEN DE MAGNITUD (algo que pasa de segundos
a minutos), no una prueba de rendimiento. Ajustarlos al milisegundo los haría
fallar en cualquier máquina distinta y acabarían desactivados.
"""
from __future__ import annotations

import io
import json
import time
import tracemalloc
from pathlib import Path

import openpyxl
import pytest

from app.services import import_service, tsv_parser_service, xlsx_import_guard
from app.services.excel_reader import get_bd_productos_cache

TAMANOS = [1, 10, 100, 500]

#: Techos por tamaño (segundos). Ver la nota de arriba: detectan catástrofes.
TECHO_EXPORTACION = {1: 5.0, 10: 5.0, 100: 10.0, 500: 30.0}
TECHO_ANALISIS = {1: 5.0, 10: 5.0, 100: 15.0, 500: 45.0}


def _modelos(settings, cantidad: int) -> list[str]:
    cache = get_bd_productos_cache(settings)
    header = cache.column_map.headers[cache.column_map.col("modelo") - 1]
    modelos: list[str] = []
    for fila in cache.rows:
        valor = fila.values.get(header)
        if valor is not None and str(valor).strip():
            modelos.append(str(valor))
        if len(modelos) == cantidad:
            break
    assert len(modelos) == cantidad, "el libro real no tiene suficientes productos para esta prueba"
    return modelos


def _editar_una_de_cada_diez(contenido: bytes) -> bytes:
    """Edita ~10% de las filas: un archivo real no vuelve con todo cambiado."""
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    ws = wb["PRODUCTOS"]
    columna = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)].index("Observaciones") + 1
    for fila in range(2, ws.max_row + 1, 10):
        celda = ws.cell(fila, columna)
        celda.value = f"EDITADO EN LA PRUEBA DE VOLUMEN {fila}"
        celda.data_type = "s"
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def test_volumen_1_10_100_y_500_productos(export_client, settings):
    tc, export_settings = export_client
    medidas = []
    # Los Modelos se resuelven ANTES de medir: la primera consulta carga las
    # 7.622 filas del libro en caché y son ~5 s que no son de la exportación.
    # Medirlos dentro haría que el primer tamaño pareciera el más caro.
    seleccion = {cantidad: _modelos(settings, cantidad) for cantidad in TAMANOS}

    for cantidad in TAMANOS:
        inicio = time.perf_counter()
        respuesta = tc.post(
            "/api/exports/products/xlsx",
            json={"selection_mode": "SELECCIONADOS", "identificadores": seleccion[cantidad]},
        )
        exportacion_s = time.perf_counter() - inicio
        assert respuesta.status_code == 200, respuesta.text
        contenido = respuesta.content
        assert int(respuesta.headers["x-gtg-export-rows"]) == cantidad

        editado = _editar_una_de_cada_diez(contenido)

        inicio = time.perf_counter()
        xlsx_import_guard.validar(editado)
        validacion_s = time.perf_counter() - inicio

        inicio = time.perf_counter()
        encabezados, filas, _vacias, _manifiesto = import_service._leer_libro(editado, 500)
        lectura_s = time.perf_counter() - inicio

        inicio = time.perf_counter()
        tsv_parser_service.parse_matriz(export_settings, encabezados, [c for _, c in filas])
        parseo_s = time.perf_counter() - inicio

        tracemalloc.start()
        inicio = time.perf_counter()
        analisis = import_service.analizar(export_settings, editado, usuario="test-suite")
        analisis_s = time.perf_counter() - inicio
        _actual, pico = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        assert analisis.resumen.filas_leidas == cantidad
        assert analisis.manifiesto.contexto == "EXPORTACION_VERIFICADA"
        # ~10% de las filas editadas, una celda cada una.
        assert analisis.resumen.celdas_a_aplicar == len(range(2, cantidad + 2, 10))
        assert exportacion_s < TECHO_EXPORTACION[cantidad], f"exportar {cantidad} tardó {exportacion_s:.1f}s"
        assert analisis_s < TECHO_ANALISIS[cantidad], f"analizar {cantidad} tardó {analisis_s:.1f}s"

        medidas.append({
            "productos": cantidad,
            "xlsx_kb": round(len(contenido) / 1024, 1),
            "xlsx_editado_kb": round(len(editado) / 1024, 1),
            "respuesta_json_kb": round(len(analisis.model_dump_json()) / 1024, 1),
            "exportacion_s": round(exportacion_s, 3),
            "validacion_s": round(validacion_s, 3),
            "lectura_s": round(lectura_s, 3),
            "parseo_s": round(parseo_s, 3),
            "analisis_completo_s": round(analisis_s, 3),
            "memoria_pico_mb": round(pico / (1024 * 1024), 1),
            "celdas_comparadas": analisis.resumen.celdas_comparadas,
            "celdas_a_aplicar": analisis.resumen.celdas_a_aplicar,
        })

    destino = Path(__file__).resolve().parents[2] / "reports" / "importacion_volumen.json"
    destino.parent.mkdir(exist_ok=True)
    destino.write_text(json.dumps(medidas, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + json.dumps(medidas, ensure_ascii=False, indent=2))


def test_pasar_el_limite_se_rechaza_y_no_se_analiza_nada(export_client, settings):
    """El límite es un RECHAZO, no un recorte: una fila de más no puede
    colarse como 'las primeras N'."""
    tc, export_settings = export_client
    limite_rechazo = export_settings.MAX_BULK_SEARCH_ITEMS + 1
    modelos = _modelos(settings, 1)
    respuesta = tc.post(
        "/api/exports/products/xlsx", json={"selection_mode": "SELECCIONADOS", "identificadores": modelos}
    )
    encabezados = [
        c.value
        for c in next(openpyxl.load_workbook(io.BytesIO(respuesta.content), read_only=True)["PRODUCTOS"].iter_rows(max_row=1))
    ]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "PRODUCTOS"
    for indice, header in enumerate(encabezados, start=1):
        ws.cell(1, indice).value = header
    for numero in range(limite_rechazo):
        ws.cell(numero + 2, 1).value = f"VOLUMEN-{numero}"
        ws.cell(numero + 2, 2).value = f"SKU-VOLUMEN-{numero}"
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()

    with pytest.raises(xlsx_import_guard.ImportRejected) as exc:
        import_service.analizar(export_settings, buffer.getvalue(), usuario="test-suite")
    assert exc.value.motivo == "DEMASIADOS_PRODUCTOS"
    assert str(export_settings.MAX_BULK_SEARCH_ITEMS) in exc.value.mensaje
