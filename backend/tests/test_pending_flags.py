"""Catálogo de filtros de pendientes (fase 2026-08-25).

La garantía que persiguen estas pruebas no es "el filtro devuelve algo": es
que **la cifra de una tarjeta del dashboard y el total del listado al pulsarla
son el mismo número**, porque salen de la misma definición. Ese era el defecto
de origen -- las siete filas de "Pendientes por sección" navegaban al listado
completo, sin filtrar, así que ni siquiera podían compararse.
"""
from __future__ import annotations

import pytest

from app.models.product import CampoValorItem, CaracItem, Product
from app.services import pending_flags
from app.services.avance_service import calcular_avance_propuesto


# --- Integridad del catálogo ------------------------------------------------

def test_los_ids_del_catalogo_son_unicos():
    ids = [f.id for f in pending_flags.CATALOGO]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(pending_flags.IDS)
    assert tuple(ids) == pending_flags.IDS_ORDENADOS


def test_cada_alias_apunta_a_un_id_real_y_no_encadena():
    for alias, canonico in pending_flags.ALIAS.items():
        assert alias in pending_flags.IDS
        assert canonico in pending_flags.IDS
        assert canonico not in pending_flags.ALIAS, "un alias no puede apuntar a otro alias"


def test_toda_bandera_del_catalogo_tiene_etiqueta_y_definicion():
    for f in pending_flags.CATALOGO:
        assert f.etiqueta.strip()
        assert f.tooltip.strip(), f"{f.id} sin definición: la interfaz escribiría la suya"
        assert f.severidad in {"error", "advertencia", "estado"}
        assert f.grupo in {"seccion", "campo_valor", "estado"}


def test_campo_editor_solo_en_lo_que_se_corrige_a_mano():
    """"Llévame a corregirlo" (docs/MASCOTA.md): cada pendiente que se corrige
    tecleando apunta a un input real del editor; lo calculado y los estados, a nada."""
    import re

    for f in pending_flags.CATALOGO:
        if f.grupo == "estado" or f.id == "avance_pendiente":
            assert f.campo_editor is None, f.id
        else:
            assert f.campo_editor and re.fullmatch(
                r"aplicacion|recomendaciones|observaciones|(campo|carac|valorpunto)[0-9]+", f.campo_editor
            ), f.id


def test_ningun_subtipo_de_campo_valor_vuelve_a_pendientes_por_seccion():
    """Guarda de la unificación del 2026-08-13.

    Aquella fase retiró "Sin especificaciones", "Con huecos intermedios" y
    "Total errores" del dashboard porque contaban dos veces el mismo producto
    junto a "Errores Campo/Valor". Esta fase añade esos mismos conceptos como
    FILTROS, que es legítimo -- pero si alguno se marcara `grupo="seccion"`
    reaparecería como fila del dashboard y el doble conteo volvería.
    """
    de_seccion = {f.id for f in pending_flags.CATALOGO if f.grupo == "seccion"}
    assert de_seccion == {
        "aplicacion", "recomendaciones", "observaciones",
        "accesorios", "medidas", "peso", "empaque", "avance_pendiente",
    }
    for prohibido in ("sin_especificaciones", "especificaciones", "campo_sin_valor",
                      "valor_sin_campo", "hueco_intermedio", "con_errores", "incompleto"):
        assert prohibido not in de_seccion, prohibido


def test_validar_ids_senala_los_desconocidos_y_acepta_los_del_catalogo():
    assert pending_flags.validar_ids([]) == []
    assert pending_flags.validar_ids(list(pending_flags.IDS)) == []
    assert pending_flags.validar_ids(["medidas", "no_existe", "otro"]) == ["no_existe", "otro"]


# --- Evaluación -------------------------------------------------------------

def _producto(**campos) -> Product:
    """Producto mínimo con las 31 parejas y las 6 Carac vacías, salvo lo que
    se pase. Las cabeceras reales no importan aquí: la regla mira contenido."""
    base = dict(
        excel_row=2, modelo="M-1", sku="S-1",
        especificaciones=[
            CampoValorItem(numero=n, campo_header=f"Campo{n}", valor_header=f"Valor{n}")
            for n in range(1, 32)
        ],
        caracteristicas=[
            CaracItem(numero=n, carac_header=f"Carac{n}",
                      valor_header=(f"Valor.{n}" if n <= 5 else None))
            for n in range(1, 7)
        ],
    )
    base.update(campos)
    return Product(**base)


def _evaluar(product: Product) -> frozenset[str]:
    return pending_flags.evaluar(product, calcular_avance_propuesto(product))


def test_producto_vacio_marca_todos_los_pendientes_de_seccion():
    banderas = _evaluar(_producto())
    for esperado in ("aplicacion", "recomendaciones", "observaciones",
                     "accesorios", "medidas", "peso", "empaque",
                     "sin_especificaciones", "especificaciones",
                     "con_errores", "incompleto"):
        assert esperado in banderas, esperado
    assert "completo" not in banderas


def test_producto_completo_no_marca_ningun_pendiente_de_seccion():
    p = _producto(aplicacion="A", recomendaciones="R", observaciones="O")
    p.especificaciones[0].campo = "Color"
    p.especificaciones[0].valor = "Rojo"
    for numero, valor in ((1, "acc"), (2, "10x10"), (3, "2kg"), (4, "caja")):
        p.caracteristicas[numero - 1].carac = "x"
        p.caracteristicas[numero - 1].valor = valor

    banderas = _evaluar(p)
    for ausente in ("aplicacion", "recomendaciones", "observaciones",
                    "accesorios", "medidas", "peso", "empaque",
                    "sin_especificaciones", "con_errores", "incompleto"):
        assert ausente not in banderas, ausente
    assert "completo" in banderas


@pytest.mark.parametrize("campo,valor,bandera", [
    ("campo", "Color", "campo_sin_valor"),
    ("valor", "Rojo", "valor_sin_campo"),
])
def test_pareja_a_medias_marca_su_codigo(campo, valor, bandera):
    p = _producto(aplicacion="A", recomendaciones="R", observaciones="O")
    setattr(p.especificaciones[0], campo, valor)
    assert bandera in _evaluar(p)


def test_hueco_intermedio_se_distingue_de_una_pareja_a_medias():
    p = _producto()
    p.especificaciones[0].campo, p.especificaciones[0].valor = "A", "1"
    p.especificaciones[2].campo, p.especificaciones[2].valor = "C", "3"
    banderas = _evaluar(p)
    assert "hueco_intermedio" in banderas
    assert "campo_sin_valor" not in banderas
    assert "valor_sin_campo" not in banderas


def test_los_sinonimos_valen_siempre_lo_mismo_que_su_canonico():
    """`incompleto`/`con_errores` y `especificaciones`/`sin_especificaciones`
    son el MISMO predicado con dos nombres: nunca pueden diferir, porque el
    alias se copia del canónico en vez de evaluarse por su cuenta."""
    for producto in (_producto(), _producto(aplicacion="A", recomendaciones="R", observaciones="O")):
        banderas = _evaluar(producto)
        for alias, canonico in pending_flags.ALIAS.items():
            assert (alias in banderas) == (canonico in banderas), alias


def test_vigente_y_ft_web_se_leen_de_la_columna_almacenada():
    """Desde la migración del 2026-08-25 CK y CL SON el valor calculado, así
    que el filtro los lee de ahí -- que es lo mismo que ya hacían los enlaces
    `?vigente_actual=` / `?ft_web_actual=` del dashboard."""
    assert "vigente" in _evaluar(_producto(vigente_actual="VIGENTE"))
    assert "descontinuado" in _evaluar(_producto(vigente_actual=" descontinuado "))
    assert "ft_web_no" in _evaluar(_producto(ft_web_actual="NO"))
    assert "ft_web_no" not in _evaluar(_producto(ft_web_actual="SI"))
    sin_dato = _evaluar(_producto())
    assert "vigente" not in sin_dato and "descontinuado" not in sin_dato


def test_avance_pendiente_compara_el_almacenado_con_el_propuesto():
    p = _producto(aplicacion="A", recomendaciones="R", observaciones="O")
    propuesto = calcular_avance_propuesto(p).avance_propuesto

    p.avance_actual = propuesto
    assert "avance_pendiente" not in _evaluar(p)

    p.avance_actual = "cualquier otra cosa"
    assert "avance_pendiente" in _evaluar(p)


def test_con_advertencias_sale_de_carac_valor_no_de_campo_valor():
    """Los seis códigos Campo/Valor son todos BLOQUEANTES, así que una
    advertencia solo puede venir de una pareja Carac/Valor a medias."""
    p = _producto(aplicacion="A", recomendaciones="R", observaciones="O")
    p.especificaciones[0].campo, p.especificaciones[0].valor = "A", "1"
    for numero in (1, 2, 3, 4):
        p.caracteristicas[numero - 1].carac = "x"
        p.caracteristicas[numero - 1].valor = "y"
    assert "con_advertencias" not in _evaluar(p)

    p.caracteristicas[4].carac = "Carac5 con contenido"  # Valor.5 vacío
    assert "con_advertencias" in _evaluar(p)


def test_evaluar_no_toca_el_producto_ni_depende_del_orden():
    p = _producto(aplicacion="A")
    antes = p.model_dump()
    primera = _evaluar(p)
    segunda = _evaluar(p)
    assert primera == segunda
    assert p.model_dump() == antes, "evaluar debe ser de solo lectura"
