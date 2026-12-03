"""Parser PURO de la respuesta futura de Copilot (fase 2A).

Sin NLP, sin heurísticas de similitud de texto: reconoce únicamente marcas
estructurales exactas (`AUDITORIA:` al inicio, o las seis etiquetas exactas
del contrato en `togroup_prompt_templates.py`, más `DESCRIPCION:`, séptima y
OPCIONAL -- ver `ETIQUETA_DESCRIPCION`). No interpreta el CONTENIDO
de ninguna sección -- eso es responsabilidad de la plantilla (instruir a
Copilot) y, más adelante, de una revisión humana; este módulo solo decide
si la ESTRUCTURA de la respuesta es válida y, si lo es, en qué categoría.

No se usa todavía (el bridge de Copilot no existe en esta fase) -- se deja
listo y probado para cuando exista una respuesta real que parsear.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Optional

ETIQUETAS: tuple[str, ...] = (
    "ESPECIFICACIONES", "APLICACION", "RECOMENDACION", "OBSERVACION", "ACCESORIOS", "EMPAQUE",
)

#: Corrección de Descripción tras una auditoría (fase 2026-09-28): a
#: diferencia de las seis de arriba, NUNCA obligatoria -- Copilot solo la
#: incluye cuando la Descripción original quedó invalidada por la decisión
#: del usuario (ver la plantilla). Reconocida por el mismo regex de línea
#: que las demás, pero excluida de las validaciones de "falta(n) etiqueta(s)".
ETIQUETA_DESCRIPCION = "DESCRIPCION"

#: Solo en las fichas de otras marcas (2026-12-03): ahí no hay Excel de TOGroup y la IA
#: separa peso y medida de la nota. También opcionales, y pueden venir vacías.
ETIQUETAS_OTRAS_MARCAS: tuple[str, ...] = ("MEDIDA", "PESO")


def _re_linea_etiqueta(otras_marcas: bool) -> re.Pattern[str]:
    extra = ETIQUETAS_OTRAS_MARCAS if otras_marcas else ()
    return re.compile(r"^(" + "|".join((*ETIQUETAS, ETIQUETA_DESCRIPCION, *extra)) + r"):(.*)$")


_MARCADOR_AUDITORIA = "AUDITORIA:"

#: Fase 2B.1, corrección 6: dos formas de Markdown ESTRUCTURAL inequívocas
#: (nunca aparecerían en texto técnico legítimo) -- encabezado y fila
#: separadora de tabla. Límite deliberado (`ponytail:` documentado en el
#: docstring del módulo): NO se rechazan guiones/asteriscos sueltos dentro
#: del contenido (medidas reales como "12/14/16/18/20 mm" o un rango con
#: "-" son legítimos); inventar esa heurística arriesga falsos positivos
#: sobre texto técnico real. Si algún día hace falta más, subir de acá.
_RE_MARKDOWN_ENCABEZADO = re.compile(r"^#{1,6}\s")
_RE_MARKDOWN_TABLA = re.compile(r"^\|?[\s:|-]+\|[\s:|-]*$")


@dataclass(frozen=True)
class ResultadoAuditoria:
    tipo: Literal["AUDITORIA"] = "AUDITORIA"
    pregunta: str = ""


@dataclass(frozen=True)
class ResultadoFicha:
    tipo: Literal["FICHA"] = "FICHA"
    especificaciones: str = ""
    aplicacion: str = ""
    recomendacion: str = ""
    observacion: str = ""
    accesorios: str = ""
    empaque: str = ""
    #: `None` = Copilot no la incluyó (Descripción original sigue valiendo).
    descripcion: Optional[str] = None
    #: Solo otras marcas; `None` = la IA no las encontró (nunca se inventan).
    medida: Optional[str] = None
    peso: Optional[str] = None


@dataclass(frozen=True)
class ResultadoInvalido:
    tipo: Literal["INVALIDA"] = "INVALIDA"
    motivo: str = ""


ResultadoParseo = ResultadoAuditoria | ResultadoFicha | ResultadoInvalido


def _contiene_alguna_etiqueta(texto: str, otras_marcas: bool) -> bool:
    patron = _re_linea_etiqueta(otras_marcas)
    return any(patron.match(linea.strip()) for linea in texto.splitlines())


def parsear_respuesta_copilot(texto_crudo: str, *, otras_marcas: bool = False) -> ResultadoParseo:
    texto = (texto_crudo or "").strip()
    if not texto:
        return ResultadoInvalido(motivo="Contenido vacío no permitido.")

    if "```" in texto:
        return ResultadoInvalido(motivo="Contiene bloques de código (```), formato no permitido.")

    if texto.startswith(_MARCADOR_AUDITORIA):
        resto = texto[len(_MARCADOR_AUDITORIA):].strip()
        if _contiene_alguna_etiqueta(texto, otras_marcas):
            return ResultadoInvalido(motivo="Mezcla AUDITORIA con etiquetas de ficha.")
        if not resto:
            return ResultadoInvalido(motivo="AUDITORIA sin pregunta.")
        return ResultadoAuditoria(pregunta=resto)

    return _parsear_ficha(texto, otras_marcas)


def _parsear_ficha(texto: str, otras_marcas: bool) -> ResultadoParseo:
    patron = _re_linea_etiqueta(otras_marcas)
    lineas = texto.splitlines()
    secciones: dict[str, list[str]] = {}
    conteo: dict[str, int] = {}
    actual: Optional[str] = None

    for linea in lineas:
        limpia = linea.strip()
        m = patron.match(limpia)
        if m:
            tag, resto = m.group(1), m.group(2).strip()
            conteo[tag] = conteo.get(tag, 0) + 1
            secciones.setdefault(tag, [])
            actual = tag
            if resto:
                secciones[tag].append(resto)
            continue
        if actual is None:
            if limpia:
                return ResultadoInvalido(motivo="Texto extra antes de la primera etiqueta reconocida.")
            continue
        if limpia:
            if _RE_MARKDOWN_ENCABEZADO.match(limpia):
                return ResultadoInvalido(motivo=f"Contiene un encabezado Markdown, formato no permitido: {limpia!r}.")
            if _RE_MARKDOWN_TABLA.match(limpia):
                return ResultadoInvalido(motivo=f"Contiene una fila de tabla Markdown, formato no permitido: {limpia!r}.")
            secciones[actual].append(limpia)

    if not conteo:
        return ResultadoInvalido(motivo="No se reconoce ni AUDITORIA ni las seis etiquetas de ficha.")

    duplicadas = [t for t, n in conteo.items() if n > 1]
    if duplicadas:
        return ResultadoInvalido(motivo=f"Etiqueta(s) duplicada(s): {', '.join(sorted(duplicadas))}.")

    faltantes = [t for t in ETIQUETAS if t not in conteo]
    if faltantes:
        return ResultadoInvalido(motivo=f"Falta(n) etiqueta(s): {', '.join(faltantes)}.")

    contenidos = {tag: "\n".join(lineas_tag).strip() for tag, lineas_tag in secciones.items()}
    vacias = [tag for tag, contenido in contenidos.items() if not contenido and tag not in ETIQUETAS_OTRAS_MARCAS]
    if vacias:
        return ResultadoInvalido(
            motivo=f"Etiqueta(s) sin contenido (usar 'NO APLICA' si no corresponde): {', '.join(sorted(vacias))}."
        )

    return ResultadoFicha(
        especificaciones=contenidos["ESPECIFICACIONES"],
        aplicacion=contenidos["APLICACION"],
        recomendacion=contenidos["RECOMENDACION"],
        observacion=contenidos["OBSERVACION"],
        accesorios=contenidos["ACCESORIOS"],
        empaque=contenidos["EMPAQUE"],
        descripcion=_sin_comillas(contenidos.get(ETIQUETA_DESCRIPCION)),
        medida=_dato(contenidos.get("MEDIDA")),
        peso=_dato(contenidos.get("PESO")),
    )


def _dato(texto: Optional[str]) -> Optional[str]:
    """Un dato real, o `None` si la IA dijo que no lo encontró."""
    limpio = (texto or "").strip().rstrip(".").strip()
    return limpio if limpio and limpio.upper() not in {"NO APLICA", "NO ESPECIFICADO", "N/A", "-"} else None


def _sin_comillas(texto: Optional[str]) -> Optional[str]:
    """Copilot suele citar la Descripción ("SET DE ..."); las comillas no son parte de ella."""
    if texto and len(texto) >= 2 and texto[0] == texto[-1] == '"':
        return texto[1:-1].strip()
    return texto
