"""Particion matematica de los tres modos de ACTUALIZAR DATA -- seccion 9 del
encargo (fase 2026-08-27).

Lo que hay que demostrar, sobre el analisis REAL (no sobre conteos):

    CAMBIOS_Y_NORMALIZACIONES = SOLO_CAMBIOS_SUSTANTIVOS union SOLO_NORMALIZACIONES
    SOLO_CAMBIOS_SUSTANTIVOS  interseccion SOLO_NORMALIZACIONES = vacio

La igualdad se comprueba por IDENTIDAD DE CELDA (clave de producto, Modelo,
SKU, fila, campo, valor anterior, valor propuesto y clasificacion), no
comparando cardinales: dos conjuntos distintos pueden tener el mismo tamano.

El analisis es de solo lectura sobre XLSM y ZK productivos; no escribe nada.
"""
from __future__ import annotations

import pytest

from app.services import actualizar_data_service
from app.services import update_data_plan_service as plan_service


def _identidad(celda: dict) -> tuple:
    """Identidad completa de una celda candidata. Incluye Modelo y SKU ademas
    de la clave y la fila: si dos modos difirieran en cualquiera de estos
    campos, no serian la misma celda."""
    return (
        celda["clave"],
        celda["modelo"],
        celda["sku"],
        celda["excel_row"],
        celda["campo"],
        celda["valor_actual"],
        celda["valor_propuesto"],
        celda["clasificacion"],
    )


@pytest.fixture(scope="module")
def analisis(settings):
    """Una sola pasada de analisis para las tres comprobaciones: cuesta ~7 s
    contra las fuentes productivas y no cambia entre pruebas."""
    return actualizar_data_service.analizar(settings)


@pytest.fixture(scope="module")
def conjuntos(analisis):
    return {
        modo: {_identidad(c) for c in plan_service.celdas_candidatas(analisis, modo)}
        for modo in plan_service.MODOS
    }


def test_las_clasificaciones_de_los_dos_modos_son_disjuntas():
    """Antes que el dato: la particion es una propiedad de la DEFINICION.
    Si estos dos conjuntos se solaparan, ninguna cifra podria arreglarlo."""
    assert not (
        plan_service.CLASIFICACIONES_SUSTANTIVAS & plan_service.CLASIFICACIONES_NORMALIZACION
    )
    assert (
        plan_service.clasificaciones_del_modo("CAMBIOS_Y_NORMALIZACIONES")
        == plan_service.CLASIFICACIONES_SUSTANTIVAS | plan_service.CLASIFICACIONES_NORMALIZACION
    )


def test_interseccion_vacia_por_referencia_de_celda(conjuntos):
    comun = conjuntos["SOLO_CAMBIOS_SUSTANTIVOS"] & conjuntos["SOLO_NORMALIZACIONES"]
    assert not comun, f"{len(comun)} celdas aparecen en los dos modos: {sorted(comun)[:5]}"


def test_el_combinado_es_la_union_exacta(conjuntos):
    union = conjuntos["SOLO_CAMBIOS_SUSTANTIVOS"] | conjuntos["SOLO_NORMALIZACIONES"]
    combinado = conjuntos["CAMBIOS_Y_NORMALIZACIONES"]
    assert combinado - union == set(), "el combinado trae celdas que no estan en ningun modo simple"
    assert union - combinado == set(), "el combinado pierde celdas de los modos simples"
    assert combinado == union


def test_el_combinado_no_tiene_duplicados(analisis):
    """Ninguna celda puede aparecer dos veces en el modo combinado: seria un
    producto contado (y escrito) dos veces."""
    celdas = plan_service.celdas_candidatas(analisis, "CAMBIOS_Y_NORMALIZACIONES")
    identidades = [_identidad(c) for c in celdas]
    assert len(identidades) == len(set(identidades))
    # Y ninguna celda fisica (fila, campo) repetida, aunque cambiara el valor.
    fisicas = [(c["excel_row"], c["campo"]) for c in celdas]
    assert len(fisicas) == len(set(fisicas)), "hay dos propuestas para la misma celda fisica"


def test_ninguna_normalizacion_entra_en_el_modo_sustantivo(analisis):
    celdas = plan_service.celdas_candidatas(analisis, "SOLO_CAMBIOS_SUSTANTIVOS")
    intrusas = [c for c in celdas if c["clasificacion"] in plan_service.CLASIFICACIONES_NORMALIZACION]
    assert not intrusas, f"{len(intrusas)} normalizaciones en el modo sustantivo"


def test_ningun_cambio_sustantivo_entra_en_el_modo_normalizacion(analisis):
    celdas = plan_service.celdas_candidatas(analisis, "SOLO_NORMALIZACIONES")
    intrusas = [c for c in celdas if c["clasificacion"] in plan_service.CLASIFICACIONES_SUSTANTIVAS]
    assert not intrusas, f"{len(intrusas)} cambios sustantivos en el modo normalizacion"


def test_los_cardinales_suman(conjuntos):
    """Consecuencia de la particion, no su demostracion: se comprueba DESPUES
    de la igualdad por identidad, nunca en su lugar."""
    assert (
        len(conjuntos["SOLO_CAMBIOS_SUSTANTIVOS"]) + len(conjuntos["SOLO_NORMALIZACIONES"])
        == len(conjuntos["CAMBIOS_Y_NORMALIZACIONES"])
    )


def test_modo_desconocido_es_error_de_dominio():
    from app.services.actualizar_data_service import ActualizarDataError

    with pytest.raises(ActualizarDataError, match="Modo de plan desconocido"):
        plan_service.clasificaciones_del_modo("MODO_INVENTADO")
