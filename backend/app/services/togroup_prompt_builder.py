"""Funciones puras de construcción del prompt determinístico (fase 2B.1).

Trasladadas literalmente desde `Desktop/GENERADOR_PAQUETES_FICHAS/generar_paquetes.py`
(`escapar_entre_comillas`, `validar_plantilla`, `crear_prompt`, y los dos
helpers triviales `texto`/`clave` de los que dependen) -- ese archivo se
conserva INTACTO en Desktop y ya no se importa dinámicamente en el camino de
ejecución normal del backend (antes: `importlib` + `GENERADOR_PAQUETES_DIR`
en `togroup_pipeline_service._cargar_generar_paquetes`). Este pipeline es
permanente, no un experimento -- una dependencia en tiempo de ejecución sobre
un archivo suelto en el Desktop del usuario (fuera de control de versiones,
editable a mano) no debe decidir si el backend arranca o no.

Los cuerpos se copiaron tal cual, con UNA diferencia deliberada (2026-09-18):
`crear_prompt` valida contra el modelo/descripción ESCAPADOS (no los
originales), porque el original de Desktop compara contra el texto sin
escapar y por eso rechaza -- siempre, aunque el prompt esté bien armado --
cualquier modelo/descripción con comillas o backslash. `backend/tests/
test_togroup_prompt_builder.py` prueba equivalencia byte a byte contra el
archivo real de Desktop salvo en esa validación (import dinámico SOLO
dentro del test, nunca en este módulo ni en el resto del backend).
"""
from __future__ import annotations

from typing import Iterable, Optional


def texto(valor: Optional[object]) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def clave(valor: Optional[object]) -> str:
    return texto(valor).upper()


def escapar_entre_comillas(valor: Optional[object]) -> str:
    return texto(valor).replace("\\", "\\\\").replace('"', '\\"')


def validar_plantilla(plantilla: str) -> None:
    marcadores = ('"modelo"', '"descripcion"', '"especificaciones"')
    faltantes = [m for m in marcadores if m not in plantilla]
    if faltantes:
        raise ValueError(
            "La plantilla PROMPT para fichas.txt no contiene los marcadores originales: "
            + ", ".join(faltantes)
            + ". Es posible que la plantilla haya sido sobrescrita con datos de un producto. "
              "Restaure los tres textos exactos entre comillas antes de ejecutar."
        )


def crear_prompt(
    plantilla: str, modelo: str, descripcion: str, especificaciones: Iterable[object],
) -> str:
    # Siempre parte de la plantilla original validada y crea una cadena nueva.
    resultado = str(plantilla)
    bloque_specs = "\n".join(str(x).strip() for x in especificaciones if str(x).strip())
    modelo_escapado = escapar_entre_comillas(modelo)
    descripcion_escapada = escapar_entre_comillas(descripcion)
    resultado = resultado.replace('"modelo"', f'"{modelo_escapado}"')
    resultado = resultado.replace('"descripcion"', f'"{descripcion_escapada}"')
    resultado = resultado.replace('"especificaciones"', bloque_specs)

    # Validación cruzada para evitar prompts copiados de otro producto. Se
    # compara contra la versión ESCAPADA (la que realmente quedó insertada):
    # un modelo/descripción con " o \ nunca aparece literal en `resultado`.
    if clave(modelo_escapado) not in clave(resultado):
        raise ValueError(f"El modelo {modelo} no quedo escrito dentro del prompt")
    if descripcion_escapada and clave(descripcion_escapada) not in clave(resultado):
        raise ValueError(f"La descripcion de {modelo} no quedo escrita dentro del prompt")
    if bloque_specs and clave(bloque_specs.splitlines()[0]) not in clave(resultado):
        raise ValueError(f"Las especificaciones de {modelo} no quedaron dentro del prompt")
    return resultado
