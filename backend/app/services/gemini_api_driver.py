"""Implementación de `CopilotDriverPort` sobre la API REST de Gemini.

Mismo contrato que `copilot_selenium_driver`, sin navegador: el bridge no se
entera de cuál cerebro tiene delante. Importado PEREZOSAMENTE desde
`copilot_bridge_service._crear_driver` (igual que el de Selenium).

Una "conversación" es un archivo `DATA_DIR/gemini_chats/<id>.json` con el
historial en el formato de la propia API; su "URL" es `gemini://<id>`. Así las
auditorías, las correcciones manuales y el borrado de chats terminados siguen
funcionando igual que con Copilot.

Nunca se escribe la clave en un mensaje de error ni en un log: va solo en la
cabecera `x-goog-api-key`.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import httpx

from app.core.config import Settings
from app.core.exceptions import (
    TogroupCopilotAdjuntoRechazadoError,
    TogroupCopilotSesionNoIniciadaError,
    TogroupCopilotUrlConversacionNoDisponibleError,
)

ESQUEMA = "gemini://"
_API = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
# ponytail: adjuntos inline (la API acepta ~20 MB por petición; en base64 son ~14 MB
# reales). Si un modelo los supera, subir a la Files API (vence a las 48 h).
_LIMITE_ADJUNTOS_BYTES = 14 * 1024 * 1024
# Cuota gratuita: 429/5xx son normales. Esperas entre reintentos, en segundos.
_ESPERAS_REINTENTO_S = (15, 45, 90)
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class GeminiApiDriver:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._dir = Path(settings.DATA_DIR) / "gemini_chats"
        self._chat_id: Optional[str] = None
        self._historial: list[dict[str, Any]] = []
        self._adjuntos: list[tuple[str, dict[str, Any], int]] = []  # (nombre, parte, bytes)
        self._turno: Optional[dict[str, Any]] = None

    # --- sesión ---------------------------------------------------------
    def _clave(self) -> str:
        secreto = self._settings.GEMINI_API_KEY
        clave = secreto.get_secret_value().strip() if secreto else ""
        if not clave:
            raise TogroupCopilotSesionNoIniciadaError("GEMINI_API_KEY no está configurada en el .env.")
        return clave

    def abrir_sesion(self) -> None:
        self._clave()

    def sesion_iniciada(self) -> bool:
        try:
            self._clave()
        except TogroupCopilotSesionNoIniciadaError:
            return False
        return True

    def aviso_limite_diario(self) -> None:
        return None  # el aviso es de Copilot Chat; la API de Gemini responde con su propio error

    def cerrar(self) -> None:
        pass

    def seleccionar_modelo(self) -> None:
        pass  # el modelo va en la URL de cada petición (GEMINI_MODEL)

    # --- conversación ---------------------------------------------------
    def nuevo_chat(self) -> None:
        self._chat_id = uuid.uuid4().hex
        self._historial, self._adjuntos, self._turno = [], [], None

    def _ruta(self, chat_id: str) -> Path:
        return self._dir / f"{chat_id}.json"

    @staticmethod
    def _id_de_url(chat_url: str) -> Optional[str]:
        if not chat_url.startswith(ESQUEMA):
            return None
        chat_id = chat_url[len(ESQUEMA):]
        return chat_id if _ID_RE.match(chat_id) else None

    def abrir_chat(self, chat_url: str) -> None:
        chat_id = self._id_de_url(chat_url)
        if chat_id is None or not self._ruta(chat_id).is_file():
            raise TogroupCopilotUrlConversacionNoDisponibleError(
                "La conversación de Gemini ya no existe en este equipo."
            )
        self._chat_id = chat_id
        self._historial = json.loads(self._ruta(chat_id).read_text(encoding="utf-8"))
        self._adjuntos, self._turno = [], None

    def url_actual(self) -> str:
        return f"{ESQUEMA}{self._chat_id}" if self._chat_id else ""

    def esperar_url_conversacion_especifica(self, timeout: Optional[float] = None) -> str:
        return self.url_actual()

    def tiene_mensaje_usuario(self) -> bool:
        return any(t["role"] == "user" for t in self._historial) or self._turno is not None

    def esperar_mensaje_usuario(self, timeout: Optional[float] = None) -> bool:
        return self.tiene_mensaje_usuario()

    def eliminar_chat(self, chat_url: str) -> None:
        chat_id = self._id_de_url(chat_url)
        if chat_id is not None:
            self._ruta(chat_id).unlink(missing_ok=True)

    # --- adjuntos -------------------------------------------------------
    def adjuntar_archivo(self, ruta: Path) -> None:
        ruta = Path(ruta)
        mime = mimetypes.guess_type(ruta.name)[0]
        if mime is None:
            raise TogroupCopilotAdjuntoRechazadoError(f"Tipo de archivo no reconocido: {ruta.name}.")
        datos = ruta.read_bytes()
        if sum(b for _, _, b in self._adjuntos) + len(datos) > _LIMITE_ADJUNTOS_BYTES:
            raise TogroupCopilotAdjuntoRechazadoError(
                "Los adjuntos de este modelo pesan demasiado para enviarlos a Gemini."
            )
        parte = {"inline_data": {"mime_type": mime, "data": base64.b64encode(datos).decode("ascii")}}
        self._adjuntos.append((ruta.name, parte, len(datos)))

    def esperar_adjuntos_listos(self, nombres_esperados: list[str]) -> None:
        pass

    def hay_error_carga(self) -> bool:
        return False

    def textos_error_carga(self) -> list[str]:
        return []

    def nombres_adjuntos_presentes(self) -> list[str]:
        return [n for n, _, _ in self._adjuntos]

    def quitar_adjunto(self, nombre_archivo: str) -> None:
        self._adjuntos = [a for a in self._adjuntos if a[0] != nombre_archivo]

    # --- envío ----------------------------------------------------------
    def enviar_prompt(self, texto: str) -> None:
        """Solo prepara el turno; la petición sale en `esperar_respuesta`."""
        self._turno = {"role": "user", "parts": [*(p for _, p, _ in self._adjuntos), {"text": texto}]}

    def esperar_respuesta(self) -> str:
        if self._turno is None:
            raise RuntimeError("No hay un mensaje pendiente de enviar a Gemini.")
        contenido = [*self._historial, self._turno]
        texto = self._generar(contenido)
        self._historial = [*contenido, {"role": "model", "parts": [{"text": texto}]}]
        self._turno, self._adjuntos = None, []
        self._dir.mkdir(parents=True, exist_ok=True)
        self._ruta(self._chat_id).write_text(json.dumps(self._historial), encoding="utf-8")
        return texto

    def _generar(self, contenido: list[dict[str, Any]]) -> str:
        clave = self._clave()
        url = _API.format(modelo=self._settings.GEMINI_MODEL)
        for espera in (*_ESPERAS_REINTENTO_S, None):
            try:
                r = httpx.post(
                    url, headers={"x-goog-api-key": clave}, json={"contents": contenido},
                    timeout=self._settings.GEMINI_TIMEOUT_SECONDS,
                )
            except httpx.HTTPError as exc:
                raise RuntimeError(f"No se pudo contactar a Gemini ({type(exc).__name__}).") from None
            if r.status_code in (429, 500, 503) and espera is not None:
                time.sleep(espera)
                continue
            break
        if r.status_code != 200:
            try:
                motivo = r.json()["error"]["message"]
            except Exception:  # noqa: BLE001 -- cuerpo no JSON: solo el código
                motivo = ""
            raise RuntimeError(f"Gemini respondió {r.status_code}: {motivo[:200].replace(clave, '***')}")
        data = r.json()
        bloqueo = (data.get("promptFeedback") or {}).get("blockReason")
        if bloqueo:
            raise RuntimeError(f"Gemini bloqueó la consulta ({bloqueo}).")
        candidatos = data.get("candidates") or []
        if not candidatos:
            raise RuntimeError("Gemini no devolvió ninguna respuesta.")
        cand = candidatos[0]
        fin = cand.get("finishReason")
        # MAX_TOKENS u otro corte = respuesta incompleta: nunca se parsea una ficha a medias.
        if fin != "STOP":
            raise RuntimeError(f"Gemini terminó sin respuesta completa ({fin}).")
        texto = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought")).strip()
        if not texto:
            raise RuntimeError("Gemini devolvió una respuesta vacía.")
        return texto
