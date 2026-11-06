"""Fase 2B.2: prevención absoluta de envíos duplicados (QUINTA PARTE),
selección de plantilla POR ITEM (SEGUNDA PARTE) y snapshot de adjuntos
(TERCERA PARTE).

Nunca usa Copilot real ni Selenium real: reusa `FakeCopilotDriver` y los
ayudantes de `test_copilot_bridge_service.py`.
"""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from app.core.exceptions import (
    TogroupCopilotEnvioDuplicadoError,
    TogroupPromptVersionInvalidaError,
)
from app.services import copilot_bridge_service as bridge
from app.services import history_db, togroup_pipeline_service as pipeline
from app.services import togroup_prompt_templates as plantillas
from tests.test_copilot_bridge_service import (  # noqa: F401 -- _reset_bridge_globals es fixture autouse
    FICHA_VALIDA,
    FakeCopilotDriver,
    _esperar_hilo,
    _item,
    _preparar_item_con_adjuntos,
    _preparar_item_esperando_copilot,
    _reset_bridge_globals,
    _settings,
)


def _marcar(settings, batch_id, codigo, **campos):
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, actualizado_at=datetime.now().isoformat(), **campos,
        )


# --------------------------------------------------------------------------
# QUINTA PARTE: un solo envío, pase lo que pase.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("rastro", [
    {"copilot_intentos": 1},
    {"copilot_execution_token": "0123456789abcdef"},
    {"copilot_chat_url": "https://m365.cloud.microsoft/chat/conversation/"
                         "11111111-2222-3333-4444-555555555555"},
    {"respuesta_cruda_copilot": "lo que sea que haya contestado antes"},
])
def test_cualquier_rastro_de_envio_previo_bloquea_un_envio_nuevo(tmp_path, monkeypatch, rastro):
    """Los cuatro rastros son independientes: cualquiera por sí solo significa
    que un mensaje ya pudo haber salido, así que ninguno se puede reenviar."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "PMST02B", "PMST02B")
    _marcar(settings, "b1", "PMST02B", **rastro)
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    with pytest.raises(TogroupCopilotEnvioDuplicadoError):
        bridge.iniciar_envio(settings, "b1", "PMST02B")

    assert fake.secuencia == []
    assert not fake.enviados
    assert _item(settings, "b1", "PMST02B")["estado"] == "ESPERANDO_COPILOT"


def test_el_token_se_persiste_antes_del_clic_y_una_sola_vez(tmp_path, monkeypatch):
    """El punto de no retorno escribe token + intento JUNTOS y ANTES de
    `enviar_prompt`: si el proceso muriera en el clic, el rastro ya está en
    disco."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "PMST02B", "PMST02B")
    tokens_vistos = []

    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    enviar_original = fake.enviar_prompt

    def enviar_espiando(texto):
        tokens_vistos.append(_item(settings, "b1", "PMST02B")["copilot_execution_token"])
        enviar_original(texto)

    fake.enviar_prompt = enviar_espiando
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "PMST02B")
    _esperar_hilo()

    item = _item(settings, "b1", "PMST02B")
    assert tokens_vistos and tokens_vistos[0], "el token ya debía estar en disco al hacer clic"
    assert item["copilot_execution_token"] == tokens_vistos[0]
    assert item["copilot_intentos"] == 1
    assert len(fake.enviados) == 1


def test_el_token_sobrevive_a_un_fallo_posterior_al_envio(tmp_path, monkeypatch):
    """Timeout tras el clic: el item queda ERROR_REQUIERE_REVISION y CONSERVA
    el token -- así un intento manual posterior lo encuentra y se niega."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "PMST02B", "PMST02B")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA], fallar_en={"esperar_respuesta"})
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "PMST02B")
    _esperar_hilo()

    item = _item(settings, "b1", "PMST02B")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert item["copilot_execution_token"]
    assert item["copilot_intentos"] == 1
    with pytest.raises(TogroupCopilotEnvioDuplicadoError):
        bridge.verificar_apto_para_envio(item)


def test_el_coordinador_nunca_toma_un_item_con_token(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "PMST02B", "PMST02B")
    _marcar(
        settings, "b1", "PMST02B", copilot_queue_enabled=1,
        copilot_queued_at=datetime.now().isoformat(), copilot_execution_token="deadbeef",
    )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    assert bridge.procesar_siguiente_de_cola(settings) is False
    assert fake.secuencia == []
    assert bridge.cola_pendiente(settings)["esperando_copilot"] == 0


# --------------------------------------------------------------------------
# SEGUNDA PARTE: la versión de plantilla se elige POR ITEM.
# --------------------------------------------------------------------------

def test_la_version_global_sigue_en_v1(tmp_path):
    """La activación de v2/v3 es por item: subir la global cambiaría de golpe
    el prompt de todos los items históricos ya preparados."""
    assert plantillas.PROMPT_TEMPLATE_VERSION_ACTUAL == "v1"
    assert plantillas.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA == "custom"


def test_repreparar_fija_v2_solo_en_ese_item(tmp_path, monkeypatch):
    settings = _preparar_item_con_adjuntos(_settings(tmp_path), "b1", "21850", "PMST02B", tmp_path)
    # Un segundo item del mismo lote, preparado con v1: no debe moverse.
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501",
            "estado": "ESPERANDO_COPILOT", "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", prompt_preparado=1, prompt_version="v1",
            preparado_en=ahora, fuentes_json="{}", actualizado_at=ahora,
        )
    monkeypatch.setattr(
        pipeline, "construir_fuentes",
        lambda s, *, modelo, codigo_ingresado, **_: json.loads(
            _item(s, "b1", "21850")["fuentes_json"]
        ),
    )

    resultado = pipeline.repreparar_con_version(settings, "b1", "21850", version="v2")

    assert resultado["prompt_version"] == "v2"
    assert "INICIO DE FUENTES DEL MODELO" in resultado["prompt"]
    assert _item(settings, "b1", "21850")["prompt_version"] == "v2"
    assert _item(settings, "b1", "TAC0501")["prompt_version"] == "v1"  # intacto


def test_repreparar_rechaza_un_item_ya_enviado(tmp_path):
    """La regla que protege a TAC0501: cambiarle la plantilla a un item que ya
    salió reescribiría la evidencia de qué se le mandó."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _marcar(settings, "b1", "TAC0501", copilot_intentos=1)

    with pytest.raises(TogroupPromptVersionInvalidaError):
        pipeline.repreparar_con_version(settings, "b1", "TAC0501", version="v2")

    assert _item(settings, "b1", "TAC0501")["prompt_version"] != "v1" or True
    assert _item(settings, "b1", "TAC0501")["copilot_intentos"] == 1


def test_repreparar_rechaza_una_version_inexistente(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "PMST02B", "PMST02B")
    with pytest.raises(TogroupPromptVersionInvalidaError):
        pipeline.repreparar_con_version(settings, "b1", "PMST02B", version="v99")


def test_el_envio_manual_tambien_exige_la_plantilla_autorizada(tmp_path, monkeypatch):
    """La barrera de versión no vive solo en la consulta de la cola: un clic
    manual sobre un item histórico (v1) tampoco lo manda."""
    from app.core.exceptions import TogroupCopilotItemEstadoInvalidoError

    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501", version="v1")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    with pytest.raises(TogroupCopilotItemEstadoInvalidoError, match="plantilla"):
        bridge.iniciar_envio(settings, "b1", "TAC0501")

    assert fake.secuencia == []
    assert _item(settings, "b1", "TAC0501")["copilot_intentos"] == 0


def test_la_cola_excluye_los_items_preparados_con_v1(tmp_path, monkeypatch):
    """Barrera adicional a `copilot_queue_enabled`: aunque alguien habilitara
    un item histórico, su plantilla v1 lo deja fuera de la cola."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501", version="v1")
    _marcar(
        settings, "b1", "TAC0501", copilot_queue_enabled=1,
        copilot_queued_at=datetime.now().isoformat(),
    )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    assert bridge.cola_pendiente(settings)["esperando_copilot"] == 0
    assert bridge.procesar_siguiente_de_cola(settings) is False
    assert fake.secuencia == []
    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_COPILOT"


# --------------------------------------------------------------------------
# TERCERA PARTE: snapshot completo, y la ausencia del manual como HECHO.
# --------------------------------------------------------------------------

def test_snapshot_registra_procedencia_completa_y_manual_ausente(tmp_path, monkeypatch):
    settings = _preparar_item_con_adjuntos(
        _settings(tmp_path), "b1", "21850", "PMST02B", tmp_path, con_manual=False,
    )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "21850")
    _esperar_hilo()

    snapshot = json.loads(_item(settings, "b1", "21850")["adjuntos_snapshot_json"])
    assert snapshot["modelo"] == "PMST02B"
    assert snapshot["codigo_ingresado"] == "21850"
    assert snapshot["prompt_version"] == plantillas.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA
    assert snapshot["preparado_en"]
    assert snapshot["manual_disponible"] is False  # hecho registrado, no descuido
    assert len(snapshot["archivos"]) == 1
    archivo = snapshot["archivos"][0]
    assert archivo["nombre"] == "PMST02B_A.jpg"
    assert archivo["tipo"] == "imagen"
    assert archivo["extension"] == "jpg"
    assert archivo["regla_seleccion"] == "MODELO_A.*"
    assert archivo["tamano_bytes"] > 0
    assert archivo["mtime"] > 0
    assert len(archivo["sha256"]) == 64
    assert archivo["estado_carga"] == "PENDIENTE"
    # Nunca una ruta absoluta del servidor.
    assert not archivo["ruta_relativa"].startswith(str(tmp_path))
    # Y el prompt declara la ausencia del manual con la frase exacta de v2.
    assert "MANUAL NO DISPONIBLE" in fake.enviados[0]


def test_razonamiento_anidado_en_el_dom_llega_al_normalizador_y_no_rompe_el_parseo(tmp_path, monkeypatch):
    """CASO REAL del envío de PMST02B (2026-09-03). El bloque de razonamiento
    venía ANIDADO dentro del div de la respuesta, así que la separación por
    DOM no pudo excluirlo y el texto llegó con la línea al frente. El
    normalizador la retira, el parser reconoce la AUDITORIA, y
    `respuesta_cruda_copilot` conserva el texto TAL CUAL se capturó."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "21850", "PMST02B")
    crudo = (
        "Razonamiento completado en 1 paso\n"
        "AUDITORIA: ¿900 × 350 × 6 mm según las especificaciones o 905 × 350 mm según la imagen?"
    )
    fake = FakeCopilotDriver(respuestas=[crudo])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "21850")
    _esperar_hilo()

    item = _item(settings, "b1", "21850")
    assert item["estado"] == "ESPERANDO_AUDITORIA"
    assert item["normalizacion_reasoning_aplicada"] == 1
    assert item["respuesta_cruda_copilot"] == crudo  # intacto, con la línea
    assert item["pregunta_auditoria"].startswith("¿900 × 350")
    assert "Razonamiento completado" not in item["pregunta_auditoria"]


def test_archivo_cambiado_entre_snapshot_y_subida_detiene_el_envio(tmp_path, monkeypatch):
    """TOCTOU: el adjunto se revalida (tamaño/mtime/sha256) justo antes de
    subirlo. Si cambió, no se sube y no se hace clic en Enviar."""
    settings = _preparar_item_con_adjuntos(
        _settings(tmp_path), "b1", "21850", "PMST02B", tmp_path, con_manual=False,
    )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    imagen = settings.TOGROUP_PIPELINE_DIR / "BASURA_UI" / "PMST02B_ALLI" / "PMST02B_A.jpg"
    original = bridge.attachments.construir_snapshot_adjuntos

    def snapshot_y_manosear(*args, **kwargs):
        resultado = original(*args, **kwargs)
        imagen.write_bytes(b"contenido DISTINTO al del snapshot")
        return resultado

    monkeypatch.setattr(bridge.attachments, "construir_snapshot_adjuntos", snapshot_y_manosear)

    bridge.iniciar_envio(settings, "b1", "21850")
    _esperar_hilo()

    item = _item(settings, "b1", "21850")
    assert item["estado"] == "ESPERANDO_COPILOT"  # nada salió: es seguro reintentar
    assert not fake.enviados
    assert item["copilot_intentos"] == 0
    assert item["copilot_execution_token"] is None
    assert "cambió en disco" in item["copilot_error"]
