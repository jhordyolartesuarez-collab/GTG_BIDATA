"""Auto-respuesta de la PRIMERA auditoría de Copilot cuando el item tiene
fotos físicas del equipo (`TOGROUP_AUTO_AUDITORIA_FOTOS`, captura BIGDATA con
ESPEC o ALLI). Nunca usa Selenium ni Copilot real: llama a
`_aplicar_respuesta` directo, sobre una base aislada (`META_DB_PATH`)."""
from __future__ import annotations

import json

import pytest
from PIL import Image

from app.services import copilot_bridge_service as bridge
from app.services import history_db
from tests.test_copilot_bridge_service import (  # noqa: F401 -- _reset_bridge_globals es fixture autouse
    _item,
    _preparar_item_esperando_copilot,
    _reset_bridge_globals,
    _settings,
)

AUDITORIA = "AUDITORIA: ¿Qué voltaje usa el modelo, 110V o 220V?"


def _preparar(tmp_path, *, encendido=True, tipos=("ALLI",)):
    """`tipos`: carpetas con una foto en la última captura del modelo (Control Packing UL)."""
    settings = _settings(tmp_path, TOGROUP_AUTO_AUDITORIA_FOTOS=encendido, BIGDATA_DIR=tmp_path / "bigdata")
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    root = settings.BIGDATA_DIR / "PACKING" / "P2026-88" / "TAC0501"
    root.mkdir(parents=True)
    (root / ".captura.json").write_text(json.dumps({"modo": "PACKING", "packing_id": "P2026-88", "creada_at": "2026-10-19T10:00:00"}))
    for tipo in tipos:
        (root / tipo / "originales").mkdir(parents=True)
        Image.new("RGB", (40, 30), "red").save(root / tipo / "originales" / "001.jpg")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", copilot_chat_url="https://copilot.microsoft.com/chats/abc",
        )
    return settings


def _auditorias(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        return history_db.list_togroup_item_audits(conn, "b1", "TAC0501")


def _notificaciones(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        return conn.execute("SELECT * FROM notifications WHERE tipo = 'COPILOT_ESPERANDO_AUDITORIA'").fetchall()


def test_primera_auditoria_con_fotos_se_responde_sola(tmp_path):
    settings = _preparar(tmp_path)
    bridge._aplicar_respuesta(settings, "b1", "TAC0501", "TAC0501", AUDITORIA)

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTA_PARA_REANUDAR"
    assert item["copilot_queue_enabled"] == 1
    assert item["pregunta_auditoria"] == "¿Qué voltaje usa el modelo, 110V o 220V?"
    (audit,) = _auditorias(settings)
    assert audit["estado"] == "RESPONDIDA"
    assert audit["respuesta"] == bridge.AUTO_FOTOS_RESPUESTA
    assert audit["respuesta"].startswith(bridge.AUTO_FOTOS_MARCADOR)
    assert _notificaciones(settings) == []
    assert bridge._estado(0).reservado_para == ("b1", "TAC0501")


def test_solo_espec_tambien_cuenta_como_fotos(tmp_path):
    settings = _preparar(tmp_path, tipos=("ESPEC",))
    bridge._aplicar_respuesta(settings, "b1", "TAC0501", "TAC0501", AUDITORIA)
    assert _item(settings, "b1", "TAC0501")["estado"] == "LISTA_PARA_REANUDAR"


def test_segunda_auditoria_siempre_va_al_humano(tmp_path):
    settings = _preparar(tmp_path)
    bridge._aplicar_respuesta(settings, "b1", "TAC0501", "TAC0501", AUDITORIA)
    bridge._aplicar_respuesta(settings, "b1", "TAC0501", "TAC0501", "AUDITORIA: ¿Y la frecuencia?")

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_AUDITORIA"
    assert [a["estado"] for a in _auditorias(settings)] == ["RESPONDIDA", "PENDIENTE"]
    assert len(_notificaciones(settings)) == 1


@pytest.mark.parametrize("kwargs", [
    {"encendido": False},
    {"tipos": ()},  # captura sin fotos
])
def test_sin_las_tres_condiciones_queda_esperando_auditoria(tmp_path, kwargs):
    settings = _preparar(tmp_path, **kwargs)
    bridge._aplicar_respuesta(settings, "b1", "TAC0501", "TAC0501", AUDITORIA)

    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_AUDITORIA"
    (audit,) = _auditorias(settings)
    assert audit["estado"] == "PENDIENTE"
    assert len(_notificaciones(settings)) == 1


def test_pdf_fotos_del_equipo_junta_todas_las_fotos(tmp_path):
    from app.services import foto_fuentes_service
    settings = _preparar(tmp_path, tipos=("MAN", "ESPEC", "ALLI"))
    pdf = foto_fuentes_service.pdf_fotos_del_equipo(settings, "TAC0501")
    assert pdf.name == "TAC0501_FOTOS_EQUIPO.pdf"
    assert pdf.read_bytes().count(b"/Type /Page\n") == 3
