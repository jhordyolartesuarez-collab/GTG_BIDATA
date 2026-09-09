"""Fase 2026-09-09: encolar varios items de una para el coordinador de
Copilot, sin dispararlos. `encolar_items` solo enciende
`copilot_queue_enabled`/`copilot_queued_at` -- nunca toca `estado`,
`_driver_lock` ni el candado interproceso (Fase 2C); es
`procesar_siguiente_de_cola` quien los toma de a uno, en el orden que ya
impone `history_db.get_togroup_item_esperando_copilot_mas_antiguo`
(`copilot_queued_at ASC`).

Nunca usa Copilot real ni Selenium real: reusa `FakeCopilotDriver` y los
ayudantes de `test_copilot_bridge_service.py`.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app.core.exceptions import TogroupBatchNotFoundError
from app.services import copilot_bridge_service as bridge
from app.services import history_db
from app.services import togroup_prompt_templates as plantillas
from tests.test_copilot_bridge_service import (  # noqa: F401 -- _reset_bridge_globals es fixture autouse
    FICHA_VALIDA,
    FakeCopilotDriver,
    _esperar_hilo,
    _item,
    _preparar_item_esperando_copilot,
    _reset_bridge_globals,
    _settings,
)


def _agregar_item_al_mismo_lote(
    settings, batch_id: str, codigo: str, modelo: str,
    version: str = plantillas.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
    **campos_extra,
) -> None:
    """Como `_preparar_item_esperando_copilot`, pero sin crear el lote (ya
    existe) -- para poder tener varios items en el mismo `batch_id`."""
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_togroup_batch_items(conn, batch_id, [{
            "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, prompt_preparado=1, prompt_version=version, preparado_en=ahora,
            fuentes_json='{"modelo": "%s", "sku_ingresado": null, "descripcion": "d", "especificaciones": ["Spec A"], '
                         '"medida": "10x10", "peso": "1kg", '
                         '"imagen": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                         '"manual": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                         '"observaciones": []}' % modelo,
            medida="10x10cm", peso="1.5kg", actualizado_at=ahora, **campos_extra,
        )


def test_encolar_varios_items_validos_los_habilita_sin_disparar_nada(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "A1", "A1")
    _agregar_item_al_mismo_lote(settings, "b1", "A2", "A2")

    resultados = bridge.encolar_items(settings, "b1", ["A1", "A2"])

    assert resultados["A1"] == {"encolado": True, "motivo": None}
    assert resultados["A2"] == {"encolado": True, "motivo": None}
    item1, item2 = _item(settings, "b1", "A1"), _item(settings, "b1", "A2")
    assert item1["copilot_queue_enabled"] == 1 and item1["copilot_queued_at"]
    assert item2["copilot_queue_enabled"] == 1 and item2["copilot_queued_at"]
    # Nunca dispara el envío: el estado sigue en ESPERANDO_COPILOT.
    assert item1["estado"] == "ESPERANDO_COPILOT"
    assert item2["estado"] == "ESPERANDO_COPILOT"


def test_encolar_rechaza_un_item_preparado_con_plantilla_vieja(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "VIEJO", "VIEJO", version="v1")

    resultados = bridge.encolar_items(settings, "b1", ["VIEJO"])

    assert resultados["VIEJO"]["encolado"] is False
    assert "plantilla" in resultados["VIEJO"]["motivo"]
    assert _item(settings, "b1", "VIEJO")["copilot_queue_enabled"] == 0


def test_encolar_rechaza_un_item_con_intento_previo(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "YAENVIADO", "YAENVIADO")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, "b1", "YAENVIADO", copilot_intentos=1, actualizado_at=datetime.now().isoformat(),
        )

    resultados = bridge.encolar_items(settings, "b1", ["YAENVIADO"])

    assert resultados["YAENVIADO"]["encolado"] is False
    assert _item(settings, "b1", "YAENVIADO")["copilot_queue_enabled"] == 0


def test_encolar_un_item_valido_y_uno_invalido_no_aborta_al_otro(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "OK", "OK")
    _agregar_item_al_mismo_lote(settings, "b1", "VIEJO", "VIEJO", version="v1")

    resultados = bridge.encolar_items(settings, "b1", ["OK", "VIEJO"])

    assert resultados["OK"]["encolado"] is True
    assert resultados["VIEJO"]["encolado"] is False
    assert _item(settings, "b1", "OK")["copilot_queue_enabled"] == 1


def test_encolar_lote_inexistente_lanza(tmp_path):
    settings = _settings(tmp_path)
    with pytest.raises(TogroupBatchNotFoundError):
        bridge.encolar_items(settings, "no-existe", ["A1"])


def test_encolar_item_inexistente_se_reporta_como_rechazado(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "A1", "A1")

    resultados = bridge.encolar_items(settings, "b1", ["A1", "NOEXISTE"])

    assert resultados["A1"]["encolado"] is True
    assert resultados["NOEXISTE"]["encolado"] is False


def test_coordinador_toma_los_items_encolados_en_orden_de_encolado(tmp_path, monkeypatch):
    """`encolar_items` fija `copilot_queued_at` en el momento de encolar --
    el coordinador respeta ese orden (más antiguo primero), no el orden de
    la lista pasada a `encolar_items`."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "SEGUNDO", "SEGUNDO")
    _agregar_item_al_mismo_lote(settings, "b1", "PRIMERO", "PRIMERO")

    bridge.encolar_items(settings, "b1", ["PRIMERO"])
    bridge.encolar_items(settings, "b1", ["SEGUNDO"])

    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA, FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    assert bridge.procesar_siguiente_de_cola(settings) is True
    _esperar_hilo()
    assert _item(settings, "b1", "PRIMERO")["estado"] == "LISTO"
    assert _item(settings, "b1", "SEGUNDO")["estado"] == "ESPERANDO_COPILOT"

    assert bridge.procesar_siguiente_de_cola(settings) is True
    _esperar_hilo()
    assert _item(settings, "b1", "SEGUNDO")["estado"] == "LISTO"
