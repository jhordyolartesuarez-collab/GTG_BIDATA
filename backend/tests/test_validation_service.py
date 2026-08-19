"""Categorías D y E del plan de pruebas: Campo/Valor y Carac/Valor. 100% en
memoria (fixture make_product), no tocan ningún Excel."""
from __future__ import annotations

import pytest

from tests.conftest import set_pair

from app.services.validation_service import validar_campo_valor, validar_carac_valor, validar_producto


# --- D. Campo/Valor -----------------------------------------------------

def test_pareja_completa(make_product):
    p = make_product()
    set_pair(p.especificaciones, 1, "Voltaje", "220V")
    issues, completos = validar_campo_valor(p)
    assert completos == 1
    assert not any(i.severidad == "ERROR" for i in issues)


def test_pareja_vacia_es_valida(make_product):
    p = make_product()
    set_pair(p.especificaciones, 5, None, None)
    issues, completos = validar_campo_valor(p)
    assert not any(i.numero_pareja == 5 for i in issues)


def test_campo_sin_valor(make_product):
    p = make_product()
    set_pair(p.especificaciones, 4, "Potencia", None)
    issues, _ = validar_campo_valor(p)
    assert any(i.codigo == "FIELD_WITHOUT_VALUE" and i.numero_pareja == 4 for i in issues)


def test_valor_sin_campo(make_product):
    p = make_product()
    set_pair(p.especificaciones, 3, None, "220V")
    issues, _ = validar_campo_valor(p)
    assert any(i.codigo == "VALUE_WITHOUT_FIELD" and i.numero_pareja == 3 for i in issues)


def test_sin_especificaciones(make_product):
    p = make_product()
    result = validar_producto(p)
    assert result.valido_para_subir is False
    assert any(i.codigo == "NO_TECHNICAL_SPECIFICATIONS" for i in result.issues)


def test_hueco_intermedio(make_product):
    """CAMBIO DE REGLA (2026-08-13, decisión del usuario): el hueco intermedio
    pasó de ADVERTENCIA no bloqueante (`INTERMEDIATE_SPECIFICATION_GAP`) a
    ERROR bloqueante (`INTERMEDIATE_PAIR_GAP`), y se señala la pareja VACÍA
    (la 2) en vez de la completa que venía detrás (la 3): el problema está en
    el hueco, no en el dato que lo sigue. La prueba no se debilitó -- afirma
    la regla nueva, que es más estricta que la anterior."""
    p = make_product()
    set_pair(p.especificaciones, 1, "Voltaje", "220V")
    # pareja 2 queda vacía (hueco) y la 3 vuelve a estar completa
    set_pair(p.especificaciones, 3, "Color", "Rojo")
    issues, completos = validar_campo_valor(p)
    assert completos == 2
    gaps = [i for i in issues if i.codigo == "INTERMEDIATE_PAIR_GAP"]
    assert [i.numero_pareja for i in gaps] == [2]
    assert gaps[0].bloqueante is True
    assert gaps[0].severidad == "ERROR"


def test_31_parejas_completas(make_product):
    p = make_product()
    for n in range(1, 32):
        set_pair(p.especificaciones, n, f"Campo{n}real", f"Valor{n}real")
    issues, completos = validar_campo_valor(p)
    assert completos == 31
    assert not any(i.severidad == "ERROR" for i in issues)


def test_resultado_bloqueante(make_product):
    p = make_product()
    set_pair(p.especificaciones, 1, "Campo", None)
    result = validar_producto(p)
    assert result.valido_para_subir is False
    assert result.total_errores >= 1


def test_pareja_incompleta_no_se_reporta_ademas_como_hueco(make_product):
    """Una pareja con error (Campo sin Valor) NO es un hueco: tiene contenido.
    Se reporta una sola incidencia, la que describe el problema real, sin
    duplicarla como discontinuidad."""
    p = make_product()
    set_pair(p.especificaciones, 1, "Voltaje", "220V")   # completa
    set_pair(p.especificaciones, 2, "SoloCampo", None)     # error, con contenido
    set_pair(p.especificaciones, 3, "Color", "Rojo")         # completa
    issues, completos = validar_campo_valor(p)
    assert completos == 2
    assert not any(i.codigo == "INTERMEDIATE_PAIR_GAP" for i in issues)
    assert [i.codigo for i in issues if i.bloqueante] == ["FIELD_WITHOUT_VALUE"]


# --- E. Carac/Valor ------------------------------------------------------

def test_carac_valores_completos_sin_issues(make_product):
    p = make_product()
    for item in p.caracteristicas:
        if item.valor_header:
            item.carac, item.valor = "Etiqueta", "Contenido"
    assert validar_carac_valor(p) == []


def test_accesorios_vacios(make_product):
    p = make_product()
    p.caracteristicas[0].carac, p.caracteristicas[0].valor = "Accesorio", None
    issues = validar_carac_valor(p)
    assert any(i.codigo == "CARAC_WITHOUT_VALUE" and i.numero_pareja == 1 for i in issues)


def test_medidas_vacias(make_product):
    p = make_product()
    p.caracteristicas[1].carac, p.caracteristicas[1].valor = "Medida", None
    issues = validar_carac_valor(p)
    assert any(i.codigo == "CARAC_WITHOUT_VALUE" and i.numero_pareja == 2 for i in issues)


def test_peso_vacio(make_product):
    p = make_product()
    p.caracteristicas[2].carac, p.caracteristicas[2].valor = "Peso", None
    issues = validar_carac_valor(p)
    assert any(i.codigo == "CARAC_WITHOUT_VALUE" and i.numero_pareja == 3 for i in issues)


def test_empaque_vacio(make_product):
    p = make_product()
    p.caracteristicas[3].carac, p.caracteristicas[3].valor = "Empaque", None
    issues = validar_carac_valor(p)
    assert any(i.codigo == "CARAC_WITHOUT_VALUE" and i.numero_pareja == 4 for i in issues)


def test_carac_con_texto_no_estandar_no_genera_error(make_product):
    """Regla confirmada: no se exige texto literal 'Accesorio/Medida/Peso/Empaque'."""
    p = make_product()
    p.caracteristicas[0].carac = "Accesorios incluidos (texto distinto al esperado)"
    p.caracteristicas[0].valor = "listado de accesorios"
    issues = validar_carac_valor(p)
    assert not any(i.numero_pareja == 1 for i in issues)


def test_carac6_sin_valor_punto_no_se_evalua(make_product):
    """Carac6 no tiene Valor.6 (confirmado en auditoría): no debe generar issues."""
    p = make_product()
    p.caracteristicas[5].carac = "Cualquier cosa"
    issues = validar_carac_valor(p)
    assert not any(i.numero_pareja == 6 for i in issues)


# ===========================================================================
# Regla Campo/Valor unificada (fase 2026-08-13). Fuente ÚNICA de verdad: la
# consumen dashboard, listado, editar, detalle y auditoría previa.
# ===========================================================================


def _con_parejas(make_product, parejas: dict[int, tuple]):
    """`parejas` = {numero: (campo, valor)}; el resto quedan vacías."""
    p = make_product()
    for item in p.especificaciones:
        item.campo = None
        item.valor = None
    for numero, (campo, valor) in parejas.items():
        set_pair(p.especificaciones, numero, campo, valor)
    return p


@pytest.mark.parametrize(
    "descripcion, parejas, espera_error, codigo_esperado",
    [
        # --- casos VÁLIDOS -------------------------------------------------
        ("N y O completas, resto vacio", {1: ("Voltaje", "220V")}, False, None),
        ("parejas 1-2-3 consecutivas completas",
         {1: ("A", "1"), 2: ("B", "2"), 3: ("C", "3")}, False, None),
        # --- casos INVÁLIDOS -----------------------------------------------
        # Con una sola celda de la pareja 1 rellena, el código preciso es el
        # genérico -- no se emite además un REQUIRED_FIRST_*, que duplicaría
        # la incidencia sobre la misma celda.
        ("N vacia y O llena", {1: (None, "220V")}, True, "VALUE_WITHOUT_FIELD"),
        ("N llena y O vacia", {1: ("Voltaje", None)}, True, "FIELD_WITHOUT_VALUE"),
        ("pareja 1 vacia y pareja 2 completa", {2: ("B", "2")}, True, "REQUIRED_FIRST_FIELD_MISSING"),
        ("1 completa, 2 vacia, 3 completa",
         {1: ("A", "1"), 3: ("C", "3")}, True, "INTERMEDIATE_PAIR_GAP"),
        ("1 completa, Campo2 lleno y Valor2 vacio",
         {1: ("A", "1"), 2: ("B", None)}, True, "FIELD_WITHOUT_VALUE"),
        ("1 completa, Campo2 vacio y Valor2 lleno",
         {1: ("A", "1"), 2: (None, "2")}, True, "VALUE_WITHOUT_FIELD"),
    ],
)
def test_regla_campo_valor_parametrizada(make_product, descripcion, parejas, espera_error, codigo_esperado):
    p = _con_parejas(make_product, parejas)
    issues, _completos = validar_campo_valor(p)
    bloqueantes = [i for i in issues if i.bloqueante]
    assert bool(bloqueantes) is espera_error, f"{descripcion}: {[i.codigo for i in issues]}"
    if codigo_esperado:
        assert any(i.codigo == codigo_esperado for i in bloqueantes), (
            f"{descripcion}: se esperaba {codigo_esperado}, llegaron {[i.codigo for i in bloqueantes]}"
        )


@pytest.mark.parametrize("vacio", [None, "", "   ", "\t", "\n", " \t\n ", "\r\n"])
def test_normalizacion_de_vacios(make_product, vacio):
    """None, cadena vacía, espacios, tabs y saltos de línea cuentan como
    vacío. Una fórmula cuyo valor cacheado es "" llega aquí ya como cadena
    vacía (el libro se lee con data_only=True), así que queda cubierta por el
    mismo caso."""
    p = _con_parejas(make_product, {1: ("Voltaje", vacio)})
    issues, completos = validar_campo_valor(p)
    assert completos == 0
    assert any(i.codigo == "FIELD_WITHOUT_VALUE" and i.numero_pareja == 1 for i in issues)


def test_producto_con_varias_incidencias_cuenta_una_sola_vez(make_product):
    """El indicador general cuenta PRODUCTOS; el detalle, incidencias."""
    p = _con_parejas(make_product, {1: ("A", None), 3: (None, "3"), 5: ("E", None)})
    resultado = validar_producto(p)
    assert resultado.tiene_error_campo_valor is True   # UN producto
    assert resultado.is_valid is False
    assert resultado.cantidad_incidencias >= 3          # varias incidencias
    assert len(resultado.motivos) == resultado.cantidad_incidencias


def test_detalle_conserva_todas_las_incidencias(make_product):
    p = _con_parejas(make_product, {1: ("A", "1"), 3: ("C", None), 5: (None, "5")})
    resultado = validar_producto(p)
    numeros = {i.numero_pareja for i in resultado.issues if i.bloqueante}
    assert {3, 5}.issubset(numeros)          # ambas incidencias reales presentes
    assert "FIELD_WITHOUT_VALUE" in resultado.tipos_error
    assert "VALUE_WITHOUT_FIELD" in resultado.tipos_error


def test_columnas_afectadas_se_reportan(make_product):
    p = _con_parejas(make_product, {1: ("A", "1"), 7: ("G", None)})
    issues, _ = validar_campo_valor(p)
    fallo = next(i for i in issues if i.codigo == "FIELD_WITHOUT_VALUE")
    assert fallo.numero_pareja == 7
    assert fallo.columna_campo == "Campo7"
    assert fallo.columna_valor == "Valor7"


def test_limite_n_bw_las_31_parejas_se_validan(make_product):
    """La pareja 31 (BV/BW) se valida igual que la primera: el recorrido llega
    hasta el final del rango N:BW, sin cortarse antes."""
    parejas = {n: (f"C{n}", f"V{n}") for n in range(1, 31)}
    parejas[31] = ("C31", None)
    p = _con_parejas(make_product, parejas)
    issues, completos = validar_campo_valor(p)
    assert completos == 30
    assert any(i.codigo == "FIELD_WITHOUT_VALUE" and i.numero_pareja == 31 for i in issues)


def test_producto_totalmente_vacio_solo_reporta_sin_especificaciones(make_product):
    """Sin ninguna celda con contenido, el único reproche es que no hay
    especificaciones -- no se emiten además 31 huecos ni los REQUIRED_FIRST_*,
    que solo confundirían."""
    p = _con_parejas(make_product, {})
    issues, completos = validar_campo_valor(p)
    assert completos == 0
    assert [i.codigo for i in issues] == ["NO_TECHNICAL_SPECIFICATIONS"]


def test_parejas_vacias_despues_de_la_ultima_usada_son_validas(make_product):
    """Caso normalísimo: se usan las 3 primeras y las 28 restantes quedan
    vacías. Eso NO es un hueco."""
    p = _con_parejas(make_product, {1: ("A", "1"), 2: ("B", "2"), 3: ("C", "3")})
    issues, completos = validar_campo_valor(p)
    assert completos == 3
    assert [i for i in issues if i.bloqueante] == []
