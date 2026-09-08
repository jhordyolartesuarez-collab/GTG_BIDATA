"""Verificación estructural del composer Lexical de Copilot.

Extraído verbatim de `backend/scripts/diagnostico_composer_copilot.py`
(Fase 5C, hash autorizado `8e27db1630c81f123ce26c541065e4143bc6f1acbf704c1131fe0a80e84d5298`)
para que `SeleniumCopilotDriver.enviar_prompt` lo reutilice sin reimplementar
la lógica ya validada. El script diagnóstico NO se modificó para importar de
acá -- su hash está bajo autorización explícita del orquestador humano y
cambiarlo exige una re-autorización aparte; por eso este módulo es una copia
textual, no una extracción con el script apuntando acá. Ambas copias deben
mantenerse idénticas a mano si una cambia (riesgo documentado, no resuelto
por este archivo).

Solo lectura y comparación pura: ninguna función de acá hace clic, submit,
ni adjunta nada. `leer_parrafos_composer`/`tres_lecturas_vacias` leen el DOM
vía `execute_script`; `comparar_parrafos_composer`/`clasificar_marcadores_lexical`
son funciones puras, sin navegador.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

#: Únicos code points confirmados como marcador interno de Lexical (evidencia
#: real, validación exploratoria por extensión, 2026-09-07): U+200B (ZERO
#: WIDTH SPACE) y U+200C (ZERO WIDTH NON-JOINER), siempre como sufijo de un
#: span final `aria-hidden="true"` fuera del contenido visible. Nunca se
#: amplía esta lista por sospecha -- solo con su propia evidencia. Escritos
#: como escapes `\u` (nunca el carácter invisible literal en el código
#: fuente) -- a propósito, para que quede auditable por lectura.
MARCADORES_LEXICAL_CONOCIDOS = ("​", "‌")

#: Fase 5C -- códigos de motivo de `comparar_parrafos_composer`.
MOTIVO_PARRAFOS_EXACT_MATCH = "PARRAFOS_EXACT_MATCH"
MOTIVO_PARRAFOS_FALTANTE = "PARRAFO_FALTANTE"
MOTIVO_PARRAFOS_ADICIONAL = "PARRAFO_ADICIONAL"
MOTIVO_PARRAFOS_CONTENT_MISMATCH = "PARRAFO_CONTENT_MISMATCH"
#: Un mismatch cuyo párrafo crudo contiene un carácter de categoría Unicode
#: Cf/Cc que NO está en `MARCADORES_LEXICAL_CONOCIDOS` -- candidato a un
#: marcador interno de Lexical todavía no documentado. Nunca se recorta ni
#: se trata como coincidencia: solo cambia el diagnóstico de "contenido
#: distinto" a "posible marcador nuevo, requiere revisión".
MOTIVO_PARRAFOS_MARCADOR_NO_RECONOCIDO = "MARCADOR_NO_RECONOCIDO"
#: La lectura estructural no se pudo obtener en absoluto (`leer_parrafos_composer`
#: devolvió `None`). Nunca se confunde con "cero párrafos" (lista vacía real).
MOTIVO_PARRAFOS_ESTRUCTURA_NO_LEGIBLE = "ESTRUCTURA_NO_LEGIBLE"

JS_LEER_PARRAFOS = (
    "return Array.from(arguments[0].children).map(function(p){"
    "return {"
    "etiqueta: p.tagName,"
    "texto_crudo: p.textContent,"
    "outer_html: p.outerHTML,"
    "nodos_lexical_text: p.querySelectorAll('[data-lexical-text]').length"
    "};"
    "});"
)
JS_TEXT_CONTENT = "return arguments[0].textContent;"
JS_INNER_TEXT = "return arguments[0].innerText;"


@dataclass
class LecturaClasificada:
    cruda: str
    semantica: str
    marcadores_encontrados: list[dict[str, Any]]


def clasificar_marcadores_lexical(cruda: str) -> LecturaClasificada:
    """Separa fidelidad del contenido del usuario (`semantica`) de estructura
    interna de Lexical (`marcadores_encontrados`). Recorta EXCLUSIVAMENTE un
    sufijo compuesto por `MARCADORES_LEXICAL_CONOCIDOS` -- nunca en medio de
    la cadena, nunca un espacio o salto real escrito por el usuario."""
    semantica = cruda
    marcadores: list[dict[str, Any]] = []
    while semantica and semantica[-1] in MARCADORES_LEXICAL_CONOCIDOS:
        marcadores.append({"code_point": ord(semantica[-1]), "posicion": len(semantica) - 1})
        semantica = semantica[:-1]
    marcadores.reverse()
    return LecturaClasificada(cruda=cruda, semantica=semantica, marcadores_encontrados=marcadores)


def _codigo_punto_invisible_no_reconocido(texto: str) -> Optional[int]:
    """Punto de código (o `None`) del primer carácter Cf/Cc en `texto` que NO
    está en `MARCADORES_LEXICAL_CONOCIDOS`. Nunca se usa para recortar nada
    -- solo para distinguir un posible marcador no documentado de un
    mismatch de contenido real."""
    import unicodedata
    for caracter in texto:
        if caracter not in MARCADORES_LEXICAL_CONOCIDOS and unicodedata.category(caracter) in ("Cf", "Cc"):
            return ord(caracter)
    return None


@dataclass
class ComparacionParrafos:
    coincide: bool
    motivo: str
    lineas_esperadas: list[str]
    parrafos_observados_crudos: Optional[list[str]]
    parrafos_observados_semanticos: Optional[list[str]]
    indice_primera_diferencia: Optional[int]
    codigo_punto_no_reconocido: Optional[int] = None


def comparar_parrafos_composer(
    lineas_esperadas: list[str], parrafos_observados_crudos: Optional[list[str]],
) -> ComparacionParrafos:
    """Compara el prompt (`texto.split("\\n")`) contra los párrafos REALES
    del composer -- 1:1 por índice, nunca contra una cadena aplanada."""
    if parrafos_observados_crudos is None:
        return ComparacionParrafos(
            coincide=False, motivo=MOTIVO_PARRAFOS_ESTRUCTURA_NO_LEGIBLE, lineas_esperadas=lineas_esperadas,
            parrafos_observados_crudos=None, parrafos_observados_semanticos=None, indice_primera_diferencia=None,
        )
    semanticos = [clasificar_marcadores_lexical(p).semantica for p in parrafos_observados_crudos]
    if len(semanticos) < len(lineas_esperadas):
        return ComparacionParrafos(
            coincide=False, motivo=MOTIVO_PARRAFOS_FALTANTE, lineas_esperadas=lineas_esperadas,
            parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
            indice_primera_diferencia=len(semanticos),
        )
    if len(semanticos) > len(lineas_esperadas):
        return ComparacionParrafos(
            coincide=False, motivo=MOTIVO_PARRAFOS_ADICIONAL, lineas_esperadas=lineas_esperadas,
            parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
            indice_primera_diferencia=len(lineas_esperadas),
        )
    for indice, (esperada, observada) in enumerate(zip(lineas_esperadas, semanticos)):
        if esperada != observada:
            codigo_no_reconocido = _codigo_punto_invisible_no_reconocido(parrafos_observados_crudos[indice])
            motivo = (
                MOTIVO_PARRAFOS_MARCADOR_NO_RECONOCIDO if codigo_no_reconocido is not None
                else MOTIVO_PARRAFOS_CONTENT_MISMATCH
            )
            return ComparacionParrafos(
                coincide=False, motivo=motivo, lineas_esperadas=lineas_esperadas,
                parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
                indice_primera_diferencia=indice, codigo_punto_no_reconocido=codigo_no_reconocido,
            )
    return ComparacionParrafos(
        coincide=True, motivo=MOTIVO_PARRAFOS_EXACT_MATCH, lineas_esperadas=lineas_esperadas,
        parrafos_observados_crudos=parrafos_observados_crudos, parrafos_observados_semanticos=semanticos,
        indice_primera_diferencia=None,
    )


@dataclass
class ParrafoLeido:
    indice: int
    etiqueta: str
    texto_crudo: str
    texto_semantico: str
    nodos_lexical_text: int
    html_parrafo: str
    marcadores_encontrados: list[dict[str, Any]]


def leer_parrafos_composer(driver, elemento) -> Optional[list["ParrafoLeido"]]:
    """Lectura estructural de solo lectura: un `ParrafoLeido` por cada hijo
    de bloque real del composer, en el mismo orden del DOM -- nunca aplana a
    un string. Devuelve `None` (nunca lanza) si `execute_script` falla o si
    el DOM devuelve `null`/`undefined`."""
    try:
        crudos = driver.execute_script(JS_LEER_PARRAFOS, elemento)
    except Exception:
        return None
    if crudos is None:
        return None
    parrafos: list[ParrafoLeido] = []
    for indice, crudo in enumerate(crudos):
        texto_crudo = crudo.get("texto_crudo") or ""
        clasificado = clasificar_marcadores_lexical(texto_crudo)
        parrafos.append(ParrafoLeido(
            indice=indice,
            etiqueta=crudo.get("etiqueta") or "",
            texto_crudo=texto_crudo,
            texto_semantico=clasificado.semantica,
            nodos_lexical_text=crudo.get("nodos_lexical_text") or 0,
            html_parrafo=crudo.get("outer_html") or "",
            marcadores_encontrados=clasificado.marcadores_encontrados,
        ))
    return parrafos


def tres_lecturas_vacias(driver, elemento) -> tuple[bool, dict[str, str]]:
    """Vacío solo si las TRES lecturas semánticas quedan vacías -- nunca solo
    `.text` (un `<br>` o un párrafo vacío puede dejar `textContent`/
    `innerText` con contenido invisible)."""
    canonica = elemento.text or ""
    text_content = driver.execute_script(JS_TEXT_CONTENT, elemento) or ""
    inner_text = driver.execute_script(JS_INNER_TEXT, elemento) or ""
    vacio = not canonica.strip() and not text_content.strip() and not inner_text.strip()
    return vacio, {"selenium_text": canonica, "text_content": text_content, "inner_text": inner_text}
