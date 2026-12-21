"""Buzon de Supabase: las descargas que Operaciones registro con la PC apagada (docs/OPERACIONES.md, «Sin PC»). El
navegador deja cada una en `public.buzon` (tipo DESCARGA, migraciones 0004 y 0007); con la PC encendida, esta tarea las
toma cada `INTERVALO` segundos y las aplica con `operaciones_service.aplicar_envio`.

- Quien envio sale del token de Supabase (default + RLS); aqui se revalida que siga activo, sin contrasena temporal y
  con acceso a Operaciones.
- Lo aplicado se borra de Supabase. Lo rechazado queda ahi con su motivo `RETENCION_DIAS` y avisa a quien lo envio, con
  lo que escribio.
- Nunca reintenta en bucle: un error inesperado tambien queda RECHAZADO, en el log el tipo. Solo una base ocupada espera.
- En cada vuelta deja al dia la copia que se ve sin PC (`operaciones_sin_pc`).
- Apagado por defecto (SUPABASE_OPERACIONES=false). Hilo propio: un fallo de red solo se registra.
- Hasta el 2026-12-21 tambien recibia fotos y revisiones de calidad; se quito porque no se iba a usar (Jhordy).
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.services import auth_service, history_db
from app.services import notification_service, operaciones_service, operaciones_sin_pc

logger = get_logger()

INTERVALO = 20
RETENCION_DIAS = 30
#: Supabase guarda en UTC; las descargas se registran con la hora de Lima (sin horario de verano), como en la PC.
LIMA = timezone(timedelta(hours=-5))
_parar = threading.Event()


class Rechazo(Exception):
    """Motivo legible para quien envio la solicitud."""


def _instante(texto: str) -> datetime:
    # Python 3.10: fromisoformat no acepta 'Z' ni fracciones de 1-5 digitos (PostgREST las recorta).
    t = texto.replace("Z", "+00:00")
    if "." not in t:
        t = t[:19] + ".0" + t[19:]
    return datetime.strptime(t, "%Y-%m-%dT%H:%M:%S.%f%z")


def _usuario(settings: Settings, nombre: str) -> str:
    with history_db.session(settings.META_DB_PATH) as conn:
        u = auth_service.get_user(conn, nombre)
    if u is None or not u["active"] or u["debe_cambiar_password"] or u["role"] not in operaciones_sin_pc.ROLES:
        raise Rechazo("Tu usuario no puede registrar descargas (inactivo, sin permiso o con contraseña temporal).")
    return u["username"]


def _aplicar_descarga(settings: Settings, fila: dict) -> None:
    usuario = _usuario(settings, fila["usuario"])
    enviado = _instante(fila["creado_at"]).astimezone(LIMA).replace(tzinfo=None)
    operaciones_service.aplicar_envio(settings, fila["id"], fila["payload"], usuario, enviado)


def _avisar_rechazo(settings: Settings, fila: dict, motivo: Optional[str]) -> None:
    """Con la PC encendida ya nadie mira el modo sin PC: el rechazo llega por la campana y al celular, con lo escrito."""
    try:
        p = fila["payload"]
        packing = str(p.get("packing_id"))
        campos = p.get("campos") or {}
        envio = p.get("accion") or ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in campos.items())
        mensaje = f"{packing}: lo que registraste con la PC apagada no se guardó. {motivo} Enviaste: {envio}."
        with history_db.session(settings.META_DB_PATH) as conn:
            u = auth_service.get_user(conn, fila["usuario"])
            if u is None:
                return
            notification_service.notificar_usuario(conn, u["username"], "DESCARGA_RECHAZADA", mensaje,
                                                   f"/operaciones/{packing}", referencia=f"buzon:{fila['id']}")
        notification_service.push_a_usuario(settings, u["username"], "Operaciones", mensaje, f"/operaciones/{packing}",
                                            categoria=None)
    except Exception as exc:  # noqa: BLE001 -- la solicitud sigue en Supabase con su motivo
        logger.warning("Buzon: no se pudo avisar el rechazo de %s (%s)", fila.get("id"), type(exc).__name__)


def _resolver(settings: Settings, fila: dict) -> tuple[str, Optional[str]]:
    try:
        _aplicar_descarga(settings, fila)
        return "APLICADO", None
    except (Rechazo, operaciones_service.OperacionesError, operaciones_service.ConflictoError) as exc:
        return "RECHAZADO", str(exc)
    except sqlite3.OperationalError:
        raise  # base ocupada un momento: sigue PENDIENTE y se aplica en la proxima vuelta, en su orden
    except Exception as exc:  # noqa: BLE001 -- nunca reintentar en bucle
        logger.warning("Buzon: error inesperado en la solicitud %s (%s)", fila.get("id"), type(exc).__name__)
        return "RECHAZADO", "Error en la PC al aplicarlo. Vuelve a enviarlo o avisa al administrador."


def _cliente(settings: Settings) -> httpx.Client:
    llave = settings.SUPABASE_SERVICE_KEY
    return httpx.Client(
        base_url=settings.SUPABASE_URL.rstrip("/"), timeout=60,
        headers={"apikey": llave, "Authorization": f"Bearer {llave}", "Prefer": "return=minimal"},
    )


def procesar_pendientes(settings: Settings) -> int:
    """Una vuelta: aplica las pendientes en orden de llegada, marca cada una y purga las viejas."""
    with _cliente(settings) as c:
        r = c.get("/rest/v1/buzon", params={"tipo": "eq.DESCARGA", "estado": "eq.PENDIENTE", "order": "id", "limit": "50"})
        r.raise_for_status()
        filas = r.json()
        aplicadas: list[int] = []
        for fila in filas:
            try:
                estado, motivo = _resolver(settings, fila)
            except sqlite3.OperationalError:
                logger.warning("Buzon: base ocupada; la solicitud %s y las siguientes esperan.", fila["id"])
                break
            packing = fila["payload"].get("packing_id") if isinstance(fila["payload"], dict) else "?"
            logger.info("Buzon: solicitud %s de %s (%s) -> %s %s", fila["id"], fila["usuario"], packing, estado, motivo or "")
            if estado == "APLICADO":
                aplicadas.append(fila["id"])
                continue
            ahora = datetime.now(timezone.utc).isoformat()
            c.patch(
                "/rest/v1/buzon", params={"id": f"eq.{fila['id']}", "estado": "eq.PENDIENTE"},
                json={"estado": estado, "motivo": motivo, "procesado_at": ahora},
            ).raise_for_status()
            _avisar_rechazo(settings, fila, motivo)
        if aplicadas:
            _copiar_operaciones(settings, c)  # antes de borrar: quien mira sin PC nunca ve desaparecer lo suyo
            c.delete("/rest/v1/buzon", params={"id": f"in.({','.join(map(str, aplicadas))})"}).raise_for_status()
        limite = (datetime.now(timezone.utc) - timedelta(days=RETENCION_DIAS)).isoformat()
        c.delete("/rest/v1/buzon", params={"estado": "neq.PENDIENTE", "procesado_at": f"lt.{limite}"}).raise_for_status()
    return len(filas)


def _copiar_operaciones(settings: Settings, c: httpx.Client) -> None:
    """Un fallo al copiar no frena el buzon: se reintenta en la proxima vuelta."""
    try:
        operaciones_sin_pc.copiar(settings, c)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Operaciones sin PC: no se pudo copiar a Supabase (%s)", type(exc).__name__)


def copiar_operaciones(settings: Settings) -> None:
    with _cliente(settings) as c:
        _copiar_operaciones(settings, c)


def _bucle(settings: Settings) -> None:
    while not _parar.wait(INTERVALO):
        for tarea in (procesar_pendientes, copiar_operaciones):
            try:
                tarea(settings)
            except Exception as exc:  # noqa: BLE001 -- sin red o Supabase pausado: se reintenta en la proxima vuelta
                logger.warning("Buzon: %s fallo (%s)", tarea.__name__, type(exc).__name__)


def iniciar(settings: Settings) -> bool:
    if not (settings.SUPABASE_OPERACIONES and settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY):
        return False
    _parar.clear()
    threading.Thread(target=_bucle, args=(settings,), name="supabase-buzon", daemon=True).start()
    return True


def detener() -> None:
    _parar.set()
