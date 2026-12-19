"""Autenticación real de administrador (Etapa 6, ver docs/AUTHENTICATION.md).

Contraseñas: nunca en texto plano. Hash con `hashlib.scrypt` (stdlib, sin
dependencia nueva) + sal aleatoria de 16 bytes por usuario.

Sesiones: tokens OPACOS de alta entropía (`secrets.token_urlsafe(32)`), nunca
JWT -- el servidor solo guarda el hash del token (con pepper de
SESSION_SECRET) en `sessions`; el token crudo solo existe en la cookie
HttpOnly del navegador y en la respuesta de login. Un token filtrado de la
base de datos por sí solo no sirve para nada (es un hash de un valor de alta
entropía); el pepper es defensa adicional, no la única defensa.

El rol vive en `users.role` (catálogo `ROLES`) y se lee en cada petición.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from app.core.config import Settings
from app.core.exceptions import AccountLockedError, AuthenticationError
from app.services import history_db

# Parámetros de costo de scrypt. Fijos a propósito (no expuestos por env):
# es un valor razonable para un solo administrador local: subirlo no aporta
# nada sin una amenaza real de fuerza bruta offline distribuida, y agregar un
# knob de configuración que nadie va a tocar es la abstracción que ponytail
# pide evitar.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 64


#: Roles del sistema: única lista (la usan `crear_usuario.py` y la pantalla «Usuarios»).
ROLES: dict[str, str] = {
    "ADMINISTRADOR": "Todo el sistema.",
    "CONTROL_CALIDAD": "Control Packing UL, buscar productos, ficha en lectura, almacén y Ayuda.",
    # 2026-10-22: técnicos y otras áreas.
    "SOLICITANTE": "Solo el almacén de repuestos: consultar y pedir.",
    # 2026-11-24
    "MARKETING": "Ve los packings de Control Packing UL y conversa en ellos.",
    # 2026-11-27
    "GARANTIAS": "Ve los packings, conversa en ellos y pide repuestos del almacén.",
    # 2026-12-03
    "IMPORTACIONES": "Ve los contenedores y los packings, busca productos, ficha en lectura y conversa en los packings.",
    # 2026-12-18
    "OPERACIONES": "Descargas de contenedores: tablero, agenda, registro y calidad de datos; packings y productos en lectura, y conversa en los packings.",
}

#: Quiénes conversan en los packings (y reciben sus avisos): todos los que los ven (2026-12-19, pedido de Jhordy).
#: SOLICITANTE no los ve; conversa en sus solicitudes de repuestos.
ROLES_CHAT_PACKING = tuple(r for r in ROLES if r != "SOLICITANTE")

#: Quiénes buscan productos y abren la ficha.
ROLES_PRODUCTOS = ("ADMINISTRADOR", "CONTROL_CALIDAD", "IMPORTACIONES", "OPERACIONES")


class AuthError(RuntimeError):
    """Error de dominio de infraestructura de autenticación (no HTTP). Mensaje en español."""


def hash_password(password: str, salt: Optional[bytes] = None) -> tuple[str, str]:
    """Devuelve (hash_hex, salt_hex). Si no se pasa `salt`, genera uno nuevo aleatorio."""
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_DKLEN,
    )
    return digest.hex(), salt.hex()


def verify_password(password: str, hash_hex: str, salt_hex: str) -> bool:
    salt = bytes.fromhex(salt_hex)
    candidate, _ = hash_password(password, salt=salt)
    return hmac.compare_digest(candidate, hash_hex)


def _hash_token(token: str, pepper: str) -> str:
    return hashlib.sha256(f"{pepper}:{token}".encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# users
# --------------------------------------------------------------------------

def create_user(
    conn: sqlite3.Connection, *, username: str, password: str, role: str = "ADMINISTRADOR",
    debe_cambiar_password: bool = False,
) -> None:
    """`debe_cambiar_password`: contraseña TEMPORAL (Fase 3, 2026-10-06) -- el
    usuario no alcanza ningún endpoint salvo /me y /change-password hasta
    cambiarla (ver deps.require_authenticated_user)."""
    if get_user(conn, username) is not None:
        raise AuthError(f"El usuario '{username}' ya existe.")
    password_hash, salt = hash_password(password)
    conn.execute(
        "INSERT INTO users (username, password_hash, password_salt, role, active, created_at, last_login_at, "
        "debe_cambiar_password) VALUES (?, ?, ?, ?, 1, ?, NULL, ?)",
        (username, password_hash, salt, role, datetime.now().isoformat(), int(debe_cambiar_password)),
    )


def set_password(conn: sqlite3.Connection, username: str, new_password: str, *, temporal: bool = False) -> None:
    """Cambia la contraseña. Con `temporal=False` (lo normal) también quita la
    obligación de cambiarla; con `temporal=True` la deja puesta."""
    password_hash, salt = hash_password(new_password)
    cur = conn.execute(
        "UPDATE users SET password_hash = ?, password_salt = ?, debe_cambiar_password = ? WHERE username = ?",
        (password_hash, salt, int(temporal), username),
    )
    if cur.rowcount == 0:
        raise AuthError(f"El usuario '{username}' no existe.")


#: Sin caracteres que se confunden al dictarla o leerla (0/O, 1/l/I).
_ALFABETO_TEMPORAL = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"


def generar_password_temporal() -> str:
    """Contraseña temporal segura (Fase 3): 12 caracteres aleatorios de
    `secrets` en 3 grupos de 4 ("Kq7m-Tz4p-Wx9a", 14 con guiones), siempre con
    mayúscula, minúscula y dígito. Supera el mínimo de 8 de
    `ChangePasswordRequest` y solo sirve hasta el primer ingreso."""
    while True:
        cuerpo = "".join(secrets.choice(_ALFABETO_TEMPORAL) for _ in range(12))
        if any(c.isupper() for c in cuerpo) and any(c.islower() for c in cuerpo) and any(c.isdigit() for c in cuerpo):
            return "-".join(cuerpo[i:i + 4] for i in range(0, 12, 4))


def get_user(conn: sqlite3.Connection, username: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone()


def set_active(conn: sqlite3.Connection, username: str, active: bool) -> None:
    cur = conn.execute("UPDATE users SET active = ? WHERE username = ?", (int(active), username))
    if cur.rowcount == 0:
        raise AuthError(f"El usuario '{username}' no existe.")


def set_role(conn: sqlite3.Connection, username: str, role: str) -> None:
    if role not in ROLES:
        raise AuthError(f"Rol desconocido '{role}'. Válidos: {', '.join(ROLES)}.")
    cur = conn.execute("UPDATE users SET role = ? WHERE username = ?", (role, username))
    if cur.rowcount == 0:
        raise AuthError(f"El usuario '{username}' no existe.")


def any_user_exists(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None


# --------------------------------------------------------------------------
# login_attempts / bloqueo temporal (prevención básica de fuerza bruta)
# --------------------------------------------------------------------------

def record_attempt(conn: sqlite3.Connection, *, username: str, success: bool, ip: Optional[str]) -> None:
    conn.execute(
        "INSERT INTO login_attempts (username, success, ip, timestamp) VALUES (?, ?, ?, ?)",
        (username, int(success), ip, datetime.now().isoformat()),
    )


@dataclass
class LockStatus:
    locked: bool
    retry_after_seconds: int = 0
    failed_count: int = 0


def check_lockout(conn: sqlite3.Connection, username: str, *, max_attempts: int, lockout_minutes: int) -> LockStatus:
    """Cuenta los intentos fallidos MÁS RECIENTES y CONSECUTIVOS (una racha
    que un login exitoso interrumpe), dentro de la ventana de
    `lockout_minutes`. Si la racha alcanza `max_attempts`, la cuenta queda
    bloqueada hasta que el intento fallido más antiguo de la racha salga de
    la ventana."""
    since = (datetime.now() - timedelta(minutes=lockout_minutes)).isoformat()
    rows = conn.execute(
        "SELECT success, timestamp FROM login_attempts WHERE username = ? COLLATE NOCASE AND timestamp >= ? "
        "ORDER BY id DESC",
        (username, since),
    ).fetchall()
    consecutive_fails = 0
    oldest_relevant_ts: Optional[str] = None
    for row in rows:
        if row["success"]:
            break
        consecutive_fails += 1
        oldest_relevant_ts = row["timestamp"]

    if consecutive_fails < max_attempts or oldest_relevant_ts is None:
        return LockStatus(locked=False, failed_count=consecutive_fails)

    locked_until = datetime.fromisoformat(oldest_relevant_ts) + timedelta(minutes=lockout_minutes)
    remaining = (locked_until - datetime.now()).total_seconds()
    if remaining <= 0:
        return LockStatus(locked=False, failed_count=consecutive_fails)
    return LockStatus(locked=True, retry_after_seconds=int(remaining) + 1, failed_count=consecutive_fails)


# --------------------------------------------------------------------------
# sessions
# --------------------------------------------------------------------------

def create_session(conn: sqlite3.Connection, *, username: str, expire_minutes: int, pepper: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    conn.execute(
        "INSERT INTO sessions (token_hash, username, created_at, expires_at, last_access_at) VALUES (?, ?, ?, ?, ?)",
        (_hash_token(token, pepper), username, now.isoformat(),
         (now + timedelta(minutes=expire_minutes)).isoformat(), now.isoformat()),
    )
    return token


def get_session_user(conn: sqlite3.Connection, token: str, *, pepper: str) -> Optional[sqlite3.Row]:
    row = conn.execute(
        "SELECT s.token_hash, s.username, s.expires_at, s.last_access_at, u.role, u.active, "
        "u.debe_cambiar_password "
        "FROM sessions s JOIN users u ON u.username = s.username WHERE s.token_hash = ?",
        (_hash_token(token, pepper),),
    ).fetchone()
    if row is None:
        return None
    if datetime.now() >= datetime.fromisoformat(row["expires_at"]):
        return None
    if not row["active"]:
        return None
    return row


def touch_session(conn: sqlite3.Connection, token: str, *, pepper: str) -> None:
    conn.execute(
        "UPDATE sessions SET last_access_at = ? WHERE token_hash = ?",
        (datetime.now().isoformat(), _hash_token(token, pepper)),
    )


def delete_session(conn: sqlite3.Connection, token: str, *, pepper: str) -> bool:
    cur = conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token, pepper),))
    return cur.rowcount > 0


def cerrar_otras_sesiones(conn: sqlite3.Connection, username: str, token_actual: Optional[str], *, pepper: str) -> int:
    """Al cambiar la contraseña, ninguna OTRA sesión abierta con la anterior
    sigue sirviendo (la que hizo el cambio se conserva). Fase 3, 2026-10-06."""
    actual = _hash_token(token_actual, pepper) if token_actual else ""
    return conn.execute(
        "DELETE FROM sessions WHERE username = ? AND token_hash != ?", (username, actual),
    ).rowcount


def delete_expired_sessions(conn: sqlite3.Connection) -> int:
    return conn.execute("DELETE FROM sessions WHERE expires_at < ?", (datetime.now().isoformat(),)).rowcount


# --------------------------------------------------------------------------
# orquestación de alto nivel (usada por los endpoints)
# --------------------------------------------------------------------------

@dataclass
class LoginResult:
    token: str
    username: str
    role: str
    expires_minutes: int
    debe_cambiar_password: bool = False


def login(settings: Settings, *, username: str, password: str, ip: Optional[str]) -> LoginResult:
    # IMPORTANTE: ningún error de este flujo se lanza DENTRO del bloque
    # `with` -- `history_db.session` hace ROLLBACK si una excepción escapa
    # del bloque, lo que borraría el intento fallido recién registrado
    # (bug real encontrado durante las pruebas manuales de esta etapa: un
    # login rechazado nunca quedaba en `login_attempts`, así que el bloqueo
    # por fuerza bruta jamás se activaba). Se decide el desenlace adentro,
    # se deja que el bloque termine y confirme (commit), y recién after eso
    # se lanza la excepción correspondiente.
    outcome_error: Optional[Exception] = None
    result: Optional[LoginResult] = None

    with history_db.session(settings.META_DB_PATH) as conn:
        lock = check_lockout(
            conn, username, max_attempts=settings.MAX_LOGIN_ATTEMPTS, lockout_minutes=settings.LOGIN_LOCKOUT_MINUTES,
        )
        if lock.locked:
            outcome_error = AccountLockedError(
                f"Cuenta bloqueada temporalmente tras {lock.failed_count} intentos fallidos. "
                f"Vuelve a intentarlo en {lock.retry_after_seconds} segundos."
            )
        else:
            user = get_user(conn, username)
            ok = (
                user is not None
                and bool(user["active"])
                and verify_password(password, user["password_hash"], user["password_salt"])
            )
            if user is not None:
                # usa la casing canonica de la tabla (no lo tecleado) para que
                # sessions/login_attempts queden consistentes con el JOIN
                # case-sensitive de get_session_user
                username = user["username"]
            record_attempt(conn, username=username, success=ok, ip=ip)
            if not ok:
                outcome_error = AuthenticationError("Usuario o contraseña incorrectos.")
            else:
                token = create_session(
                    conn, username=username, expire_minutes=settings.SESSION_EXPIRE_MINUTES, pepper=settings.SESSION_SECRET,
                )
                conn.execute(
                    "UPDATE users SET last_login_at = ? WHERE username = ?", (datetime.now().isoformat(), username)
                )
                result = LoginResult(
                    token=token, username=username, role=user["role"], expires_minutes=settings.SESSION_EXPIRE_MINUTES,
                    debe_cambiar_password=bool(user["debe_cambiar_password"]),
                )

    if outcome_error is not None:
        raise outcome_error
    assert result is not None
    return result


def reautenticar(settings: Settings, *, username: str, password: str, ip: Optional[str]) -> None:
    """Vuelve a pedir la contraseña a quien ya tiene sesión. Cuenta para el
    mismo bloqueo que el login (sin él, este sería un punto para probar
    contraseñas sin límite). Igual que en `login`, el error se lanza FUERA del
    `with` para que el intento fallido quede guardado."""
    error: Optional[Exception] = None
    with history_db.session(settings.META_DB_PATH) as conn:
        lock = check_lockout(
            conn, username, max_attempts=settings.MAX_LOGIN_ATTEMPTS, lockout_minutes=settings.LOGIN_LOCKOUT_MINUTES,
        )
        if lock.locked:
            error = AccountLockedError(
                f"Cuenta bloqueada temporalmente tras {lock.failed_count} intentos fallidos. "
                f"Vuelve a intentarlo en {lock.retry_after_seconds} segundos."
            )
        else:
            user = get_user(conn, username)
            ok = (
                user is not None
                and bool(user["active"])
                and verify_password(password, user["password_hash"], user["password_salt"])
            )
            record_attempt(conn, username=username, success=ok, ip=ip)
            if not ok:
                error = AuthenticationError("La contraseña no es correcta.")
    if error is not None:
        raise error


def logout(settings: Settings, token: str) -> bool:
    with history_db.session(settings.META_DB_PATH) as conn:
        return delete_session(conn, token, pepper=settings.SESSION_SECRET)


def resolve_session(settings: Settings, token: Optional[str]) -> Optional[sqlite3.Row]:
    """Usada por la dependencia FastAPI `get_current_user`. Devuelve None si
    no hay token, la sesión no existe, expiró, o el usuario está desactivado
    -- nunca lanza, el llamador decide si eso es un 401."""
    if not token:
        return None
    with history_db.session(settings.META_DB_PATH) as conn:
        row = get_session_user(conn, token, pepper=settings.SESSION_SECRET)
        if row is not None and _toca_registrar_acceso(row["last_access_at"]):
            # Fase 2 de rendimiento: `last_access_at` es informativo (la
            # caducidad la decide `expires_at`, fijo desde el login), así que
            # se anota como mucho una vez por minuto y SIN esperar detrás de
            # otra escritura -- antes cada petición escribía y esperaba.
            history_db.escribir_sin_esperar(
                conn, "UPDATE sessions SET last_access_at = ? WHERE token_hash = ?",
                (datetime.now().isoformat(), _hash_token(token, settings.SESSION_SECRET)),
            )
        return row


#: Cada cuánto, como mucho, se anota el último acceso de una sesión.
INTERVALO_REGISTRO_ACCESO = timedelta(seconds=60)


def _toca_registrar_acceso(ultimo: Optional[str]) -> bool:
    try:
        return ultimo is None or datetime.now() - datetime.fromisoformat(ultimo) >= INTERVALO_REGISTRO_ACCESO
    except ValueError:
        return True
