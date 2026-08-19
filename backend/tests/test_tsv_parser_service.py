"""Categoría E (Etapa 3): parser TSV. No escribe nada."""
from __future__ import annotations

from app.services.tsv_parser_service import parse_tsv


def test_encabezados_validos(settings):
    texto = "Modelo\tSku\r\nABC123\t1000"
    result = parse_tsv(settings, texto)
    assert "Modelo" in result.encabezados_reconocidos
    assert "Sku" in result.encabezados_reconocidos
    assert result.cantidad_filas == 1
    assert result.filas[0]["modelo"] == "ABC123"
    assert result.filas[0]["sku"] == "1000"


def test_columnas_reordenadas(settings):
    texto = "Sku\tModelo\n1000\tABC123"
    result = parse_tsv(settings, texto)
    assert result.filas[0]["modelo"] == "ABC123"
    assert result.filas[0]["sku"] == "1000"


def test_celdas_vacias(settings):
    texto = "Modelo\tSku\tMarca\nABC123\t1000\t"
    result = parse_tsv(settings, texto)
    assert result.filas[0]["marca"] is None


def test_encabezado_desconocido(settings):
    texto = "Modelo\tColumnaQueNoExiste\nABC123\tvalor"
    result = parse_tsv(settings, texto)
    assert "ColumnaQueNoExiste" in result.encabezados_desconocidos


def test_encabezado_duplicado(settings):
    texto = "Modelo\tModelo\tSku\nABC\tDEF\t1000"
    result = parse_tsv(settings, texto)
    assert "Modelo" in result.encabezados_duplicados


def test_columnas_calculadas_ci_cl_recibidas(settings):
    texto = "Modelo\tSku\tNº ORDEN\tAVANCE\tVIGENTE\tFT. WEB\nABC\t1000\t99\tpendiente\tVIGENTE\tSI"
    result = parse_tsv(settings, texto)
    assert set(result.columnas_calculadas_recibidas) == {"Nº ORDEN", "AVANCE", "VIGENTE", "FT. WEB"}


def test_caracteres_utf8(settings):
    texto = "Modelo\tSku\tDescripción Corta\nABC\t1000\tAmoladora Ángulo Recto Ñandú"
    result = parse_tsv(settings, texto)
    assert result.filas[0]["descripcion"] == "Amoladora Ángulo Recto Ñandú"


def test_varias_filas(settings):
    texto = "Modelo\tSku\nA\t1\nB\t2\nC\t3"
    result = parse_tsv(settings, texto)
    assert result.cantidad_filas == 3


def test_filas_completamente_vacias_se_descartan(settings):
    texto = "Modelo\tSku\nA\t1\n\t\nB\t2"
    result = parse_tsv(settings, texto)
    assert result.cantidad_filas == 2
    assert result.filas_vacias == 1


def test_encabezados_criticos_faltantes(settings):
    texto = "Marca\tDescripción Corta\nSAFARI\tProducto de prueba"
    result = parse_tsv(settings, texto)
    assert "Modelo" in result.encabezados_criticos_faltantes
    assert "Sku" in result.encabezados_criticos_faltantes


def test_texto_vacio(settings):
    result = parse_tsv(settings, "")
    assert result.cantidad_filas == 0
    assert result.errores_estructura != []
