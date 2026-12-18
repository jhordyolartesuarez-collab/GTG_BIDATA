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
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

import httpx
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.core.config import Settings
from app.core.exceptions import (
    TogroupCopilotAdjuntoRechazadoError,
    TogroupCopilotLimiteDiarioError,
    TogroupCopilotSesionNoIniciadaError,
    TogroupCopilotUrlConversacionNoDisponibleError,
)
from app.core.logging import get_logger

logger = get_logger()

ESQUEMA = "gemini://"
_API = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"

#: Modelos de Gemini elegibles en Estado técnico, para las fichas y para la mascota (límites gratuitos de la
#: cuenta, 2026-11-24; la mascota usa otra clave, así que su cuota es aparte). Flash Lite aguanta las horas pico;
#: Hydrogen escribe y razona mejor, pero Google lo satura (503) en horas pico y solo da 20 por día: lo que no
#: alcance a hacer lo hace Flash Lite (en las fichas, `MODELO_RESPALDO`; en la mascota, `MASCOTA_GEMINI_MODEL`).
MODELOS_GEMINI = {
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite · 500 por día",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen · mejor calidad, 20 por día; después sigue Flash Lite",
}
#: Quien responde una ficha cuando el elegido no puede. Con Flash Lite elegido no hay otro detrás.
MODELO_RESPALDO = "gemini-3.5-flash-lite"
#: Modelo -> día (`_dia_cuota`) en que Google dijo que agotó su cuota DIARIA: ese día ya no se le pregunta. En
#: memoria y compartido entre workers; tras un reinicio cuesta un solo 429 volver a saberlo.
_sin_cuota: dict[str, date] = {}
# ponytail: adjuntos inline (la API acepta ~20 MB por petición; en base64 son ~14 MB
# reales). Si un modelo los supera, subir a la Files API (vence a las 48 h).
_LIMITE_ADJUNTOS_BYTES = 14 * 1024 * 1024
# Cuota gratuita: 429/5xx son normales. Esperas entre reintentos, en segundos.
_ESPERAS_REINTENTO_S = (15, 45, 90)
# Con otro modelo detrás se insiste menos: el límite por minuto se renueva en 60 s; un modelo saturado, quién sabe.
_ESPERAS_CON_RESPALDO_S = {429: (15, 45), 500: (15,), 503: (15,)}
# Abrir la conexión tarda menos de 1 s. El 2026-12-03 una se colgó los 480 s de
# `GEMINI_TIMEOUT_SECONDS` sin haber mandado nada y dejó parada toda la cola.
_ESPERA_CONEXION_S = 15.0
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
# Un PDF más pesado se achica EN MEMORIA antes de mandarlo (pedido 2026-11-24);
# el archivo en disco nunca se toca.
_UMBRAL_PDF_BYTES = 13 * 1024 * 1024
# Primero sin pérdida; después fotos con el lado mayor en N px y calidad JPEG.
_ESCALONES_PDF = ((None, 0), (2000, 80), (1400, 70), (1000, 60), (800, 50))
# Un PDF a la vez entre todos los workers: comprimir uno de 160 MB ocupa mucha memoria y el servidor tiene 8 GB.
_compresion_lock = threading.Lock()


class _ModeloNoDisponible(TogroupCopilotLimiteDiarioError):
    """Este modelo no respondió por cuota o saturación. Si hay otro detrás, responde él; si no, la cola se pausa."""


def nombre_modelo(modelo: str) -> str:
    """«Gemini 4 Hydrogen», sin la explicación de la cuota."""
    return MODELOS_GEMINI.get(modelo, modelo).split(" · ")[0]


def _dia_cuota() -> date:
    """Google renueva la cuota diaria a medianoche del Pacífico. Con UTC-8 fijo, en su horario de verano el día
    cambia una hora DESPUÉS que el de Google, nunca antes (así no hace falta `tzdata` en Windows)."""
    return (datetime.now(timezone.utc) - timedelta(hours=8)).date()


def _es_cuota_del_dia(r: httpx.Response) -> bool:
    """Un 429 dice qué límite se pasó (`QuotaFailure.violations[].quotaId`: «…PerDay…» o «…PerMinute…»). Si no
    lo dice, se trata como el de por minuto: se espera, y si sigue igual responde el otro modelo."""
    try:
        detalles = r.json()["error"].get("details") or []
        return any("PerDay" in str(v.get("quotaId")) for d in detalles for v in d.get("violations") or [])
    except Exception:  # noqa: BLE001 -- cuerpo no JSON o con otra forma
        return False


def _achicar_imagen(pagina: Any, nombre: str, lado: int, calidad: int) -> None:
    # ponytail: una imagen que supera el tope de pypdf contra PDFs maliciosos
    # (FLATE_MAX_BUFFER_SIZE, 75 MB) queda como está; subirlo es global al proceso.
    try:
        img = pagina.images[nombre]
        im = img.image
        if max(im.size) <= lado:
            return
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            im = Image.new("RGB", im.size, "white")
            im.paste(rgba, mask=rgba.split()[-1])
        elif im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        im.thumbnail((lado, lado))
        img.replace(im, quality=calidad)
    except Exception:  # noqa: BLE001 -- una imagen rara queda como estaba
        pass


def comprimir_pdf(datos: bytes, limite: int) -> bytes:
    """Devuelve el PDF más chico que logra (aunque no baje del límite: el
    llamador decide). Nunca más grande que el original."""
    mejor = datos
    for lado, calidad in _ESCALONES_PDF:
        try:
            w = PdfWriter(clone_from=PdfReader(BytesIO(datos)))
            for pagina in w.pages:
                pagina.compress_content_streams()
                if lado:
                    for nombre in pagina.images.keys():  # leer una por una: una rota no corta el resto
                        _achicar_imagen(pagina, nombre, lado, calidad)
            w.compress_identical_objects()  # duplicados y objetos sin referencia
            buf = BytesIO()
            w.write(buf)
        except Exception as exc:  # noqa: BLE001 -- PDF que pypdf no entiende: queda el original
            logger.warning("Gemini: no se pudo comprimir un PDF (%s).", type(exc).__name__)
            return mejor
        if buf.tell() < len(mejor):
            mejor = buf.getvalue()
        if len(mejor) <= limite:
            break
    return mejor


class GeminiApiDriver:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._dir = Path(settings.DATA_DIR) / "gemini_chats"
        self._chat_id: Optional[str] = None
        self._historial: list[dict[str, Any]] = []
        self._adjuntos: list[tuple[str, dict[str, Any], int]] = []  # (nombre, parte, bytes)
        self._turno: Optional[dict[str, Any]] = None
        #: Qué está haciendo ahora (sin navegador no hay ventana que mirar): lo lee
        #: `estado_bridge` sin el lock, para que la pantalla muestre que avanza.
        self.paso: Optional[str] = None
        self.paso_desde = 0.0
        #: Modelo que escribió la última respuesta (puede no ser el elegido): el bridge lo anota en la ficha.
        self.modelo_usado: Optional[str] = None

    def _paso(self, texto: Optional[str]) -> None:
        self.paso, self.paso_desde = texto, time.time()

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
        pass  # el modelo va en la URL de cada petición (`_generar`)

    # --- conversación ---------------------------------------------------
    def nuevo_chat(self) -> None:
        self._chat_id = uuid.uuid4().hex
        self._historial, self._adjuntos, self._turno = [], [], None
        self._paso(None)  # nunca el paso del modelo anterior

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
        self._paso(None)  # nunca el paso del modelo anterior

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
        if mime == "application/pdf" and len(datos) > _UMBRAL_PDF_BYTES:
            original = len(datos)
            self._paso(f"Comprimiendo {ruta.name} ({original / 2**20:.0f} MB)")
            with _compresion_lock:
                datos = comprimir_pdf(datos, _UMBRAL_PDF_BYTES)
            logger.info("Gemini: %s comprimido de %.1f a %.1f MB.", ruta.name, original / 2**20, len(datos) / 2**20)
        # Cada petición reenvía TODA la conversación: al reanudar una auditoría, los adjuntos
        # del primer envío (guardados en el historial, en base64) cuentan para el mismo tope.
        previos = sum(
            len(p["inline_data"]["data"]) * 3 // 4
            for turno in self._historial for p in turno["parts"] if "inline_data" in p
        )
        if previos + sum(b for _, _, b in self._adjuntos) + len(datos) > _LIMITE_ADJUNTOS_BYTES:
            raise TogroupCopilotAdjuntoRechazadoError(
                f"{ruta.name} no entra junto con lo que esta conversación ya le mandó a Gemini "
                "(tope por envío): hay que responder a mano." if previos else
                "Los adjuntos de este modelo pesan demasiado para enviarlos a Gemini (aun comprimidos)."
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
        """Responde el modelo elegido en Estado técnico; si hoy no tiene cuota o está saturado, `MODELO_RESPALDO`.
        Cambiar de modelo dentro de una conversación es seguro: el historial guarda solo texto, nunca las firmas
        de pensamiento (que sí atan a un modelo, ver la mascota)."""
        cadena = list(dict.fromkeys([self._settings.GEMINI_MODEL, MODELO_RESPALDO]))
        hoy = _dia_cuota()
        candidatos = [m for m in cadena if _sin_cuota.get(m) != hoy] or cadena[-1:]
        for modelo in candidatos[:-1]:
            try:
                texto = self._pedir(modelo, contenido, hay_respaldo=True)
                self.modelo_usado = modelo
                return texto
            except _ModeloNoDisponible as exc:
                logger.warning("Gemini: responde el modelo siguiente de la cadena. %s", exc)
        texto = self._pedir(candidatos[-1], contenido, hay_respaldo=False)
        self.modelo_usado = candidatos[-1]
        return texto

    def _pedir(self, modelo: str, contenido: list[dict[str, Any]], hay_respaldo: bool) -> str:
        clave = self._clave()
        url, nombre = _API.format(modelo=modelo), nombre_modelo(modelo)
        intentos = len(_ESPERAS_REINTENTO_S) + 1
        for n, espera in enumerate((*_ESPERAS_REINTENTO_S, None), start=1):
            self._paso(f"Esperando la respuesta de {nombre} (intento {n} de {intentos})")
            try:
                r = httpx.post(
                    url, headers={"x-goog-api-key": clave}, json={"contents": contenido},
                    timeout=httpx.Timeout(self._settings.GEMINI_TIMEOUT_SECONDS, connect=_ESPERA_CONEXION_S),
                )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # Sin conexión no salió nada: reintentar no duplica ni gasta cuota. Si no
                # vuelve, pausa la cola (como el 503) en vez de mandar cada modelo a revisión.
                if espera is None:
                    raise TogroupCopilotLimiteDiarioError(
                        f"No se pudo conectar con Gemini ({type(exc).__name__}): revisa el internet del servidor"
                    ) from None
                self._paso(f"Sin conexión con Gemini: reintento en {espera} s")
                time.sleep(espera)
                continue
            except httpx.HTTPError as exc:
                raise RuntimeError(f"No se pudo contactar a Gemini ({type(exc).__name__}).") from None
            if r.status_code == 429 and _es_cuota_del_dia(r):
                _sin_cuota[modelo] = _dia_cuota()
                break  # hasta mañana no hay nada que esperar
            if r.status_code in (429, 500, 503) and espera is not None:
                if hay_respaldo and n > len(_ESPERAS_CON_RESPALDO_S[r.status_code]):
                    break
                causa = "en su límite por minuto" if r.status_code == 429 else "saturado"
                self._paso(f"{nombre} {causa} ({r.status_code}): reintento en {espera} s")
                time.sleep(espera)
                continue
            break
        if r.status_code != 200:
            try:
                motivo = r.json()["error"]["message"]
            except Exception:  # noqa: BLE001 -- cuerpo no JSON: solo el código
                motivo = ""
            motivo = motivo[:200].replace(clave, "***")
            if r.status_code in (429, 503) or (r.status_code == 500 and hay_respaldo):
                # Cuota del día agotada, o sigue así tras los reintentos (503 visto el 2026-11-24 con
                # Hydrogen). Si hay otro modelo detrás, responde él (`_generar`); si no, pausa la cola
                # como Copilot en vez de mandar cada modelo a revisión.
                causa = "agotó su cuota gratuita" if r.status_code == 429 else "está saturado"
                raise _ModeloNoDisponible(f"{nombre} {causa}: «{motivo}»")
            raise RuntimeError(f"Gemini respondió {r.status_code}: {motivo}")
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
