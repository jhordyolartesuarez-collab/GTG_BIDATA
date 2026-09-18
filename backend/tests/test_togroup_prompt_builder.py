"""Equivalencia entre `app/services/togroup_prompt_builder.py` (portado, se
usa en el camino de ejecución normal) y el archivo real e intacto
`Desktop/GENERADOR_PAQUETES_FICHAS/generar_paquetes.py` (fase 2B.1).

El import dinámico del archivo real ocurre SOLO en este test -- nunca en
`app/services/`. Si el archivo real no está presente en esta máquina, las
pruebas de equivalencia se saltan (no todas las máquinas de desarrollo tienen
el Desktop del usuario), pero las pruebas de comportamiento del módulo
portado siempre corren.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.services import togroup_prompt_builder as builder

_RUTA_REAL = Path(r"C:\Users\Intel\Desktop\GENERADOR_PAQUETES_FICHAS\generar_paquetes.py")

_PLANTILLA = 'Modelo: "modelo"\nDescripcion: "descripcion"\nSpecs:\n"especificaciones"\n'

_CASOS = [
    ("MOD1", "Descripcion simple", ["Spec A", "Spec B"]),
    ("MOD2", "Descripcion sin comillas ni barras", ["Spec normal"]),
    ("MOD3", "", []),
    ("mod4", "Descripcion en minusculas", ["  espacio al borde  ", "", "otra"]),
]


def _cargar_modulo_real():
    if not _RUTA_REAL.is_file():
        pytest.skip(f"No está disponible el archivo real en esta máquina: {_RUTA_REAL}")
    spec = importlib.util.spec_from_file_location("generar_paquetes_real_test_only", _RUTA_REAL)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.parametrize("modelo,descripcion,specs", _CASOS)
def test_crear_prompt_equivalente_al_original(modelo, descripcion, specs):
    real = _cargar_modulo_real()
    esperado = real.crear_prompt(_PLANTILLA, modelo, descripcion, specs)
    obtenido = builder.crear_prompt(_PLANTILLA, modelo, descripcion, specs)
    assert obtenido == esperado


def test_crear_prompt_con_comillas_en_descripcion_diferencia_deliberada():
    """Único punto donde el port se aparta a propósito del original
    (2026-09-18, incidente real con JDPL3606: `ALICATE CORTE DIAGONAL 6"
    160MM`). El script real de Desktop valida la descripción escrita contra
    la descripción SIN escapar, así que SIEMPRE falla si esta trae comillas
    o backslashes -- aunque el prompt haya quedado bien armado. El port
    valida contra la versión escapada (la que realmente se insertó) y por
    eso, únicamente en este caso, no falla."""
    real = _cargar_modulo_real()
    descripcion = 'Descripcion con "comillas"'
    with pytest.raises(ValueError):
        real.crear_prompt(_PLANTILLA, "MOD1", descripcion, [])
    resultado = builder.crear_prompt(_PLANTILLA, "MOD1", descripcion, [])
    assert 'Descripcion con \\"comillas\\"' in resultado


def test_escapar_entre_comillas_equivalente():
    real = _cargar_modulo_real()
    for valor in ['simple', 'con "comillas"', "con \\barra", None, 123]:
        assert builder.escapar_entre_comillas(valor) == real.escapar_entre_comillas(valor)


def test_validar_plantilla_equivalente_ok():
    real = _cargar_modulo_real()
    real.validar_plantilla(_PLANTILLA)
    builder.validar_plantilla(_PLANTILLA)  # no lanza


def test_validar_plantilla_equivalente_falla_igual():
    real = _cargar_modulo_real()
    incompleta = 'Modelo: "modelo"\n'
    with pytest.raises(ValueError):
        real.validar_plantilla(incompleta)
    with pytest.raises(ValueError):
        builder.validar_plantilla(incompleta)


# --- Comportamiento propio (corre siempre, sin depender del archivo real) --

def test_crear_prompt_reemplaza_marcadores():
    resultado = builder.crear_prompt(_PLANTILLA, "MOD1", "Desc", ["Spec A", "Spec B"])
    assert '"MOD1"' in resultado
    assert '"Desc"' in resultado
    assert "Spec A\nSpec B" in resultado
    assert '"modelo"' not in resultado


def test_crear_prompt_rechaza_si_modelo_no_quedo_escrito():
    with pytest.raises(ValueError):
        builder.crear_prompt("Plantilla sin marcadores", "MOD1", "Desc", [])


def test_validar_plantilla_rechaza_marcador_faltante():
    with pytest.raises(ValueError):
        builder.validar_plantilla('Solo "modelo" y "descripcion"')
