"""Notificaciones in-app + push real (fase 2026-09-04).

`enviar()` es el único punto de entrada que deben usar los servicios que
generan un evento notificable: escribe la fila in-app (siempre) y, si hay
suscripciones push registradas, intenta empujarlas -- mejor esfuerzo, sin
cola de reintentos, coherente con cómo el proyecto ya trata otros resultados
inciertos (loguear y seguir, nunca reintentar solo). Una suscripción que
responde 404/410 (expiró o el usuario revocó el permiso) se borra; cualquier
otro error se loguea y no bloquea las demás.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from typing import Optional

from pywebpush import WebPushException, webpush

from app.core.config import Settings
from app.core.logging import get_logger
from app.services import history_db

logger = get_logger()

# Notificaciones cuyo `referencia` apunta a un estado externo que puede
# resolverse solo -- `_resuelta()` decide, por tipo, si ese estado ya cambió.
_TIPOS_CON_ESTADO_EXTERNO = frozenset({"RECONCILIACION_PENDIENTE", "COPILOT_ESPERANDO_AUDITORIA"})


def _ahora() -> str:
    return datetime.now().isoformat()


def crear(conn: sqlite3.Connection, tipo: str, mensaje: str,
          enlace: Optional[str] = None, referencia: Optional[str] = None) -> sqlite3.Row:
    id_ = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO notifications (id, tipo, mensaje, enlace, referencia, creado_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (id_, tipo, mensaje, enlace, referencia, _ahora()),
    )
    return conn.execute("SELECT * FROM notifications WHERE id = ?", (id_,)).fetchone()


def existe_referencia(conn: sqlite3.Connection, referencia: str) -> bool:
    """`crear()`/`enviar()` no evitan duplicados por sí solas -- un llamador
    que quiera enviar una notificación una sola vez por evento (p. ej. un
    lote que puede quedar "listo" visto por más de un worker a la vez, ver
    `togroup_pipeline_service.avisar_si_lote_listo`) debe comprobar esto
    ANTES de llamar a `enviar()`, con el MISMO `conn`/transacción que ya
    tiene el lock de escritura -- nunca con una conexión nueva, que no
    cerraría la ventana de carrera entre workers."""
    fila = conn.execute(
        "SELECT 1 FROM notifications WHERE referencia = ? LIMIT 1", (referencia,)
    ).fetchone()
    return fila is not None


def listar(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Filtro de LECTURA, idempotente (nunca escribe -- mismo espíritu que
    `diagnose()` de conciliación): oculta las notificaciones cuya
    `referencia` ya no está en el estado que las generó. La fila sigue en
    `notifications` para auditoría/historial -- `operations`/
    `togroup_batch_items` son la fuente de verdad real, esto solo decide qué
    se lista/cuenta acá."""
    filas = conn.execute("SELECT * FROM notifications ORDER BY creado_at DESC").fetchall()
    return [f for f in filas if not _resuelta(conn, f)]


def _resuelta(conn: sqlite3.Connection, fila: sqlite3.Row) -> bool:
    referencia = fila["referencia"]
    if fila["tipo"] not in _TIPOS_CON_ESTADO_EXTERNO or not referencia:
        return False
    if fila["tipo"] == "RECONCILIACION_PENDIENTE":
        operacion = history_db.get_operation(conn, referencia)
        return operacion is None or operacion["estado"] != "UNCERTAIN_REQUIRES_RECONCILIATION"
    # COPILOT_ESPERANDO_AUDITORIA: referencia = "{batch_id}:{codigo_ingresado}".
    batch_id, _, codigo_ingresado = referencia.partition(":")
    item = history_db.get_togroup_batch_item(conn, batch_id, codigo_ingresado)
    return item is None or item["estado"] != "ESPERANDO_AUDITORIA"


def marcar_leida(conn: sqlite3.Connection, id_: str, *, usuario: str) -> Optional[sqlite3.Row]:
    conn.execute(
        "UPDATE notifications SET leido_at = ?, leido_por = ? WHERE id = ? AND leido_at IS NULL",
        (_ahora(), usuario, id_),
    )
    return conn.execute("SELECT * FROM notifications WHERE id = ?", (id_,)).fetchone()


def descartar(conn: sqlite3.Connection, id_: str) -> None:
    """Borra la fila de `notifications`. Idempotente (un id que no existe no
    es error) -- solo toca esta tabla, nunca `operations` ni el estado de
    conciliación/Copilot que la haya originado."""
    conn.execute("DELETE FROM notifications WHERE id = ?", (id_,))


def guardar_suscripcion(conn: sqlite3.Connection, endpoint: str, p256dh: str, auth: str) -> None:
    conn.execute(
        "INSERT INTO web_push_subscriptions (endpoint, p256dh, auth, creado_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth",
        (endpoint, p256dh, auth, _ahora()),
    )


def borrar_suscripcion(conn: sqlite3.Connection, endpoint: str) -> None:
    conn.execute("DELETE FROM web_push_subscriptions WHERE endpoint = ?", (endpoint,))


def enviar(settings: Settings, conn: sqlite3.Connection, tipo: str, mensaje: str,
           enlace: Optional[str] = None, *, referencia: Optional[str] = None) -> sqlite3.Row:
    fila = crear(conn, tipo, mensaje, enlace, referencia)
    payload = json.dumps({"titulo": "GTG.BIDATA", "mensaje": mensaje, "enlace": enlace})
    for sub in conn.execute("SELECT * FROM web_push_subscriptions").fetchall():
        try:
            webpush(
                subscription_info={
                    "endpoint": sub["endpoint"],
                    "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
                },
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": "mailto:admin@gtg-bidata.local"},
            )
        except WebPushException as exc:
            status = exc.status_code
            if status in (404, 410):
                borrar_suscripcion(conn, sub["endpoint"])
            else:
                logger.warning("Push a %s falló (%s): %s", sub["endpoint"], status, exc)
    return fila
