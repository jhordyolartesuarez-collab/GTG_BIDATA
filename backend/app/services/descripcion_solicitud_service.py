"""Solicitudes de cambio de descripción para el grupo de WhatsApp de
importaciones (2026-09-29). Solo escribe en la base auxiliar; nunca toca ZK,
DESCARGA CONTENEDORES ni el XLSM -- el mensaje lo copia y pega el usuario.

Nacen de los items TOGroup LISTO con `descripcion_corregida` (Copilot la
corrigió tras la auditoría). `sincronizar` corre en cada `listar`: los lotes
nunca se borran, así que alcanza y además levanta las correcciones previas a
esta tabla sin tocar `copilot_bridge_service`."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.core.config import Settings
from app.core.exceptions import DescripcionSolicitudNoEditableError

PENDIENTE, ENVIADA, APLICADA = "PENDIENTE", "ENVIADA", "APLICADA"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm(texto: Any) -> str:
    return " ".join(str(texto or "").split()).casefold()


def sincronizar(conn: sqlite3.Connection) -> None:
    ahora = _now()
    items = conn.execute(
        "SELECT batch_id, codigo_ingresado, modelo_resuelto, fuentes_json, descripcion_corregida "
        "FROM togroup_batch_items WHERE estado = 'LISTO' AND descripcion_corregida IS NOT NULL"
    ).fetchall()
    for it in items:
        try:
            fuentes = json.loads(it["fuentes_json"] or "{}")
        except (TypeError, ValueError):
            fuentes = {}
        if _norm(fuentes.get("descripcion")) == _norm(it["descripcion_corregida"]):
            continue
        # Una corrección nueva de Copilot pisa solo lo que sigue PENDIENTE --
        # nunca reescribe lo que ya se mandó.
        conn.execute(
            "INSERT INTO descripcion_solicitudes (batch_id, codigo_ingresado, modelo, sku, "
            "descripcion_anterior, descripcion_nueva, creado_at, actualizado_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(batch_id, codigo_ingresado) DO UPDATE SET "
            "descripcion_nueva = excluded.descripcion_nueva, actualizado_at = excluded.actualizado_at "
            "WHERE estado = 'PENDIENTE' AND descripcion_nueva != excluded.descripcion_nueva",
            (it["batch_id"], it["codigo_ingresado"], it["modelo_resuelto"], fuentes.get("sku_ingresado"),
             fuentes.get("descripcion"), it["descripcion_corregida"], ahora, ahora),
        )


def _marcar_aplicadas(settings: Settings, conn: sqlite3.Connection) -> None:
    """APLICADA sola cuando ZK ya trae la descripción nueva. ZK caído: no
    cambia nada (nunca adivina)."""
    from app.services import zk_consulta_service

    try:
        cache = zk_consulta_service.get_consulta_cache(settings)
    except Exception:
        return
    filas = conn.execute(
        "SELECT id, modelo, descripcion_nueva FROM descripcion_solicitudes WHERE estado != 'APLICADA'"
    ).fetchall()
    for f in filas:
        if not f["modelo"]:
            continue
        campo = zk_consulta_service.lookup(cache, f["modelo"]).campos.get("descripcion")
        if campo is not None and not campo.clave_ausente and _norm(campo.valor) == _norm(f["descripcion_nueva"]):
            conn.execute(
                "UPDATE descripcion_solicitudes SET estado = 'APLICADA', actualizado_at = ? WHERE id = ?",
                (_now(), f["id"]),
            )


def listar(settings: Settings, conn: sqlite3.Connection) -> list[dict]:
    """Solo las que todavía requieren algo del usuario (PENDIENTE/ENVIADA)."""
    sincronizar(conn)
    _marcar_aplicadas(settings, conn)
    filas = conn.execute(
        "SELECT id, batch_id, codigo_ingresado, modelo, sku, descripcion_anterior, descripcion_nueva, "
        "estado, enviada_por, enviada_at FROM descripcion_solicitudes "
        "WHERE estado != 'APLICADA' ORDER BY estado = 'ENVIADA', creado_at DESC"
    ).fetchall()
    return [dict(f) for f in filas]


def editar(conn: sqlite3.Connection, solicitud_id: int, texto: str) -> None:
    """Corrige el texto propuesto y la ficha TOGroup del item a la vez (así la
    ficha y el mensaje de WhatsApp dicen lo mismo). Solo mientras PENDIENTE."""
    texto = " ".join(texto.split())
    fila = conn.execute(
        "SELECT batch_id, codigo_ingresado, estado FROM descripcion_solicitudes WHERE id = ?", (solicitud_id,)
    ).fetchone()
    if fila is None or fila["estado"] != PENDIENTE or not texto:
        raise DescripcionSolicitudNoEditableError(
            "Solo se puede editar una solicitud pendiente (todavía no enviada), con texto."
        )
    ahora = _now()
    conn.execute(
        "UPDATE descripcion_solicitudes SET descripcion_nueva = ?, actualizado_at = ? WHERE id = ?",
        (texto, ahora, solicitud_id),
    )
    conn.execute(
        "UPDATE togroup_batch_items SET descripcion_corregida = ?, actualizado_at = ? "
        "WHERE batch_id = ? AND codigo_ingresado = ?",
        (texto, ahora, fila["batch_id"], fila["codigo_ingresado"]),
    )


def marcar_enviadas(conn: sqlite3.Connection, ids: list[int], usuario: str) -> int:
    if not ids:
        return 0
    marcas = ",".join("?" * len(ids))
    cur = conn.execute(
        f"UPDATE descripcion_solicitudes SET estado = 'ENVIADA', enviada_por = ?, enviada_at = ?, "
        f"actualizado_at = ? WHERE estado = 'PENDIENTE' AND id IN ({marcas})",
        (usuario, _now(), _now(), *ids),
    )
    return cur.rowcount
