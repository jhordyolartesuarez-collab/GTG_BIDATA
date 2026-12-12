"""Coordinador de cola no bloqueante (fase 2B.1, corrección 5). Nunca usa
Copilot real: reusa `FakeCopilotDriver` de `test_copilot_bridge_service.py`.
El foco de este archivo es el PUNTO DE ENTRADA único que llama el
coordinador (`copilot_bridge_service.procesar_siguiente_de_cola`) y el
ciclo de vida del hilo (`togroup_copilot_coordinator`) -- nunca se activa el
coordinador real contra Copilot real en estas pruebas.
"""
from __future__ import annotations

import time
from datetime import datetime

import pytest
from pydantic import SecretStr

from app.services import copilot_bridge_service as bridge
from app.services import history_db, togroup_prompt_templates
from app.services import togroup_copilot_coordinator as coordinator
from tests.test_copilot_bridge_service import (
    AVISO_LIMITE,
    FICHA_VALIDA,
    FakeCopilotDriver,
    _esperar_hilo,
    _item,
    _preparar_item_esperando_copilot,
    _reset_bridge_globals,  # noqa: F401 -- fixture autouse
    _settings,
)


def _agregar_item_esperando_copilot(
    settings, batch_id, codigo, modelo,
    version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
):
    """Como `_preparar_item_esperando_copilot`, pero sobre un LOTE que ya
    existe -- para pruebas con varios items en el mismo batch_id."""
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
            medida="10x10cm", peso="1.5kg", actualizado_at=ahora,
        )


def _habilitar_para_cola(settings, batch_id, codigo):
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, copilot_queue_enabled=1, copilot_queued_at=datetime.now().isoformat(),
            actualizado_at=datetime.now().isoformat(),
        )


@pytest.fixture(autouse=True)
def _detener_coordinador_real():
    """Nunca debe quedar un hilo del coordinador real corriendo entre
    pruebas -- cada prueba de este archivo llama a `procesar_siguiente_de_cola`
    directamente, no arranca `coordinator.iniciar()` salvo la sección
    dedicada al ciclo de vida del hilo."""
    yield
    if coordinator.esta_corriendo():
        coordinator.detener()


# --------------------------------------------------------------------------
# Seguridad: nunca procesa items históricos sin habilitación explícita.
# --------------------------------------------------------------------------

def test_item_esperando_copilot_sin_habilitar_nunca_se_procesa(tmp_path, monkeypatch):
    """Clarificación de seguridad: `copilot_queue_enabled=0` (el valor por
    defecto de CUALQUIER item, incluidos los históricos) bloquea al
    coordinador -- nunca se envía un prompt real sin autorización explícita
    por item."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    tomo_algo = bridge.procesar_siguiente_de_cola(settings)

    assert tomo_algo is False
    assert fake.secuencia == []
    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_COPILOT"  # nunca se tocó


def test_item_habilitado_si_se_procesa(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _habilitar_para_cola(settings, "b1", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    assert _item(settings, "b1", "TAC0501")["estado"] == "LISTO"


def test_lote_cancelado_nunca_se_procesa_aunque_este_habilitado(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _habilitar_para_cola(settings, "b1", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch(conn, "b1", estado="CANCELADO", actualizado_at=datetime.now().isoformat())
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    tomo_algo = bridge.procesar_siguiente_de_cola(settings)

    assert tomo_algo is False
    assert fake.secuencia == []


# --------------------------------------------------------------------------
# Prioridad y continuidad de la cola.
# --------------------------------------------------------------------------

def test_auditoria_reserva_el_worker_y_no_toma_otro_item(tmp_path, monkeypatch):
    """Incidente 2026-09-14 (SKU 28036): reabrir la MISMA conversación en una
    sesión que mientras tanto se reusó para OTRO item rompía la continuidad
    -- Copilot repetía la misma pregunta de auditoría sin importar la
    respuesta. Ahora un item en ESPERANDO_AUDITORIA RESERVA su worker: ni
    siquiera un ESPERANDO_COPILOT habilitado y más viejo lo desplaza. Un
    worker LIBRE (acá, el 1) sí puede tomar el item nuevo -- la reserva es
    por worker, no global."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "MOD_AUDIT", "MOD_AUDIT")
    _habilitar_para_cola(settings, "b1", "MOD_AUDIT")
    fake = FakeCopilotDriver(respuestas=["AUDITORIA: ¿220V o 110V?"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    assert bridge.procesar_siguiente_de_cola(settings) is True
    _esperar_hilo()
    assert _item(settings, "b1", "MOD_AUDIT")["estado"] == "ESPERANDO_AUDITORIA"
    assert bridge._estado(0).reservado_para == ("b1", "MOD_AUDIT")

    _agregar_item_esperando_copilot(settings, "b1", "MOD_SIGUIENTE", "MOD_SIGUIENTE")
    _habilitar_para_cola(settings, "b1", "MOD_SIGUIENTE")
    fake.respuestas.append(FICHA_VALIDA)
    llamadas_antes = len(fake.secuencia)

    # El MISMO worker (0), reservado, no toca MOD_SIGUIENTE aunque esté
    # habilitado y sea el único elegible.
    assert bridge.procesar_siguiente_de_cola(settings, worker_id=0) is False
    assert _item(settings, "b1", "MOD_SIGUIENTE")["estado"] == "ESPERANDO_COPILOT"
    assert len(fake.secuencia) == llamadas_antes  # ni se tocó Selenium para MOD_SIGUIENTE

    # Un worker LIBRE (1) sí puede tomarlo.
    fake_w1 = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(
        bridge, "_crear_driver",
        lambda s: fake_w1 if str(s.COPILOT_CHROME_PROFILE_DIR).endswith("_w1") else fake,
    )
    tomo_algo = bridge.procesar_siguiente_de_cola(settings, worker_id=1)
    _esperar_hilo()

    assert tomo_algo is True
    assert _item(settings, "b1", "MOD_SIGUIENTE")["estado"] == "LISTO"
    # El primero sigue esperando -- nadie lo tocó ni lo perdió.
    assert _item(settings, "b1", "MOD_AUDIT")["estado"] == "ESPERANDO_AUDITORIA"


def test_dos_modelos_en_auditoria_en_workers_distintos_conservan_chats_distintos(tmp_path, monkeypatch):
    """Cada worker reservado para SU auditoría propia (ver test de arriba) --
    dos auditorías simultáneas solo pueden coexistir en workers distintos."""
    settings = _settings(tmp_path)
    fake_w0 = FakeCopilotDriver(respuestas=["AUDITORIA: ¿pregunta de MOD_A?"])
    fake_w1 = FakeCopilotDriver(respuestas=["AUDITORIA: ¿pregunta de MOD_B?"])

    def _crear_driver_por_worker(s):
        return fake_w1 if str(s.COPILOT_CHROME_PROFILE_DIR).endswith("_w1") else fake_w0

    monkeypatch.setattr(bridge, "_crear_driver", _crear_driver_por_worker)

    _preparar_item_esperando_copilot(settings, "b1", "MOD_A", "MOD_A")
    _habilitar_para_cola(settings, "b1", "MOD_A")
    assert bridge.procesar_siguiente_de_cola(settings, worker_id=0) is True
    _esperar_hilo()

    _agregar_item_esperando_copilot(settings, "b1", "MOD_B", "MOD_B")
    _habilitar_para_cola(settings, "b1", "MOD_B")
    assert bridge.procesar_siguiente_de_cola(settings, worker_id=1) is True
    _esperar_hilo()

    url_a = _item(settings, "b1", "MOD_A")["copilot_chat_url"]
    url_b = _item(settings, "b1", "MOD_B")["copilot_chat_url"]
    assert url_a and url_b and url_a != url_b
    assert _item(settings, "b1", "MOD_A")["estado"] == "ESPERANDO_AUDITORIA"
    assert _item(settings, "b1", "MOD_B")["estado"] == "ESPERANDO_AUDITORIA"
    assert bridge._estado(0).reservado_para == ("b1", "MOD_A")
    assert bridge._estado(1).reservado_para == ("b1", "MOD_B")


def test_responder_auditoria_libera_la_reserva_al_llegar_a_listo(tmp_path, monkeypatch):
    """La reserva no es para siempre: se libera apenas el item deja de
    necesitar esta sesión (LISTO), y el worker vuelve a tomar cola normal."""
    settings = _settings(tmp_path)
    fake = FakeCopilotDriver(respuestas=["AUDITORIA: ¿220V o 110V?"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    _preparar_item_esperando_copilot(settings, "b1", "MOD_AUDIT", "MOD_AUDIT")
    _habilitar_para_cola(settings, "b1", "MOD_AUDIT")
    bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()
    assert bridge._estado(0).reservado_para == ("b1", "MOD_AUDIT")

    fake.respuestas.append(FICHA_VALIDA)
    bridge.enviar_respuesta_auditoria(settings, "b1", "MOD_AUDIT", "MOD_AUDIT", "220V")
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    assert _item(settings, "b1", "MOD_AUDIT")["estado"] == "LISTO"
    assert bridge._estado(0).reservado_para is None

    # Libre de nuevo: toma un item nuevo sin problema.
    _agregar_item_esperando_copilot(settings, "b1", "MOD_SIGUIENTE", "MOD_SIGUIENTE")
    _habilitar_para_cola(settings, "b1", "MOD_SIGUIENTE")
    fake.respuestas.append(FICHA_VALIDA)
    assert bridge.procesar_siguiente_de_cola(settings) is True


def test_respuesta_de_auditoria_entra_en_cola_prioritaria_antes_que_esperando_copilot(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    # 1) Un modelo llega a ESPERANDO_AUDITORIA.
    _preparar_item_esperando_copilot(settings, "b1", "MOD_AUDIT", "MOD_AUDIT")
    _habilitar_para_cola(settings, "b1", "MOD_AUDIT")
    fake_audit = FakeCopilotDriver(respuestas=["AUDITORIA: ¿220V o 110V?"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake_audit)
    bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    # 2) Otro modelo queda ESPERANDO_COPILOT, habilitado, más "antiguo" en
    # la cola que la respuesta de auditoría que llega recién ahora.
    _agregar_item_esperando_copilot(settings, "b1", "MOD_NUEVO", "MOD_NUEVO")
    _habilitar_para_cola(settings, "b1", "MOD_NUEVO")

    # 3) El usuario responde la auditoría -- entra a la cola prioritaria.
    fake_audit.respuestas.append(FICHA_VALIDA)
    bridge.enviar_respuesta_auditoria(settings, "b1", "MOD_AUDIT", "MOD_AUDIT", "220V")
    assert _item(settings, "b1", "MOD_AUDIT")["estado"] == "LISTA_PARA_REANUDAR"

    # El siguiente tick del coordinador debe tomar la auditoría respondida
    # ANTES que el ESPERANDO_COPILOT nuevo.
    fake_nuevo = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake_nuevo)  # no debería usarse en este tick
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    assert _item(settings, "b1", "MOD_AUDIT")["estado"] == "LISTO"
    assert _item(settings, "b1", "MOD_NUEVO")["estado"] == "ESPERANDO_COPILOT"  # todavía no le tocó
    assert fake_nuevo.secuencia == []  # no se usó este tick -- el driver activo siguió siendo fake_audit


def test_item_en_error_no_bloquea_que_el_coordinador_siga_con_los_demas(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "MOD_ERROR", "MOD_ERROR")
    _habilitar_para_cola(settings, "b1", "MOD_ERROR")
    fake = FakeCopilotDriver(respuestas=["texto sin ninguna etiqueta reconocida"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()
    assert _item(settings, "b1", "MOD_ERROR")["estado"] == "ERROR"

    _agregar_item_esperando_copilot(settings, "b1", "MOD_OK", "MOD_OK")
    _habilitar_para_cola(settings, "b1", "MOD_OK")
    fake.respuestas.append(FICHA_VALIDA)

    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    assert _item(settings, "b1", "MOD_OK")["estado"] == "LISTO"
    assert _item(settings, "b1", "MOD_ERROR")["estado"] == "ERROR"  # sigue en ERROR, nadie lo reintentó solo


def test_reinicio_reconstruye_auditorias_pendientes_de_envio(tmp_path):
    """`LISTA_PARA_REANUDAR` es un estado 100% persistido en SQLite -- un
    "reinicio" (simulado sin matar el proceso real) no pierde nada: el
    coordinador la recoge en su próximo tick tal cual."""
    settings = _settings(tmp_path)
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "LISTA_PARA_REANUDAR",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", copilot_chat_url="https://m365.cloud.microsoft/chat/conversation/x",
            copilot_queue_enabled=1, copilot_queued_at=ahora, actualizado_at=ahora,
        )
        history_db.insert_togroup_item_audit(
            conn, batch_id="b1", codigo_ingresado="TAC0501", modelo="TAC0501",
            pregunta="¿220V o 110V?", preguntado_en=ahora,
        )
        auditoria = history_db.get_togroup_item_audit_pendiente(conn, "b1", "TAC0501")
        history_db.responder_togroup_item_audit(conn, auditoria["id"], respuesta="220V", respondido_en=ahora)

    with history_db.session(settings.META_DB_PATH) as conn:
        pendiente = history_db.get_togroup_item_lista_para_reanudar(conn)
    assert pendiente is not None
    assert pendiente["codigo_ingresado"] == "TAC0501"


# --------------------------------------------------------------------------
# Ciclo de vida del hilo del coordinador (nunca contra Copilot real).
# --------------------------------------------------------------------------

def test_coordinador_apagado_salvo_que_se_encienda_a_proposito():
    """El coordinador nunca arranca solo en una instalación nueva.

    Se comprueba el DEFAULT DEL CÓDIGO (`Settings.model_fields`), no el valor
    efectivo de `settings`: desde la fase 2B.2 el `.env` REAL de esta máquina
    tiene `COPILOT_COORDINATOR_ENABLED=true`, encendido a propósito tras
    demostrar que la cola elegible estaba vacía. Leer el valor efectivo haría
    que esta prueba dependiera del despliegue, no de la garantía -- y la
    garantía es que hay que encenderlo explícitamente."""
    from app.core.config import Settings

    assert Settings.model_fields["COPILOT_COORDINATOR_ENABLED"].default is False


def test_el_arranque_solo_inicia_el_hilo_si_el_flag_esta_encendido(tmp_path, monkeypatch):
    """La decisión vive en el llamador (`main.py` lifespan), no dentro del
    coordinador: con el flag apagado, `iniciar()` ni siquiera se llama."""
    import app.main as main

    llamadas = []
    monkeypatch.setattr(coordinator, "iniciar", lambda s, n_workers=1: llamadas.append(s))
    fuente = __import__("inspect").getsource(main)
    assert "if settings.COPILOT_COORDINATOR_ENABLED:" in fuente
    assert (
        "settings, n_workers=settings.COPILOT_COORDINATOR_WORKERS, n_gemini=settings.GEMINI_COORDINATOR_WORKERS," in fuente
    )
    assert llamadas == []  # nada arrancó por importar el módulo


def test_iniciar_y_detener_el_hilo_es_idempotente(tmp_path, monkeypatch):
    settings = _settings(tmp_path, COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS=0.01)
    llamadas = []
    monkeypatch.setattr(bridge, "procesar_siguiente_de_cola", lambda s, worker_id=0: llamadas.append(1) or False)

    assert coordinator.esta_corriendo() is False
    coordinator.iniciar(settings)
    coordinator.iniciar(settings)  # segunda llamada no debe duplicar el hilo
    assert coordinator.esta_corriendo() is True
    time.sleep(0.05)
    assert len(llamadas) > 0  # sí está haciendo tick

    coordinator.detener()
    assert coordinator.esta_corriendo() is False


def test_un_fallo_en_un_tick_no_tumba_el_coordinador(tmp_path, monkeypatch):
    settings = _settings(tmp_path, COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS=0.01)

    def _falla(s, worker_id=0):
        raise RuntimeError("fallo simulado de un tick")

    monkeypatch.setattr(bridge, "procesar_siguiente_de_cola", _falla)
    coordinator.iniciar(settings)
    time.sleep(0.05)
    assert coordinator.esta_corriendo() is True  # sigue vivo pese al fallo


def test_iniciar_arranca_n_workers_y_valida_el_techo(tmp_path, monkeypatch):
    settings = _settings(tmp_path, COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS=0.01)
    monkeypatch.setattr(bridge, "procesar_siguiente_de_cola", lambda s, worker_id=0: False)

    coordinator.iniciar(settings, n_workers=3)
    assert coordinator.n_workers_corriendo() == 3
    coordinator.detener()
    assert coordinator.n_workers_corriendo() == 0

    with pytest.raises(ValueError):
        coordinator.iniciar(settings, n_workers=0)
    with pytest.raises(ValueError):
        coordinator.iniciar(settings, n_workers=coordinator.MAX_WORKERS + 1)


def test_los_workers_extra_de_gemini_solo_trabajan_con_gemini(tmp_path, monkeypatch):
    settings = _settings(tmp_path, COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS=0.01)
    vistos = {}
    monkeypatch.setattr(
        bridge, "procesar_siguiente_de_cola",
        lambda s, worker_id=0, solo_gemini=False: vistos.__setitem__(worker_id, solo_gemini) or False,
    )
    coordinator.iniciar(settings, n_workers=1, n_gemini=2)
    fin = time.monotonic() + 3
    while len(vistos) < 2 and time.monotonic() < fin:
        time.sleep(0.01)
    coordinator.detener()
    assert vistos == {0: False, 1: True}

    coordinator.iniciar(settings, n_workers=1, n_gemini=99)  # .env mal puesto: se recorta, el backend arranca igual
    assert coordinator.n_workers_corriendo() == coordinator.MAX_WORKERS


def test_worker_extra_de_gemini_nunca_abre_chrome(tmp_path, monkeypatch):
    """Con Copilot elegido no toma nada; con Gemini elegido no reanuda una auditoría de Copilot (le toca al
    worker 0) pero sí sigue con los modelos nuevos."""
    settings = _settings(tmp_path, GEMINI_API_KEY=SecretStr("k"))
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _agregar_item_esperando_copilot(settings, "b1", "TAC0502", "TAC0502")
    for codigo in ("TAC0501", "TAC0502"):
        _habilitar_para_cola(settings, "b1", codigo)
    creados = []

    def _crear(s):
        creados.append(s.AI_BRAIN)
        return FakeCopilotDriver(respuestas=[FICHA_VALIDA])

    monkeypatch.setattr(bridge, "_crear_driver", _crear)
    assert bridge.procesar_siguiente_de_cola(settings, worker_id=1, solo_gemini=True) is False
    assert creados == []

    bridge.cambiar_cerebro(settings, "gemini", "qa")
    with history_db.session(settings.META_DB_PATH) as conn:
        audit_id = history_db.insert_togroup_item_audit(
            conn, batch_id="b1", codigo_ingresado="TAC0501", modelo="TAC0501", pregunta="?", preguntado_en="2026-12-12")
        history_db.responder_togroup_item_audit(conn, audit_id, respuesta="sí", respondido_en="2026-12-12")
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", estado="LISTA_PARA_REANUDAR",
            copilot_chat_url="https://m365.cloud.microsoft/chat/conversation/x")
    assert bridge.procesar_siguiente_de_cola(settings, worker_id=1, solo_gemini=True) is True
    assert creados == ["gemini"]
    assert _item(settings, "b1", "TAC0501")["estado"] == "LISTA_PARA_REANUDAR"
    assert _item(settings, "b1", "TAC0502")["estado"] == "LISTO"


def test_cada_worker_muestra_su_modelo_y_la_ficha_guarda_quien_la_escribio(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _habilitar_para_cola(settings, "b1", "TAC0501")
    estados = []

    class Fake(FakeCopilotDriver):
        modelo_usado = None

        def esperar_respuesta(self):
            estados.extend(bridge.estado_bridge_workers(settings, 2))
            self.modelo_usado = "gemini-3.5-flash-lite"  # respondió el respaldo, no el elegido
            return super().esperar_respuesta()

    monkeypatch.setattr(bridge, "_crear_driver", lambda s: Fake(respuestas=[FICHA_VALIDA]))
    assert bridge.procesar_siguiente_de_cola(settings, worker_id=1) is True
    assert [e["modelo_activo"] for e in estados] == [None, "TAC0501"]
    item = _item(settings, "b1", "TAC0501")
    assert (item["estado"], item["perfil_copilot"]) == ("LISTO", "gemini-3.5-flash-lite")


# --------------------------------------------------------------------------
# Paralelización: dos workers nunca se llevan el mismo item de la cola
# (`_claim_lock`, ver `copilot_bridge_service.procesar_siguiente_de_cola`).
# --------------------------------------------------------------------------

def test_dos_workers_concurrentes_nunca_toman_el_mismo_item(tmp_path, monkeypatch):
    """Un solo item elegible, dos hilos (worker 0 y worker 1) intentando
    `procesar_siguiente_de_cola` AL MISMO TIEMPO (barrera real, no solo
    llamadas secuenciales) -- sin `_claim_lock` protegiendo el SELECT+UPDATE
    que reclama el item, los dos podrían leerlo como disponible antes de que
    cualquiera lo marque tomado y enviarlo dos veces. Con `_claim_lock`,
    exactamente uno de los dos se lo lleva; el otro nunca abre un chat ni envía.

    Desde el pedido 2026-09-26 cada worker abre su navegador ANTES de
    reclamar (`_navegador_listo_para_tomar_item`), así que el perdedor puede
    haber abierto el suyo: eso no es un envío. La prueba exigía `[]` y fallaba
    siempre que los dos llegaban a la vez (5 de 5 ya en #115)."""
    import threading

    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _habilitar_para_cola(settings, "b1", "TAC0501")

    fake_w0 = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    fake_w1 = FakeCopilotDriver(respuestas=[FICHA_VALIDA])

    def _crear_driver_por_worker(s):
        # worker 1 tiene su propio perfil derivado ("..._w1"), worker 0 el
        # perfil base -- ver `copilot_bridge_service._perfil_dir_worker`.
        return fake_w1 if str(s.COPILOT_CHROME_PROFILE_DIR).endswith("_w1") else fake_w0

    monkeypatch.setattr(bridge, "_crear_driver", _crear_driver_por_worker)

    barrera = threading.Barrier(2)
    resultados: dict[int, bool] = {}

    def _correr(worker_id: int) -> None:
        barrera.wait(timeout=5)
        resultados[worker_id] = bridge.procesar_siguiente_de_cola(settings, worker_id=worker_id)

    hilos = [threading.Thread(target=_correr, args=(i,)) for i in (0, 1)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=5)

    # Exactamente uno de los dos se llevó el item -- el otro no encontró
    # nada elegible (ya estaba tomado): a lo sumo abrió su navegador.
    assert sorted(resultados.values()) == [False, True]
    ganador = 0 if resultados[0] else 1
    perdedor = 1 - ganador
    fakes = {0: fake_w0, 1: fake_w1}
    assert "enviar_prompt" in fakes[ganador].secuencia
    assert set(fakes[perdedor].secuencia) <= {"abrir_sesion"}
    assert _item(settings, "b1", "TAC0501")["estado"] == "LISTO"
    # El envío real (`enviar_prompt`) ocurrió una sola vez en total.
    assert len(fake_w0.enviados) + len(fake_w1.enviados) == 1


# --------------------------------------------------------------------------
# Límite diario de Copilot Chat (2026-11-23).
# --------------------------------------------------------------------------

def _avisos_de_limite(settings):
    with history_db.session(settings.META_DB_PATH) as conn:
        return conn.execute("SELECT * FROM notifications WHERE tipo = 'COPILOT_LIMITE_DIARIO'").fetchall()


def test_limite_diario_antes_de_enviar_no_toma_ningun_modelo_y_pausa_la_cola(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _habilitar_para_cola(settings, "b1", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    fake.aviso_limite = AVISO_LIMITE
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    assert bridge.procesar_siguiente_de_cola(settings) is False
    assert bridge.procesar_siguiente_de_cola(settings) is False  # el tick siguiente tampoco toma nada

    assert bridge.limite_diario_alcanzado() is True
    assert "enviar_prompt" not in fake.secuencia
    assert fake.cerrado is False  # el navegador está sano: no se descarta
    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_COPILOT"
    assert len(_avisos_de_limite(settings)) == 1


def test_limite_diario_tras_enviar_queda_para_reintento_manual_y_no_sigue_con_la_cola(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _agregar_item_esperando_copilot(settings, "b1", "TAC0502", "TAC0502")
    _habilitar_para_cola(settings, "b1", "TAC0501")
    _habilitar_para_cola(settings, "b1", "TAC0502")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA, FICHA_VALIDA])
    fake.limite_tras_envio = True
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    assert bridge.procesar_siguiente_de_cola(settings) is True
    assert bridge.procesar_siguiente_de_cola(settings) is False

    items = [_item(settings, "b1", c) for c in ("TAC0501", "TAC0502")]
    assert sorted(i["estado"] for i in items) == ["ERROR_REQUIERE_REVISION", "ESPERANDO_COPILOT"]
    enviado = next(i for i in items if i["estado"] == "ERROR_REQUIERE_REVISION")
    assert "Reintentar manualmente" in enviado["copilot_error"]
    assert len(fake.enviados) == 1  # nunca se reenvió solo ni se pasó al siguiente
    assert bridge.limite_diario_alcanzado() is True
    assert fake.cerrado is False
    assert len(_avisos_de_limite(settings)) == 1


def test_el_coordinador_se_apaga_solo_con_el_limite_y_encenderlo_lo_reanuda(tmp_path, monkeypatch):
    settings = _settings(tmp_path, COPILOT_COORDINATOR_POLL_INTERVAL_SECONDS=0.01)
    monkeypatch.setattr(
        bridge, "procesar_siguiente_de_cola",
        lambda s, worker_id=0: bridge._registrar_limite_diario(s, worker_id, AVISO_LIMITE) or False,
    )
    coordinator.iniciar(settings, n_workers=2)
    fin = time.monotonic() + 3
    while coordinator.esta_corriendo() and time.monotonic() < fin:
        time.sleep(0.01)
    assert coordinator.esta_corriendo() is False  # todos los workers se apagaron
    assert bridge.limite_diario_alcanzado() is True
    assert len(_avisos_de_limite(settings)) == 1

    monkeypatch.setattr(bridge, "procesar_siguiente_de_cola", lambda s, worker_id=0: False)
    coordinator.iniciar(settings)  # el paso explícito del usuario
    assert bridge.limite_diario_alcanzado() is False
    assert coordinator.esta_corriendo() is True
