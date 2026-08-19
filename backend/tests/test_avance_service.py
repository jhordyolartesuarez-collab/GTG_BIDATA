"""Categoría G del plan de pruebas: AVANCE. 100% en memoria."""
from __future__ import annotations

from tests.conftest import set_pair

from app.services.avance_service import calcular_avance_propuesto


def test_producto_completo(make_product):
    p = make_product()
    for n in range(1, 32):
        set_pair(p.especificaciones, n, f"C{n}", f"V{n}")
    for item in p.caracteristicas:
        if item.valor_header:
            item.valor = "algo"
    av = calcular_avance_propuesto(p)
    assert av.avance_propuesto == ""
    assert av.mensajes_propuestos == []


def test_falta_aplicacion(make_product):
    p = make_product(aplicacion=None)
    av = calcular_avance_propuesto(p)
    assert "Falta aplicación." in av.mensajes_propuestos


def test_falta_recomendaciones(make_product):
    p = make_product(recomendaciones="   ")
    av = calcular_avance_propuesto(p)
    assert "Faltan recomendaciones." in av.mensajes_propuestos


def test_falta_observaciones(make_product):
    p = make_product(observaciones=None)
    av = calcular_avance_propuesto(p)
    assert "Faltan observaciones." in av.mensajes_propuestos


def test_falta_accesorios(make_product):
    p = make_product()
    av = calcular_avance_propuesto(p)  # caracteristicas por defecto no tienen valor
    assert "Faltan accesorios." in av.mensajes_propuestos


def test_falta_medidas(make_product):
    p = make_product()
    av = calcular_avance_propuesto(p)
    assert "Faltan medidas." in av.mensajes_propuestos


def test_falta_peso(make_product):
    p = make_product()
    av = calcular_avance_propuesto(p)
    assert "Falta peso." in av.mensajes_propuestos


def test_falta_empaque(make_product):
    p = make_product()
    av = calcular_avance_propuesto(p)
    assert "Falta empaque." in av.mensajes_propuestos


def test_varios_faltantes_a_la_vez(make_product):
    p = make_product(aplicacion=None, recomendaciones=None)
    av = calcular_avance_propuesto(p)
    assert "Falta aplicación." in av.mensajes_propuestos
    assert "Faltan recomendaciones." in av.mensajes_propuestos


def test_campo_sin_valor_genera_mensaje(make_product):
    p = make_product()
    set_pair(p.especificaciones, 5, "Diametro", None)
    av = calcular_avance_propuesto(p)
    assert any("Campo5" in m and "Valor5" in m for m in av.mensajes_propuestos)


def test_valor_sin_campo_genera_mensaje(make_product):
    p = make_product()
    set_pair(p.especificaciones, 7, None, "220V")
    av = calcular_avance_propuesto(p)
    assert any("Valor7" in m and "Campo7" in m for m in av.mensajes_propuestos)


def test_diferencia_entre_actual_y_propuesto(make_product):
    """Caso real de la auditoría: AVANCE actual vacío pero con un error Campo/Valor
    que la fórmula de Excel no detecta (solo revisa el primer par)."""
    p = make_product(avance_actual=None)
    set_pair(p.especificaciones, 1, "Voltaje", "220V")   # al menos una pareja completa
    set_pair(p.especificaciones, 4, "Potencia", None)     # error en el par 4, invisible para la formula actual
    for item in p.caracteristicas:                          # sin pendientes de accesorios/medidas/peso/empaque
        if item.valor_header:
            item.valor = "algo"
    av = calcular_avance_propuesto(p)
    assert av.coincide_con_actual is False
    # Con la regla nueva (2026-08-13) este producto tiene además dos huecos
    # bloqueantes: las parejas 2 y 3 están vacías entre la 1 y la 4 usadas.
    assert {i.codigo for i in av.errores_bloqueantes} == {"FIELD_WITHOUT_VALUE", "INTERMEDIATE_PAIR_GAP"}
    assert [i.numero_pareja for i in av.errores_bloqueantes if i.codigo == "FIELD_WITHOUT_VALUE"] == [4]
    # LO IMPORTANTE: el TEXTO de AVANCE (columna CJ, que sí se escribe en el
    # Excel al editar) no cambió -- los códigos nuevos no generan mensaje.
    assert av.avance_propuesto == 'Campo4 contiene "Potencia", pero Valor4 está vacío.'


def test_avance_no_incluye_regla_de_vigente(make_product):
    """AVANCE no debe depender de VIGENTE (responsabilidad separada)."""
    p = make_product(vigente_actual="DESCONTINUADO")
    for n in range(1, 32):
        set_pair(p.especificaciones, n, f"C{n}", f"V{n}")
    for item in p.caracteristicas:
        if item.valor_header:
            item.valor = "algo"
    av = calcular_avance_propuesto(p)
    assert av.avance_propuesto == ""  # DESCONTINUADO no afecta el resultado
