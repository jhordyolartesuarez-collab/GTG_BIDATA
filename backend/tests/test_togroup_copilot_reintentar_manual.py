"""Recuperación manual de un item ERROR_REQUIERE_REVISION (2026-09-16):
decisión explícita de Jhordy tras un "resultado incierto" real en
producción. Exige un clic explícito -- nunca automática -- y limpia los 4
rastros que `verificar_apto_para_envio` revisa (nunca caducan por sí
solos), así que sin esta función el item queda bloqueado para siempre
aunque su `estado` vuelva a ESPERANDO_COPILOT.

Nunca usa Copilot real ni Selenium real: reusa los ayudantes de
`test_copilot_bridge_service.py`.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app.core.exceptions import TogroupBatchNotFoundError, TogroupCopilotItemEstadoInvalidoError
from app.services import copilot_bridge_service as bridge
from app.services import history_db
from tests.test_copilot_bridge_service import (  # noqa: F401 -- _reset_bridge_globals es fixture autouse
    _item,
    _preparar_item_esperando_copilot,
    _reset_bridge_globals,
    _settings,
)


def _llevar_a_error_requiere_revision(settings, batch_id: str, codigo: str, modelo: str) -> None:
    """Simula un item que pasó el punto de no retorno y terminó incierto --
    mismos 4 rastros que dejaría `_marcar_incierto` real."""
    _preparar_item_esperando_copilot(settings, batch_id, codigo, modelo)
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo,
            estado="ERROR_REQUIERE_REVISION",
            copilot_error="Resultado incierto tras enviar/procesar: timeout",
            copilot_intentos=1, copilot_execution_token="tok-123",
            copilot_chat_url="https://copilot.microsoft.com/chats/abc123",
            respuesta_cruda_copilot="algo de Copilot",
            actualizado_at=ahora,
        )


def test_reintentar_limpia_los_4_rastros_y_vuelve_a_esperando_copilot(tmp_path):
    settings = _settings(tmp_path)
    _llevar_a_error_requiere_revision(settings, "b1", "TAC0501", "TAC0501")

    bridge.reintentar_manualmente_tras_revision(settings, "b1", "TAC0501", "JOLARTE")

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_COPILOT"
    assert item["copilot_intentos"] == 0
    assert item["copilot_execution_token"] is None
    assert item["copilot_chat_url"] is None
    assert item["respuesta_cruda_copilot"] is None


def test_reintentar_deja_rastro_trazable_de_quien_y_por_que(tmp_path):
    settings = _settings(tmp_path)
    _llevar_a_error_requiere_revision(settings, "b1", "TAC0501", "TAC0501")

    bridge.reintentar_manualmente_tras_revision(settings, "b1", "TAC0501", "JOLARTE")

    copilot_error = _item(settings, "b1", "TAC0501")["copilot_error"]
    assert "JOLARTE" in copilot_error
    assert "Resultado incierto" in copilot_error  # motivo original, conservado


def test_reintentar_desbloquea_encolar_items_que_antes_lo_rechazaba(tmp_path):
    """El caso real: sin esta función, `encolar_items` rechaza el item para
    siempre (ver test_encolar_rechaza_un_item_con_intento_previo). Con ella,
    vuelve a encolarse con el flujo normal."""
    settings = _settings(tmp_path)
    _llevar_a_error_requiere_revision(settings, "b1", "TAC0501", "TAC0501")

    rechazo = bridge.encolar_items(settings, "b1", ["TAC0501"])
    assert rechazo["TAC0501"]["encolado"] is False

    bridge.reintentar_manualmente_tras_revision(settings, "b1", "TAC0501", "JOLARTE")

    resultado = bridge.encolar_items(settings, "b1", ["TAC0501"])
    assert resultado["TAC0501"] == {"encolado": True, "motivo": None}


def test_reintentar_rechaza_un_item_que_no_esta_en_error_requiere_revision(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")  # ESPERANDO_COPILOT

    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.reintentar_manualmente_tras_revision(settings, "b1", "TAC0501", "JOLARTE")

    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_COPILOT"


def test_reintentar_item_inexistente_lanza(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")

    with pytest.raises(TogroupBatchNotFoundError):
        bridge.reintentar_manualmente_tras_revision(settings, "b1", "NO_EXISTE", "JOLARTE")
