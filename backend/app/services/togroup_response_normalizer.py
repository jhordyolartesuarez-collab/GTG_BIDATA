"""Red de seguridad sobre la respuesta cruda de Copilot, ANTES de que la vea
`togroup_prompt_parser.py` (que sigue siendo puro y estructural, sin NLP:
estas funciones no le agregan heurísticas, solo corrigen desajustes de
formato ya conocidos y documentados entre lo que Copilot realmente escribe y
lo que ese parser exige).

`normalizar_encabezado_razonamiento` (fase 2B.1): dentro de
`.fai-CopilotMessage__content` hay dos hijos -- `div.scc-ChainOfThought
.scc-BebopChainOfThought` (bloque de razonamiento colapsable) y un `div` sin
clase distintiva con la respuesta real. `MENSAJE_COPILOT_RESPUESTA_FINAL`
(`copilot_selectors.py`) ya excluye el primero al capturar `crudo`, así que
en un envío nuevo la línea de razonamiento no debería llegar nunca hasta acá.
Esta función es la red de seguridad pedida explícitamente para el caso en
que el DOM cambie y esa separación deje de ser posible: retira ÚNICAMENTE
`^Razonamiento completado en N (paso|pasos)$` al INICIO del texto, como
línea completa, como máximo una vez. Nunca toca el resto del contenido.

`normalizar_etiquetas_sin_salto_de_linea` (fase 2B.3): evidencia real del
2026-09-03 (THFB4301, plantillas v2 y v3) -- Copilot a veces escribe las seis
etiquetas de la ficha corridas dentro del mismo párrafo ("...UTGT11246
APLICACION:Indicado para..."), sin ningún salto de línea entre el contenido
de una y el nombre de la siguiente. `togroup_prompt_parser` exige que cada
etiqueta esté al INICIO de su línea (`^ETIQUETA:`), así que esa etiqueta
nunca se reconoce y la respuesta queda `INVALIDA` con "Falta(n)
etiqueta(s)" aunque Copilot sí haya escrito el contenido completo. Esta
función inserta un salto de línea inmediatamente antes de cualquiera de las
seis etiquetas exactas (`togroup_prompt_parser.ETIQUETAS`) que aparezca
pegada a texto previo -- nunca antes de otra palabra, nunca si ya está al
inicio de su línea (idempotente).
"""
from __future__ import annotations

import re

from app.services.togroup_prompt_parser import ETIQUETA_DESCRIPCION, ETIQUETAS, ETIQUETAS_OTRAS_MARCAS

#: Ancla al INICIO absoluto del texto (`match()`, no `search()`) y exige que
#: la línea termine ahí mismo (salto de línea o fin de cadena) -- nunca
#: retira la frase si tiene texto extra en la misma línea (ej. "...en 1
#: paso." con punto final, o seguida de otra palabra).
#: Segunda variante real (TCBNLI38136, 2026-10-16): "Razonado para 1s" /
#: "Razonado para 1 min 3s" (duración en vez de número de pasos).
_RE_ENCABEZADO_RAZONAMIENTO = re.compile(
    r"^(?:Razonamiento completado en \d+ (?:paso|pasos)"
    r"|Razonado para (?:\d+ ?(?:h|min|m|s)\b ?)+)[ \t]*(\r?\n|\Z)",
)


def normalizar_encabezado_razonamiento(texto: str) -> tuple[str, bool]:
    """Devuelve `(texto_normalizado, se_aplico)`. `se_aplico` es True solo si
    la línea exacta apareció al inicio y se retiró -- nunca se dispara para
    frases parecidas ("Razonamiento completado", sin "en N paso(s)"; "Pasos
    de razonamiento completados"; la frase en medio del texto, no al inicio)."""
    if texto is None:
        return texto, False
    match = _RE_ENCABEZADO_RAZONAMIENTO.match(texto)
    if not match:
        return texto, False
    return texto[match.end():], True


#: Ancla a una etiqueta exacta (con límite de palabra antes, para no matchear
#: dentro de otra palabra) que NO esté ya precedida por un salto de línea.
#: `(?<!\n)` es un lookbehind de ancho fijo (1 char): en la posición 0 del
#: texto siempre "pasa" (no hay `\n` antes porque no hay nada antes), por eso
#: `normalizar_etiquetas_sin_salto_de_linea` descarta explícitamente los
#: matches que no tienen más que espacios en blanco antes -- esos ya están
#: efectivamente al inicio y no hace falta ni corresponde insertarles un
#: salto.
#: Incluye DESCRIPCION (opcional): pegada tras EMPAQUE quedaba dentro de su
#: contenido ("EMPAQUE: Etiqueta DESCRIPCION: ...", THT18803, 2026-11-06).
_RE_ETIQUETA_PEGADA = re.compile(r"(?<!\n)\b(?:" + "|".join((*ETIQUETAS, ETIQUETA_DESCRIPCION)) + r"):")
_RE_ETIQUETA_PEGADA_OTRAS_MARCAS = re.compile(
    r"(?<!\n)\b(?:" + "|".join((*ETIQUETAS, ETIQUETA_DESCRIPCION, *ETIQUETAS_OTRAS_MARCAS)) + r"):"
)


def normalizar_etiquetas_sin_salto_de_linea(texto: str, *, otras_marcas: bool = False) -> tuple[str, bool]:
    """Devuelve `(texto_normalizado, se_aplico)`. Inserta un `\\n` antes de
    cada etiqueta exacta de `togroup_prompt_parser.ETIQUETAS` que aparezca
    pegada a texto previo no vacío. Nunca toca etiquetas ya al inicio de su
    línea (idempotente); nunca inventa ni reordena contenido."""
    if texto is None:
        return texto, False

    aplico = False

    def _con_salto(match: re.Match[str]) -> str:
        nonlocal aplico
        if texto[:match.start()].strip() == "":
            return match.group(0)
        aplico = True
        return "\n" + match.group(0)

    patron = _RE_ETIQUETA_PEGADA_OTRAS_MARCAS if otras_marcas else _RE_ETIQUETA_PEGADA
    normalizado = patron.sub(_con_salto, texto)
    return normalizado, aplico
