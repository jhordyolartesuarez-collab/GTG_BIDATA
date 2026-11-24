from __future__ import annotations

import pytest

from app.services.togroup_estado_presentacion import derivar_estados_presentacion


def _item(estado, **extra):
    base = {
        "estado": estado, "copilot_chat_url": None, "copilot_intentos": 0,
        "respuesta_cruda_copilot": None, "pregunta_auditoria": None,
    }
    base.update(extra)
    return base


@pytest.mark.parametrize("estado,esperado_scraping", [
    ("NO_ENCONTRADO", "No encontrado en ZK"),
    ("PENDIENTE", "Pendiente"),
    ("SCRAPEANDO", "Buscando"),
])
def test_estados_puros_de_scraping(estado, esperado_scraping):
    scraping, copilot = derivar_estados_presentacion(_item(estado))
    assert scraping == esperado_scraping
    assert copilot == "—"


@pytest.mark.parametrize("estado,etiqueta_copilot", [
    ("ESPERANDO_COPILOT", "Sin encolar"),
    ("ENVIANDO_COPILOT", "Enviando"),
    ("PROCESANDO_COPILOT", "Procesando"),
    ("ESPERANDO_AUDITORIA", "Auditoría pendiente"),
    ("LISTA_PARA_REANUDAR", "En cola (reanudar)"),
    ("LISTO", "Listo"),
    ("ERROR_REQUIERE_REVISION", "Requiere revisión"),
])
def test_estados_exclusivos_de_copilot(estado, etiqueta_copilot):
    scraping, copilot = derivar_estados_presentacion(_item(estado))
    assert scraping == "Encontrado"
    assert copilot == etiqueta_copilot


def test_esperando_dice_si_esta_en_la_cola():
    """Sin encolar el coordinador no lo toma nunca: "Esperando" a secas confundía."""
    assert derivar_estados_presentacion(_item("ESPERANDO_COPILOT", copilot_queue_enabled=1))[1] == "En cola"


def test_error_de_scraping_nunca_se_muestra_como_error_de_copilot():
    """Item ERROR que NUNCA llegó a Copilot -- ej. `_finalizar_scraping` no lo
    encontró en el resultado del scraper."""
    scraping, copilot = derivar_estados_presentacion(_item("ERROR"))
    assert scraping == "Error"
    assert copilot == "—"


@pytest.mark.parametrize("campo_activo,valor", [
    ("copilot_chat_url", "https://m365.cloud.microsoft/chat/conversation/x"),
    ("copilot_intentos", 1),
    ("respuesta_cruda_copilot", "texto extra antes de la etiqueta"),
    ("pregunta_auditoria", "¿220V o 110V?"),
])
def test_error_de_copilot_nunca_se_muestra_como_error_de_scraping(campo_activo, valor):
    scraping, copilot = derivar_estados_presentacion(_item("ERROR", **{campo_activo: valor}))
    assert scraping == "Encontrado"
    assert copilot == "Error"


def test_interrumpido_de_scraping():
    scraping, copilot = derivar_estados_presentacion(_item("INTERRUMPIDO"))
    assert scraping == "Interrumpido"
    assert copilot == "—"


def test_interrumpido_de_copilot_nunca_se_muestra_como_scraping_activo():
    scraping, copilot = derivar_estados_presentacion(
        _item("INTERRUMPIDO", pregunta_auditoria="¿Cuál de las dos fuentes vale?")
    )
    assert scraping == "Encontrado"
    assert copilot == "Interrumpido"


def test_estado_desconocido_no_inventa_etiqueta():
    scraping, copilot = derivar_estados_presentacion(_item("ALGO_NUEVO_NO_MAPEADO"))
    assert scraping == "ALGO_NUEVO_NO_MAPEADO"
    assert copilot == "—"
