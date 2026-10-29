"""Autorización de dispositivos (fase 2026-08-13, ver docs/DEVICE_AUTHORIZATION.md).

Credenciales correctas ya NO bastan para operar: cada dispositivo nuevo queda
PENDIENTE hasta que el administrador lo apruebe desde su celular principal.

Desde 2026-10-29 eso solo rige con `DEVICE_APPROVAL_REQUIRED=true`. Por
defecto el dispositivo queda APROBADO al iniciar sesión, sin vencimiento (ver
`registrar_o_verificar`); la cookie, el listado y revocar siguen igual.

Identidad del dispositivo
-------------------------
Un token OPACO de alta entropía (`secrets.token_urlsafe(32)`, 256 bits),
generado por el servidor y guardado en una cookie `HttpOnly`. De él, la base
solo almacena `sha256(SESSION_SECRET:token)` -- mismo criterio que las
sesiones (`auth_service`): un volcado de la base no permite suplantar a nadie.

NO se usa la IP ni el User-Agent como identidad: ambos cambian solos (redes
móviles, actualizaciones del navegador) y ambos los controla el cliente. Se
guardan únicamente como INFORMACIÓN para que una persona reconozca el
dispositivo al aprobarlo, nunca como credencial.

Caducidad
---------
`expira_at = aprobado_at + DEVICE_APPROVAL_DAYS`, fijada UNA vez al aprobar.
La actividad posterior actualiza `ultimo_acceso_at` pero **nunca** toca
`expira_at`: pasados los 7 días el dispositivo vuelve a pedir autorización.

Estados: PENDIENTE, APROBADO, RECHAZADO, VENCIDO, REVOCADO.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from app.core.config import Settings
from app.core.exceptions import DeviceOperationError
from app.services import history_db

ESTADO_PENDIENTE = "PENDIENTE"
ESTADO_APROBADO = "APROBADO"
ESTADO_RECHAZADO = "RECHAZADO"
ESTADO_VENCIDO = "VENCIDO"
ESTADO_REVOCADO = "REVOCADO"


#: Error de dominio de autorización de dispositivos. Es el error de dominio
#: común del proyecto (400 + código estable), para que el manejador global lo
#: traduzca igual venga de una ruta o de un script, sin envoltorios por ruta.
DeviceError = DeviceOperationError


def _hash(valor: str, pepper: str) -> str:
    return hashlib.sha256(f"{pepper}:{valor}".encode("utf-8")).hexdigest()


def _ahora() -> str:
    return datetime.now().isoformat()


# --------------------------------------------------------------------------
# Descripción del dispositivo (informativa, NUNCA identidad)
# --------------------------------------------------------------------------

def describir_user_agent(user_agent: Optional[str]) -> tuple[str, str, str]:
    """Devuelve (tipo, navegador, sistema_operativo) APROXIMADOS.

    Deliberadamente simple y deliberadamente aproximado: sirve para que una
    persona reconozca "mi celular Android con Chrome" en la pantalla de
    aprobación. El User-Agent lo controla el cliente y puede mentir, así que
    esto nunca decide nada -- solo se muestra.
    """
    ua = (user_agent or "").strip()
    if not ua:
        return "Desconocido", "Desconocido", "Desconocido"

    if re.search(r"iPad|Tablet", ua, re.I):
        tipo = "Tablet"
    elif re.search(r"Mobi|Android|iPhone", ua, re.I):
        tipo = "Celular"
    else:
        tipo = "Computadora"

    # El orden importa: Edge y Opera también dicen "Chrome"; Chrome también
    # dice "Safari". Se comprueban de más específico a más genérico.
    for patron, nombre in (
        (r"Edg[e/]", "Edge"), (r"OPR/|Opera", "Opera"), (r"Firefox/", "Firefox"),
        (r"Chrome/", "Chrome"), (r"Safari/", "Safari"),
    ):
        if re.search(patron, ua, re.I):
            navegador = nombre
            break
    else:
        navegador = "Desconocido"

    for patron, nombre in (
        (r"Windows NT", "Windows"), (r"iPhone|iPad|iPod", "iOS"), (r"Mac OS X", "macOS"),
        (r"Android", "Android"), (r"Linux", "Linux"),
    ):
        if re.search(patron, ua, re.I):
            so = nombre
            break
    else:
        so = "Desconocido"

    return tipo, navegador, so


def _registrar_evento(conn, device_id: str, evento: str, actor: Optional[str], detalle: Optional[str] = None) -> None:
    conn.execute(
        "INSERT INTO device_events (device_id, evento, actor, detalle, timestamp) VALUES (?, ?, ?, ?, ?)",
        (device_id, evento, actor, detalle, _ahora()),
    )


# --------------------------------------------------------------------------
# Consulta y caducidad
# --------------------------------------------------------------------------

def get_by_token(conn: sqlite3.Connection, token: Optional[str], *, pepper: str) -> Optional[sqlite3.Row]:
    if not token:
        return None
    return conn.execute(
        "SELECT * FROM devices WHERE token_hash = ?", (_hash(token, pepper),)
    ).fetchone()


def get_by_id(conn: sqlite3.Connection, device_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchone()


def caducar_vencidos(conn: sqlite3.Connection) -> int:
    """Marca VENCIDO todo lo que pasó su plazo. La caducidad la decide SIEMPRE
    el servidor comparando contra su reloj, nunca el cliente.

    - APROBADO cuyo `expira_at` ya pasó -> VENCIDO (vuelve a pedir permiso).
    - PENDIENTE que nadie resolvió a tiempo -> VENCIDO (no se puede aprobar
      una solicitud vieja que quizá ya nadie recuerde haber hecho).

    El dispositivo PRINCIPAL nunca vence: `expira_at` es NULL para él.
    """
    ahora = _ahora()
    limite_pendiente = (datetime.now() - timedelta(hours=24)).isoformat()
    # Fase 2 de rendimiento: esto corre en CADA petición. Un UPDATE pide el
    # candado de escritura aunque no cambie ninguna fila (y espera detrás de
    # cualquier escritura larga); el SELECT previo no. Casi siempre no hay
    # nada vencido y no se escribe nada.
    hay_vencidos = conn.execute(
        "SELECT 1 FROM devices WHERE (estado = ? AND expira_at IS NOT NULL AND expira_at < ?) "
        "OR (estado = ? AND solicitado_at < ?) LIMIT 1",
        (ESTADO_APROBADO, ahora, ESTADO_PENDIENTE, limite_pendiente),
    ).fetchone()
    if hay_vencidos is None:
        return 0
    n = conn.execute(
        "UPDATE devices SET estado = ? WHERE estado = ? AND expira_at IS NOT NULL AND expira_at < ?",
        (ESTADO_VENCIDO, ESTADO_APROBADO, ahora),
    ).rowcount
    n += conn.execute(
        "UPDATE devices SET estado = ? WHERE estado = ? AND solicitado_at < ?",
        (ESTADO_VENCIDO, ESTADO_PENDIENTE, limite_pendiente),
    ).rowcount
    return n


@dataclass
class DeviceCheck:
    """Resultado de evaluar el dispositivo que llega en una petición."""
    autorizado: bool
    estado: str
    device_id: Optional[str] = None
    token_nuevo: Optional[str] = None   # solo cuando se acaba de crear la solicitud
    es_principal: bool = False
    mensaje: str = ""


def registrar_o_verificar(
    conn: sqlite3.Connection, *, token: Optional[str], username: str, settings: Settings,
    user_agent: Optional[str], ip: Optional[str],
) -> DeviceCheck:
    """Se llama tras validar las credenciales, ANTES de crear la sesión.

    Si el dispositivo ya está aprobado y vigente -> autorizado.
    En cualquier otro caso -> se crea (o se reutiliza) una solicitud PENDIENTE
    y NO se concede sesión.

    Con `DEVICE_APPROVAL_REQUIRED=false` (por defecto desde 2026-10-29) no hay
    solicitud: el dispositivo queda APROBADO en el acto, sin vencimiento.
    """
    caducar_vencidos(conn)
    fila = get_by_token(conn, token, pepper=settings.SESSION_SECRET)
    automatico = not settings.DEVICE_APPROVAL_REQUIRED

    if fila is not None:
        estado = fila["estado"]
        if estado == ESTADO_APROBADO:
            # La actividad NO extiende la autorización: solo se anota. Sin
            # aprobación obligatoria, lo aprobado antes deja de vencer.
            sql = "UPDATE devices SET ultimo_acceso_at = ?" + (", expira_at = NULL" if automatico else "")
            conn.execute(sql + " WHERE device_id = ?", (_ahora(), fila["device_id"]))
            return DeviceCheck(True, estado, fila["device_id"], es_principal=bool(fila["es_principal"]),
                               mensaje="Dispositivo autorizado.")
        if estado == ESTADO_PENDIENTE:
            if automatico:
                # Una solicitud que quedó pendiente antes del cambio se resuelve
                # sola, conservando su identidad (candado de captura, auditoría).
                _aprobar_automatico(conn, fila["device_id"])
                return DeviceCheck(True, ESTADO_APROBADO, fila["device_id"], mensaje="Dispositivo autorizado.")
            return DeviceCheck(False, estado, fila["device_id"],
                               mensaje="Este dispositivo está pendiente de autorización.")
        if estado == ESTADO_RECHAZADO and not automatico:
            return DeviceCheck(False, estado, fila["device_id"],
                               mensaje="Este dispositivo fue rechazado por el administrador.")
        # VENCIDO o REVOCADO (y, sin aprobación obligatoria, también
        # RECHAZADO): se emite una solicitud NUEVA, con token nuevo. Nunca se
        # reutiliza la fila anterior -- una autorización vencida o revocada no
        # debe poder "revivir" reusando su propio identificador.

    check = _crear_solicitud(conn, username=username, settings=settings,
                             user_agent=user_agent, ip=ip)
    if automatico:
        _aprobar_automatico(conn, check.device_id)
        return DeviceCheck(True, ESTADO_APROBADO, check.device_id, token_nuevo=check.token_nuevo,
                           mensaje="Dispositivo autorizado.")
    return check


def _aprobar_automatico(conn, device_id: str) -> None:
    """Sin aprobación obligatoria: APROBADO sin vencimiento, con su evento de
    auditoría como cualquier otra aprobación."""
    conn.execute(
        "UPDATE devices SET estado = ?, resuelto_at = ?, resuelto_por = ?, expira_at = NULL WHERE device_id = ?",
        (ESTADO_APROBADO, _ahora(), "automatico", device_id),
    )
    _registrar_evento(conn, device_id, "APROBADO", "automatico", "sin aprobación obligatoria")


def _crear_solicitud(conn, *, username: str, settings: Settings,
                     user_agent: Optional[str], ip: Optional[str]) -> DeviceCheck:
    token = secrets.token_urlsafe(32)
    device_id = secrets.token_hex(16)
    tipo, navegador, so = describir_user_agent(user_agent)
    conn.execute(
        "INSERT INTO devices (device_id, token_hash, username, nombre, estado, es_principal, "
        "tipo, navegador, sistema_operativo, ip, solicitado_at) "
        "VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
        (device_id, _hash(token, settings.SESSION_SECRET), username,
         f"{tipo} {navegador}".strip(), ESTADO_PENDIENTE, tipo, navegador, so, ip, _ahora()),
    )
    _registrar_evento(conn, device_id, "SOLICITADO", username, f"{tipo}/{navegador}/{so}")
    return DeviceCheck(False, ESTADO_PENDIENTE, device_id, token_nuevo=token,
                       mensaje="Se creó una solicitud de autorización para este dispositivo.")


def verificar_sesion(conn: sqlite3.Connection, token: Optional[str], *, settings: Settings) -> bool:
    """Comprobación por PETICIÓN: el dispositivo que la envía sigue aprobado.

    Es la que hace que revocar surta efecto de inmediato -- sin esto, una
    sesión ya emitida seguiría funcionando hasta caducar aunque el dispositivo
    se hubiera revocado.
    """
    vencidos = caducar_vencidos(conn)
    fila = get_by_token(conn, token, pepper=settings.SESSION_SECRET)
    if fila is None or fila["estado"] != ESTADO_APROBADO:
        return False
    if _toca_registrar_acceso(fila["ultimo_acceso_at"]):
        sql = "UPDATE devices SET ultimo_acceso_at = ? WHERE device_id = ?"
        if vencidos:  # ya hay escrituras pendientes en esta transacción: escritura normal
            conn.execute(sql, (_ahora(), fila["device_id"]))
        else:
            # Fase 2 de rendimiento: informativo, una vez por minuto y sin esperar.
            history_db.escribir_sin_esperar(conn, sql, (_ahora(), fila["device_id"]))
    return True


#: Cada cuánto, como mucho, se anota `ultimo_acceso_at` en `verificar_sesion`.
INTERVALO_REGISTRO_ACCESO = timedelta(seconds=60)


def _toca_registrar_acceso(ultimo: Optional[str]) -> bool:
    try:
        return ultimo is None or datetime.now() - datetime.fromisoformat(ultimo) >= INTERVALO_REGISTRO_ACCESO
    except ValueError:
        return True


# --------------------------------------------------------------------------
# Acciones administrativas (solo el administrador, desde su principal)
# --------------------------------------------------------------------------

def listar(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    caducar_vencidos(conn)
    return conn.execute(
        "SELECT * FROM devices ORDER BY "
        "CASE estado WHEN 'PENDIENTE' THEN 0 WHEN 'APROBADO' THEN 1 ELSE 2 END, solicitado_at DESC"
    ).fetchall()


def aprobar(conn: sqlite3.Connection, device_id: str, *, actor: str, dias: int) -> sqlite3.Row:
    caducar_vencidos(conn)
    fila = get_by_id(conn, device_id)
    if fila is None:
        raise DeviceError("El dispositivo indicado no existe.")
    if fila["estado"] != ESTADO_PENDIENTE:
        # Cubre "no puede aprobarse dos veces" y "una solicitud vencida no
        # puede reutilizarse", sin necesitar dos comprobaciones distintas.
        raise DeviceError(
            f"Solo puede aprobarse una solicitud pendiente; esta está en estado {fila['estado']}."
        )
    expira = (datetime.now() + timedelta(days=dias)).isoformat()
    conn.execute(
        "UPDATE devices SET estado = ?, resuelto_at = ?, resuelto_por = ?, expira_at = ? WHERE device_id = ?",
        (ESTADO_APROBADO, _ahora(), actor, expira, device_id),
    )
    _registrar_evento(conn, device_id, "APROBADO", actor, f"vence {expira}")
    return get_by_id(conn, device_id)


def rechazar(conn: sqlite3.Connection, device_id: str, *, actor: str) -> sqlite3.Row:
    fila = get_by_id(conn, device_id)
    if fila is None:
        raise DeviceError("El dispositivo indicado no existe.")
    if fila["estado"] != ESTADO_PENDIENTE:
        raise DeviceError(f"Solo puede rechazarse una solicitud pendiente; esta está en estado {fila['estado']}.")
    conn.execute(
        "UPDATE devices SET estado = ?, resuelto_at = ?, resuelto_por = ? WHERE device_id = ?",
        (ESTADO_RECHAZADO, _ahora(), actor, device_id),
    )
    _registrar_evento(conn, device_id, "RECHAZADO", actor)
    return get_by_id(conn, device_id)


def revocar(conn: sqlite3.Connection, device_id: str, *, actor: str) -> sqlite3.Row:
    fila = get_by_id(conn, device_id)
    if fila is None:
        raise DeviceError("El dispositivo indicado no existe.")
    if fila["es_principal"]:
        # Puede haber varios principales (ver `promover_principal`). Revocar
        # uno está bien MIENTRAS quede al menos otro -- el único caso
        # bloqueado es dejar el sistema sin ningún principal, que solo se
        # recupera con el procedimiento local.
        otro_principal = conn.execute(
            "SELECT 1 FROM devices WHERE es_principal = 1 AND estado = ? AND device_id != ? LIMIT 1",
            (ESTADO_APROBADO, device_id),
        ).fetchone()
        if otro_principal is None:
            raise DeviceError(
                "No se puede revocar el único dispositivo principal desde la interfaz. "
                "Usa el procedimiento local de recuperación (scripts/recuperar_dispositivo_principal.py)."
            )
    conn.execute(
        "UPDATE devices SET estado = ?, es_principal = 0, resuelto_at = ?, resuelto_por = ?, "
        "expira_at = NULL WHERE device_id = ?",
        (ESTADO_REVOCADO, _ahora(), actor, device_id),
    )
    # Cortar también las sesiones vivas de ese dispositivo sería lo ideal,
    # pero `sessions` no guarda a qué dispositivo pertenece cada una. La
    # comprobación por petición (`verificar_sesion`) hace que la revocación
    # surta efecto inmediato de todas formas, que es el requisito.
    _registrar_evento(conn, device_id, "REVOCADO", actor)
    return get_by_id(conn, device_id)


def renombrar(conn: sqlite3.Connection, device_id: str, nombre: str, *, actor: str) -> sqlite3.Row:
    if not nombre.strip():
        raise DeviceError("El nombre del dispositivo no puede quedar vacío.")
    fila = get_by_id(conn, device_id)
    if fila is None:
        raise DeviceError("El dispositivo indicado no existe.")
    conn.execute("UPDATE devices SET nombre = ? WHERE device_id = ?", (nombre.strip()[:80], device_id))
    _registrar_evento(conn, device_id, "RENOMBRADO", actor, nombre.strip()[:80])
    return get_by_id(conn, device_id)


def eventos(conn: sqlite3.Connection, device_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM device_events WHERE device_id = ? ORDER BY id ASC", (device_id,)
    ).fetchall()


def hay_principal(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM devices WHERE es_principal = 1 AND estado = ? LIMIT 1", (ESTADO_APROBADO,)
    ).fetchone() is not None


def promover_principal(conn: sqlite3.Connection, device_id: str, *, actor: str) -> sqlite3.Row:
    """Agrega OTRO dispositivo principal sin tocar los existentes -- a
    diferencia de `consagrar_principal_con_codigo` (recuperación local, que
    SUSTITUYE al principal porque no puede depender del dispositivo perdido),
    esto es una acción normal desde la interfaz: solo la puede ejecutar quien
    ya es principal (`require_device_admin`), sobre un dispositivo ya
    aprobado."""
    fila = get_by_id(conn, device_id)
    if fila is None:
        raise DeviceError("El dispositivo indicado no existe.")
    if fila["estado"] != ESTADO_APROBADO:
        raise DeviceError(
            f"Solo puede promoverse a principal un dispositivo aprobado; este está en estado {fila['estado']}."
        )
    if fila["es_principal"]:
        raise DeviceError("Este dispositivo ya es principal.")
    conn.execute("UPDATE devices SET es_principal = 1 WHERE device_id = ?", (device_id,))
    _registrar_evento(conn, device_id, "PRINCIPAL_ASIGNADO", actor, "promovido desde /dispositivos")
    return get_by_id(conn, device_id)


# --------------------------------------------------------------------------
# Dispositivo principal y recuperación local
# --------------------------------------------------------------------------

def crear_codigo_recuperacion(conn: sqlite3.Connection, *, username: str, settings: Settings) -> str:
    """Genera un código de un solo uso y devuelve el valor CRUDO (que solo ve
    quien ejecuta el script en el equipo local). La base guarda su hash.

    Se invalida cualquier código anterior sin usar: solo puede haber uno
    vigente, para que un código viejo filtrado no siga sirviendo.
    """
    conn.execute("DELETE FROM device_recovery_codes WHERE used_at IS NULL")
    codigo = "-".join(secrets.token_hex(3).upper() for _ in range(3))  # 72 bits
    conn.execute(
        "INSERT INTO device_recovery_codes (code_hash, username, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (_hash(codigo, settings.SESSION_SECRET), username, _ahora(),
         (datetime.now() + timedelta(minutes=settings.DEVICE_RECOVERY_CODE_MINUTES)).isoformat()),
    )
    return codigo


def consagrar_principal_con_codigo(
    conn: sqlite3.Connection, *, codigo: str, device_id: str, settings: Settings, nombre: Optional[str] = None,
) -> sqlite3.Row:
    """Convierte un dispositivo en el ADMINISTRADOR PRINCIPAL usando un código
    de recuperación de un solo uso.

    Invalida el principal anterior (requisito explícito: la recuperación no
    puede depender de que el celular perdido siga accesible) y deja auditoría
    de ambos lados.
    """
    fila_codigo = conn.execute(
        "SELECT * FROM device_recovery_codes WHERE code_hash = ?",
        (_hash(codigo.strip().upper(), settings.SESSION_SECRET),),
    ).fetchone()

    # Comparación en tiempo constante sobre el hash ya localizado, y mensaje
    # idéntico para "no existe" y "ya usado": no se filtra si el código
    # existía.
    if fila_codigo is None or fila_codigo["used_at"] is not None:
        raise DeviceError("El código de recuperación no es válido o ya fue utilizado.")
    if not hmac.compare_digest(
        fila_codigo["code_hash"], _hash(codigo.strip().upper(), settings.SESSION_SECRET)
    ):
        raise DeviceError("El código de recuperación no es válido o ya fue utilizado.")
    if datetime.now() >= datetime.fromisoformat(fila_codigo["expires_at"]):
        raise DeviceError("El código de recuperación caducó. Genera uno nuevo desde el equipo local.")

    dispositivo = get_by_id(conn, device_id)
    if dispositivo is None:
        raise DeviceError("El dispositivo indicado no existe.")

    anterior = conn.execute("SELECT device_id FROM devices WHERE es_principal = 1").fetchall()
    for row in anterior:
        if row["device_id"] == device_id:
            continue
        conn.execute(
            "UPDATE devices SET es_principal = 0, estado = ?, resuelto_at = ?, "
            "resuelto_por = ?, expira_at = NULL WHERE device_id = ?",
            (ESTADO_REVOCADO, _ahora(), "recuperacion_local", row["device_id"]),
        )
        _registrar_evento(conn, row["device_id"], "REVOCADO", "recuperacion_local",
                          "sustituido por un principal nuevo")

    conn.execute(
        "UPDATE devices SET es_principal = 1, estado = ?, resuelto_at = ?, resuelto_por = ?, "
        "expira_at = NULL, nombre = COALESCE(?, nombre) WHERE device_id = ?",
        (ESTADO_APROBADO, _ahora(), "recuperacion_local", nombre, device_id),
    )
    conn.execute(
        "UPDATE device_recovery_codes SET used_at = ?, used_by_device_id = ? WHERE code_hash = ?",
        (_ahora(), device_id, fila_codigo["code_hash"]),
    )
    _registrar_evento(conn, device_id, "PRINCIPAL_ASIGNADO", "recuperacion_local",
                      f"principales anteriores revocados: {len(anterior)}")
    return get_by_id(conn, device_id)


def puede_administrar_dispositivos(fila: Optional[sqlite3.Row], username: str, settings: Settings) -> bool:
    """Solo el administrador, y solo desde su dispositivo PRINCIPAL.

    Requisito explícito: "Por ahora, únicamente JOLARTE puede aprobar
    dispositivos". Exigir además que sea el principal evita que un dispositivo
    recién aprobado (con 7 días de vida) pueda a su vez aprobar otros y
    perpetuar el acceso sin pasar nunca por el celular principal.
    """
    if username != history_db.ADMIN_USERNAME:
        return False
    return fila is not None and bool(fila["es_principal"]) and fila["estado"] == ESTADO_APROBADO
