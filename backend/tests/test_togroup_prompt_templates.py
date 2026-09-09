"""Plantillas de prompt (fase 2A/2B.1). v1 se conserva intacta; v2 es nueva
y NO es la versión activa todavía -- ver `PROMPT_TEMPLATE_VERSION_ACTUAL`.
"""
from __future__ import annotations

import pytest

from app.services import togroup_prompt_templates as templates
from app.services import togroup_prompt_builder as builder


def test_version_activa_sigue_siendo_v1():
    """Corrección 6: v2 existe pero no se activa como default en este corte
    -- solo se usa bajo demanda (`version="v2"`)."""
    assert templates.PROMPT_TEMPLATE_VERSION_ACTUAL == "v1"


def test_v1_intacta_y_recuperable():
    assert templates.get_template("v1") == templates.TEMPLATE_V1


def test_v2_existe_y_es_distinta_de_v1():
    v2 = templates.get_template("v2")
    assert v2 != templates.TEMPLATE_V1


def test_version_desconocida_lanza():
    with pytest.raises(ValueError):
        templates.get_template("v4")


def test_v2_tiene_los_marcadores_originales():
    templates.get_template("v2")
    builder.validar_plantilla(templates.TEMPLATE_V2)  # no lanza


def test_v2_delimita_las_fuentes_explicitamente():
    v2 = templates.TEMPLATE_V2
    assert "INICIO DE FUENTES DEL MODELO" in v2
    assert "FIN DE FUENTES DEL MODELO" in v2
    assert v2.index("INICIO DE FUENTES DEL MODELO") < v2.index("FIN DE FUENTES DEL MODELO")


def test_v2_instruye_no_reutilizar_otras_fuentes():
    assert "No reutilices información de conversaciones, productos o modelos anteriores." in templates.TEMPLATE_V2


def test_v2_prohibe_razonamiento_y_saludos():
    assert "Razonamiento completado" in templates.TEMPLATE_V2  # se menciona para PROHIBIRLO
    assert "No incluyas saludos" in templates.TEMPLATE_V2


def test_v2_es_deterministica_misma_entrada_mismo_prompt():
    prompt_a = builder.crear_prompt(templates.TEMPLATE_V2, "MOD1", "Desc", ["Spec A", "Spec B"])
    prompt_b = builder.crear_prompt(templates.TEMPLATE_V2, "MOD1", "Desc", ["Spec A", "Spec B"])
    assert prompt_a == prompt_b


def test_v1_y_v2_producen_prompts_distintos_para_la_misma_entrada():
    prompt_v1 = builder.crear_prompt(templates.TEMPLATE_V1, "MOD1", "Desc", ["Spec A"])
    prompt_v2 = builder.crear_prompt(templates.TEMPLATE_V2, "MOD1", "Desc", ["Spec A"])
    assert prompt_v1 != prompt_v2


def test_v3_existe_y_es_distinta_de_v1_y_v2():
    v3 = templates.get_template("v3")
    assert v3 != templates.TEMPLATE_V1
    assert v3 != templates.TEMPLATE_V2


def test_v3_tiene_los_marcadores_originales():
    builder.validar_plantilla(templates.TEMPLATE_V3)  # no lanza


def test_v3_reemplaza_el_bloque_de_diferencias_por_auditoria_de_una_sola_linea():
    """Corrección del prompt original del usuario: el parser puro solo
    reconoce una línea `AUDITORIA:`, nunca el bloque `Diferencias
    detectadas` / `Fuente 1` / `Fuente 2` del prompt original."""
    assert "AUDITORIA:" in templates.TEMPLATE_V3
    assert "Diferencias detectadas" not in templates.TEMPLATE_V3
    assert "Fuente 1:" not in templates.TEMPLATE_V3


def test_v3_nunca_pide_generar_una_seccion_modelo_en_la_respuesta():
    """El sistema ya agrega el modelo aparte -- una sección 'Modelo' en la
    respuesta de Copilot rompería el parser (texto no reconocido)."""
    assert 'Modelo:\n[Código completo del modelo]' not in templates.TEMPLATE_V3
    assert "nunca se incluye en la respuesta" in templates.TEMPLATE_V3


def test_v3_es_deterministica_misma_entrada_mismo_prompt():
    prompt_a = builder.crear_prompt(templates.TEMPLATE_V3, "MOD1", "Desc", ["Spec A", "Spec B"])
    prompt_b = builder.crear_prompt(templates.TEMPLATE_V3, "MOD1", "Desc", ["Spec A", "Spec B"])
    assert prompt_a == prompt_b


def test_v3_contrato_de_ficha_es_compatible_con_el_parser_real():
    """Valida el punto del encargo: una respuesta que sigue el contrato de
    salida de v3 debe parsear como FICHA con el parser puro real, no solo
    "verse bien" a ojo."""
    from app.services import togroup_prompt_parser as parser

    texto_60_palabras = ("dato " * 65).strip()
    respuesta = (
        "ESPECIFICACIONES:\n"
        "Tipo;Taladro;Voltaje;220V\n"
        "APLICACION:\n" + texto_60_palabras + "\n"
        "RECOMENDACION:\n" + texto_60_palabras + "\n"
        "OBSERVACION:\n" + texto_60_palabras + "\n"
        "ACCESORIOS:\n"
        "No incluye accesorios adicionales\n"
        "EMPAQUE:\n"
        "No especificado\n"
    )
    resultado = parser.parsear_respuesta_copilot(respuesta)
    assert resultado.tipo == "FICHA"


def test_v3_contrato_de_auditoria_es_compatible_con_el_parser_real():
    from app.services import togroup_prompt_parser as parser

    resultado = parser.parsear_respuesta_copilot(
        "AUDITORIA: El voltaje difiere entre especificaciones (220V) y manual (230V); ¿cuál se toma como válido?"
    )
    assert resultado.tipo == "AUDITORIA"
