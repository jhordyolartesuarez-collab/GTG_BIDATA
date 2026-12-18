"""«Es mi celular» (2026-12-12, docs/DEVICE_AUTHORIZATION.md): como GitHub Mobile.

Cada persona puede marcar UN celular como suyo. Desde ese momento, entrar con su usuario desde un
dispositivo que todavía no confirmó exige decir que sí en ese celular, escribiendo el número de dos
cifras que muestra la otra pantalla (así nadie aprueba por costumbre un ingreso ajeno).

- Se AGREGA a la contraseña, nunca la reemplaza; quien no marca su celular entra como siempre.
- Un dispositivo confirmado queda confirmado para esa persona: no se vuelve a preguntar.
- Celular perdido: el administrador lo quita en «Dispositivos». Si el perdido es el suyo, el código
  local de recuperación (`/api/auth/device-recovery`) también lo quita: nadie queda afuera para siempre.
- El número se ve SOLO en la pantalla que quiere entrar: nunca viaja en el aviso ni al celular.
"""
from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from app.core.exceptions import DeviceOperationError
from app.services import device_service

PENDIENTE, ACEPTADA, RECHAZADA = "PENDIENTE", "ACEPTADA", "RECHAZADA"
#: Lo que vale una solicitud sin responder, y lo que se espera tras un «No fui yo».
VIGENCIA = timedelta(minutes=10)


@dataclass
class Exigencia:
    """Este ingreso no puede seguir todavía."""
    mensaje: str
    avisar: bool = False   # solicitud nueva: hay que despertar al celular


def _hace_rato() -> str:
    return (datetime.now() - VIGENCIA).isoformat()


def celular_de(conn: sqlite3.Connection, username: str) -> Optional[sqlite3.Row]:
    """El celular marcado, si su dispositivo sigue autorizado (revocarlo apaga la confirmación)."""
    return conn.execute(
        "SELECT d.*, m.desde FROM mi_celular m JOIN devices d ON d.device_id = m.device_id "
        "WHERE m.username = ? AND d.estado = ?", (username, device_service.ESTADO_APROBADO),
    ).fetchone()


def exigir_confirmacion(conn: sqlite3.Connection, *, username: str, device_id: str,
                        ip: Optional[str]) -> Optional[Exigencia]:
    """Se llama con la contraseña ya validada y ANTES de entregar la sesión. `None` = puede entrar."""
    celular = celular_de(conn, username)
    if celular is None or celular["device_id"] == device_id:
        return None
    if conn.execute("SELECT 1 FROM ingresos_por_confirmar WHERE username = ? AND device_id = ? AND estado = ?",
                    (username, device_id, ACEPTADA)).fetchone():
        return None
    # Un «No fui yo» frena a TODOS los dispositivos sin confirmar: quien tiene la contraseña robada no
    # puede seguir mandando avisos hasta que alguien acepte por cansancio.
    if conn.execute("SELECT 1 FROM ingresos_por_confirmar WHERE username = ? AND estado = ? AND resuelto_at > ?",
                    (username, RECHAZADA, _hace_rato())).fetchone():
        return Exigencia("Desde tu celular se respondió «No fui yo». Espera 10 minutos para volver a intentarlo.")
    fila = conn.execute(
        "SELECT numero FROM ingresos_por_confirmar WHERE username = ? AND device_id = ? AND estado = ? AND creado_at > ?",
        (username, device_id, PENDIENTE, _hace_rato())).fetchone()
    numero = fila["numero"] if fila else str(secrets.randbelow(90) + 10)
    if fila is None:
        conn.execute("INSERT INTO ingresos_por_confirmar (username, device_id, numero, estado, ip, creado_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (username, device_id, numero, PENDIENTE, ip, datetime.now().isoformat()))
        device_service._registrar_evento(conn, device_id, "INGRESO_POR_CONFIRMAR", username)
    return Exigencia(
        f"Confirma en tu celular que eres tú: abre GTG.BIDATA ahí, escribe el número {numero} y vuelve a presionar "
        "Ingresar. Si ya no tienes ese celular, pide a JOLARTE que lo quite en Dispositivos.", avisar=fila is None)


def estado_ingreso(conn: sqlite3.Connection, device_id: Optional[str]) -> Optional[str]:
    """Lo último que se respondió sobre ESTE dispositivo; lo pregunta la pantalla de ingreso."""
    fila = conn.execute("SELECT estado FROM ingresos_por_confirmar WHERE device_id = ? ORDER BY id DESC LIMIT 1",
                        (device_id,)).fetchone()
    return fila["estado"] if fila else None


def resumen(conn: sqlite3.Connection, username: str, dispositivo: Optional[sqlite3.Row]) -> dict[str, Any]:
    celular = celular_de(conn, username)
    es_este = bool(celular and dispositivo and celular["device_id"] == dispositivo["device_id"])
    pendientes = conn.execute(
        "SELECT i.id, i.ip, i.creado_at, d.tipo, d.navegador, d.sistema_operativo FROM ingresos_por_confirmar i "
        "JOIN devices d ON d.device_id = i.device_id WHERE i.username = ? AND i.estado = ? AND i.creado_at > ? "
        "ORDER BY i.id DESC", (username, PENDIENTE, _hace_rato())).fetchall() if es_este else []
    return {
        "es_celular": bool(dispositivo and dispositivo["tipo"] in ("Celular", "Tablet")),
        "es_este": es_este,
        "celular": {"nombre": celular["nombre"], "desde": celular["desde"]} if celular else None,
        "pendientes": [dict(p) for p in pendientes],  # sin el número: hay que leerlo en la otra pantalla
    }


def marcar(conn: sqlite3.Connection, username: str, dispositivo: Optional[sqlite3.Row]) -> None:
    if dispositivo is None or dispositivo["tipo"] not in ("Celular", "Tablet"):
        raise DeviceOperationError("Esto se hace desde tu celular: ábrelo ahí e inicia sesión.")
    celular = celular_de(conn, username)
    if celular is not None and celular["device_id"] != dispositivo["device_id"]:
        raise DeviceOperationError("Ya tienes otro celular marcado. Quítalo desde ese celular, o pide a JOLARTE que lo quite.")
    if conn.execute("SELECT 1 FROM mi_celular WHERE device_id = ? AND username != ?",
                    (dispositivo["device_id"], username)).fetchone():
        raise DeviceOperationError("Este celular ya está marcado como el de otra persona.")
    conn.execute("INSERT INTO mi_celular (username, device_id, desde) VALUES (?, ?, ?) "
                 "ON CONFLICT(username) DO UPDATE SET device_id = excluded.device_id, desde = excluded.desde",
                 (username, dispositivo["device_id"], datetime.now().isoformat()))
    device_service._registrar_evento(conn, dispositivo["device_id"], "MI_CELULAR", username)


def quitar(conn: sqlite3.Connection, username: str, *, actor: str) -> None:
    fila = conn.execute("SELECT device_id FROM mi_celular WHERE username = ?", (username,)).fetchone()
    if fila is not None:
        conn.execute("DELETE FROM mi_celular WHERE username = ?", (username,))
        device_service._registrar_evento(conn, fila["device_id"], "MI_CELULAR_QUITADO", actor, username)


def _exigir_mi_celular(conn: sqlite3.Connection, username: str, dispositivo: Optional[sqlite3.Row]) -> None:
    celular = celular_de(conn, username)
    if celular is None or dispositivo is None or celular["device_id"] != dispositivo["device_id"]:
        raise DeviceOperationError("Esto solo se puede hacer desde tu celular marcado.")


def quitar_desde_el_celular(conn: sqlite3.Connection, username: str, dispositivo: Optional[sqlite3.Row]) -> None:
    _exigir_mi_celular(conn, username, dispositivo)
    quitar(conn, username, actor=username)


def responder(conn: sqlite3.Connection, username: str, dispositivo: Optional[sqlite3.Row], ingreso_id: int,
              *, aceptar: bool, numero: str) -> None:
    _exigir_mi_celular(conn, username, dispositivo)
    fila = conn.execute("SELECT * FROM ingresos_por_confirmar WHERE id = ? AND username = ? AND estado = ? AND creado_at > ?",
                        (ingreso_id, username, PENDIENTE, _hace_rato())).fetchone()
    if fila is None:
        raise DeviceOperationError("Esa solicitud ya no está vigente. Vuelve a intentarlo desde el otro dispositivo.")
    if aceptar and not secrets.compare_digest(numero.strip().encode(), fila["numero"].encode()):
        raise DeviceOperationError("Ese número no coincide con el de la otra pantalla.")
    estado = ACEPTADA if aceptar else RECHAZADA
    conn.execute("UPDATE ingresos_por_confirmar SET estado = ?, resuelto_at = ? WHERE id = ?",
                 (estado, datetime.now().isoformat(), ingreso_id))
    device_service._registrar_evento(conn, fila["device_id"], "INGRESO_CONFIRMADO" if aceptar else "INGRESO_RECHAZADO", username)
