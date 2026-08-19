"""Historial externo auxiliar (Etapa 5, sección 16 del encargo) -- sustituto
futuro de LOG_GESTION. Usa `sqlite3` de la librería estándar (ninguna
dependencia nueva) para registrar operaciones/eventos/cambios/previews de
guardado seguro.

BD_PRODUCTOS (el Excel) sigue siendo la ÚNICA fuente maestra de productos.
Esta base SQLite NUNCA almacena una copia completa de un producto -- solo
identificadores, los campos efectivamente cambiados, resultados calculados
afectados, y metadatos de la operación (sección 17: no duplicar las 90
columnas si solo cambiaron dos).

Todas las funciones reciben una conexión ya abierta (`sqlite3.Connection`)
en vez de abrir la suya propia, para que las pruebas puedan usar bases en
memoria (`:memory:`) sin tocar el archivo real `data/bd_mejorada_meta.sqlite3`.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS operations (
    operation_id TEXT PRIMARY KEY,
    batch_id TEXT,
    preview_id TEXT,
    usuario TEXT NOT NULL,
    modo TEXT NOT NULL,
    inicio TEXT NOT NULL,
    fin TEXT,
    estado TEXT NOT NULL,
    source_path TEXT NOT NULL,
    source_hash_before TEXT,
    source_hash_after TEXT,
    zk_hash TEXT,
    backup_path TEXT,
    temp_path TEXT,
    cantidad_recibida INTEGER DEFAULT 0,
    altas INTEGER DEFAULT 0,
    actualizaciones INTEGER DEFAULT 0,
    sin_cambios INTEGER DEFAULT 0,
    bloqueados INTEGER DEFAULT 0,
    celdas_modificadas INTEGER DEFAULT 0,
    celdas_borradas INTEGER DEFAULT 0,
    dry_run INTEGER NOT NULL DEFAULT 1,
    write_enabled INTEGER NOT NULL DEFAULT 0,
    replacement_performed INTEGER NOT NULL DEFAULT 0,
    rollback_performed INTEGER NOT NULL DEFAULT 0,
    error TEXT
);

CREATE TABLE IF NOT EXISTS operation_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    estado TEXT NOT NULL,
    detalle TEXT,
    FOREIGN KEY (operation_id) REFERENCES operations(operation_id)
);

CREATE TABLE IF NOT EXISTS product_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id TEXT NOT NULL,
    modelo TEXT,
    sku TEXT,
    n_orden TEXT,
    fila INTEGER,
    columna TEXT,
    encabezado TEXT,
    valor_anterior TEXT,
    valor_anterior_truncado INTEGER NOT NULL DEFAULT 0,
    valor_nuevo TEXT,
    valor_nuevo_truncado INTEGER NOT NULL DEFAULT 0,
    tipo_cambio TEXT,
    calculado INTEGER NOT NULL DEFAULT 0,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (operation_id) REFERENCES operations(operation_id)
);

CREATE TABLE IF NOT EXISTS previews (
    preview_id TEXT PRIMARY KEY,
    modo TEXT NOT NULL,
    usuario TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    zk_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    consumed INTEGER NOT NULL DEFAULT 0,
    consumed_at TEXT,
    consumed_by_operation_id TEXT
);

CREATE TABLE IF NOT EXISTS audit_errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id TEXT,
    preview_id TEXT,
    mensaje TEXT NOT NULL,
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id TEXT,
    preview_id TEXT,
    mensaje TEXT NOT NULL,
    timestamp TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_operation ON operation_events(operation_id);
CREATE INDEX IF NOT EXISTS idx_changes_operation ON product_changes(operation_id);
CREATE INDEX IF NOT EXISTS idx_changes_modelo ON product_changes(modelo);
CREATE INDEX IF NOT EXISTS idx_changes_sku ON product_changes(sku);

-- Etapa 6: autenticación real (ver docs/AUTHENTICATION.md). Tablas nuevas,
-- IF NOT EXISTS -- no altera ni borra ninguna tabla de la Etapa 5.
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'ADMINISTRADOR',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_access_at TEXT NOT NULL,
    FOREIGN KEY (username) REFERENCES users(username)
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    success INTEGER NOT NULL,
    ip TEXT,
    timestamp TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_username ON sessions(username);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_login_attempts_username_ts ON login_attempts(username, timestamp);

-- Autorización de dispositivos (fase 2026-08-13, ver docs/DEVICE_AUTHORIZATION.md).
-- Credenciales correctas NO bastan: un dispositivo desconocido queda
-- PENDIENTE hasta que el administrador lo apruebe desde su celular principal.
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    -- Nunca se guarda el token crudo: solo sha256(SESSION_SECRET:token),
    -- igual que las sesiones. El valor crudo vive únicamente en la cookie.
    token_hash TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    nombre TEXT,
    estado TEXT NOT NULL,          -- PENDIENTE|APROBADO|RECHAZADO|VENCIDO|REVOCADO
    es_principal INTEGER NOT NULL DEFAULT 0,
    tipo TEXT,
    navegador TEXT,
    sistema_operativo TEXT,
    ip TEXT,
    solicitado_at TEXT NOT NULL,
    resuelto_at TEXT,
    resuelto_por TEXT,
    expira_at TEXT,                -- exactamente 7 días desde la aprobación
    ultimo_acceso_at TEXT,
    FOREIGN KEY (username) REFERENCES users(username)
);

CREATE TABLE IF NOT EXISTS device_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    evento TEXT NOT NULL,          -- SOLICITADO|APROBADO|RECHAZADO|VENCIDO|REVOCADO|PRINCIPAL_ASIGNADO|RENOMBRADO
    actor TEXT,
    detalle TEXT,
    timestamp TEXT NOT NULL
);

-- Códigos de recuperación de un solo uso, generados SOLO desde el equipo
-- local (scripts/recuperar_dispositivo_principal.py). Se guarda el hash.
CREATE TABLE IF NOT EXISTS device_recovery_codes (
    code_hash TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    used_by_device_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_devices_username ON devices(username);
CREATE INDEX IF NOT EXISTS idx_devices_estado ON devices(estado);
CREATE INDEX IF NOT EXISTS idx_device_events_device ON device_events(device_id);

CREATE TABLE IF NOT EXISTS schema_migrations (
    nombre TEXT PRIMARY KEY,
    aplicada_at TEXT NOT NULL
);
"""


# Renombrado del administrador (fase 2026-08-13, decisión del usuario).
LEGACY_ADMIN_USERNAME = "admin"
ADMIN_USERNAME = "JOLARTE"

#: Nombre de la migración de DATOS del renombrado, registrada en
#: `schema_migrations`. Ver `aplicar_migraciones_pendientes`.
MIGRACION_ADMIN_JOLARTE = "admin_username_a_jolarte"


def aplicar_migraciones_pendientes(conn: sqlite3.Connection) -> list[str]:
    """Ejecuta UNA sola vez cada migración de DATOS y registra que se aplicó.
    Devuelve los nombres de las que se ejecutaron en esta llamada.

    Por qué hace falta un registro (defecto real corregido el 2026-08-19)
    --------------------------------------------------------------------
    El ESQUEMA es idempotente por construcción (`CREATE TABLE IF NOT EXISTS`),
    así que puede reejecutarse en cada apertura sin consecuencias. Una
    migración de DATOS no: `migrate_admin_username` renombra *cualquier*
    usuario llamado `admin`, y si se ejecuta en cada `connect()` deja de ser
    una migración histórica para convertirse en una regla permanente
    ("nunca puede existir un usuario `admin`") que nadie decidió.

    El efecto real: crear un usuario `admin` en una conexión y usarlo en la
    siguiente lo encontraba ya renombrado a `JOLARTE` -- inofensivo en la base
    productiva (donde `admin` ya no existe y la migración era no-op), pero
    rompía cuatro pruebas legítimas y habría roto igual a cualquier
    instalación futura que decidiera llamar `admin` a un usuario suyo.

    Por qué aquí y no en un arranque aparte
    ---------------------------------------
    Se conserva la razón original de vivir en `connect()`: es el único punto
    por el que pasan TODAS las aperturas (aplicación, scripts y pruebas), así
    que no hace falta un arranque especial ni un comando manual que alguien
    pueda olvidar. Lo que cambia es que ahora se ejecuta una vez y queda
    registrada, en vez de en cada apertura.

    Una base NUEVA nace ya migrada: se registra la migración sin cambiar nada,
    porque no hay ningún `admin` histórico que convertir. Una base LEGACY (sin
    fila en `schema_migrations`) la aplica de verdad en su primera apertura
    con este código.
    """
    aplicadas = {
        fila["nombre"] for fila in conn.execute("SELECT nombre FROM schema_migrations")
    }
    ejecutadas: list[str] = []
    if MIGRACION_ADMIN_JOLARTE not in aplicadas:
        migrate_admin_username(conn)
        conn.execute(
            "INSERT INTO schema_migrations (nombre, aplicada_at) VALUES (?, ?)",
            (MIGRACION_ADMIN_JOLARTE, datetime.now().isoformat()),
        )
        ejecutadas.append(MIGRACION_ADMIN_JOLARTE)
    return ejecutadas


def migrate_admin_username(conn: sqlite3.Connection) -> bool:
    """Renombra el usuario `admin` a `JOLARTE`. IDEMPOTENTE: si ya está
    renombrado, o si no existe `admin`, no hace nada y devuelve False.

    Se RENOMBRA el usuario existente en vez de crear uno nuevo, para conservar
    su rol, su hash de contraseña, su sal, su estado activo, su fecha de
    creación y su último acceso. No se crea un segundo administrador.

    Qué NO se toca, a propósito:
      - `operations.usuario`, `previews.usuario` y `device_events.actor` son
        texto libre SIN clave foránea: son el registro histórico de QUIÉN hizo
        cada operación en su momento. Reescribirlos falsificaría el historial
        (las 11 operaciones ya ejecutadas las hizo un usuario llamado `admin`),
        y el encargo pide explícitamente no corromperlos.
      - `login_attempts` tampoco: es la bitácora de intentos tal como
        ocurrieron.

    Las SESIONES vivas sí se eliminan: `sessions.username` tiene clave foránea
    a `users.username`, y arrastrar sesiones emitidas bajo la identidad
    anterior es peor que pedir un único inicio de sesión (decisión del
    usuario, 2026-08-13).
    """
    ya_existe = conn.execute(
        "SELECT 1 FROM users WHERE username = ?", (ADMIN_USERNAME,)
    ).fetchone()
    legacy = conn.execute(
        "SELECT 1 FROM users WHERE username = ?", (LEGACY_ADMIN_USERNAME,)
    ).fetchone()

    if ya_existe is not None or legacy is None:
        return False  # nada que migrar (ya migrado, o nunca existió `admin`)

    # Las sesiones se borran ANTES del UPDATE: con PRAGMA foreign_keys=ON, y
    # sin ON UPDATE CASCADE, renombrar la clave padre con hijos vivos violaría
    # la restricción.
    conn.execute("DELETE FROM sessions WHERE username = ?", (LEGACY_ADMIN_USERNAME,))
    conn.execute("UPDATE devices SET username = ? WHERE username = ?",
                 (ADMIN_USERNAME, LEGACY_ADMIN_USERNAME))
    conn.execute("UPDATE users SET username = ? WHERE username = ?",
                 (ADMIN_USERNAME, LEGACY_ADMIN_USERNAME))
    return True


def connect(db_path: Path) -> sqlite3.Connection:
    """Abre (y crea si hace falta) la base auxiliar. `db_path` puede ser
    ':memory:' en pruebas -- `Path(':memory:')` no es válido, así que las
    pruebas deben pasar la cadena literal, no un Path, en ese caso."""
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # ponytail: espera si otra conexión tiene un lock de escritura en vez de
    # fallar de inmediato con "database is locked" -- si el guardado se abre a
    # más usuarios concurrentes, migrar a WAL (`PRAGMA journal_mode=WAL`)
    # resuelve el caso de raíz (lectores y escritores dejan de bloquearse
    # entre sí).
    #
    # Hallazgo real (fase de estabilización de pruebas, 2026-08-06): con 5000
    # (5s), un login real durante la suite E2E completa recibió un 500 real
    # ("Error no controlado en /api/auth/login" -> sqlite3.OperationalError:
    # database is locked, ver logs/backend.log). Causa real (no una prueba
    # mal escrita): `safe_save_service.execute()` mantiene abierta una
    # transacción de escritura de ESTA misma base durante el pipeline
    # completo del dry-run (respaldo + escritor XML + verificación exhaustiva
    # sobre el XLSM real de 6.75MB), medido en 27-47s reales en corridas de
    # esta fase -- muy por encima de 5s. Acotar esa transacción a solo las
    # escrituras puntuales de historial es la corrección de raíz correcta,
    # pero reestructurar el manejo de errores/rollback de esa pieza crítica
    # de seguridad de escritura está fuera del alcance de esta fase de
    # estabilización de pruebas. Subir a 60s (con margen real sobre el peor
    # caso medido de 47s) hace que un escritor concurrente legítimo ESPERE su
    # turno en vez de fallar -- no oculta el problema, lo resuelve
    # correctamente para el volumen de uso real de un solo administrador.
    conn.execute("PRAGMA busy_timeout = 60000")
    conn.executescript(SCHEMA)
    # Migraciones de DATOS: una sola vez cada una, registradas en
    # `schema_migrations`. Van aquí, junto al esquema, porque este es el único
    # punto por el que pasan TODAS las aperturas de la base (aplicación,
    # scripts y pruebas) -- así no hace falta un arranque especial ni un
    # comando manual que alguien pueda olvidar. El coste es un SELECT sobre
    # una tabla de una fila.
    aplicar_migraciones_pendientes(conn)
    conn.commit()
    return conn


@contextmanager
def session(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _truncate(text: Optional[str], max_length: int) -> tuple[Optional[str], bool]:
    """Política de la sección 17: nunca truncar en silencio. Si el texto
    excede el límite, se guarda completo igualmente (el límite es solo una
    señal para reportes/():`valor_*_truncado` documenta cuándo un consumidor
    debería preferir mostrar un resumen), salvo que sea absurdamente grande
    (10x el límite), caso en el que sí se recorta y se marca explícitamente
    truncado -- documentado en docs/EXTERNAL_AUDIT_LOG.md."""
    if text is None:
        return None, False
    hard_limit = max_length * 10
    if len(text) <= hard_limit:
        return text, False
    return text[:hard_limit] + f"...[truncado, {len(text)} caracteres originales]", True


# --------------------------------------------------------------------------
# operations / operation_events
# --------------------------------------------------------------------------

def create_operation(conn: sqlite3.Connection, **fields: Any) -> None:
    columns = ", ".join(fields.keys())
    placeholders = ", ".join(f":{k}" for k in fields)
    conn.execute(f"INSERT INTO operations ({columns}) VALUES ({placeholders})", fields)


def update_operation(conn: sqlite3.Connection, operation_id: str, **fields: Any) -> None:
    if not fields:
        return
    set_clause = ", ".join(f"{k} = :{k}" for k in fields)
    fields["operation_id"] = operation_id
    conn.execute(f"UPDATE operations SET {set_clause} WHERE operation_id = :operation_id", fields)


def record_event(conn: sqlite3.Connection, operation_id: str, timestamp: str, estado: str, detalle: Optional[dict] = None) -> None:
    conn.execute(
        "INSERT INTO operation_events (operation_id, timestamp, estado, detalle) VALUES (?, ?, ?, ?)",
        (operation_id, timestamp, estado, json.dumps(detalle, ensure_ascii=False) if detalle else None),
    )


def get_operation(conn: sqlite3.Connection, operation_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM operations WHERE operation_id = ?", (operation_id,)).fetchone()


def get_latest_operation_for_path(conn: sqlite3.Connection, source_path: str) -> Optional[sqlite3.Row]:
    """Última operación registrada para un `source_path` exacto (comparación
    de texto tal cual se guardó), sin importar su estado -- uso general/
    diagnóstico. Para decidir bloqueos de reconciliación usar
    `get_latest_reconciliation_marker`, NO esta función (ver su docstring)."""
    return conn.execute(
        "SELECT * FROM operations WHERE source_path = ? ORDER BY inicio DESC LIMIT 1", (source_path,)
    ).fetchone()


def get_latest_reconciliation_marker(conn: sqlite3.Connection, source_path: str) -> Optional[sqlite3.Row]:
    """Fase de endurecimiento SMB (2026-08-06): última operación para
    `source_path` cuyo estado sea `UNCERTAIN_REQUIRES_RECONCILIATION` o
    `RECONCILED` -- ES DECIR, ignora deliberadamente cualquier intento
    bloqueado (`BLOCKED_PENDING_RECONCILIATION`) o cualquier otro estado
    intermedio. Bug real encontrado en esta misma fase: si se usara "la
    última operación de cualquier tipo" (`get_latest_operation_for_path`),
    cada intento BLOQUEADO generaría su propia fila más reciente con estado
    `BLOCKED_PENDING_RECONCILIATION` -- que NO coincide con
    `UNCERTAIN_REQUIRES_RECONCILIATION`, así que el bloqueo se "autolevantaba"
    después del primer intento rechazado. Filtrar solo estos dos estados
    evita ese problema por construcción."""
    return conn.execute(
        "SELECT * FROM operations WHERE source_path = ? AND estado IN "
        "('UNCERTAIN_REQUIRES_RECONCILIATION', 'RECONCILED') ORDER BY inicio DESC LIMIT 1",
        (source_path,),
    ).fetchone()


def get_events(conn: sqlite3.Connection, operation_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM operation_events WHERE operation_id = ? ORDER BY id ASC", (operation_id,)
    ).fetchall()


# --------------------------------------------------------------------------
# product_changes
# --------------------------------------------------------------------------

def record_change(
    conn: sqlite3.Connection, *, operation_id: str, modelo: Optional[str], sku: Optional[str],
    n_orden: Optional[str], fila: Optional[int], columna: str, encabezado: str,
    valor_anterior: Optional[str], valor_nuevo: Optional[str], tipo_cambio: str,
    calculado: bool, timestamp: str, max_text_length: int = 4000,
) -> None:
    v_ant, v_ant_trunc = _truncate(valor_anterior, max_text_length)
    v_new, v_new_trunc = _truncate(valor_nuevo, max_text_length)
    conn.execute(
        """INSERT INTO product_changes
           (operation_id, modelo, sku, n_orden, fila, columna, encabezado,
            valor_anterior, valor_anterior_truncado, valor_nuevo, valor_nuevo_truncado,
            tipo_cambio, calculado, timestamp)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (operation_id, modelo, sku, n_orden, fila, columna, encabezado,
         v_ant, int(v_ant_trunc), v_new, int(v_new_trunc), tipo_cambio, int(calculado), timestamp),
    )


def get_changes(conn: sqlite3.Connection, operation_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM product_changes WHERE operation_id = ? ORDER BY id ASC", (operation_id,)
    ).fetchall()


def get_changes_by_modelo(conn: sqlite3.Connection, modelo: str) -> list[sqlite3.Row]:
    """Sucesor del VLOOKUP de LOG_GESTION por Modelo (sección 22 del plan de
    pruebas: no debe perderse esa capacidad de trazabilidad)."""
    return conn.execute(
        "SELECT * FROM product_changes WHERE modelo = ? ORDER BY id DESC", (modelo,)
    ).fetchall()


# --------------------------------------------------------------------------
# audit_errors / audit_warnings
# --------------------------------------------------------------------------

def record_error(conn: sqlite3.Connection, *, operation_id: Optional[str], preview_id: Optional[str], mensaje: str, timestamp: str) -> None:
    conn.execute(
        "INSERT INTO audit_errors (operation_id, preview_id, mensaje, timestamp) VALUES (?, ?, ?, ?)",
        (operation_id, preview_id, mensaje, timestamp),
    )


def record_warning(conn: sqlite3.Connection, *, operation_id: Optional[str], preview_id: Optional[str], mensaje: str, timestamp: str) -> None:
    conn.execute(
        "INSERT INTO audit_warnings (operation_id, preview_id, mensaje, timestamp) VALUES (?, ?, ?, ?)",
        (operation_id, preview_id, mensaje, timestamp),
    )


# --------------------------------------------------------------------------
# previews (ver preview_service.py para la lógica de inmutabilidad/expiración)
# --------------------------------------------------------------------------

def insert_preview(conn: sqlite3.Connection, **fields: Any) -> None:
    columns = ", ".join(fields.keys())
    placeholders = ", ".join(f":{k}" for k in fields)
    conn.execute(f"INSERT INTO previews ({columns}) VALUES ({placeholders})", fields)


def get_preview(conn: sqlite3.Connection, preview_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM previews WHERE preview_id = ?", (preview_id,)).fetchone()


# --------------------------------------------------------------------------
# Consultas paginadas de operaciones (Etapa 6, sucesor del VLOOKUP de
# LOG_GESTION -- ver docs/EXTERNAL_AUDIT_LOG.md sección 5).
# --------------------------------------------------------------------------

def list_operations(
    conn: sqlite3.Connection, *, page: int, page_size: int,
    usuario: Optional[str] = None, estado: Optional[str] = None,
    modelo: Optional[str] = None, sku: Optional[str] = None,
    desde: Optional[str] = None, hasta: Optional[str] = None,
) -> tuple[list[sqlite3.Row], int]:
    where: list[str] = []
    params: list[Any] = []
    if usuario:
        where.append("usuario = ?")
        params.append(usuario)
    if estado:
        where.append("estado = ?")
        params.append(estado)
    if desde:
        where.append("inicio >= ?")
        params.append(desde)
    if hasta:
        where.append("inicio <= ?")
        params.append(hasta)
    if modelo:
        where.append("operation_id IN (SELECT operation_id FROM product_changes WHERE modelo = ?)")
        params.append(modelo)
    if sku:
        where.append("operation_id IN (SELECT operation_id FROM product_changes WHERE sku = ?)")
        params.append(sku)

    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = conn.execute(f"SELECT COUNT(*) AS n FROM operations {clause}", params).fetchone()["n"]

    page = max(1, page)
    page_size = max(1, min(page_size, 200))
    offset = (page - 1) * page_size
    rows = conn.execute(
        f"SELECT * FROM operations {clause} ORDER BY inicio DESC LIMIT ? OFFSET ?",
        [*params, page_size, offset],
    ).fetchall()
    return rows, total


def get_errors(conn: sqlite3.Connection, operation_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM audit_errors WHERE operation_id = ? ORDER BY id ASC", (operation_id,)
    ).fetchall()


def get_warnings(conn: sqlite3.Connection, operation_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM audit_warnings WHERE operation_id = ? ORDER BY id ASC", (operation_id,)
    ).fetchall()


def consume_preview(conn: sqlite3.Connection, preview_id: str, operation_id: str, consumed_at: str) -> bool:
    """Marca el preview como consumido SOLO si todavía no lo estaba --
    `UPDATE ... WHERE consumed = 0` + `rowcount` es la comprobación atómica
    (dentro de la misma conexión/transacción SQLite) de "solo se consume una
    vez" exigida por la sección 18. Devuelve False si ya estaba consumido."""
    cur = conn.execute(
        "UPDATE previews SET consumed = 1, consumed_at = ?, consumed_by_operation_id = ? "
        "WHERE preview_id = ? AND consumed = 0",
        (consumed_at, operation_id, preview_id),
    )
    return cur.rowcount == 1
