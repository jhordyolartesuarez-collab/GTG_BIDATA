"""Bridge Selenium de Copilot (fase 2B). Nunca usa Copilot real ni Selenium
real: `FakeCopilotDriver` implementa el mismo puerto (`CopilotDriverPort`)
que `SeleniumCopilotDriver`, con listas en memoria en vez de un navegador.
La interpretación de la respuesta la sigue haciendo el parser puro real
(`togroup_prompt_parser`) -- estas pruebas nunca lo duplican ni lo esquivan.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import pytest

from app.core.config import Settings
from app.core.exceptions import (
    TogroupCopilotAdjuntoRechazadoError,
    TogroupCopilotAuditoriaModeloInvalidoError,
    TogroupCopilotItemEstadoInvalidoError,
    TogroupCopilotLimiteDiarioError,
    TogroupCopilotNavegadorNoAbiertoError,
    TogroupCopilotNoConfiguradoError,
    TogroupCopilotOcupadoError,
    TogroupCopilotSesionNoIniciadaError,
    TogroupFuentesNoDisponiblesError,
)
from app.core import copilot_process_lock
from app.services import copilot_bridge_service as bridge
from app.services import history_db, togroup_prompt_templates

#: Texto real visto el 2026-11-23 en Copilot Chat.
AVISO_LIMITE = "Has usado tu límite diario de chats. Inténtelo de nuevo mañana."


class FakeCopilotDriver:
    """Doble de prueba de `CopilotDriverPort`. `fallar_en` simula un fallo
    real en un método puntual (ej. `{"esperar_respuesta"}` == timeout tras
    hacer clic en enviar). `secuencia` registra cada llamada, en orden --
    las pruebas de "mismo turno" (fase 2B.1) verifican el ORDEN exacto, no
    solo que cada método se haya llamado."""

    def __init__(
        self, *, sesion: bool = True, respuestas: Optional[list[str]] = None, fallar_en: Optional[set] = None,
        url_especifica_disponible: bool = True, mensaje_usuario_presente: bool = True,
        error_carga_adjunto: bool = False, adjuntos_ajenos: Optional[list[str]] = None,
    ):
        self.sesion = sesion
        self.respuestas = list(respuestas or [])
        self.fallar_en = fallar_en or set()
        self.enviados: list[str] = []
        self.chats_abiertos: list[str] = []
        self.modelo_seleccionado = 0
        self.cerrado = False
        self._contador_chats = 0
        self.current_url = "https://m365.cloud.microsoft/chat"
        self._via_nuevo_chat = False
        self.url_especifica_disponible = url_especifica_disponible
        self.mensaje_usuario_presente = mensaje_usuario_presente
        #: Simula la condición de carrera real (TG10911576, 2026-09-09):
        #: cuántos polls de `tiene_mensaje_usuario` hacen falta antes de que
        #: devuelva True (1 == ya está desde el primer poll). Solo tiene
        #: efecto si `mensaje_usuario_presente` es True.
        self.polls_hasta_mensaje_usuario = 1
        self._polls_mensaje_usuario = 0
        self.error_carga_adjunto = error_carga_adjunto
        self.adjuntados: list[Path] = []
        self.adjuntos_esperados_en_ultima_espera: list[str] = []
        #: Secuencia completa de llamadas, en orden -- ver docstring de la clase.
        self.secuencia: list[str] = []
        #: Fase 2026-09-15: chats "borrados" (mejor esfuerzo) -- ver `eliminar_chat`.
        self.chats_eliminados: list[str] = []
        #: Pedido 2026-09-26: chips que YA estaban en el composer al abrir el
        #: chat nuevo (residuo de otro intento) -- ver `nombres_adjuntos_presentes`.
        self.adjuntos_ajenos = list(adjuntos_ajenos or [])
        self._adjuntos_chat: list[str] = []
        #: 2026-11-23: aviso de límite diario ya en pantalla ANTES de enviar
        #: (`aviso_limite_diario`), o que aparece recién tras el clic en vez de
        #: la respuesta (`limite_tras_envio`, lo lanza `esperar_respuesta`).
        self.aviso_limite: Optional[str] = None
        self.limite_tras_envio = False

    def _quizas_fallar(self, metodo: str) -> None:
        if metodo in self.fallar_en:
            raise RuntimeError(f"fallo simulado en {metodo}")

    def abrir_sesion(self) -> None:
        self.secuencia.append("abrir_sesion")
        self._quizas_fallar("abrir_sesion")

    def sesion_iniciada(self) -> bool:
        self._quizas_fallar("sesion_iniciada")
        return self.sesion

    def nuevo_chat(self) -> None:
        self.secuencia.append("nuevo_chat")
        self._quizas_fallar("nuevo_chat")
        self._contador_chats += 1
        self._adjuntos_chat = []
        self.current_url = "https://m365.cloud.microsoft/chat"
        self._via_nuevo_chat = True

    def abrir_chat(self, chat_url: str) -> None:
        self.secuencia.append("abrir_chat")
        self._quizas_fallar("abrir_chat")
        self.chats_abiertos.append(chat_url)
        self.current_url = chat_url
        self._via_nuevo_chat = False

    def seleccionar_modelo(self) -> None:
        self.secuencia.append("seleccionar_modelo")
        self._quizas_fallar("seleccionar_modelo")
        self.modelo_seleccionado += 1

    def adjuntar_archivo(self, ruta: Path) -> None:
        self.secuencia.append(f"adjuntar_archivo:{Path(ruta).name}")
        self._quizas_fallar("adjuntar_archivo")
        self.adjuntados.append(Path(ruta))
        self._adjuntos_chat.append(Path(ruta).name)

    def esperar_adjuntos_listos(self, nombres_esperados: list[str]) -> None:
        self.secuencia.append("esperar_adjuntos_listos")
        self._quizas_fallar("esperar_adjuntos_listos")
        # Igual que `SeleniumCopilotDriver.esperar_adjuntos_listos` real: si
        # Copilot muestra el aviso de error, se corta ACÁ, dentro del propio
        # método -- nunca se llega a devolver el control para que
        # `_adjuntar_todo_o_nada` lo detecte recién después con un segundo
        # `hay_error_carga()`. Reproducir esto tal cual fue necesario: la
        # ruta real de producción pasaba por acá, no por el chequeo posterior
        # del bridge (ver incidente TG10911576, 2026-09-05).
        if self.error_carga_adjunto:
            raise TogroupCopilotAdjuntoRechazadoError(
                f"Copilot mostró un aviso de error mientras cargaba {nombres_esperados} "
                "-- no se hace clic en Enviar."
            )
        self.adjuntos_esperados_en_ultima_espera = list(nombres_esperados)
        nombres_subidos = {p.name for p in self.adjuntados}
        faltantes = [n for n in nombres_esperados if n not in nombres_subidos]
        if faltantes:
            raise RuntimeError(f"Adjuntos no subidos antes de esperar_adjuntos_listos: {faltantes}")

    def hay_error_carga(self) -> bool:
        self.secuencia.append("hay_error_carga")
        return self.error_carga_adjunto

    def textos_error_carga(self) -> list[str]:
        return []

    def nombres_adjuntos_presentes(self) -> list[str]:
        return [*self.adjuntos_ajenos, *self._adjuntos_chat]

    def enviar_prompt(self, texto: str) -> None:
        self.secuencia.append("enviar_prompt")
        self._quizas_fallar("enviar_prompt")
        self.enviados.append(texto)
        if self.url_especifica_disponible and self._via_nuevo_chat:
            import uuid as _uuid
            self.current_url = f"https://m365.cloud.microsoft/chat/conversation/{_uuid.uuid4()}"

    def esperar_respuesta(self) -> str:
        self.secuencia.append("esperar_respuesta")
        self._quizas_fallar("esperar_respuesta")
        if self.limite_tras_envio:
            raise TogroupCopilotLimiteDiarioError(f"Copilot mostró su aviso de límite diario: «{AVISO_LIMITE}»")
        if not self.respuestas:
            raise AssertionError("FakeCopilotDriver sin respuestas programadas para esperar_respuesta().")
        return self.respuestas.pop(0)

    def url_actual(self) -> str:
        self._quizas_fallar("url_actual")
        return self.current_url

    def tiene_mensaje_usuario(self) -> bool:
        if not self.mensaje_usuario_presente:
            return False
        self._polls_mensaje_usuario += 1
        return self._polls_mensaje_usuario >= self.polls_hasta_mensaje_usuario

    def esperar_mensaje_usuario(self, timeout: Optional[float] = None) -> bool:
        self.secuencia.append("esperar_mensaje_usuario")
        self._quizas_fallar("esperar_mensaje_usuario")
        # Nunca un sleep real en pruebas -- un tope de intentos generoso basta
        # para ejercer "tarda pero aparece" vs. "nunca aparece".
        for _ in range(1000):
            if self.tiene_mensaje_usuario():
                return True
        return False

    def esperar_url_conversacion_especifica(self, timeout: Optional[float] = None) -> str:
        self.secuencia.append("esperar_url_conversacion_especifica")
        self._quizas_fallar("esperar_url_conversacion_especifica")
        if not self.url_especifica_disponible:
            raise RuntimeError("La URL no cambió a una conversación específica (simulado).")
        return self.current_url

    def cerrar(self) -> None:
        self.cerrado = True

    def aviso_limite_diario(self) -> Optional[str]:
        return self.aviso_limite

    def eliminar_chat(self, chat_url: str) -> None:
        self.secuencia.append("eliminar_chat")
        self._quizas_fallar("eliminar_chat")
        self.chats_eliminados.append(chat_url)


def _reset_bridge_workers() -> None:
    """Los `_WorkerState` (fase de paralelización) son estado de PROCESO real
    (así es como el bridge garantiza un solo navegador a la vez POR WORKER)
    -- se resetean entre pruebas para que no se contaminen entre sí, para
    TODOS los workers (no solo el 0, algunas pruebas de coordinador usan
    varios)."""
    for st in bridge._workers.values():
        if st.driver_lock.locked():
            st.driver_lock.release()
    bridge._workers.clear()
    bridge.limpiar_limite_diario()


@pytest.fixture(autouse=True)
def _reset_bridge_globals():
    _reset_bridge_workers()
    yield
    _reset_bridge_workers()


def _settings(tmp_path: Path, **overrides) -> Settings:
    excel = tmp_path / "excel.xlsm"
    excel.write_bytes(b"sintetico")
    zk = tmp_path / "zk.xlsx"
    from tests.test_zk_consulta_service import build_zk
    build_zk(zk, total_zk_rows=[], sistemas_rows=[])
    defaults = dict(
        EXCEL_PATH=excel, ZK_PATH=zk, META_DB_PATH=tmp_path / "meta.sqlite3",
        SESSION_SECRET="pytest", COPILOT_CHROME_PROFILE_DIR=tmp_path / "perfil-copilot",
        COPILOT_POLL_INTERVAL_SECONDS=0.01, COPILOT_STABLE_SECONDS=0.0,
        # Fase 2C: sin esto, el candado interproceso (`copilot_process_lock`)
        # escribiría/bloquearía un archivo real en el `locks/` del repo --
        # nunca en pruebas.
        LOCK_DIR=tmp_path / "locks",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _preparar_item_esperando_copilot(
    settings: Settings, batch_id: str, codigo: str, modelo: str,
    version: str = togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
) -> None:
    """Inserta un item YA en ESPERANDO_COPILOT con prompt preparado -- sin
    pasar por scraping real, que es lo que ejercen otras pruebas. `version`
    por defecto es la que la COLA autoriza (fase 2B.2): así estas pruebas
    ejercen el camino real; la exclusión de una versión no autorizada tiene
    su propia prueba explícita."""
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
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


def _item(settings: Settings, batch_id: str, codigo: str):
    with history_db.session(settings.META_DB_PATH) as conn:
        return history_db.get_togroup_batch_item(conn, batch_id, codigo)


def _esperar_hilo(timeout: float = 3.0) -> None:
    """Espera a que el hilo de fondo suelte `_driver_lock` -- reemplaza un
    `Thread.join()` porque el bridge no expone el hilo, a propósito (el
    llamador real es un endpoint HTTP, no una prueba)."""
    fin = time.monotonic() + timeout
    while bridge._estado(0).driver_lock.locked() and time.monotonic() < fin:
        time.sleep(0.01)
    assert not bridge._estado(0).driver_lock.locked(), "el hilo de fondo no terminó a tiempo"


FICHA_VALIDA = (
    "ESPECIFICACIONES: Tipo;Taladro;Voltaje;220V\n"
    "APLICACION: Uso general.\n"
    "RECOMENDACION: Usar con cuidado.\n"
    "OBSERVACION: Ninguna.\n"
    "ACCESORIOS: No incluye accesorios adicionales\n"
    "EMPAQUE: No especificado\n"
)


# --------------------------------------------------------------------------
# Perfil / sesión / candado
# --------------------------------------------------------------------------

def test_iniciar_envio_sin_perfil_configurado(tmp_path):
    settings = _settings(tmp_path, COPILOT_CHROME_PROFILE_DIR=None)
    with pytest.raises(TogroupCopilotNoConfiguradoError):
        bridge.iniciar_envio(settings, "b1", "TAC0501")


def test_abrir_perfil_sin_configurar(tmp_path):
    settings = _settings(tmp_path, COPILOT_CHROME_PROFILE_DIR=None)
    with pytest.raises(TogroupCopilotNoConfiguradoError):
        bridge.abrir_perfil(settings)


def test_cerrar_perfil_sin_navegador_abierto(tmp_path):
    settings = _settings(tmp_path)
    with pytest.raises(TogroupCopilotNavegadorNoAbiertoError):
        bridge.cerrar_perfil(settings)


def test_cerrar_perfil_con_auditoria_pendiente_y_navegador_vivo_se_rechaza(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = FakeCopilotDriver()
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    bridge.abrir_perfil(settings)
    bridge._estado(0).reservado_para = ("b1", "TAC0501")

    with pytest.raises(TogroupCopilotOcupadoError):
        bridge.cerrar_perfil(settings)
    assert bridge._estado(0).driver is fake
    assert bridge._estado(0).reservado_para == ("b1", "TAC0501")


def test_cerrar_perfil_con_auditoria_pendiente_y_ventana_cerrada_a_mano_libera(tmp_path, monkeypatch):
    """Pedido 2026-10-28: el usuario cerró Chrome a mano y luego "Cerrar
    navegador" -- no hay sesión que proteger, no se rechaza."""
    settings = _settings(tmp_path)
    fake = FakeCopilotDriver(fallar_en={"url_actual"})
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    bridge.abrir_perfil(settings)
    bridge._estado(0).reservado_para = ("b1", "TAC0501")

    bridge.cerrar_perfil(settings)

    assert bridge._estado(0).driver is None
    assert bridge._estado(0).reservado_para is None
    assert not bridge._estado(0).driver_lock.locked()


def test_cerrar_perfil_no_modifica_items_ni_la_cola(tmp_path, monkeypatch):
    """Fase 3A, sección 2/8 (ítem 11): el cierre OFICIAL del perfil
    persistente (`cerrar_perfil`, detrás de `POST /profile/close`) solo toca
    `_driver`/`_driver_lock` -- ninguna fila de `togroup_batch_items` cambia,
    ninguna bandera de cola se toca."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", copilot_queue_enabled=1)
    item_antes = _item(settings, "b1", "TAC0501")

    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    bridge.abrir_perfil(settings)

    bridge.cerrar_perfil(settings)

    item_despues = _item(settings, "b1", "TAC0501")
    assert dict(item_despues) == dict(item_antes)
    assert bridge._estado(0).driver is None
    assert not bridge._estado(0).driver_lock.locked()


def test_sesion_no_iniciada_revierte_a_esperando_copilot(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: FakeCopilotDriver(sesion=False))

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_COPILOT"  # nunca se envió nada -- seguro reintentar
    assert item["copilot_error"]
    assert item["copilot_chat_url"] is None


def test_candado_de_un_solo_navegador(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "PMST02B", "modelo_resuelto": "PMST02B", "estado": "PENDIENTE",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "PMST02B", estado="ESPERANDO_COPILOT", prompt_preparado=1, prompt_version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
            preparado_en=ahora, fuentes_json='{"modelo": "PMST02B", "sku_ingresado": null, "descripcion": "d", '
            '"especificaciones": ["Spec A"], "medida": "1x1", "peso": "1kg", '
            '"imagen": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
            '"manual": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
            '"observaciones": []}',
            actualizado_at=ahora,
        )
    # El primer driver nunca "termina" (esperar_respuesta bloquea de verdad)
    # -- se simula reteniendo el lock manualmente en vez de bloquear un hilo.
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: FakeCopilotDriver(respuestas=[FICHA_VALIDA]))
    assert bridge._estado(0).driver_lock.acquire(blocking=False)
    try:
        with pytest.raises(TogroupCopilotOcupadoError):
            bridge.iniciar_envio(settings, "b1", "PMST02B")
    finally:
        bridge._estado(0).driver_lock.release()


# --------------------------------------------------------------------------
# Envío inicial: FICHA / AUDITORIA / INVALIDA / timeout incierto
# --------------------------------------------------------------------------

def test_envio_inicial_ficha_valida_marca_listo_y_conserva_medida_peso(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    assert item["especificaciones"] == "Tipo;Taladro;Voltaje;220V"
    assert item["aplicacion"] == "Uso general."
    assert item["medida"] == "10x10cm"  # nunca lo toca Copilot
    assert item["peso"] == "1.5kg"
    assert item["copilot_chat_url"].startswith("https://m365.cloud.microsoft/chat/conversation/")
    assert item["copilot_intentos"] == 1
    assert item["perfil_copilot"] == settings.COPILOT_MODEL_NOMBRE
    assert fake.modelo_seleccionado == 1
    assert fake.enviados == [
        (bridge.pipeline.obtener_prompt(settings, "b1", "TAC0501"))["prompt"]
    ]
    # Fase 2026-09-15: LISTO es terminal de verdad -- borra el chat (mejor esfuerzo).
    assert fake.chats_eliminados == [item["copilot_chat_url"]]


def test_envio_inicial_ficha_valida_con_un_solo_item_avisa_lote_listo(tmp_path, monkeypatch):
    """T10 del plan de conexión de pantallas: único item del lote, llega a
    LISTO -> ya no queda ningún item activo -> avisa "lote listo" una vez."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    with history_db.session(settings.META_DB_PATH) as conn:
        notis = conn.execute("SELECT * FROM notifications WHERE tipo = 'TOGROUP_LOTE_LISTO'").fetchall()
    assert len(notis) == 1
    assert notis[0]["referencia"] == "b1:lote-listo"
    assert notis[0]["mensaje"] == "Lote TOGroup listo: 1 ficha(s) para revisar"
    assert notis[0]["enlace"] == "/administracion/fichas-togroup?batch=b1"


def test_envio_inicial_ficha_valida_con_otro_item_esperando_copilot_no_avisa_lote_listo(tmp_path, monkeypatch):
    """Un segundo item del MISMO lote sigue en ESPERANDO_COPILOT (todavía sin
    worker que lo tome) -- el lote no está listo de verdad, así que no debe
    avisarse todavía aunque el primer item ya haya terminado."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "PMST02B", "modelo_resuelto": "PMST02B", "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    with history_db.session(settings.META_DB_PATH) as conn:
        notis = conn.execute("SELECT * FROM notifications WHERE tipo = 'TOGROUP_LOTE_LISTO'").fetchall()
    assert notis == []


def test_envio_inicial_respuesta_auditoria(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=["AUDITORIA: ¿Qué voltaje usa el modelo, 110V o 220V?"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_AUDITORIA"
    assert item["pregunta_auditoria"] == "¿Qué voltaje usa el modelo, 110V o 220V?"
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
        # Notificaciones (fase 2026-09-04): llegar a ESPERANDO_AUDITORIA debe
        # crear una notificación in-app apuntando a la ficha TOGroup.
        notis = conn.execute(
            "SELECT * FROM notifications WHERE tipo = 'COPILOT_ESPERANDO_AUDITORIA'"
        ).fetchall()
    assert len(auditorias) == 1
    assert auditorias[0]["estado"] == "PENDIENTE"
    assert notis and notis[0]["referencia"] == "b1:TAC0501"
    # El enlace tiene que apuntar a la ruta real registrada (con el batch_id
    # correcto) -- nunca a "/togroup", que no existe (404). Fase 2026-09-15:
    # apunta además al item exacto, no solo al lote entero.
    assert notis[0]["enlace"] == "/administracion/fichas-togroup?batch=b1&item=TAC0501"
    # Fase 2026-09-15: ESPERANDO_AUDITORIA reabre la MISMA conversación más
    # tarde (`_conducir_reanudacion_auditoria`) -- nunca se borra el chat acá.
    assert fake.chats_eliminados == []


def test_fallo_al_borrar_el_chat_no_afecta_el_resultado_ya_guardado(tmp_path, monkeypatch):
    """Fase 2026-09-15: `eliminar_chat` es mejor esfuerzo, nunca bloqueante --
    mismo criterio que las notificaciones push (CLAUDE.md sección 2). Un
    fallo real de Selenium ahí (elemento no encontrado, timeout) no debe
    tumbar el LISTO ya persistido."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA], fallar_en={"eliminar_chat"})
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    assert item["especificaciones"] == "Tipo;Taladro;Voltaje;220V"
    assert fake.chats_eliminados == []  # el intento falló, nunca se registró


def test_envio_inicial_respuesta_invalida_marca_error_certero(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(respuestas=["esto no tiene ninguna etiqueta reconocida"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR"
    assert item["respuesta_cruda_copilot"] == "esto no tiene ninguna etiqueta reconocida"
    assert item["copilot_error"]
    # 2026-09-18: a diferencia de LISTO, ERROR por respuesta mal formada NO
    # borra el chat -- `enviar_correccion_manual` reabre esta MISMA
    # conversación para pedirle a Copilot que reformatee (ver su docstring).
    assert fake.chats_eliminados == []
    assert item["copilot_chat_url"]


def test_timeout_tras_enviar_marca_error_requiere_revision_no_reenvia(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(fallar_en={"esperar_respuesta"})
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    # se capturó ANTES de esperar (esperar_url_conversacion_especifica corre
    # antes de esperar_respuesta).
    assert item["copilot_chat_url"].startswith("https://m365.cloud.microsoft/chat/conversation/")
    assert fake.enviados, "el prompt sí se llegó a enviar -- por eso NO se reintenta solo"
    # Fase 2026-09-15: la URL específica SÍ se confirmó antes del timeout de
    # esperar_respuesta -- ERROR_REQUIERE_REVISION es terminal, borra el chat.
    assert fake.chats_eliminados == [item["copilot_chat_url"]]
    # Único item del lote, terminó en ERROR_REQUIERE_REVISION -- avisa igual.
    with history_db.session(settings.META_DB_PATH) as conn:
        notis = conn.execute("SELECT * FROM notifications WHERE tipo = 'TOGROUP_LOTE_LISTO'").fetchall()
    assert len(notis) == 1

    # Un segundo intento de /start debe rechazarse -- nunca reenvío automático.
    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.iniciar_envio(settings, "b1", "TAC0501")


def test_navegador_cerrado_durante_espera_marca_incierto(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(fallar_en={"esperar_respuesta"})
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    assert _item(settings, "b1", "TAC0501")["estado"] == "ERROR_REQUIERE_REVISION"
    # Notificación inmediata (a diferencia de "lote listo", que solo avisa al
    # terminar el lote entero) -- el caso más confuso de los tres, porque no
    # se sabe si el mensaje llegó a Copilot.
    with history_db.session(settings.META_DB_PATH) as conn:
        notis = conn.execute(
            "SELECT * FROM notifications WHERE tipo = 'COPILOT_ITEM_REQUIERE_REVISION'"
        ).fetchall()
    assert len(notis) == 1
    assert notis[0]["referencia"] == "b1:TAC0501:revision"
    assert "TAC0501" in notis[0]["mensaje"]
    assert "Resultado incierto" in notis[0]["mensaje"]
    assert notis[0]["enlace"] == "/administracion/fichas-togroup?batch=b1&item=TAC0501"


def test_falla_antes_de_enviar_por_seleccionar_modelo_es_reintentable(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    fake = FakeCopilotDriver(fallar_en={"seleccionar_modelo"})
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_COPILOT"  # nada se envió
    assert not fake.enviados


def test_iniciar_envio_rechaza_item_que_no_esta_esperando_copilot(tmp_path):
    settings = _settings(tmp_path)
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="SCRAPEANDO", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "SCRAPEANDO",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.iniciar_envio(settings, "b1", "TAC0501")


def test_iniciar_envio_sin_prompt_preparado(tmp_path):
    settings = _settings(tmp_path)
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
    with pytest.raises(TogroupFuentesNoDisponiblesError):
        bridge.iniciar_envio(settings, "b1", "TAC0501")


# --------------------------------------------------------------------------
# Respuesta de auditoría
# --------------------------------------------------------------------------

def _llevar_a_esperando_auditoria(settings, batch_id, codigo, modelo, monkeypatch, pregunta="¿110V o 220V?"):
    _preparar_item_esperando_copilot(settings, batch_id, codigo, modelo)
    fake = FakeCopilotDriver(respuestas=[f"AUDITORIA: {pregunta}"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    bridge.iniciar_envio(settings, batch_id, codigo)
    _esperar_hilo()
    assert _item(settings, batch_id, codigo)["estado"] == "ESPERANDO_AUDITORIA"
    return fake


def test_audit_answer_no_toca_selenium_ni_el_lock_dentro_del_request(tmp_path, monkeypatch):
    """Fase 2B.1: `enviar_respuesta_auditoria` guarda y marca
    LISTA_PARA_REANUDAR, nunca dispara Selenium dentro del request -- el
    lock queda libre y `fake.secuencia` sigue vacía después de llamarla."""
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    fake.secuencia.clear()  # limpiar lo que dejó el envío inicial -- solo interesa desde acá

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")

    assert fake.secuencia == []  # nada de Selenium se llamó todavía
    assert not bridge._estado(0).driver_lock.locked()
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTA_PARA_REANUDAR"
    assert item["copilot_queue_enabled"] == 1
    assert item["copilot_queued_at"]
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    assert auditorias[0]["estado"] == "RESPONDIDA"
    assert auditorias[0]["respuesta"] == "220V"


def test_audit_answer_reabre_el_mismo_chat_y_marca_listo(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    fake.respuestas.append(FICHA_VALIDA)
    chat_url_original = _item(settings, "b1", "TAC0501")["copilot_chat_url"]

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")
    # El coordinador (o, en esta prueba, la llamada directa a su único punto
    # de entrada) es quien de verdad conduce Selenium -- nunca el request.
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    assert fake.chats_abiertos == [chat_url_original]
    assert fake.enviados[-1] == "220V"
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    assert item["pregunta_auditoria"] is None
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    assert len(auditorias) == 1
    assert auditorias[0]["estado"] == "RESPONDIDA"
    assert auditorias[0]["respuesta"] == "220V"
    # Fase 2026-09-15: la reanudación SÍ conoce el chat_url (es la conversación
    # reabierta) -- LISTO al final de una auditoría también borra el chat.
    assert fake.chats_eliminados == [chat_url_original]


def test_descripcion_corregida_se_aplica_solo_si_copilot_la_manda(tmp_path, monkeypatch):
    """Séptima etiqueta (fase 2026-09-28): se guarda cuando Copilot la manda
    tras resolver la auditoría, y un LISTO posterior SIN esa etiqueta no
    borra la corrección ya guardada -- ausencia = "sigue valiendo", nunca
    "deshacer un turno anterior"."""
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    fake.respuestas.append(FICHA_VALIDA + "DESCRIPCION: Taladro 220V (corregida).\n")

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")
    bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    assert item["descripcion_corregida"] == "Taladro 220V (corregida)."

    # Un reprocesamiento posterior sin la etiqueta no debe borrar la corrección.
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", estado="ESPERANDO_COPILOT")
    bridge._aplicar_respuesta(settings, "b1", "TAC0501", "TAC0501", FICHA_VALIDA, worker_id=0)
    assert _item(settings, "b1", "TAC0501")["descripcion_corregida"] == "Taladro 220V (corregida)."


def test_auditorias_consecutivas_crean_una_fila_por_ronda(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(
        settings, "b1", "TAC0501", "TAC0501", monkeypatch, pregunta="¿Primera pregunta?",
    )
    fake.respuestas.append("AUDITORIA: ¿Segunda pregunta?")

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "primera respuesta")
    bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_AUDITORIA"
    assert item["pregunta_auditoria"] == "¿Segunda pregunta?"
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    assert [a["estado"] for a in auditorias] == ["RESPONDIDA", "PENDIENTE"]


def test_audit_answer_modelo_equivocado_se_rechaza(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    with pytest.raises(TogroupCopilotAuditoriaModeloInvalidoError):
        bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "OTRO_MODELO", "220V")
    # Nunca se tocó el item -- sigue esperando auditoría con la misma pregunta.
    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_AUDITORIA"


def test_audit_answer_vacia_se_rechaza(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "   ")


def test_audit_answer_sin_auditoria_pendiente_se_rechaza(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")  # nunca se envió
    with pytest.raises(TogroupCopilotItemEstadoInvalidoError):
        bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")


def test_audit_answer_falla_al_reabrir_chat_revierte_sin_perder_la_pregunta(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch, pregunta="¿110V o 220V?")
    fake.fallar_en = {"abrir_chat"}

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")
    bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_AUDITORIA"  # nada se envió -- se puede reintentar
    assert item["pregunta_auditoria"] == "¿110V o 220V?"
    assert len(fake.enviados) == 1, "solo el prompt inicial -- la respuesta '220V' nunca llegó a enviarse"
    # TG10911576 (2026-09-09): sin esta auditoría PENDIENTE nueva,
    # `enviar_respuesta_auditoria` nunca vuelve a encontrar una pendiente --
    # la pregunta quedaría visible pero irrespondible para siempre.
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    assert [a["estado"] for a in auditorias] == ["RESPONDIDA", "PENDIENTE"]
    assert auditorias[-1]["pregunta"] == "¿110V o 220V?"
    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V otra vez")  # ya no es callejón sin salida


def test_reanudacion_no_falla_si_el_mensaje_de_usuario_tarda_en_aparecer(tmp_path, monkeypatch):
    """Fix 1 (TG10911576, 2026-09-09): el DOM de la conversación reabierta
    puede tardar en pintar el historial -- un solo intento de
    `tiene_mensaje_usuario` es una condición de carrera. `esperar_mensaje_usuario`
    debe esperar y no revertir el item si el mensaje aparece a tiempo."""
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    fake.respuestas.append(FICHA_VALIDA)
    fake.polls_hasta_mensaje_usuario = 5  # tarda unos polls, pero aparece

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    assert fake.enviados[-1] == "220V"


def test_reanudacion_por_timeout_real_del_mensaje_de_usuario_revierte_y_deja_pendiente(tmp_path, monkeypatch):
    """Fix 1 + Fix 2 juntos: si el mensaje de usuario nunca aparece (timeout
    real, no una demora), el item vuelve a ESPERANDO_AUDITORIA Y queda una
    auditoría PENDIENTE nueva con la misma pregunta para reintentar."""
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch, pregunta="¿110V o 220V?")
    fake.mensaje_usuario_presente = False  # nunca aparece

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    _esperar_hilo()

    assert tomo_algo is True
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_AUDITORIA"
    assert item["pregunta_auditoria"] == "¿110V o 220V?"
    assert len(fake.enviados) == 1, "solo el prompt inicial -- la respuesta '220V' nunca llegó a enviarse"
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    assert [a["estado"] for a in auditorias] == ["RESPONDIDA", "PENDIENTE"]
    assert auditorias[-1]["pregunta"] == "¿110V o 220V?"


# --------------------------------------------------------------------------
# Recuperación tras reinicio
# --------------------------------------------------------------------------

def test_recuperacion_marca_enviando_y_procesando_como_error_requiere_revision(tmp_path):
    settings = _settings(tmp_path)
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [
            {"codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "ENVIANDO_COPILOT",
             "observacion_resolucion": None, "actualizado_at": ahora},
            {"codigo_ingresado": "PMST02B", "modelo_resuelto": "PMST02B", "estado": "PROCESANDO_COPILOT",
             "observacion_resolucion": None, "actualizado_at": ahora},
            {"codigo_ingresado": "YA_LISTO", "modelo_resuelto": "YA_LISTO", "estado": "LISTO",
             "observacion_resolucion": None, "actualizado_at": ahora},
        ])

    recuperados = bridge.recuperar_copilot_interrumpidos(settings)

    assert set(recuperados) == {"b1/TAC0501", "b1/PMST02B"}
    assert _item(settings, "b1", "TAC0501")["estado"] == "ERROR_REQUIERE_REVISION"
    assert _item(settings, "b1", "PMST02B")["estado"] == "ERROR_REQUIERE_REVISION"
    assert _item(settings, "b1", "YA_LISTO")["estado"] == "LISTO"  # nunca tocado
    # Fase 2026-09-15: tras la recuperación no queda ningún item activo en
    # b1 -- avisa, igual que si hubiera terminado por el camino normal.
    with history_db.session(settings.META_DB_PATH) as conn:
        notis = conn.execute("SELECT * FROM notifications WHERE tipo = 'TOGROUP_LOTE_LISTO'").fetchall()
    assert len(notis) == 1
    assert notis[0]["referencia"] == "b1:lote-listo"


def test_recuperacion_conserva_esperando_auditoria(tmp_path):
    settings = _settings(tmp_path)
    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "ESPERANDO_AUDITORIA",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", pregunta_auditoria="¿110V o 220V?",
            copilot_chat_url="fake://copilot/chat/1", actualizado_at=ahora,
        )

    recuperados = bridge.recuperar_copilot_interrumpidos(settings)

    assert recuperados == []
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_AUDITORIA"
    assert item["pregunta_auditoria"] == "¿110V o 220V?"
    assert item["copilot_chat_url"] == "fake://copilot/chat/1"


# --------------------------------------------------------------------------
# Estado del bridge (`GET /status`)
# --------------------------------------------------------------------------

def test_estado_bridge_sin_nada_configurado(tmp_path):
    settings = _settings(tmp_path, COPILOT_CHROME_PROFILE_DIR=None)
    estado = bridge.estado_bridge(settings)
    assert estado["configurado"] is False
    assert estado["navegador_abierto"] is False
    assert estado["ejecucion_activa"] is False
    assert estado["candado_interproceso_ocupado"] is False
    assert estado["candado_interproceso_proposito"] is None


def test_estado_bridge_reporta_candado_interproceso_tomado(tmp_path, monkeypatch):
    """Lectura en memoria del propio proceso -- no toca el archivo de lock ni
    intenta adquirirlo (nunca debe abrir/cerrar Chrome ni Selenium)."""
    settings = _settings(tmp_path)
    info = copilot_process_lock.CopilotLockInfo(
        pid=os.getpid(), proposito="coordinador", adquirido_en=datetime.now().isoformat(),
        id_adquisicion="test-id",
    )
    candado_falso = object.__new__(copilot_process_lock.CandadoAbierto)
    candado_falso.info = info
    monkeypatch.setattr(bridge._estado(0), "candado_interproceso", candado_falso)
    estado = bridge.estado_bridge(settings)
    assert estado["candado_interproceso_ocupado"] is True
    assert estado["candado_interproceso_proposito"] == "coordinador"


def test_estado_bridge_reporta_item_activo(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    # esperar_respuesta nunca se resuelve en esta prueba: se retiene el lock
    # a mano para simular una ejecución en curso sin bloquear el hilo de test.
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", estado="PROCESANDO_COPILOT", actualizado_at=datetime.now().isoformat(),
        )
    estado = bridge.estado_bridge(settings)
    assert estado["ejecucion_activa"] is True
    assert estado["batch_id_activo"] == "b1"
    assert estado["estado_item_activo"] == "PROCESANDO_COPILOT"


# --------------------------------------------------------------------------
# Fase 2B.1, corrección 4: adjuntos + prompt en el mismo turno.
# --------------------------------------------------------------------------

def _preparar_item_con_adjuntos(
    settings: Settings, batch_id: str, codigo: str, modelo: str, tmp_path: Path,
    *, con_imagen: bool = True, con_manual: bool = True, especificaciones=None,
) -> Settings:
    """Como `_preparar_item_esperando_copilot`, pero con TOGROUP_PIPELINE_DIR
    real (archivos de verdad bajo BASURA_UI) para ejercer
    `togroup_attachment_service` de punta a punta."""
    pipeline_dir = tmp_path / "pipeline"
    basura_ui = pipeline_dir / "BASURA_UI"
    basura_ui.mkdir(parents=True)
    s = settings.model_copy(update={"TOGROUP_PIPELINE_DIR": pipeline_dir})

    imagen_json = '{"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}'
    if con_imagen:
        carpeta = basura_ui / f"{modelo}_ALLI"
        carpeta.mkdir()
        (carpeta / f"{modelo}_A.jpg").write_bytes(b"contenido de imagen")
        imagen_json = (
            '{"encontrada": true, "nombre_archivo": "%s_A.jpg", '
            '"ruta_relativa": "%s_ALLI/%s_A.jpg", "observacion": "OK"}' % (modelo, modelo, modelo)
        )
    manual_json = '{"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}'
    if con_manual:
        carpeta = basura_ui / f"{modelo}_MAN"
        carpeta.mkdir()
        (carpeta / f"{modelo}_UNIDO.pdf").write_bytes(b"%PDF-1.4 contenido de manual")
        manual_json = (
            '{"encontrada": true, "nombre_archivo": "%s_UNIDO.pdf", '
            '"ruta_relativa": "%s_MAN/%s_UNIDO.pdf", "observacion": "OK"}' % (modelo, modelo, modelo)
        )

    specs = especificaciones if especificaciones is not None else ["Spec A"]
    ahora = datetime.now().isoformat()
    with history_db.session(s.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id=batch_id, usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, batch_id, [{
            "codigo_ingresado": codigo, "modelo_resuelto": modelo, "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, batch_id, codigo, prompt_preparado=1, preparado_en=ahora,
            prompt_version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
            fuentes_json=(
                '{"modelo": "%s", "sku_ingresado": null, "descripcion": "d", "especificaciones": %s, '
                '"medida": "10x10", "peso": "1kg", "imagen": %s, "manual": %s, "observaciones": []}'
            ) % (modelo, json.dumps(specs), imagen_json, manual_json),
            medida="10x10cm", peso="1.5kg", actualizado_at=ahora,
        )
    return s


def test_adjunta_imagen_y_manual_antes_de_escribir_el_prompt(tmp_path, monkeypatch):
    settings = _preparar_item_con_adjuntos(_settings(tmp_path), "b1", "TAC0501", "TAC0501", tmp_path)
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"
    assert {p.name for p in fake.adjuntados} == {"TAC0501_A.jpg", "TAC0501_UNIDO.pdf"}
    # Mismo turno: nuevo_chat -> modelo -> AMBOS adjuntos -> esperar_adjuntos
    # -> UN SOLO enviar_prompt -- nunca antes de terminar los adjuntos, nunca
    # dos veces, nunca en mensajes separados.
    orden = [paso.split(":")[0] for paso in fake.secuencia]
    ultimo_adjuntar = max(i for i, p in enumerate(orden) if p == "adjuntar_archivo")
    assert orden.count("adjuntar_archivo") == 2
    assert orden.index("esperar_adjuntos_listos") > ultimo_adjuntar
    assert orden.count("enviar_prompt") == 1
    assert orden.index("enviar_prompt") > orden.index("esperar_adjuntos_listos")
    assert json.loads(item["adjuntos_snapshot_json"])["modelo"] == "TAC0501"


def test_adjunto_con_error_de_carga_impide_el_envio(tmp_path, monkeypatch):
    settings = _preparar_item_con_adjuntos(_settings(tmp_path), "b1", "TAC0501", "TAC0501", tmp_path)
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA], error_carga_adjunto=True)
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    # Copilot rechazó el archivo en sí -- el archivo no cambia solo en disco,
    # así que ESPERANDO_COPILOT (con la cola habilitada) haría que el
    # coordinador reintentara el mismo adjunto para siempre. Requiere
    # revisión manual, nunca un reintento automático.
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert "enviar_prompt" not in fake.secuencia
    assert not fake.enviados

    with history_db.session(settings.META_DB_PATH) as conn:
        elegible = history_db.get_togroup_item_esperando_copilot_mas_antiguo(
            conn, prompt_version_autorizada=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA,
        )
    assert elegible is None  # el coordinador nunca lo vuelve a tomar solo


def test_coordinador_no_reintenta_en_bucle_un_adjunto_rechazado_tras_reinicio(tmp_path, monkeypatch):
    """Incidente TG10911576 (2026-09-05): un item quedó en ESPERANDO_COPILOT
    con `copilot_queue_enabled=1` (encendido por un `iniciar_envio` manual
    ANTERIOR a un reinicio del backend -- nunca se apaga solo). Al reiniciar,
    el coordinador lo toma de nuevo en su primer tick -- eso es correcto y
    esperado (`copilot_queue_enabled=1` significa "seguí intentando"). El bug
    real era que, tras fallar por el mismo adjunto rechazado, un SEGUNDO tick
    volvía a tomarlo -- porque el driver real corta la espera DENTRO de
    `esperar_adjuntos_listos` (ver `FakeCopilotDriver.esperar_adjuntos_listos`
    arriba), no en el chequeo posterior de `_adjuntar_todo_o_nada`. Reproduce
    la ruta exacta vía `procesar_siguiente_de_cola` -- el único punto de
    entrada que el coordinador de fondo llama en cada tick -- nunca llama
    directo a `iniciar_envio`."""
    settings = _preparar_item_con_adjuntos(_settings(tmp_path), "b1", "TG10911576", "TG10911576", tmp_path)
    # Simula el estado real encontrado en producción: ya en cola desde ANTES
    # del reinicio (nunca se llega a `iniciar_envio` en este test -- el
    # backend arranca con el item ya así en disco).
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(
            conn, "b1", "TG10911576", copilot_queue_enabled=1, copilot_queued_at="2026-09-05T08:19:48",
        )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA], error_carga_adjunto=True)
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    # Primer tick del coordinador tras el reinicio: lo toma (correcto) y
    # falla contra el mismo adjunto rechazado.
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)
    assert tomo_algo is True
    item = _item(settings, "b1", "TG10911576")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert "enviar_prompt" not in fake.secuencia

    # Segundo tick: el bug relanzaba el mismo item sin fin. Con el fix, no
    # hay nada elegible -- `procesar_siguiente_de_cola` no toma nada.
    tomo_algo_de_nuevo = bridge.procesar_siguiente_de_cola(settings)
    assert tomo_algo_de_nuevo is False
    item_final = _item(settings, "b1", "TG10911576")
    assert item_final["estado"] == "ERROR_REQUIERE_REVISION"  # no cambió: no se reintentó


def test_texto_tecnico_faltante_bloquea_el_envio(tmp_path, monkeypatch):
    settings = _preparar_item_con_adjuntos(
        _settings(tmp_path), "b1", "TAC0501", "TAC0501", tmp_path, especificaciones=[],
    )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert fake.secuencia == []  # nunca se tocó Selenium
    assert "texto técnico" in item["copilot_error"]
    # Fase 2026-09-15: único item del lote, terminó en ERROR_REQUIERE_REVISION
    # -- antes nadie avisaba que el lote ya no tenía nada activo.
    with history_db.session(settings.META_DB_PATH) as conn:
        notis = conn.execute("SELECT * FROM notifications WHERE tipo = 'TOGROUP_LOTE_LISTO'").fetchall()
    assert len(notis) == 1
    assert notis[0]["mensaje"] == "Lote TOGroup terminado: 1 ficha(s) requieren revisión"


def test_manual_faltante_se_declara_sin_inventar(tmp_path, monkeypatch):
    settings = _preparar_item_con_adjuntos(
        _settings(tmp_path), "b1", "TAC0501", "TAC0501", tmp_path, con_manual=False,
    )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"  # continúa -- el manual es opcional
    assert {p.name for p in fake.adjuntados} == {"TAC0501_A.jpg"}


def test_multiples_imagenes_bloquean_el_envio(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    pipeline_dir = tmp_path / "pipeline"
    basura_ui = pipeline_dir / "BASURA_UI"
    carpeta = basura_ui / "TAC0501_ALLI"
    carpeta.mkdir(parents=True)
    (carpeta / "TAC0501_A.jpg").write_bytes(b"img1")
    (carpeta / "TAC0501_A.png").write_bytes(b"img2")
    settings = settings.model_copy(update={"TOGROUP_PIPELINE_DIR": pipeline_dir})

    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", prompt_preparado=1, prompt_version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA, preparado_en=ahora,
            fuentes_json=(
                '{"modelo": "TAC0501", "sku_ingresado": null, "descripcion": "d", "especificaciones": ["Spec A"], '
                '"medida": "10x10", "peso": "1kg", '
                '"imagen": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                '"manual": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                '"observaciones": ["Imagen: Conflicto: 2 imagenes MODELO_A"]}'
            ),
            medida="10x10cm", peso="1.5kg", actualizado_at=ahora,
        )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert fake.secuencia == []


def test_adjunto_path_traversal_rechazado_impide_envio(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    pipeline_dir = tmp_path / "pipeline"
    (pipeline_dir / "BASURA_UI").mkdir(parents=True)
    (pipeline_dir / "secreto.txt").write_bytes(b"fuera de BASURA_UI")
    settings = settings.model_copy(update={"TOGROUP_PIPELINE_DIR": pipeline_dir})

    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", prompt_preparado=1, prompt_version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA, preparado_en=ahora,
            fuentes_json=(
                '{"modelo": "TAC0501", "sku_ingresado": null, "descripcion": "d", "especificaciones": ["Spec A"], '
                '"medida": "10x10", "peso": "1kg", '
                '"imagen": {"encontrada": true, "nombre_archivo": "secreto.txt", '
                '"ruta_relativa": "../secreto.txt", "observacion": "OK"}, '
                '"manual": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                '"observaciones": []}'
            ),
            medida="10x10cm", peso="1.5kg", actualizado_at=ahora,
        )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert fake.secuencia == []


def test_adjunto_extension_no_permitida_rechazada(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    pipeline_dir = tmp_path / "pipeline"
    basura_ui = pipeline_dir / "BASURA_UI"
    carpeta = basura_ui / "TAC0501_ALLI"
    carpeta.mkdir(parents=True)
    (carpeta / "TAC0501_A.exe").write_bytes(b"no es una imagen")
    settings = settings.model_copy(update={"TOGROUP_PIPELINE_DIR": pipeline_dir})

    ahora = datetime.now().isoformat()
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.create_togroup_batch(
            conn, batch_id="b1", usuario="qa", creado_at=ahora, codigos_json="[]",
            workers_copilot=1, estado="ESPERANDO_COPILOT", paso_actual=None, error=None, actualizado_at=ahora,
        )
        history_db.insert_togroup_batch_items(conn, "b1", [{
            "codigo_ingresado": "TAC0501", "modelo_resuelto": "TAC0501", "estado": "ESPERANDO_COPILOT",
            "observacion_resolucion": None, "actualizado_at": ahora,
        }])
        history_db.update_togroup_batch_item(
            conn, "b1", "TAC0501", prompt_preparado=1, prompt_version=togroup_prompt_templates.PROMPT_TEMPLATE_VERSION_COLA_AUTORIZADA, preparado_en=ahora,
            fuentes_json=(
                '{"modelo": "TAC0501", "sku_ingresado": null, "descripcion": "d", "especificaciones": ["Spec A"], '
                '"medida": "10x10", "peso": "1kg", '
                '"imagen": {"encontrada": true, "nombre_archivo": "TAC0501_A.exe", '
                '"ruta_relativa": "TAC0501_ALLI/TAC0501_A.exe", "observacion": "OK"}, '
                '"manual": {"encontrada": false, "nombre_archivo": null, "ruta_relativa": null, "observacion": "no"}, '
                '"observaciones": []}'
            ),
            medida="10x10cm", peso="1.5kg", actualizado_at=ahora,
        )
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert fake.secuencia == []


# --------------------------------------------------------------------------
# Fase 2C: candado interproceso real -- si otro proceso (ej. el diagnóstico
# manual) lo tiene, NINGUNA ruta de Copilot reserva un item, cambia su
# estado, genera un token, incrementa intentos ni abre un WebDriver. Usa el
# MISMO módulo (`app.core.copilot_process_lock`) que integra el bridge, sobre
# `settings.LOCK_DIR` -- nunca un mock del candado.
# --------------------------------------------------------------------------

def test_iniciar_envio_con_candado_interproceso_ocupado_no_modifica_el_item(tmp_path):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)

    with copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        with pytest.raises(TogroupCopilotOcupadoError):
            bridge.iniciar_envio(settings, "b1", "TAC0501")

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_COPILOT"  # nunca se reservó
    assert item["copilot_intentos"] == 0  # ítem 9: no se incrementó
    assert item["copilot_execution_token"] is None  # ítem 8: no se generó
    assert not bridge._estado(0).driver_lock.locked()  # también se liberó el lock en-proceso


def test_procesar_siguiente_de_cola_con_candado_ocupado_no_toca_nada(tmp_path, monkeypatch):
    """Ítems 5/8/9/10: coordinador con el candado interproceso ocupado -- no
    consulta ni modifica items elegibles, no genera token, no incrementa
    intentos, no abre WebDriver."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", copilot_queue_enabled=1)
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: (_ for _ in ()).throw(
        AssertionError("ítem 10: no debía intentar abrir un WebDriver con el candado ocupado")
    ))
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)

    with copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        tomo_algo = bridge.procesar_siguiente_de_cola(settings)

    assert tomo_algo is False
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_COPILOT"
    assert item["copilot_intentos"] == 0
    assert item["copilot_execution_token"] is None
    assert not bridge._estado(0).driver_lock.locked()


def test_reanudacion_de_auditoria_con_candado_ocupado_no_modifica_el_item(tmp_path, monkeypatch):
    """Ítem 7: la reanudación tras una auditoría respondida (la única ruta
    real de `enviar_respuesta_auditoria`, que en sí misma nunca toca
    Selenium) tampoco avanza si el candado interproceso está ocupado."""
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")
    estado_antes = _item(settings, "b1", "TAC0501")["estado"]
    assert estado_antes == "LISTA_PARA_REANUDAR"
    fake.secuencia.clear()
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)

    with copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        tomo_algo = bridge.procesar_siguiente_de_cola(settings)

    assert tomo_algo is False
    assert fake.secuencia == []  # nunca se tocó Selenium
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTA_PARA_REANUDAR"  # no cambió
    assert not bridge._estado(0).driver_lock.locked()


def test_solo_reanudar_nunca_toma_un_item_nuevo_pero_si_reanuda_la_respuesta(tmp_path, monkeypatch):
    """Sin coordinador, responder una auditoría dispara solo esto: reanuda lo
    respondido y jamás envía un ESPERANDO_COPILOT habilitado de paso."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", copilot_queue_enabled=1)
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: (_ for _ in ()).throw(
        AssertionError("no debía abrir Chrome: no hay nada que reanudar")
    ))
    assert bridge.procesar_siguiente_de_cola(settings, solo_reanudar=True) is False
    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_COPILOT"

    fake = _llevar_a_esperando_auditoria(settings, "b2", "TAC0502", "TAC0502", monkeypatch)
    bridge.enviar_respuesta_auditoria(settings, "b2", "TAC0502", "TAC0502", "220V")
    fake.respuestas.append(FICHA_VALIDA)
    assert bridge.procesar_siguiente_de_cola(settings, solo_reanudar=True) is True
    assert _item(settings, "b2", "TAC0502")["estado"] == "LISTO"
    assert _item(settings, "b1", "TAC0501")["estado"] == "ESPERANDO_COPILOT"  # el nuevo, intacto


def test_procesar_siguiente_de_cola_continua_normal_tras_liberar_el_candado(tmp_path, monkeypatch):
    """Ítem 17: una vez liberado el candado interproceso, el coordinador
    procesa con total normalidad -- el intento previo ocupado no deja
    ningún residuo (ni en `_driver_lock` ni en el candado real)."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", copilot_queue_enabled=1)
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)

    with copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        assert bridge.procesar_siguiente_de_cola(settings) is False

    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    tomo_algo = bridge.procesar_siguiente_de_cola(settings)

    assert tomo_algo is True
    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"


def test_procesar_siguiente_de_cola_nunca_adquiere_el_candado_dos_veces(tmp_path, monkeypatch):
    """Ítem 18: ninguna doble adquisición accidental dentro del mismo flujo
    -- se instrumenta `intentar_adquirir_manual` para contar llamadas reales
    durante un ciclo completo (envío inicial exitoso)."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", copilot_queue_enabled=1)
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    llamadas = []
    original = copilot_process_lock.intentar_adquirir_manual

    def _contado(*a, **k):
        resultado = original(*a, **k)
        llamadas.append(resultado)
        return resultado

    monkeypatch.setattr(bridge.copilot_process_lock, "intentar_adquirir_manual", _contado)

    tomo_algo = bridge.procesar_siguiente_de_cola(settings)

    assert tomo_algo is True
    assert len(llamadas) == 1  # una sola adquisición para todo el ciclo


def test_ninguna_funcion_interna_de_selenium_readquiere_el_candado():
    """Ítem 18 (estático): `_procesar_envio_inicial`/`_conducir_reanudacion_auditoria`
    -- quienes hacen el trabajo real y LIBERAN el candado -- nunca lo
    ADQUIEREN ellas mismas (eso ya lo hizo su llamador). Grep sobre el código
    fuente real del bridge, no una suposición."""
    import inspect
    for funcion in (bridge._procesar_envio_inicial, bridge._conducir_reanudacion_auditoria):
        codigo = inspect.getsource(funcion)
        assert "intentar_adquirir_manual" not in codigo
        assert "copilot_process_lock.adquirir(" not in codigo
        assert "_liberar_candado_interproceso" in codigo  # sí deben liberar


# --------------------------------------------------------------------------
# Fase 2C.1: `enviar_respuesta_auditoria` también escribe SQLite (prepara
# LISTA_PARA_REANUDAR para el coordinador) aunque nunca toque Selenium -- el
# candado interproceso debe bloquear ESA escritura también, no solo el envío
# real. Ítems 1-6 de la sección 7.
# --------------------------------------------------------------------------

def test_enviar_respuesta_auditoria_con_candado_ocupado_no_modifica_nada(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    item_antes = _item(settings, "b1", "TAC0501")
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias_antes = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)

    with copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        with pytest.raises(TogroupCopilotOcupadoError):
            bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")

    item_despues = _item(settings, "b1", "TAC0501")
    # Ítems 2/3/4/5/6: nada cambió -- ni siquiera actualizado_at.
    assert dict(item_despues) == dict(item_antes)
    assert item_despues["estado"] == "ESPERANDO_AUDITORIA"
    assert item_despues["pregunta_auditoria"] == item_antes["pregunta_auditoria"]
    assert item_despues["copilot_queue_enabled"] != 1 or item_antes["copilot_queue_enabled"] == 1
    with history_db.session(settings.META_DB_PATH) as conn:
        auditorias_despues = history_db.list_togroup_item_audits(conn, "b1", "TAC0501")
    # Ítem 1: ninguna escritura SQLite -- ni siquiera en togroup_item_audits
    # (`responder_togroup_item_audit`, que marcaría la pregunta RESPONDIDA).
    assert [dict(a) for a in auditorias_despues] == [dict(a) for a in auditorias_antes]
    assert auditorias_despues[-1]["estado"] == "PENDIENTE"


def test_enviar_respuesta_auditoria_no_bloquea_si_el_worker_propio_esta_ocupado(tmp_path, monkeypatch):
    """Incidente 2026-09-14: a diferencia del test de arriba (candado ocupado
    por un proceso EXTERNO), si `en_curso` de ESTE proceso ya está seteado
    (el coordinador está mandando otro item real) la respuesta de auditoría
    NO debe bloquearse -- ni siquiera intenta tomar el candado, así que ni
    importa que esté ocupado."""
    settings = _settings(tmp_path)
    _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)

    with copilot_process_lock.adquirir(lock_path, proposito="otro_item_en_curso", timeout_seconds=1.0):
        bridge._estado(0).en_curso.update(batch_id="b1", codigo_ingresado="OTRO_MODELO")
        try:
            bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")
        finally:
            bridge._estado(0).en_curso.clear()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTA_PARA_REANUDAR"
    assert item["copilot_queue_enabled"] == 1


def test_enviar_respuesta_auditoria_con_candado_libre_sigue_funcionando(tmp_path, monkeypatch):
    """Confirma que la protección nueva no rompe el camino feliz ya probado
    en `test_audit_answer_no_toca_selenium_ni_el_lock_dentro_del_request`."""
    settings = _settings(tmp_path)
    fake = _llevar_a_esperando_auditoria(settings, "b1", "TAC0501", "TAC0501", monkeypatch)
    fake.secuencia.clear()

    bridge.enviar_respuesta_auditoria(settings, "b1", "TAC0501", "TAC0501", "220V")

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTA_PARA_REANUDAR"
    assert item["copilot_queue_enabled"] == 1


# --------------------------------------------------------------------------
# Fase 2C.1, sección 5: si `threading.Thread.start()` falla, ninguno de los
# dos candados queda retenido y el item vuelve a ESPERANDO_COPILOT -- nunca
# se responde éxito con el item atascado en ENVIANDO_COPILOT.
# --------------------------------------------------------------------------

def test_thread_start_fallido_libera_ambos_candados_y_revierte_el_item(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")

    class _HiloQueNuncaArranca:
        def __init__(self, *a, **k):
            pass

        def start(self):
            raise RuntimeError("no se pudo crear el hilo (simulado)")

    monkeypatch.setattr(bridge.threading, "Thread", _HiloQueNuncaArranca)

    with pytest.raises(RuntimeError, match="no se pudo crear el hilo"):
        bridge.iniciar_envio(settings, "b1", "TAC0501")

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_COPILOT"  # ítem 10: nunca quedó en ENVIANDO_COPILOT
    assert item["copilot_error"]
    assert not bridge._estado(0).driver_lock.locked()  # ítem 9: ambos candados liberados
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with copilot_process_lock.adquirir(lock_path, proposito="verificacion", timeout_seconds=1.0):
        pass  # si el candado interproceso hubiera quedado tomado, esto colgaría hasta el timeout


def test_excepcion_al_escribir_estado_antes_del_hilo_libera_ambos_candados(tmp_path, monkeypatch):
    """Ítem 11: una excepción ENTRE adquirir el candado y crear el hilo
    (acá, un fallo al escribir el UPDATE de estado) también libera todo."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    original = history_db.update_togroup_batch_item
    contador = {"n": 0}

    def _falla_la_primera_vez(conn, batch_id, codigo, **campos):
        contador["n"] += 1
        if contador["n"] == 1:
            raise RuntimeError("fallo simulado de escritura")
        return original(conn, batch_id, codigo, **campos)

    monkeypatch.setattr(bridge.history_db, "update_togroup_batch_item", _falla_la_primera_vez)

    with pytest.raises(RuntimeError, match="fallo simulado de escritura"):
        bridge.iniciar_envio(settings, "b1", "TAC0501")

    assert not bridge._estado(0).driver_lock.locked()
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)
    with copilot_process_lock.adquirir(lock_path, proposito="verificacion", timeout_seconds=1.0):
        pass


def test_todo_vuelve_a_operar_tras_liberar_el_candado(tmp_path, monkeypatch):
    """Ítem 17 (versión amplia): tras liberar el candado, auditoría, envío
    manual Y coordinador vuelven los tres a operar con normalidad -- no solo
    el coordinador (ya cubierto por
    `test_procesar_siguiente_de_cola_continua_normal_tras_liberar_el_candado`)."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    lock_path = copilot_process_lock.ruta_lock(settings.LOCK_DIR)

    with copilot_process_lock.adquirir(lock_path, proposito="otro_dueno", timeout_seconds=1.0):
        with pytest.raises(TogroupCopilotOcupadoError):
            bridge.iniciar_envio(settings, "b1", "TAC0501")

    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)
    bridge.iniciar_envio(settings, "b1", "TAC0501")
    _esperar_hilo()

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "LISTO"


# --------------------------------------------------------------------------
# Pedido 2026-09-26: navegador listo ANTES de tomar un modelo + adjuntos ajenos.
# --------------------------------------------------------------------------

def _habilitar_en_cola(settings: Settings, batch_id: str, codigo: str) -> None:
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, batch_id, codigo, copilot_queue_enabled=1)


def test_navegador_que_no_abre_no_toma_ningun_modelo_y_no_reintenta_en_bucle(tmp_path, monkeypatch):
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _habilitar_en_cola(settings, "b1", "TAC0501")
    creados: list[FakeCopilotDriver] = []

    def crear(s):
        creados.append(FakeCopilotDriver(fallar_en={"abrir_sesion"}))
        return creados[-1]
    monkeypatch.setattr(bridge, "_crear_driver", crear)

    assert bridge.procesar_siguiente_de_cola(settings) is False
    assert bridge.procesar_siguiente_de_cola(settings) is False  # dentro de la espera: ni lo intenta

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ESPERANDO_COPILOT"  # nunca se marcó ENVIANDO_COPILOT
    assert item["copilot_intentos"] == 0
    assert len(creados) == 1
    with history_db.session(settings.META_DB_PATH) as conn:
        avisos = conn.execute("SELECT COUNT(*) FROM notifications WHERE tipo = 'COPILOT_NAVEGADOR_NO_ABRE'").fetchone()[0]
    assert avisos == 1


def test_adjunto_ajeno_en_el_chat_nuevo_bloquea_sin_enviar(tmp_path, monkeypatch):
    settings = _preparar_item_con_adjuntos(_settings(tmp_path), "b1", "TAC0501", "TAC0501", tmp_path)
    _habilitar_en_cola(settings, "b1", "TAC0501")
    fake = FakeCopilotDriver(respuestas=[FICHA_VALIDA], adjuntos_ajenos=["OTRO_MODELO_A.jpg"])
    monkeypatch.setattr(bridge, "_crear_driver", lambda s: fake)

    bridge.procesar_siguiente_de_cola(settings)

    item = _item(settings, "b1", "TAC0501")
    assert item["estado"] == "ERROR_REQUIERE_REVISION"
    assert "OTRO_MODELO_A.jpg" in item["copilot_error"]
    assert fake.enviados == []
    assert fake.adjuntados == []  # ni siquiera se subió lo propio
    assert fake.cerrado  # navegador descartado: el chip ajeno no pasa al siguiente modelo


def test_vaciar_cola_desencola_solo_los_que_esperan_copilot(tmp_path):
    """Pedido 2026-10-28 ("Vaciar cola"): saca de la cola sin tocar estado,
    prompt ni fuentes; un item en otro estado queda igual."""
    settings = _settings(tmp_path)
    _preparar_item_esperando_copilot(settings, "b1", "TAC0501", "TAC0501")
    _preparar_item_esperando_copilot(settings, "b2", "TAC0502", "TAC0502")
    _preparar_item_esperando_copilot(settings, "b3", "TAC0503", "TAC0503")
    with history_db.session(settings.META_DB_PATH) as conn:
        history_db.update_togroup_batch_item(conn, "b1", "TAC0501", copilot_queue_enabled=1, copilot_queued_at="t")
        history_db.update_togroup_batch_item(conn, "b2", "TAC0502", copilot_queue_enabled=1, copilot_queued_at="t")
        history_db.update_togroup_batch_item(
            conn, "b3", "TAC0503", copilot_queue_enabled=1, estado="LISTA_PARA_REANUDAR",
        )
    antes = dict(_item(settings, "b1", "TAC0501"))

    assert bridge.vaciar_cola(settings, "JOLARTE") == 2

    despues = dict(_item(settings, "b1", "TAC0501"))
    assert despues["copilot_queue_enabled"] == 0 and despues["copilot_queued_at"] is None
    assert despues["estado"] == "ESPERANDO_COPILOT"
    assert despues["prompt_preparado"] == antes["prompt_preparado"]
    assert despues["fuentes_json"] == antes["fuentes_json"]
    assert _item(settings, "b3", "TAC0503")["copilot_queue_enabled"] == 1
    assert bridge.cola_pendiente(settings)["esperando_copilot"] == 0
