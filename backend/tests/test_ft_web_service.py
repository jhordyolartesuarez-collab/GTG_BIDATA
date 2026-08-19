"""Categoría H del plan de pruebas: FT. WEB. 100% en memoria."""
from __future__ import annotations

from app.services.ft_web_service import calcular_ft_web_propuesto


def test_autopartes_completo(make_product):
    p = make_product(l_negocio="AUTOPARTES")
    r = calcular_ft_web_propuesto(p, avance_propuesto="")
    assert r.ft_web_propuesto == "SI"


def test_autopartes_incompleto(make_product):
    p = make_product(l_negocio="AUTOPARTES")
    r = calcular_ft_web_propuesto(p, avance_propuesto="Falta aplicación.")
    assert r.ft_web_propuesto == "NO"


def test_maquinaria_completa(make_product):
    p = make_product(l_negocio="MAQUINARIA")
    r = calcular_ft_web_propuesto(p, avance_propuesto="")
    assert r.ft_web_propuesto == "SI"


def test_maquinaria_incompleta(make_product):
    p = make_product(l_negocio="MAQUINARIA")
    r = calcular_ft_web_propuesto(p, avance_propuesto="Faltan medidas.")
    assert r.ft_web_propuesto == "NO"


def test_repuestos_incompleto_pero_ft_web_si(make_product):
    p = make_product(l_negocio="REPUESTOS")
    r = calcular_ft_web_propuesto(p, avance_propuesto="Faltan medidas. Falta peso.")
    assert r.ft_web_propuesto == "SI"


def test_merchandising_siempre_si(make_product):
    p = make_product(l_negocio="MERCHANDISING")
    r = calcular_ft_web_propuesto(p, avance_propuesto="Falta empaque.")
    assert r.ft_web_propuesto == "SI"


def test_otros_siempre_si(make_product):
    p = make_product(l_negocio="OTROS")
    r = calcular_ft_web_propuesto(p, avance_propuesto="Falta empaque.")
    assert r.ft_web_propuesto == "SI"


def test_linea_de_negocio_inesperada(make_product):
    p = make_product(l_negocio="LINEA-QUE-NO-EXISTE")
    r = calcular_ft_web_propuesto(p, avance_propuesto="")
    assert r.ft_web_propuesto == ""
    assert r.advertencias


def test_descontinuado_mantiene_regla_actual(make_product):
    """Decisión confirmada por el usuario: NO se agrega una condición basada
    en VIGENTE aunque el producto esté DESCONTINUADO -- la función ni siquiera
    recibe VIGENTE como parámetro, por diseño."""
    p = make_product(l_negocio="MERCHANDISING", vigente_actual="DESCONTINUADO")
    r = calcular_ft_web_propuesto(p, avance_propuesto="")
    assert r.ft_web_propuesto == "SI"


def test_coincide_actual_vs_propuesto(make_product):
    p = make_product(l_negocio="AUTOPARTES", ft_web_actual="SI")
    r = calcular_ft_web_propuesto(p, avance_propuesto="")
    assert r.coincide is True


def test_no_coincide_actual_vs_propuesto(make_product):
    p = make_product(l_negocio="AUTOPARTES", ft_web_actual="SI")
    r = calcular_ft_web_propuesto(p, avance_propuesto="Falta aplicación.")
    assert r.coincide is False
