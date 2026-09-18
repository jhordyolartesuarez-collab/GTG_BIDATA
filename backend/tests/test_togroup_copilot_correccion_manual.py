"""Recuperación manual de un item ERROR por respuesta mal formada
(2026-09-18): a diferencia de `reintentar_manualmente_tras_revision` (ERROR_
REQUIERE_REVISION, arranca una conversación NUEVA), acá la conversación de
Copilot SÍ está confirmada -- solo respondió fuera de formato -- así que se
reabre la MISMA (`copilot_chat_url`, que `_aplicar_respuesta` deja de borrar
justamente para esto) con un mensaje de corrección escrito a mano.

Nunca usa Copilot real ni Selenium real: reusa los ayudantes de
`test_copilot_bridge_service.py`.
"""
from __future__ import annotations

import pytest

from app.core.exceptions import TogroupBatchNotFoundError, TogroupCopilotItemEstadoInvalidoError
from app.services import copilot_bridge_service as bridge
from app.services import history_db
from tests.test_copilot_bridge_service import (  # noqa: F401 -- _reset_bridge_globals es fixture autouse
    FICHA_VALIDA,
    FakeCopilotDriver,
    _esperar_hilo,
    _item,
    _preparar_item_esperando_copilot,
    _reset_bridge_globals,
    _settings,
)


def _llevar_a_error_por_respuesta_invalida(settings, batch_id, codigo, modelo, monkeypatch):
    """Simula un envío inicial cuya respuesta no tiene ninguna etiqueta
    reconocida -- mismo camino real que deja `_aplicar_respuesta` (rama
    `ResultadoInvalido`)."""
    _preparar_item_esperando_copilot(settings, batch_id, codigo, modelo)
    fake = FakeCopilotDriver(respuestas=["esto no tiene ninguna etiqueta reconocida"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    bridge.iniciar_envio(settings, batch_id, codigo)
    _esperar_hilo()
    assert _item(settings, batch_id, codigo)["estado"] == "ERROR"
    return fake


def test_corregir_no_toca_selenium_ni_el_lock_dentro_del_request(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = _llevar_a_error_por_respuesta_invalida(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    chat_url_original = _item(settings, "b1", "TAC0501")["copilot_chat_url"]
    fake.secuencia.clear()  # limpiar lo que dejó el envío inicial -- solo interesa desde acá

    bridge.enviar_correccion_manual(settings, "b1", "TAC0501", "Usá 220V, confirmado por el proveedor", "JOLARTE")

    assert fake.secuencia == []  # nada de Selenium se llamó todavía
    assert fake.chats_eliminados == []  # el chat sigue vivo, nunca se borró
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTA_PARA_REANUDAR"
    assert item["copilot_chat_url"] == chat_url_original
    assert item["copilot_queue_enabled"] == 1
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    assert auditorias[0]["estado"] == "RESPONDIDA"
    assert auditorias[0]["respuesta"] == "Usá 220V, confirmado por el proveedor"
    assert "JOLARTE" in auditorias[0]["pregunta"]


def test_corregir_reabre_el_mismo_chat_y_marca_listo_si_ahora_responde_bien(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = _llevar_a_error_por_respuesta_invalida(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    chat_url_original = _item(settings, "b1", "TAC0501")["copilot_chat_url"]
    fake.respuestas.append(FICHA_VALIDA)

    bridge.enviar_correccion_manual(settings, "b1", "TAC0501", "Regenerá la ficha con las seis etiquetas", "JOLARTE")
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    assert fake.chats_abiertos == [chat_url_original]  # reabrió la MISMA conversación, nunca una nueva
    assert fake.enviados[-1] == "Regenerá la ficha con las seis etiquetas"
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    # Recién acá, al resolverse en LISTO, se borra el chat -- mismo criterio
    # que cualquier otro camino terminal.
    assert fake.chats_eliminados == [chat_url_original]


def test_corregir_si_sigue_mal_formada_vuelve_a_error_con_el_chat_vivo(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = _llevar_a_error_por_respuesta_invalida(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    chat_url_original = _item(settings, "b1", "TAC0501")["copilot_chat_url"]
    fake.respuestas.append("sigue sin ninguna etiqueta reconocida")

    bridge.enviar_correccion_manual(settings, "b1", "TAC0501", "Necesito las seis etiquetas, nada más", "JOLARTE")
    bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR"
    assert item["copilot_chat_url"] == chat_url_original
    assert fake.chats_eliminados == []  # se puede volver a corregir


def test_corregir_rechaza_un_item_que_no_esta_en_error(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")  # ESPERANDO_COPILOT

    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.enviar_correccion_manual(settings, "b1", "TAC0501", "mensaje", "JOLARTE")


def test_corregir_rechaza_un_error_sin_conversacion_de_copilot(tmp_path):
    """El estado ERROR también existe fuera del bridge (ej. scraping fallido
    en `_finalizar_scraping`) -- sin `copilot_chat_url` no hay nada que
    reabrir."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", estado="ERROR", copilot_error="Motivo ajeno a Copilot")

    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.enviar_correccion_manual(settings, "b1", "TAC0501", "mensaje", "JOLARTE")


def test_corregir_mensaje_vacio_se_rechaza(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _llevar_a_error_por_respuesta_invalida(settings, "b1", "TAC0501", "TAC0501", monkeypatch)

    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.enviar_correccion_manual(settings, "b1", "TAC0501", "   ", "JOLARTE")


def test_corregir_item_inexistente_lanza(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _llevar_a_error_por_respuesta_invalida(settings, "b1", "TAC0501", "TAC0501", monkeypatch)

    with pytest.raises(TogroupBatchNotFoundError):
        bridge.enviar_correccion_manual(settings, "b1", "NO_EXISTE", "mensaje", "JOLARTE")
