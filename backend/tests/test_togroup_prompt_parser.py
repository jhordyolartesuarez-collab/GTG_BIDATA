"""Parser puro de la respuesta futura de Copilot (fase 2A). Sin NLP: solo
marcas estructurales exactas. No se usa todavía en producción (el bridge de
Copilot no existe) -- se deja probado para cuando haya una respuesta real."""
from __future__ import annotations

from app.services.togroup_prompt_parser import (
    ResultadoAuditoria,
    ResultadoFicha,
    ResultadoInvalido,
    parsear_respuesta_copilot,
)

FICHA_COMPLETA = """ESPECIFICACIONES:
Tipo;Taladro;Voltaje;220V

APLICACION:
Texto de aplicacion.

RECOMENDACION:
Texto de recomendacion.

OBSERVACION:
Texto de observacion.

ACCESORIOS:
No incluye accesorios adicionales

EMPAQUE:
Caja de carton"""


def test_auditoria_simple():
    r = parsear_respuesta_copilot("AUDITORIA: ¿el manual dice 220V pero especificaciones dice 110V, cuál vale?")
    assert isinstance(r, ResultadoAuditoria)
    assert r.tipo == "AUDITORIA"
    assert "220V" in r.pregunta


def test_seis_etiquetas_en_el_orden_esperado():
    r = parsear_respuesta_copilot(FICHA_COMPLETA)
    assert isinstance(r, ResultadoFicha)
    assert r.especificaciones == "Tipo;Taladro;Voltaje;220V"
    assert r.aplicacion == "Texto de aplicacion."
    assert r.recomendacion == "Texto de recomendacion."
    assert r.observacion == "Texto de observacion."
    assert r.accesorios == "No incluye accesorios adicionales"
    assert r.empaque == "Caja de carton"
    assert r.descripcion is None  # séptima etiqueta, opcional -- ausente acá


def test_descripcion_es_opcional_y_septima():
    r = parsear_respuesta_copilot(FICHA_COMPLETA + "\n\nDESCRIPCION:\nTaladro percutor 220V (corregida).")
    assert isinstance(r, ResultadoFicha)
    assert r.descripcion == "Taladro percutor 220V (corregida)."
    # el resto de la ficha no se ve afectado por agregar la séptima
    assert r.especificaciones == "Tipo;Taladro;Voltaje;220V"


def test_descripcion_duplicada_es_invalida():
    r = parsear_respuesta_copilot(
        FICHA_COMPLETA + "\n\nDESCRIPCION:\nUna.\n\nDESCRIPCION:\nOtra."
    )
    assert isinstance(r, ResultadoInvalido)
    assert "DESCRIPCION" in r.motivo


def test_descripcion_vacia_es_invalida():
    r = parsear_respuesta_copilot(FICHA_COMPLETA + "\n\nDESCRIPCION:")
    assert isinstance(r, ResultadoInvalido)
    assert "DESCRIPCION" in r.motivo


def test_etiquetas_fuera_de_orden_igual_es_valida():
    fuera_de_orden = """EMPAQUE:
Caja de carton

ACCESORIOS:
No incluye accesorios adicionales

OBSERVACION:
Texto de observacion.

RECOMENDACION:
Texto de recomendacion.

APLICACION:
Texto de aplicacion.

ESPECIFICACIONES:
Tipo;Taladro;Voltaje;220V"""
    r = parsear_respuesta_copilot(fuera_de_orden)
    assert isinstance(r, ResultadoFicha)
    assert r.especificaciones == "Tipo;Taladro;Voltaje;220V"
    assert r.empaque == "Caja de carton"


def test_no_aplica_es_contenido_valido():
    texto = FICHA_COMPLETA.replace("No incluye accesorios adicionales", "NO APLICA")
    r = parsear_respuesta_copilot(texto)
    assert isinstance(r, ResultadoFicha)
    assert r.accesorios == "NO APLICA"


def test_etiqueta_faltante_es_invalida():
    sin_empaque = "\n\n".join(FICHA_COMPLETA.split("\n\n")[:-1])
    r = parsear_respuesta_copilot(sin_empaque)
    assert isinstance(r, ResultadoInvalido)
    assert "EMPAQUE" in r.motivo


def test_etiqueta_duplicada_es_invalida():
    duplicada = FICHA_COMPLETA + "\n\nESPECIFICACIONES:\nOtra vez"
    r = parsear_respuesta_copilot(duplicada)
    assert isinstance(r, ResultadoInvalido)
    assert "ESPECIFICACIONES" in r.motivo


def test_texto_extra_antes_de_la_primera_etiqueta_es_invalido():
    con_saludo = "Claro, aquí está la ficha:\n\n" + FICHA_COMPLETA
    r = parsear_respuesta_copilot(con_saludo)
    assert isinstance(r, ResultadoInvalido)
    assert "extra" in r.motivo.lower()


def test_contenido_vacio_es_invalido():
    r = parsear_respuesta_copilot("   ")
    assert isinstance(r, ResultadoInvalido)
    assert "vac" in r.motivo.lower()


def test_mezcla_auditoria_y_ficha_es_invalida():
    mezcla = "AUDITORIA: hay una diferencia\n\n" + FICHA_COMPLETA
    r = parsear_respuesta_copilot(mezcla)
    assert isinstance(r, ResultadoInvalido)
    assert "mezcla" in r.motivo.lower() or "AUDITORIA" in r.motivo


def test_etiqueta_sin_contenido_no_permitida():
    """Una etiqueta vacía (ni contenido ni "NO APLICA") es formato ambiguo --
    no se acepta guardar una respuesta así como LISTO."""
    vacia = FICHA_COMPLETA.replace("Texto de observacion.", "")
    r = parsear_respuesta_copilot(vacia)
    assert isinstance(r, ResultadoInvalido)


def test_bloque_de_codigo_markdown_es_invalido():
    con_codigo = "```\n" + FICHA_COMPLETA + "\n```"
    r = parsear_respuesta_copilot(con_codigo)
    assert isinstance(r, ResultadoInvalido)
    assert "código" in r.motivo.lower() or "codigo" in r.motivo.lower()


def test_texto_sin_ninguna_marca_reconocida_es_invalido():
    r = parsear_respuesta_copilot("No puedo ayudarte con eso.")
    assert isinstance(r, ResultadoInvalido)


# --------------------------------------------------------------------------
# Fase 2B.1, corrección 6: Markdown estructural dentro de una sección.
# --------------------------------------------------------------------------

def test_encabezado_markdown_dentro_de_una_seccion_es_invalido():
    con_encabezado = FICHA_COMPLETA.replace("Texto de aplicacion.", "## Titulo\nTexto de aplicacion.")
    r = parsear_respuesta_copilot(con_encabezado)
    assert isinstance(r, ResultadoInvalido)
    assert "encabezado" in r.motivo.lower()


def test_fila_de_tabla_markdown_dentro_de_una_seccion_es_invalida():
    con_tabla = FICHA_COMPLETA.replace(
        "Texto de observacion.", "Campo | Valor\n---|---\nTexto de observacion.",
    )
    r = parsear_respuesta_copilot(con_tabla)
    assert isinstance(r, ResultadoInvalido)
    assert "tabla" in r.motivo.lower()


def test_guiones_legitimos_en_medidas_no_se_rechazan():
    """Límite deliberado: un rango o lista con "-"/"/" real (medidas,
    diámetros) no es Markdown y no debe rechazarse."""
    con_medidas = FICHA_COMPLETA.replace(
        "Tipo;Taladro;Voltaje;220V", "Tipo;Taladro;Diametros;12/14/16/18/20 mm;Rango;10-20 cm",
    )
    r = parsear_respuesta_copilot(con_medidas)
    assert isinstance(r, ResultadoFicha)


def test_asterisco_suelto_no_se_rechaza():
    """Un asterisco usado como referencia (ej. "220V*") no es Markdown
    estructural -- solo se rechazan encabezados y tablas."""
    con_asterisco = FICHA_COMPLETA.replace("Texto de recomendacion.", "Usar 220V* segun modelo.")
    r = parsear_respuesta_copilot(con_asterisco)
    assert isinstance(r, ResultadoFicha)
