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

import functools
import inspect
import json
import os
import sqlite3
import zlib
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

-- Permisos funcionales (Fase 3, 2026-10-06): autoridades DENTRO de una función,
-- independientes del rol. El rol sigue decidiendo qué pantallas y endpoints
-- alcanza cada usuario; un permiso funcional solo habilita decisiones dentro
-- de esa función. Catálogo cerrado en permisos_service.PERMISOS. Primero:
-- AUTORIDAD_CASOS (EVENTURA: decisión final en los casos de Fotos de fuentes).
CREATE TABLE IF NOT EXISTS permisos_funcionales (
    username TEXT NOT NULL,
    permiso TEXT NOT NULL,
    otorgado_at TEXT NOT NULL,
    otorgado_por TEXT NOT NULL,
    PRIMARY KEY (username, permiso),
    FOREIGN KEY (username) REFERENCES users(username)
);

-- Pantalla «Usuarios» (2026-12-02): quién le cambió qué a quién. Nunca se edita ni se borra.
CREATE TABLE IF NOT EXISTS usuario_eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario TEXT NOT NULL,
    evento TEXT NOT NULL CHECK (evento IN
        ('ROL', 'ACTIVADO', 'DESACTIVADO', 'PERMISO_OTORGADO', 'PERMISO_REVOCADO')),
    detalle TEXT,                      -- 'CONTROL_CALIDAD -> MARKETING', o el permiso
    actor TEXT NOT NULL,
    creado_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS usuario_eventos_sin_editar BEFORE UPDATE ON usuario_eventos
BEGIN SELECT RAISE(ABORT, 'El registro de cambios de usuarios no se edita.'); END;
CREATE TRIGGER IF NOT EXISTS usuario_eventos_sin_borrar BEFORE DELETE ON usuario_eventos
BEGIN SELECT RAISE(ABORT, 'El registro de cambios de usuarios no se borra.'); END;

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

-- «Es mi celular» (2026-12-12, ver mi_celular_service): el celular con que cada persona confirma
-- que es ella quien entra desde otro dispositivo. Sin fila = entra como siempre.
CREATE TABLE IF NOT EXISTS mi_celular (
    username TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    desde TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingresos_por_confirmar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    device_id TEXT NOT NULL,           -- el dispositivo que quiere entrar
    numero TEXT NOT NULL,              -- dos cifras que se ven en esa pantalla
    estado TEXT NOT NULL,              -- PENDIENTE|ACEPTADA|RECHAZADA
    ip TEXT,
    creado_at TEXT NOT NULL,
    resuelto_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_ingresos_por_confirmar ON ingresos_por_confirmar (username, device_id, estado);
CREATE INDEX IF NOT EXISTS ix_ingresos_por_dispositivo ON ingresos_por_confirmar (device_id, id);

CREATE TABLE IF NOT EXISTS exports (
    export_id TEXT PRIMARY KEY,
    usuario TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    file_name TEXT NOT NULL,
    -- Estado del ORIGEN en el momento de exportar. Es lo que permite decir
    -- despues si el archivo describe un estado que ya no existe.
    source_hash TEXT NOT NULL,
    source_size INTEGER NOT NULL,
    source_mtime TEXT NOT NULL,
    zk_hash TEXT NOT NULL,
    rules_version TEXT NOT NULL,
    code_version TEXT NOT NULL,
    header_fingerprint TEXT NOT NULL,
    selection_mode TEXT NOT NULL,
    filters_summary TEXT,
    workspace_id TEXT,
    total_rows INTEGER NOT NULL,
    -- CREATED | REIMPORTED | PARTIALLY_USED | EXPIRED | INVALIDATED.
    -- DOWNLOADED no existe a proposito: el servidor no puede saber de forma
    -- fiable si el navegador llego a guardar el archivo, y un estado que se
    -- adivina es peor que no tenerlo.
    estado TEXT NOT NULL,
    reimported_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_exports_usuario ON exports(usuario);
CREATE INDEX IF NOT EXISTS idx_exports_estado ON exports(estado);

CREATE TABLE IF NOT EXISTS export_rows (
    export_id TEXT NOT NULL,
    posicion INTEGER NOT NULL,        -- fila en la hoja PRODUCTOS (2..N+1)
    modelo TEXT NOT NULL,
    sku TEXT NOT NULL,
    excel_row INTEGER NOT NULL,       -- fila original en BD_PRODUCTOS
    n_orden TEXT,                     -- CI original; se conserva, nunca se recalcula al importar
    row_fingerprint TEXT NOT NULL,
    -- Valores EXPORTADOS de las columnas editables no vacias, {logical: valor}.
    -- Sin esto la comparacion de tres vias (exportado / productivo / importado)
    -- es imposible: el valor exportado no se puede reconstruir desde una huella
    -- ni leerse del archivo, porque el archivo es justo lo que el usuario edito.
    -- Solo editables (las 4 calculadas nunca se comparan) y solo no vacias.
    valores_json TEXT NOT NULL,
    PRIMARY KEY (export_id, posicion),
    FOREIGN KEY (export_id) REFERENCES exports(export_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_export_rows_modelo ON export_rows(export_id, modelo);

-- ACTUALIZAR DATA: plan inmutable (fase 2026-08-27).
--
-- NO es una segunda familia de tablas: el plan ES un preview de los que ya
-- existen -- `plan_id` es su `preview_id`, y de ahi hereda la inmutabilidad, la
-- caducidad y el consumo de un solo uso. Aqui solo vive lo que un preview
-- generico no sabe: en que MODO se armo, que politica de vacio regia cada celda,
-- y que celdas se incluyeron o se excluyeron a mano.
CREATE TABLE IF NOT EXISTS update_data_plans (
    plan_id TEXT PRIMARY KEY,              -- = preview_id; no se inventa un segundo id
    analisis_id TEXT NOT NULL,
    usuario TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    -- SOLO_CAMBIOS_SUSTANTIVOS | SOLO_NORMALIZACIONES | CAMBIOS_Y_NORMALIZACIONES
    modo TEXT NOT NULL,
    -- Estado EXACTO de las dos fuentes al armar el plan. Sin size y mtime, un
    -- archivo restaurado desde un respaldo podria pasar por el mismo estado.
    source_hash TEXT NOT NULL,
    source_size INTEGER NOT NULL,
    source_mtime TEXT NOT NULL,
    zk_hash TEXT NOT NULL,
    rules_version TEXT NOT NULL,
    code_version TEXT NOT NULL,
    productos INTEGER NOT NULL,
    celdas INTEGER NOT NULL,
    excluidas INTEGER NOT NULL DEFAULT 0,
    conflictos INTEGER NOT NULL DEFAULT 0,
    bloqueantes INTEGER NOT NULL DEFAULT 0,
    -- Huella del plan completo. Dos planes con el mismo contenido la comparten;
    -- cualquier alteracion posterior la rompe.
    plan_fingerprint TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS update_data_plan_cells (
    plan_id TEXT NOT NULL,
    clave TEXT NOT NULL,                   -- Modelo normalizado
    modelo TEXT NOT NULL,
    sku TEXT,
    excel_row INTEGER NOT NULL,
    campo TEXT NOT NULL,
    -- Valor A de la comparacion de tres vias: lo que habia AL AUDITAR. Sin el,
    -- al revalidar no se puede distinguir "lo movio produccion" de "lo movio ZK".
    valor_actual TEXT,
    valor_propuesto TEXT,
    clasificacion TEXT NOT NULL,
    politica_vacio TEXT NOT NULL,
    incluida INTEGER NOT NULL DEFAULT 1,
    motivo_exclusion TEXT,
    PRIMARY KEY (plan_id, clave, campo),
    FOREIGN KEY (plan_id) REFERENCES update_data_plans(plan_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_update_data_plan_cells_clave
    ON update_data_plan_cells(plan_id, clave);

-- ACTUALIZAR DATA: dry-run AISLADO por modo (fase 2026-08-27, Fase 5).
--
-- Cada fila es UN ensayo sobre una copia descartable -- nunca un reemplazo
-- productivo. `operation_id` es propio (no un operation_id de `operations`,
-- que es la tabla de reemplazos reales) para que no se confunda un ensayo
-- con un guardado que sí tocó el XLSM productivo.
CREATE TABLE IF NOT EXISTS update_data_dryruns (
    operation_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    modo TEXT NOT NULL,
    usuario TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    hash_inicial TEXT NOT NULL,
    hash_final TEXT,
    procedencia_json TEXT NOT NULL,
    productos_incluidos INTEGER NOT NULL DEFAULT 0,
    productos_excluidos INTEGER NOT NULL DEFAULT 0,
    celdas_previstas INTEGER NOT NULL DEFAULT 0,
    celdas_escritas INTEGER NOT NULL DEFAULT 0,
    celdas_omitidas INTEGER NOT NULL DEFAULT 0,
    conflictos INTEGER NOT NULL DEFAULT 0,
    cambios_sustantivos INTEGER NOT NULL DEFAULT 0,
    normalizaciones INTEGER NOT NULL DEFAULT 0,
    invariantes_json TEXT NOT NULL,
    resultado TEXT NOT NULL,
    duracion_ms REAL NOT NULL,
    memoria_pico_kb REAL NOT NULL,
    FOREIGN KEY (plan_id) REFERENCES update_data_plans(plan_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_update_data_dryruns_plan ON update_data_dryruns(plan_id);

-- Procesamiento de fondo de imágenes (fase 2026-08-29). Cada fila es UN
-- análisis/derivado -- nunca se actualiza el hash_original de una fila
-- existente: si el original cambió, se INSERTA una fila nueva (sección 6,
-- regla 8: "invalidar el derivado si cambia el original"), así el historial
-- de revisión de un SKU nunca se pierde. `image_background_service` siempre
-- lee la más reciente por sku.
CREATE TABLE IF NOT EXISTS image_background_derivatives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL,
    carpeta TEXT NOT NULL,
    hash_original TEXT NOT NULL,
    hash_derivado TEXT,
    clasificacion TEXT NOT NULL,
    metodo TEXT NOT NULL,
    -- Ruta RELATIVA dentro de PRODUCT_IMAGE_DERIVED_DIR -- nunca una ruta
    -- absoluta (esta tabla nunca llega tal cual a un cliente, pero se trata
    -- con la misma disciplina que el resto de la app: ninguna ruta física
    -- viaja fuera de los servicios que la resuelven).
    derivado_rel_path TEXT,
    creado_at TEXT NOT NULL,
    usuario TEXT NOT NULL,
    estado_revision TEXT NOT NULL DEFAULT 'PENDIENTE_REVISION',
    revisado_por TEXT,
    revisado_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_image_bg_sku ON image_background_derivatives(sku, id DESC);

CREATE TABLE IF NOT EXISTS schema_migrations (
    nombre TEXT PRIMARY KEY,
    aplicada_at TEXT NOT NULL
);

-- Ficha técnica TOGroup + Copilot (fase 2026-09-02, corte 1.1). Feature 100%
-- aislada: no referencia ninguna tabla de BD_PRODUCTOS/XLSM/ZK.
--
-- Recuperación de lotes huérfanos (corte 1.1, ver docs de la fase):
--   instance_token  identifica la corrida del backend que creó/está
--                   corriendo el lote (constante por proceso, generada al
--                   importar togroup_pipeline_service) -- un lote cuyo
--                   instance_token NO coincide con la corrida actual es de
--                   una corrida ANTERIOR del backend, sin importar qué PID
--                   tenga registrado (Windows reutiliza PIDs; el token no).
--   backend_pid     PID del proceso backend que lo creó -- solo diagnóstico,
--                   nunca la base de la decisión de "huérfano o no".
--   subprocess_pid  PID del bot_togroup.py en curso, si lo hay (para poder
--                   terminarlo en una cancelación).
--   heartbeat_at    se actualiza en cada paso real (preparación, cada línea
--                   STAGE/STATUS/PROGRESS del subprocess, procesamiento del
--                   Excel). Un lote de la MISMA instancia sin heartbeat
--                   reciente está colgado, no solo "lento".
--   cancel_requested bandera cooperativa: el worker la revisa mientras el
--                   subprocess corre y lo termina si se activó.
--   terminado_at    se completa al llegar a cualquier estado final
--                   (COMPLETADO|ERROR|CANCELADO|INTERRUMPIDO).
CREATE TABLE IF NOT EXISTS togroup_batches (
    batch_id TEXT PRIMARY KEY,
    usuario TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    codigos_json TEXT NOT NULL,
    -- modelos|packing -- modo packing replica extraer_modelos_packing_new.py.
    modo TEXT NOT NULL DEFAULT 'modelos',
    packing_prefix TEXT,
    packing_numero INTEGER,
    workers_copilot INTEGER NOT NULL DEFAULT 1,
    -- CREANDO|RESOLVIENDO|SCRAPEANDO|ESPERANDO_COPILOT|COMPLETADO|ERROR|CANCELADO|INTERRUMPIDO
    estado TEXT NOT NULL,
    paso_actual TEXT,
    error TEXT,
    instance_token TEXT,
    backend_pid INTEGER,
    subprocess_pid INTEGER,
    heartbeat_at TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    terminado_at TEXT,
    actualizado_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS togroup_batch_items (
    batch_id TEXT NOT NULL,
    codigo_ingresado TEXT NOT NULL,
    modelo_resuelto TEXT,
    -- NO_ENCONTRADO|PENDIENTE|SCRAPEANDO|ESPERANDO_COPILOT|ENVIANDO_COPILOT|
    -- PROCESANDO_COPILOT|ESPERANDO_AUDITORIA|LISTO|ERROR|
    -- ERROR_REQUIERE_REVISION|INTERRUMPIDO
    estado TEXT NOT NULL,
    especificaciones TEXT,
    aplicacion TEXT,
    recomendacion TEXT,
    observacion TEXT,
    accesorios TEXT,
    empaque TEXT,
    medida TEXT,
    peso TEXT,
    -- Pregunta de auditoría PENDIENTE (si hay una) -- el historial completo
    -- de pares pregunta/respuesta vive en togroup_item_audits.
    pregunta_auditoria TEXT,
    respuesta_auditoria TEXT,
    -- Último texto crudo recibido de Copilot (cualquier turno) -- lo que
    -- interpretó togroup_prompt_parser para llegar a LISTO/ERROR.
    respuesta_cruda_copilot TEXT,
    -- Modelo/modo de Copilot realmente usado en la conversación (ej. "GPT
    -- 5.6 Razonamiento profundo") -- constancia de auditoría, no una config.
    perfil_copilot TEXT,
    observacion_resolucion TEXT,
    -- Preparación determinística de fuentes/prompt (fase 2A, ver
    -- togroup_prompt_templates.py y togroup_prompt_parser.py). NUNCA
    -- binarios: solo metadatos/rutas relativas dentro de fuentes_json.
    prompt_preparado INTEGER NOT NULL DEFAULT 0,
    fuentes_json TEXT,
    prompt_version TEXT,
    preparado_en TEXT,
    -- Bridge Selenium de Copilot (fase 2B). copilot_chat_url se persiste
    -- INMEDIATAMENTE después de enviar el prompt (antes de esperar la
    -- respuesta) -- es la pieza clave de la prevención de reenvíos
    -- duplicados y de poder reabrir la MISMA conversación para una
    -- respuesta de auditoría. copilot_intentos cuenta cada intento de envío
    -- inicial (nunca se reintenta solo; queda como diagnóstico).
    copilot_chat_url TEXT,
    copilot_intentos INTEGER NOT NULL DEFAULT 0,
    copilot_enviado_en TEXT,
    copilot_respondido_en TEXT,
    copilot_error TEXT,
    -- Token único del intento de envío (fase 2B.2), escrito en el punto de
    -- no retorno. Nunca se borra: es la prueba persistente de que este item
    -- ya salió a Copilot alguna vez.
    copilot_execution_token TEXT,
    actualizado_at TEXT NOT NULL,
    PRIMARY KEY (batch_id, codigo_ingresado),
    FOREIGN KEY (batch_id) REFERENCES togroup_batches(batch_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_togroup_batch_items_batch ON togroup_batch_items(batch_id);

-- Historial de auditorías (fase 2B): una fila por pregunta de Copilot,
-- distinta de `togroup_batch_items.pregunta_auditoria` (que solo guarda la
-- ÚLTIMA pendiente) -- un item puede pasar por varias rondas de auditoría
-- antes de llegar a LISTO/ERROR y cada una se conserva.
CREATE TABLE IF NOT EXISTS togroup_item_audits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL,
    codigo_ingresado TEXT NOT NULL,
    modelo TEXT NOT NULL,
    pregunta TEXT NOT NULL,
    respuesta TEXT,
    preguntado_en TEXT NOT NULL,
    respondido_en TEXT,
    -- PENDIENTE|RESPONDIDA
    estado TEXT NOT NULL DEFAULT 'PENDIENTE',
    FOREIGN KEY (batch_id, codigo_ingresado)
        REFERENCES togroup_batch_items(batch_id, codigo_ingresado) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_togroup_item_audits_item
    ON togroup_item_audits(batch_id, codigo_ingresado, id DESC);

-- Auditoría del reprocesamiento manual de una respuesta ya guardada (fase
-- 2B.1) -- nunca abre Copilot, nunca envía nada; registra que alguien miró
-- la vista previa y, si corresponde, confirmó aplicarla.
CREATE TABLE IF NOT EXISTS togroup_reprocess_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL,
    codigo_ingresado TEXT NOT NULL,
    usuario TEXT NOT NULL,
    ejecutado_en TEXT NOT NULL,
    -- PREVIEW|CONFIRMADO
    resultado_tipo TEXT NOT NULL,
    resultado_resumen TEXT
);
CREATE INDEX IF NOT EXISTS idx_togroup_reprocess_log_item
    ON togroup_reprocess_log(batch_id, codigo_ingresado, id DESC);

-- Plantilla de prompt editable desde la interfaz (fase 2026-09-03), fila
-- única (id=1). Nunca sobrescribe TEMPLATE_V1/V2/V3 (siguen inmutables en
-- togroup_prompt_templates.py para que un prompt ya preparado con esa
-- versión siga siendo reproducible) -- esto es una versión adicional,
-- seleccionable como version="custom".
CREATE TABLE IF NOT EXISTS togroup_prompt_custom_template (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    texto TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    actualizado_por TEXT NOT NULL
);

-- Lo mismo, para los repuestos -SP- (2026-11-03): un -SP- preparado con
-- version="custom" usa esta plantilla en vez de la general.
CREATE TABLE IF NOT EXISTS togroup_prompt_repuestos_template (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    texto TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    actualizado_por TEXT NOT NULL
);

-- Lo mismo, para las fichas de otras marcas (2026-12-03).
CREATE TABLE IF NOT EXISTS togroup_prompt_otras_marcas_template (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    texto TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    actualizado_por TEXT NOT NULL
);

-- Fichas de otras marcas (2026-12-03, docs/FICHAS_OTRAS_MARCAS.md): la nota, el
-- peso/medida y las fotos escogidas de UN producto en UN packing. Nunca en la
-- carpeta de captura: una captura con solo una nota taparia a la anterior.
-- peso/medida NULL = nadie los toco: vale lo que midio CCA. fotos_json:
-- {tipo: [{"p": packing_id, "v": version}]}; prestados_json: {tipo: [packing_id]}.
CREATE TABLE IF NOT EXISTS fichas_otras_marcas (
    packing_id TEXT NOT NULL,
    modelo TEXT NOT NULL COLLATE NOCASE,
    nota TEXT NOT NULL DEFAULT '',
    peso TEXT,
    medida TEXT,
    fotos_json TEXT NOT NULL DEFAULT '{}',
    prestados_json TEXT NOT NULL DEFAULT '{}',
    batch_id TEXT,
    actualizado_por TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    PRIMARY KEY (packing_id, modelo)
);

-- Override de TOGROUP_PIPELINE_DIR editable desde la interfaz (fase
-- 2026-09-16), fila única (id=1). A diferencia de packings/specs_lineas (que
-- viven en config.json DENTRO de esa carpeta) esto tiene que estar en la base
-- auxiliar: config.json está en la ubicación VIEJA mientras se reconfigura
-- la carpeta misma.
CREATE TABLE IF NOT EXISTS togroup_pipeline_dir_override (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ruta TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    actualizado_por TEXT NOT NULL
);

-- Cerebro de IA de las fichas TOGroup elegido en Estado técnico (2026-11-24).
-- Sin fila = AI_BRAIN del .env.
CREATE TABLE IF NOT EXISTS ia_cerebro (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    cerebro TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    actualizado_por TEXT NOT NULL
);

-- Modelo de Gemini (cerebro "gemini") elegido en Estado técnico (2026-11-24).
-- Sin fila = GEMINI_MODEL del .env.
CREATE TABLE IF NOT EXISTS ia_gemini_modelo (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    modelo TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    actualizado_por TEXT NOT NULL
);

-- Modelo principal de Gemini de la mascota, elegido en Estado técnico (fase 7C, 2026-11-30).
-- Sin fila = MASCOTA_GEMINI_MODEL del .env (que ademas es su respaldo).
CREATE TABLE IF NOT EXISTS ia_mascota_modelo (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    modelo TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    actualizado_por TEXT NOT NULL
);

-- Vista de Fichas TOGroup compartida entre dispositivos (2026-10-27): lote que
-- se mira, formulario y seleccion, por usuario. `version` sube en cada guardado.
CREATE TABLE IF NOT EXISTS togroup_vista (
    usuario TEXT PRIMARY KEY,
    estado_json TEXT NOT NULL,
    version INTEGER NOT NULL,
    actualizado_at TEXT NOT NULL
);

-- Borradores de ficha (2026-09-19): antes vivian solo en sessionStorage de cada
-- pestana, asi que no se veian en otro dispositivo ni sobrevivian a cerrar la
-- pestana. Por usuario (no compartidos entre usuarios); nunca tocan el XLSM.
CREATE TABLE IF NOT EXISTS product_drafts (
    usuario TEXT NOT NULL,
    modelo TEXT NOT NULL,
    form_json TEXT NOT NULL,
    origen TEXT NOT NULL,
    hora TEXT NOT NULL,
    PRIMARY KEY (usuario, modelo)
);

-- Solicitudes de cambio de descripcion para el grupo de WhatsApp de
-- importaciones (2026-09-29). Nace cuando Copilot deja un item LISTO con
-- `descripcion_corregida`; sobrevive aunque se borre el lote. Nunca toca ZK
-- ni el XLSM: el texto se copia a mano. PENDIENTE -> ENVIADA (boton) ->
-- APLICADA (sola, cuando ZK ya trae la descripcion nueva).
CREATE TABLE IF NOT EXISTS descripcion_solicitudes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL,
    codigo_ingresado TEXT NOT NULL,
    modelo TEXT,
    sku TEXT,
    descripcion_anterior TEXT,
    descripcion_nueva TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'PENDIENTE',
    creado_at TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    enviada_por TEXT,
    enviada_at TEXT,
    UNIQUE (batch_id, codigo_ingresado)
);

-- Chat del packing (2026-10-02): el equipo de calidad conversa dentro del
-- visor, opcionalmente sobre un modelo. Solo texto; nunca toca el XLSM.
CREATE TABLE IF NOT EXISTS packing_mensajes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    packing_id TEXT NOT NULL,
    modelo TEXT,
    usuario TEXT NOT NULL,
    texto TEXT NOT NULL,
    creado_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_packing_mensajes ON packing_mensajes (packing_id, id);

-- Notificaciones (fase 2026-09-04): in-app + push real. `enlace` es la ruta
-- del frontend a la que navega la campana al hacer click; `referencia` es
-- texto libre (operation_id, o "batch_id:codigo_ingresado") solo para
-- trazabilidad manual, sin clave foránea -- el emisor ya varía entre
-- `operations` y `togroup_batch_items`.
CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    tipo TEXT NOT NULL,
    mensaje TEXT NOT NULL,
    enlace TEXT,
    referencia TEXT,
    creado_at TEXT NOT NULL,
    leido_at TEXT,
    leido_por TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_creado ON notifications(creado_at DESC);

-- Sin device_id a propósito: el envío de push es siempre "a todas las
-- suscripciones", no hay targeting por dispositivo hoy -- esa columna no
-- tendría lector. `endpoint` ya es único por navegador/dispositivo real.
--
-- Nombre `web_push_subscriptions`, NUNCA `push_subscriptions`: ese nombre ya
-- existió (fase 2026-09-02, retirado en el corte 1.1 por no tener
-- comportamiento activo) y `_ensure_togroup_recovery_columns` sigue
-- haciéndole DROP TABLE IF EXISTS en cada connect() -- reutilizarlo aquí
-- haría que esta tabla, con datos reales, se borrara sola en cada apertura.
CREATE TABLE IF NOT EXISTS web_push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    creado_at TEXT NOT NULL
);

-- «Mis avisos» (2026-12-02, docs/NOTIFICATIONS.md): qué quiere recibir cada persona en el celular. Sin fila = todo.
CREATE TABLE IF NOT EXISTS aviso_preferencias (
    usuario TEXT PRIMARY KEY,
    packing TEXT NOT NULL DEFAULT 'TODOS' CHECK (packing IN ('TODOS', 'PARTICIPO', 'NINGUNO')),
    almacen INTEGER NOT NULL DEFAULT 1,
    administracion INTEGER NOT NULL DEFAULT 1,
    ocultar_texto INTEGER NOT NULL DEFAULT 0,
    actualizado_at TEXT NOT NULL
);
-- Un chat ('packing:P2026-88', 'solicitud:5') para una persona: hasta cuándo está callado y hasta dónde lo leyó.
CREATE TABLE IF NOT EXISTS chat_ajustes (
    usuario TEXT NOT NULL,
    chat TEXT NOT NULL,
    silenciado_hasta TEXT,
    leido_hasta INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (usuario, chat)
);
-- Foto de cada persona para chats y avisos: JPEG de 192 px, vuelto a codificar por el servidor.
CREATE TABLE IF NOT EXISTS usuario_fotos (
    usuario TEXT PRIMARY KEY,
    imagen BLOB NOT NULL,
    version TEXT NOT NULL,
    actualizado_at TEXT NOT NULL
);

-- Cómo ve cada persona un chat (docs/CHATS.md): su foto del chat y su foto de fondo, vueltas a codificar.
CREATE TABLE IF NOT EXISTS chat_imagenes (
    usuario TEXT NOT NULL,
    chat TEXT NOT NULL,
    clase TEXT NOT NULL CHECK (clase IN ('FOTO', 'FONDO')),
    imagen BLOB NOT NULL,
    version TEXT NOT NULL,
    PRIMARY KEY (usuario, chat, clase)
);
-- Fotos y archivos de un mensaje (el archivo está en disco). `mensaje_id` NULL = subido y todavía sin mandar.
CREATE TABLE IF NOT EXISTS chat_adjuntos (
    id TEXT PRIMARY KEY,
    chat TEXT NOT NULL,
    mensaje_id INTEGER,
    orden INTEGER,
    usuario TEXT NOT NULL,
    nombre TEXT NOT NULL,
    foto INTEGER NOT NULL CHECK (foto IN (0, 1)),
    bytes INTEGER NOT NULL,
    ancho INTEGER,
    alto INTEGER,
    creado_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_adjuntos ON chat_adjuntos(chat, mensaje_id);
CREATE TRIGGER IF NOT EXISTS chat_adjuntos_sin_editar BEFORE UPDATE ON chat_adjuntos WHEN OLD.mensaje_id IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Un adjunto enviado no se edita.'); END;
CREATE TRIGGER IF NOT EXISTS chat_adjuntos_sin_borrar BEFORE DELETE ON chat_adjuntos WHEN OLD.mensaje_id IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Un adjunto enviado no se borra.'); END;
-- Una reacción por persona y mensaje (docs/CHATS.md, parte 3); se puede cambiar o quitar.
CREATE TABLE IF NOT EXISTS chat_reacciones (
    chat TEXT NOT NULL,
    mensaje_id INTEGER NOT NULL,
    usuario TEXT NOT NULL,
    emoji TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    PRIMARY KEY (chat, mensaje_id, usuario)
);
-- Los mensajes que cada persona guarda para ella.
CREATE TABLE IF NOT EXISTS chat_destacados (
    usuario TEXT NOT NULL,
    chat TEXT NOT NULL,
    mensaje_id INTEGER NOT NULL,
    creado_at TEXT NOT NULL,
    PRIMARY KEY (usuario, chat, mensaje_id)
);
-- Editar y eliminar como en WhatsApp (docs/CHATS.md, 2026-12-18). El mensaje original nunca cambia: lo nuevo va aquí
-- y queda todo (cada edición es una fila, la última manda). `para_todos` = 0: solo lo deja de ver `usuario`.
CREATE TABLE IF NOT EXISTS chat_ediciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat TEXT NOT NULL,
    mensaje_id INTEGER NOT NULL,
    texto TEXT NOT NULL,
    editado_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_ediciones ON chat_ediciones(chat, mensaje_id);
CREATE TRIGGER IF NOT EXISTS chat_ediciones_sin_cambios BEFORE UPDATE ON chat_ediciones
BEGIN SELECT RAISE(ABORT, 'Una edición queda como está.'); END;
CREATE TRIGGER IF NOT EXISTS chat_ediciones_sin_borrar BEFORE DELETE ON chat_ediciones
BEGIN SELECT RAISE(ABORT, 'Una edición no se borra.'); END;
CREATE TABLE IF NOT EXISTS chat_eliminados (
    chat TEXT NOT NULL,
    mensaje_id INTEGER NOT NULL,
    usuario TEXT NOT NULL,
    para_todos INTEGER NOT NULL,
    eliminado_at TEXT NOT NULL,
    PRIMARY KEY (chat, mensaje_id, usuario, para_todos)
);
CREATE TRIGGER IF NOT EXISTS chat_eliminados_sin_deshacer BEFORE DELETE ON chat_eliminados
BEGIN SELECT RAISE(ABORT, 'Un mensaje eliminado no vuelve.'); END;
-- Qué celular tiene a la vista el aviso de qué chat: al leerlo en otro equipo se le quita (2026-12-18).
CREATE TABLE IF NOT EXISTS push_avisos_chat (
    endpoint TEXT NOT NULL,
    chat TEXT NOT NULL,
    mensaje_id INTEGER NOT NULL,
    PRIMARY KEY (endpoint, chat)
);

-- Candado de captura independiente (fase 1 de captura de fuentes por el
-- equipo, docs/CAPTURA_FUENTES_EQUIPO.md) -- cuarto candado, distinto de los
-- 3 de CLAUDE.md sección 1. Dueño = dispositivo, sin TTL: se libera al
-- Enviar (mismo dispositivo) o por un admin (`forzar`). `captura_ts` es el
-- timestamp AAAAMMDD-HHMMSS de la carpeta INDEPENDIENTE/<MODELO>/<ts> que
-- usa ESTA toma del candado -- tomarlo de nuevo tras liberarlo genera un
-- timestamp (y por lo tanto una carpeta) nueva.
CREATE TABLE IF NOT EXISTS bigdata_captura_locks (
    modelo TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    captura_ts TEXT NOT NULL,
    tomado_at TEXT NOT NULL
);

-- Casos de Fotos de fuentes (Fase 4, 2026-10-06; docs/CASOS_FOTOS_FUENTES.md).
-- Un caso nace de una OBSERVACIÓN del visor de un packing (packing + modelo) y
-- concentra datos, evidencias, comentarios y decisiones. Nunca toca el XLSM,
-- el ZK ni BD_PRODUCTOS: es trabajo de calidad, solo en esta base y en BIGDATA.
-- `version` sube con cada cambio: una edición basada en una versión vieja se
-- rechaza (409) en vez de pisar lo que otro usuario acaba de hacer.
CREATE TABLE IF NOT EXISTS casos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    packing_id TEXT NOT NULL,          -- "P2026-88", mismo formato que BIGDATA/PACKING
    prefijo TEXT NOT NULL,
    numero INTEGER NOT NULL,
    modelo TEXT NOT NULL,
    sku TEXT,
    codigo TEXT,
    descripcion TEXT,
    cantidad INTEGER,
    sede_actual TEXT,
    sede_destino TEXT,
    motivo TEXT,
    observacion TEXT,
    solucion_propuesta TEXT,
    solucion_aplicada TEXT,
    ot_numero TEXT,
    sin_ot INTEGER,                    -- 1 = este caso no lleva Orden de Trabajo; NULL = sin definir
    responsable TEXT,
    prioridad TEXT NOT NULL DEFAULT 'NORMAL',
    estado TEXT NOT NULL,
    observacion_origen_json TEXT,      -- copia de observaciones.json al crear el caso
    creado_por TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    actualizado_at TEXT NOT NULL,
    visto_bueno_por TEXT,
    visto_bueno_at TEXT,
    cerrado_por TEXT,
    cerrado_at TEXT,
    version INTEGER NOT NULL DEFAULT 1
);
-- Un solo caso ABIERTO por observación: dos personas que lo crean a la vez
-- reciben el mismo caso (la base lo garantiza, no solo el código).
CREATE UNIQUE INDEX IF NOT EXISTS idx_casos_abierto_por_observacion
    ON casos(packing_id, modelo) WHERE estado != 'CERRADO';
CREATE INDEX IF NOT EXISTS idx_casos_estado ON casos(estado);

-- Auditoría + historial + fuente del tiempo real (SSE) de los casos: una fila
-- por acción importante, nunca se edita ni se borra. `cliente_id` (lo genera
-- el navegador por envío) hace idempotente un reintento tras perder la red:
-- el mismo envío dos veces deja UNA sola fila.
CREATE TABLE IF NOT EXISTS caso_eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    caso_id INTEGER NOT NULL,
    tipo TEXT NOT NULL,                -- CREADO | COMENTARIO | DECISION | DATOS | EVIDENCIA
    accion TEXT,
    usuario TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    estado_anterior TEXT,
    estado_nuevo TEXT,
    comentario TEXT,
    cambios_json TEXT,                 -- {"campo": [antes, despues]}
    menciones_json TEXT,               -- ["MLUIS", ...]
    cliente_id TEXT,
    FOREIGN KEY (caso_id) REFERENCES casos(id)
);
CREATE INDEX IF NOT EXISTS idx_caso_eventos_caso ON caso_eventos(caso_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_caso_eventos_cliente
    ON caso_eventos(usuario, cliente_id) WHERE cliente_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS caso_evidencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    caso_id INTEGER NOT NULL,
    evento_id INTEGER,
    archivo TEXT NOT NULL,             -- nombre generado por el servidor, nunca el del usuario
    bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    subido_por TEXT NOT NULL,
    subido_at TEXT NOT NULL,
    FOREIGN KEY (caso_id) REFERENCES casos(id)
);
CREATE INDEX IF NOT EXISTS idx_caso_evidencias_caso ON caso_evidencias(caso_id, id);

-- Control Packing UL (2026-10-19, ver control_packing_service): lo que el sistema no
-- sabe de un packing. `estado_importado`/`fecha_descarga`/`supervisor`: fila del Excel
-- "Control Packing 2026" (scripts/importar_control_packing.py). `estado_manual`: el
-- elegido en el dashboard por un administrador; NULL = el que calcula el sistema.
CREATE TABLE IF NOT EXISTS control_packing (
    packing_id TEXT PRIMARY KEY,       -- "P2026-90"
    emp TEXT,
    proveedor TEXT,
    estado_importado TEXT,
    fecha_descarga TEXT,               -- AAAA-MM-DD
    supervisor TEXT,
    estado_manual TEXT,
    actualizado_por TEXT,
    actualizado_at TEXT
);

-- Operaciones (2026-12-18, docs/OPERACIONES.md): lo que registra operaciones de cada descarga. Lo de
-- importaciones (contenedores, vencimiento, cajas, kilos) se lee del Excel, nunca se copia aquí.
CREATE TABLE IF NOT EXISTS descargas_operaciones (
    packing_id TEXT PRIMARY KEY,       -- "P2026-108"
    fecha_programada TEXT,             -- AAAA-MM-DD; vacía = la de importaciones
    fecha_real TEXT,
    hora_inicio TEXT,                  -- HH:MM (hora del servidor si se usó el reloj)
    hora_fin TEXT,
    pausa_min INTEGER NOT NULL DEFAULT 0,
    pausa_desde TEXT,                  -- ISO, solo mientras está en pausa
    personas INTEGER,
    cuadrilla TEXT,                    -- PROPIA | EXTERNA
    cajas_contadas INTEGER,
    cajas_danadas INTEGER,
    precinto TEXT,
    equipo TEXT,                       -- MONTACARGAS,TRANSPALETA,MANUAL (separados por coma)
    observaciones TEXT,
    actualizado_por TEXT,
    actualizado_at TEXT
);
-- Envíos del buzón de Supabase ya aplicados aquí (tipo DESCARGA, `operaciones_service.aplicar_envio`).
CREATE TABLE IF NOT EXISTS buzon_aplicados (
    envio_id INTEGER PRIMARY KEY,      -- buzon.id en Supabase
    aplicado_at TEXT NOT NULL
);

-- Medidas por modelo (2026-11-03, ver descarga_contenedores_service): la última que
-- registró calidad de cada modelo, en cualquier packing o captura independiente. El
-- `medidas.json` de cada captura sigue siendo la fuente; esto es el índice para
-- reutilizarla en otros packings y para corregir el Excel de importaciones.
CREATE TABLE IF NOT EXISTS medidas_modelo (
    clave TEXT PRIMARY KEY,            -- modelo normalizado
    modelo TEXT NOT NULL,
    peso_kg REAL,
    medidas TEXT,                      -- "40 x 30 x 20" (cm)
    origen TEXT,                       -- "P2026-90" o "INDEPENDIENTE"
    registrado_por TEXT,
    registrado_at TEXT
);

-- Historial de observaciones de calidad (2026-12-12): quién puso, cambió o quitó qué en cada
-- captura. `observaciones.json` sigue siendo el estado actual; esto solo se agrega.
CREATE TABLE IF NOT EXISTS observaciones_historial (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    captura TEXT NOT NULL,             -- "PACKING/P2026-107/TG123"
    usuario TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    datos TEXT NOT NULL                -- JSON de lo que quedó; "{}" = quitada
);
CREATE INDEX IF NOT EXISTS ix_observaciones_historial ON observaciones_historial (captura, id);
CREATE TRIGGER IF NOT EXISTS observaciones_historial_sin_editar BEFORE UPDATE ON observaciones_historial
BEGIN SELECT RAISE(ABORT, 'El historial de observaciones no se edita.'); END;
CREATE TRIGGER IF NOT EXISTS observaciones_historial_sin_borrar BEFORE DELETE ON observaciones_historial
BEGIN SELECT RAISE(ABORT, 'El historial de observaciones no se borra.'); END;

-- Importaciones del Excel DESCARGA CONTENEDORES (2026-11-03, ver
-- descarga_contenedores_service): quién y cuándo, y qué cambió por packing (JSON).
CREATE TABLE IF NOT EXISTS importaciones_excel (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    archivo TEXT NOT NULL,             -- copia en DATA_DIR/importaciones/
    importado_por TEXT NOT NULL,
    importado_at TEXT NOT NULL,
    resumen TEXT NOT NULL,             -- {"filas", "packings", "contenedores"}
    cambios TEXT NOT NULL              -- {"P2026-104": {"entran", "salen", "cantidad"}}
);

-- Almacén de repuestos (2026-10-22, docs/ALMACEN_REPUESTOS.md): reemplaza los Excel
-- 2026_INVENTARIO_ALMACEN_DE_REPUESTOS / I_O_ALDIA. Nunca toca el XLSM ni el ZK. El
-- stock NO se guarda: es la suma del kardex (`repuesto_movimientos`).
CREATE TABLE IF NOT EXISTS repuestos (
    codigo TEXT PRIMARY KEY,           -- SKU real o ID sin SKU (100001...), congelado al crearlo
    sku TEXT UNIQUE,                   -- NULL = repuesto sin SKU
    descripcion TEXT NOT NULL,
    unidad TEXT NOT NULL DEFAULT 'UND',
    estante TEXT,
    fila TEXT,
    activo INTEGER NOT NULL DEFAULT 1,
    creado_por TEXT NOT NULL,
    creado_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS repuestos_codigo_congelado BEFORE UPDATE OF codigo, sku ON repuestos
BEGIN SELECT RAISE(ABORT, 'El código de un repuesto no cambia nunca.'); END;
CREATE TRIGGER IF NOT EXISTS repuestos_sin_borrar BEFORE DELETE ON repuestos
BEGIN SELECT RAISE(ABORT, 'Un repuesto no se borra: se da de baja.'); END;

-- Cambios de ficha (descripción, unidad, ubicación, baja): auditoría, nunca se edita.
CREATE TABLE IF NOT EXISTS repuesto_cambios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL REFERENCES repuestos(codigo),
    usuario TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    cambios_json TEXT NOT NULL         -- {"campo": [antes, despues]}
);

-- Kardex: inmutable (los triggers lo garantizan en la base, no solo el código). Un error
-- se corrige con una ANULACION (`anula_id`) o un AJUSTE. `cantidad` con signo.
CREATE TABLE IF NOT EXISTS repuesto_movimientos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL REFERENCES repuestos(codigo),
    tipo TEXT NOT NULL CHECK (tipo IN
        ('INVENTARIO_INICIAL', 'INGRESO', 'SALIDA', 'AJUSTE', 'ANULACION', 'DEVOLUCION')),
    cantidad INTEGER NOT NULL CHECK (cantidad != 0),
    fecha TEXT NOT NULL,               -- AAAA-MM-DD del hecho (puede ser anterior al registro)
    motivo TEXT,
    ref_tipo TEXT CHECK (ref_tipo IN ('TK', 'OT', 'PR', 'NOTA')),
    ref_numero TEXT,                   -- "TK6123"; NULL con NOTA
    nota TEXT,
    solicitante TEXT,
    solicitud_id INTEGER REFERENCES repuesto_solicitudes(id),
    anula_id INTEGER UNIQUE REFERENCES repuesto_movimientos(id),
    origen TEXT,                       -- 'MIGRACION' en la carga inicial
    registrado_por TEXT NOT NULL,
    registrado_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_repuesto_movimientos_codigo ON repuesto_movimientos(codigo, fecha, id);
CREATE TRIGGER IF NOT EXISTS repuesto_movimientos_sin_editar BEFORE UPDATE ON repuesto_movimientos
BEGIN SELECT RAISE(ABORT, 'El kardex no se edita: registra una anulación o un ajuste.'); END;
CREATE TRIGGER IF NOT EXISTS repuesto_movimientos_sin_borrar BEFORE DELETE ON repuesto_movimientos
BEGIN SELECT RAISE(ABORT, 'El kardex no se borra: registra una anulación o un ajuste.'); END;

-- Solicitudes de repuestos con su chat. ENVIADA -> APROBADA | RECHAZADA | CANCELADA;
-- APROBADA -> ENTREGADA (genera las SALIDAS) | RECHAZADA | CANCELADA. Lo aprobado y
-- aún no entregado queda reservado (no disponible para otra solicitud).
CREATE TABLE IF NOT EXISTS repuesto_solicitudes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    solicitante TEXT NOT NULL,
    area TEXT NOT NULL,
    motivo TEXT NOT NULL,
    ref_tipo TEXT NOT NULL CHECK (ref_tipo IN ('TK', 'OT', 'PR', 'NOTA')),
    ref_numero TEXT,
    nota TEXT,
    estado TEXT NOT NULL,
    atendido_por TEXT,
    creado_at TEXT NOT NULL,
    actualizado_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_repuesto_solicitudes_estado ON repuesto_solicitudes(estado, id);
CREATE TABLE IF NOT EXISTS repuesto_solicitud_lineas (
    solicitud_id INTEGER NOT NULL REFERENCES repuesto_solicitudes(id),
    codigo TEXT NOT NULL REFERENCES repuestos(codigo),
    cantidad_pedida INTEGER NOT NULL CHECK (cantidad_pedida > 0),
    cantidad_aprobada INTEGER CHECK (cantidad_aprobada >= 0),
    PRIMARY KEY (solicitud_id, codigo)
);
-- Chat de cada solicitud. tipo EVENTO = cambio de estado escrito por el sistema
-- (queda como auditoría en la misma conversación). Nunca se edita ni se borra.
CREATE TABLE IF NOT EXISTS repuesto_mensajes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    solicitud_id INTEGER NOT NULL REFERENCES repuesto_solicitudes(id),
    tipo TEXT NOT NULL DEFAULT 'MENSAJE' CHECK (tipo IN ('MENSAJE', 'EVENTO')),
    usuario TEXT NOT NULL,
    texto TEXT NOT NULL,
    creado_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_repuesto_mensajes ON repuesto_mensajes(solicitud_id, id);
CREATE TRIGGER IF NOT EXISTS repuesto_mensajes_sin_editar BEFORE UPDATE ON repuesto_mensajes
BEGIN SELECT RAISE(ABORT, 'Un mensaje no se edita.'); END;
CREATE TRIGGER IF NOT EXISTS repuesto_mensajes_sin_borrar BEFORE DELETE ON repuesto_mensajes
BEGIN SELECT RAISE(ABORT, 'Un mensaje no se borra.'); END;
-- Mencionados con @USUARIO en el chat de una solicitud (2026-11-27): la ven y responden.
CREATE TABLE IF NOT EXISTS repuesto_menciones (
    solicitud_id INTEGER NOT NULL REFERENCES repuesto_solicitudes(id),
    username TEXT NOT NULL,
    PRIMARY KEY (solicitud_id, username)
);
-- OT en Garantías desde Control Packing (2026-12-01, docs/OT_GARANTIAS.md). Usuario de Garantías de
-- cada persona, para que la OT quede a su nombre: la contraseña va cifrada (GARANTIAS_CLAVE_CIFRADO)
-- y nunca sale del servidor.
CREATE TABLE IF NOT EXISTS garantias_usuarios (
    username TEXT PRIMARY KEY,
    usuario_garantias TEXT NOT NULL,
    clave_cifrada TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('CONECTADO', 'RECHAZADA')),
    probado_at TEXT NOT NULL
);
-- Cada pedido de OT desde una observación. FALLIDA = Garantías NO la creó (se puede volver a pedir);
-- las demás bloquean otra para el mismo modelo y packing, así nunca se manda dos veces.
CREATE TABLE IF NOT EXISTS ot_packing (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    packing_id TEXT NOT NULL,
    modelo TEXT NOT NULL,
    empresa TEXT NOT NULL,
    codigo TEXT NOT NULL,
    cantidad INTEGER NOT NULL,
    problema TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('ENVIANDO', 'CREADA', 'FALLIDA', 'INCIERTA')),
    ot TEXT,
    detalle_json TEXT,
    creado_por TEXT NOT NULL,
    usuario_garantias TEXT NOT NULL,
    creado_at TEXT NOT NULL,
    terminado_at TEXT
);
-- El índice único de la OT vigente se arma en `_ensure_togroup_recovery_columns`: usa columnas agregadas después.
-- Estados de la OT leídos de Garantías (2026-12-04): cada cambio, con cuándo lo vio GTG (no cuándo pasó allá).
CREATE TABLE IF NOT EXISTS ot_packing_estados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id INTEGER NOT NULL REFERENCES ot_packing(id),
    estado TEXT NOT NULL,
    visto_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ot_packing_estados ON ot_packing_estados(pedido_id, id);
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
    conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
    # Fase 2 de rendimiento (docs/RENDIMIENTO_FASE2.md): el esquema completo
    # (~60 sentencias) + columnas se ejecutaban en CADA apertura -- y cada
    # petición autenticada abre 2 o 3 --, ~15 veces más caro que abrir la
    # base. Ahora solo corren si la huella guardada en `PRAGMA user_version`
    # no coincide con la del código: base nueva (0), base de otra versión del
    # código o restaurada de un respaldo. Es idempotente, así que repetirlo
    # nunca daña nada.
    if str(db_path) == ":memory:" or conn.execute("PRAGMA user_version").fetchone()[0] != huella_esquema():
        conn.executescript(SCHEMA)
        _ensure_togroup_recovery_columns(conn)
        conn.commit()
        if str(db_path) != ":memory:":
            conn.execute(f"PRAGMA user_version = {huella_esquema()}")
    # Migraciones de DATOS: una sola vez cada una, registradas en
    # `schema_migrations`, y comprobadas en CADA apertura (sin huella: no
    # dependen del esquema). Van aquí porque este es el único punto por el que
    # pasan TODAS las aperturas de la base (aplicación, scripts y pruebas) --
    # así no hace falta un arranque especial ni un comando manual que alguien
    # pueda olvidar. Sin pendientes, el coste es un SELECT sobre una tabla de
    # una fila y no escribe nada.
    aplicar_migraciones_pendientes(conn)
    conn.commit()
    return conn


@functools.lru_cache(maxsize=1)
def huella_esquema() -> int:
    """Huella del esquema que este código espera: el texto de SCHEMA, las
    columnas agregadas a mano y el código de la función que las agrega.
    Cualquier cambio en ellos cambia la huella y fuerza una pasada completa
    en la siguiente apertura. Si el código fuente no se puede leer,
    una huella aleatoria por proceso (pasada completa una vez por proceso:
    el comportamiento seguro de antes)."""
    partes = [SCHEMA, repr(_TOGROUP_BATCHES_NUEVAS_COLUMNAS), repr(_TOGROUP_BATCH_ITEMS_NUEVAS_COLUMNAS)]
    try:
        partes.append(inspect.getsource(_ensure_togroup_recovery_columns))
    except (OSError, TypeError):
        partes.append(os.urandom(16).hex())
    return (zlib.crc32("\n".join(partes).encode("utf-8")) & 0x7FFFFFFF) or 1


#: Columnas de recuperación de huérfanos (corte 1.1) que una base creada
#: ANTES de este corte no tiene todavía -- `CREATE TABLE IF NOT EXISTS` no
#: las agrega a una tabla que ya existe. `ALTER TABLE ADD COLUMN` no es
#: idempotente por sí solo (falla con "duplicate column" en la segunda
#: apertura); se comprueba antes con `PRAGMA table_info` para que sí lo sea,
#: sin necesitar un registro en `schema_migrations` (es un cambio de
#: ESQUEMA, no de datos -- no hay nada que "reejecutar mal" dos veces).
_TOGROUP_BATCHES_NUEVAS_COLUMNAS: tuple[tuple[str, str], ...] = (
    ("modo", "TEXT NOT NULL DEFAULT 'modelos'"),
    ("packing_prefix", "TEXT"),
    ("packing_numero", "INTEGER"),
    ("instance_token", "TEXT"),
    ("backend_pid", "INTEGER"),
    ("subprocess_pid", "INTEGER"),
    ("heartbeat_at", "TEXT"),
    ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"),
    ("terminado_at", "TEXT"),
)

#: Preparación determinística de fuentes/prompt (fase 2A) + bridge Selenium
#: de Copilot (fase 2B, ver docstring de la tabla en SCHEMA).
_TOGROUP_BATCH_ITEMS_NUEVAS_COLUMNAS: tuple[tuple[str, str], ...] = (
    ("prompt_preparado", "INTEGER NOT NULL DEFAULT 0"),
    ("fuentes_json", "TEXT"),
    ("prompt_version", "TEXT"),
    ("preparado_en", "TEXT"),
    ("copilot_chat_url", "TEXT"),
    ("copilot_intentos", "INTEGER NOT NULL DEFAULT 0"),
    ("copilot_enviado_en", "TEXT"),
    ("copilot_respondido_en", "TEXT"),
    ("copilot_error", "TEXT"),
    # --- Fase 2B.1 ---------------------------------------------------------
    # Se marcó True solo si `togroup_response_normalizer` retiró de verdad el
    # encabezado de razonamiento de esta respuesta (red de seguridad, no el
    # camino normal -- ver ese módulo).
    ("normalizacion_reasoning_aplicada", "INTEGER NOT NULL DEFAULT 0"),
    # --- Fase 2B.3 ---------------------------------------------------------
    # Se marcó True si `togroup_response_normalizer` tuvo que insertar un
    # salto de línea antes de una etiqueta que Copilot escribió pegada al
    # contenido anterior (ver ese módulo). Columna propia y distinta de
    # `normalizacion_reasoning_aplicada`: son dos correcciones independientes,
    # nunca la misma causa.
    ("normalizacion_etiquetas_aplicada", "INTEGER NOT NULL DEFAULT 0"),
    # Snapshot de adjuntos (imagen/manual) construido ANTES de tocar Selenium
    # -- ver `togroup_attachment_service.construir_snapshot_adjuntos`.
    ("adjuntos_snapshot_json", "TEXT"),
    # Habilitación explícita, persistente y por ITEM para que el coordinador
    # de cola pueda tomarlo -- nunca se activa por una migración ni por
    # llegar a ESPERANDO_COPILOT/LISTA_PARA_REANUDAR por sí solo. Items
    # históricos (creados antes de esta fase) quedan en 0.
    ("copilot_queue_enabled", "INTEGER NOT NULL DEFAULT 0"),
    ("copilot_queued_at", "TEXT"),
    # --- Fase 2B.2 ---------------------------------------------------------
    # Token único del intento de envío, persistido en el PUNTO DE NO RETORNO
    # (justo antes del clic en Enviar) junto con el incremento de
    # `copilot_intentos`. Su sola presencia demuestra que ya hubo un envío
    # real desde este backend: `_verificar_apto_para_envio` lo trata como
    # bloqueante absoluto, y NUNCA se borra -- ni al terminar bien, ni al
    # fallar, ni al reprocesar (ver `copilot_bridge_service`).
    ("copilot_execution_token", "TEXT"),
    # Corrección de Descripción propuesta por Copilot tras resolver una
    # auditoría (fase 2026-09-28) -- NUNCA toca DESCARGA CONTENEDORES.xlsx ni
    # ninguna fuente real, solo este item (mismo espíritu que un borrador).
    # Se aplica directo (sin paso de confirmación aparte, decisión explícita
    # del usuario): `get_estado` la antepone a la descripción original en
    # cuanto está presente. NULL = nunca hubo corrección.
    ("descripcion_corregida", "TEXT"),
)


def _ensure_togroup_recovery_columns(conn: sqlite3.Connection) -> None:
    existentes = {
        fila["name"] for fila in conn.execute("PRAGMA table_info(togroup_batches)")
    }
    for nombre, definicion in _TOGROUP_BATCHES_NUEVAS_COLUMNAS:
        if nombre not in existentes:
            conn.execute(f"ALTER TABLE togroup_batches ADD COLUMN {nombre} {definicion}")

    existentes_items = {
        fila["name"] for fila in conn.execute("PRAGMA table_info(togroup_batch_items)")
    }
    for nombre, definicion in _TOGROUP_BATCH_ITEMS_NUEVAS_COLUMNAS:
        if nombre not in existentes_items:
            conn.execute(f"ALTER TABLE togroup_batch_items ADD COLUMN {nombre} {definicion}")

    # `push_subscriptions` (fase 2026-09-02, Fase 1) se retiró en el corte 1.1
    # de auditoría de alcance: nunca tuvo comportamiento activo (ver informe
    # de la fase). DROP TABLE IF EXISTS es idempotente y no pierde nada --
    # la tabla estaba vacía en toda instalación real. Notificaciones (fase
    # 2026-09-04) SÍ necesita guardar suscripciones push reales -- por eso
    # vive en `web_push_subscriptions`, un nombre distinto a propósito, para
    # que este DROP no se la lleve por delante.
    conn.execute("DROP TABLE IF EXISTS push_subscriptions")

    # 2026-10-02 (chat del packing): de quién es cada suscripción push, para
    # avisar al equipo de calidad sin mandarle las notificaciones de
    # administración. Las anteriores quedan con NULL = de un administrador
    # (solo un administrador podía suscribirse hasta hoy).
    existentes_push = {fila["name"] for fila in conn.execute("PRAGMA table_info(web_push_subscriptions)")}
    for nombre in ("usuario", "rol"):
        if nombre not in existentes_push:
            conn.execute(f"ALTER TABLE web_push_subscriptions ADD COLUMN {nombre} TEXT")

    # 2026-12-02 (avisos como WhatsApp): número único de una respuesta escrita en el aviso; si el celular la manda
    # dos veces, el mensaje se guarda una sola (mismo criterio que otros `cliente_id`: por usuario).
    for tabla in ("packing_mensajes", "repuesto_mensajes"):
        if "cliente_id" not in {fila["name"] for fila in conn.execute(f"PRAGMA table_info({tabla})")}:
            conn.execute(f"ALTER TABLE {tabla} ADD COLUMN cliente_id TEXT")
        conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS idx_{tabla}_cliente ON {tabla}(usuario, cliente_id) "
                     "WHERE cliente_id IS NOT NULL")
        # 2026-12-03 (docs/CHATS.md, parte 3): a qué mensaje responde, si viene reenviado y su tarjeta (JSON).
        existentes_msj = {fila["name"] for fila in conn.execute(f"PRAGMA table_info({tabla})")}
        for nombre, definicion in (("responde_a", "INTEGER"), ("reenviado", "INTEGER NOT NULL DEFAULT 0"), ("tarjeta", "TEXT")):
            if nombre not in existentes_msj:
                conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {definicion}")
    # Un adjunto reenviado usa el archivo del original (que nunca se borra): no se copia en disco.
    if "archivo" not in {fila["name"] for fila in conn.execute("PRAGMA table_info(chat_adjuntos)")}:
        conn.execute("ALTER TABLE chat_adjuntos ADD COLUMN archivo TEXT")

    # 2026-12-04 (docs/OT_GARANTIAS.md): a quiénes mencionó quien pidió la OT (JSON), para avisarles.
    # 2026-12-04: el estado que tiene en Garantías (Abierto, Proceso, Terminado, Cerrado, Anulado) y cuándo se leyó.
    existentes_ot = {fila["name"] for fila in conn.execute("PRAGMA table_info(ot_packing)")}
    for nombre in ("mencionados_json", "estado_garantias", "estado_leido_at"):
        if nombre not in existentes_ot:
            conn.execute(f"ALTER TABLE ot_packing ADD COLUMN {nombre} TEXT")
    # Una OT por modelo y packing, salvo las que no se crearon (FALLIDA) o que Garantías anuló: tras una
    # anulada se puede pedir otra. Reemplaza al índice anterior, que solo dejaba fuera las FALLIDA.
    conn.execute("DROP INDEX IF EXISTS ux_ot_packing_vigente")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_ot_packing_vigente2 ON ot_packing(packing_id, modelo) "
                 "WHERE estado != 'FALLIDA' AND COALESCE(estado_garantias, '') != 'Anulado'")

    # 2026-12-02 (chat nuevo, docs/CHATS.md): cómo ve cada persona cada chat. NULL = como viene.
    existentes_chat = {fila["name"] for fila in conn.execute("PRAGMA table_info(chat_ajustes)")}
    for nombre, definicion in (("nombre", "TEXT"), ("color", "TEXT"), ("fondo", "TEXT"), ("letra", "TEXT"),
                               ("fijado", "INTEGER NOT NULL DEFAULT 0")):
        if nombre not in existentes_chat:
            conn.execute(f"ALTER TABLE chat_ajustes ADD COLUMN {nombre} {definicion}")

    # 2026-10-06 (Fase 3, usuario EVENTURA): contraseña TEMPORAL que obliga a
    # cambiarla antes de usar el sistema (ver deps.require_authenticated_user).
    existentes_users = {fila["name"] for fila in conn.execute("PRAGMA table_info(users)")}
    if "debe_cambiar_password" not in existentes_users:
        conn.execute("ALTER TABLE users ADD COLUMN debe_cambiar_password INTEGER NOT NULL DEFAULT 0")

    # 2026-10-06 (Fase 4, casos): notificaciones con DESTINATARIO (menciones y
    # "te toca"). NULL = la notificación global de administración de siempre.
    existentes_notif = {fila["name"] for fila in conn.execute("PRAGMA table_info(notifications)")}
    if "destinatario" not in existentes_notif:
        conn.execute("ALTER TABLE notifications ADD COLUMN destinatario TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_notifications_destinatario ON notifications(destinatario, leido_at)")


#: Espera normal ante un candado de escritura (ver `connect`).
_BUSY_TIMEOUT_MS = 60000
#: Espera máxima de una escritura "de cortesía" (ver `escribir_sin_esperar`).
_ESPERA_CORTESIA_MS = 50


def escribir_sin_esperar(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> bool:
    """Escritura de mejor esfuerzo para datos que NO deciden nada (la hora de
    último acceso de una sesión o de un dispositivo). Fase 2 de rendimiento,
    docs/RENDIMIENTO_FASE2.md.

    Medido: con `busy_timeout` de 60 s, una escritura así esperaba detrás de
    cualquier transacción larga -- el guardado seguro mantiene una abierta
    durante todo su recorrido --, y como CADA petición autenticada hacía una,
    un guardado frenaba a todos los usuarios a la vez (2,8 s de espera en una
    petición mínima con una escritura de 3 s abierta). Aquí se espera como
    mucho 50 ms; si la base está ocupada, se omite esta vez y se reintenta en
    la próxima petición. Confirma de inmediato (commit) para no dejar el
    candado de escritura tomado. Solo debe llamarse SIN otras escrituras
    pendientes en `conn` (si la base está ocupada se hace rollback). Devuelve
    True si escribió; un error que no sea "base ocupada" se propaga."""
    conn.execute(f"PRAGMA busy_timeout = {_ESPERA_CORTESIA_MS}")
    try:
        conn.execute(sql, params)
        conn.commit()
        return True
    except sqlite3.OperationalError as exc:
        conn.rollback()
        if "locked" not in str(exc) and "busy" not in str(exc):
            raise
        return False
    finally:
        conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")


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


def get_latest_maintenance_marker(conn: sqlite3.Connection, source_path: str) -> Optional[sqlite3.Row]:
    """Fase 2026-08-24: última marca de MANTENIMIENTO para `source_path`
    (`MAINTENANCE_LOCK` o `MAINTENANCE_RELEASED`), ignorando cualquier otro
    estado. Mismo patrón y mismas razones que
    `get_latest_reconciliation_marker` -- ver su docstring para el defecto que
    obliga a filtrar SOLO los dos estados del par, en vez de mirar "la última
    operación de cualquier tipo".

    Es una consulta SEPARADA a propósito: un `RECONCILED` no debe levantar un
    bloqueo de mantenimiento ni al revés. Son dos candados independientes
    sobre la misma ruta, y basta con que uno esté echado para no aceptar
    commits nuevos."""
    return conn.execute(
        "SELECT * FROM operations WHERE source_path = ? AND estado IN "
        "('MAINTENANCE_LOCK', 'MAINTENANCE_RELEASED') ORDER BY inicio DESC LIMIT 1",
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


# --------------------------------------------------------------------------
# Exportaciones XLSX (fase 2026-08-25)
# --------------------------------------------------------------------------

def insert_export(conn: sqlite3.Connection, **fields: Any) -> None:
    columnas = ", ".join(fields)
    marcas = ", ".join("?" for _ in fields)
    conn.execute(f"INSERT INTO exports ({columnas}) VALUES ({marcas})", tuple(fields.values()))


def insert_export_rows(conn: sqlite3.Connection, export_id: str, filas: list[dict]) -> None:
    """Una sola transaccion para las hasta 500 filas: si algo falla, no queda
    una exportacion registrada a medias."""
    conn.executemany(
        "INSERT INTO export_rows (export_id, posicion, modelo, sku, excel_row, n_orden, "
        "row_fingerprint, valores_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (export_id, f["posicion"], f["modelo"], f["sku"], f["excel_row"],
             f.get("n_orden"), f["row_fingerprint"], f["valores_json"])
            for f in filas
        ],
    )


def get_export(conn: sqlite3.Connection, export_id: str) -> Optional[sqlite3.Row]:
    cur = conn.execute("SELECT * FROM exports WHERE export_id = ?", (export_id,))
    return cur.fetchone()


def get_export_rows(conn: sqlite3.Connection, export_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(
        "SELECT * FROM export_rows WHERE export_id = ? ORDER BY posicion", (export_id,)
    ))


def list_exports(conn: sqlite3.Connection, *, usuario: Optional[str] = None, limite: int = 50) -> list[sqlite3.Row]:
    if usuario:
        return list(conn.execute(
            "SELECT * FROM exports WHERE usuario = ? ORDER BY created_at DESC LIMIT ?", (usuario, limite)
        ))
    return list(conn.execute("SELECT * FROM exports ORDER BY created_at DESC LIMIT ?", (limite,)))


def marcar_exports_caducadas(conn: sqlite3.Connection, ahora_iso: str) -> int:
    """Pasa a EXPIRED las que vencieron. NO borra: el rastro sigue auditable.
    Idempotente -- solo toca las que siguen en CREATED."""
    cur = conn.execute(
        "UPDATE exports SET estado = 'EXPIRED' WHERE estado = 'CREATED' AND expires_at < ?", (ahora_iso,)
    )
    return cur.rowcount


def marcar_export_reimportada(conn: sqlite3.Connection, export_id: str, ahora_iso: str, *, parcial: bool = False) -> None:
    conn.execute(
        "UPDATE exports SET estado = ?, reimported_at = ? WHERE export_id = ?",
        ("PARTIALLY_USED" if parcial else "REIMPORTED", ahora_iso, export_id),
    )


def cadena_de_reemplazos(
    conn: sqlite3.Connection, source_path: str, hash_desde: str
) -> tuple[list[sqlite3.Row], bool]:
    """Operaciones que reemplazaron el archivo DESPUES del estado `hash_desde`.

    Reconstruye la procedencia encadenando `source_hash_before` con el
    `source_hash_after` de la anterior, que es la unica forma fiable de
    responder "quien movio el archivo desde que exporte": el hash global cambia
    con cada guardado normal y por si solo no dice nada.

    Devuelve `(operaciones, reconstruida)`. `reconstruida=False` significa que
    `hash_desde` no aparece en la cadena -- el estado se alcanzo por una via que
    el historial no registra, y hay que decirlo en vez de mostrar una lista
    vacia como si nada hubiera pasado.
    """
    filas = conn.execute(
        "SELECT * FROM operations WHERE source_path = ? AND replacement_performed = 1 "
        "AND source_hash_after IS NOT NULL ORDER BY inicio ASC",
        (source_path,),
    ).fetchall()
    for indice, fila in enumerate(filas):
        if fila["source_hash_before"] == hash_desde:
            return filas[indice:], True
    # El hash pedido es el resultado de la ultima operacion: nada cambio despues.
    if filas and filas[-1]["source_hash_after"] == hash_desde:
        return [], True
    return [], not filas


#: Etiquetas de procedencia de un tramo de la cadena de hashes.
#: `OPERACION_GTG_BIDATA` es un reemplazo REGISTRADO por el pipeline seguro.
#: `CAMBIO_EXTERNO_NO_REGISTRADO` es un tramo que el historial no explica: el
#: archivo se guardo fuera de GTG.BIDATA (tipicamente a mano en Excel). No es un
#: error ni una operacion COMPLETED, y no debe presentarse como tal.
PROCEDENCIA_OPERACION = "OPERACION_GTG_BIDATA"
PROCEDENCIA_EXTERNA = "CAMBIO_EXTERNO_NO_REGISTRADO"


def procedencia_del_archivo(
    conn: sqlite3.Connection, source_path: str, hash_actual: str, *, desde_hash: Optional[str] = None
) -> list[dict]:
    """Segmenta la historia del archivo en tramos ETIQUETADOS, en orden cronologico.

    Cada reemplazo registrado declara `source_hash_before` y `source_hash_after`.
    Si el `after` de uno no es el `before` del siguiente, entre los dos hubo un
    guardado que GTG.BIDATA no hizo: eso es un tramo externo, y decirlo es lo
    unico honesto. Lo mismo si el ultimo `after` no coincide con el hash actual.

    `desde_hash` acota el resultado a partir de un estado conocido (por ejemplo
    el que documenta un informe anterior), para no arrastrar la historia entera.

    NO decide si el archivo esta bien o mal: describe como llego a donde esta.
    """
    filas = conn.execute(
        "SELECT operation_id, usuario, modo, inicio, fin, estado, source_hash_before, "
        "source_hash_after, celdas_modificadas, celdas_borradas, backup_path "
        "FROM operations WHERE source_path = ? AND replacement_performed = 1 "
        "AND source_hash_after IS NOT NULL ORDER BY inicio ASC",
        (source_path,),
    ).fetchall()

    if desde_hash:
        for indice, fila in enumerate(filas):
            if fila["source_hash_before"] == desde_hash or fila["source_hash_after"] == desde_hash:
                filas = filas[indice:] if fila["source_hash_before"] == desde_hash else filas[indice + 1:]
                break

    segmentos: list[dict] = []
    anterior: Optional[str] = desde_hash
    for fila in filas:
        if anterior is not None and fila["source_hash_before"] != anterior:
            segmentos.append({
                "tipo": PROCEDENCIA_EXTERNA,
                "desde_hash": anterior,
                "hasta_hash": fila["source_hash_before"],
                "operation_id": None,
                "usuario": None,
                "detalle": (
                    "El archivo se guardo fuera de GTG.BIDATA. No hay operacion que lo explique y "
                    "no es un guardado del pipeline seguro."
                ),
            })
        segmentos.append({
            "tipo": PROCEDENCIA_OPERACION,
            "desde_hash": fila["source_hash_before"],
            "hasta_hash": fila["source_hash_after"],
            "operation_id": fila["operation_id"],
            "usuario": fila["usuario"],
            "modo": fila["modo"],
            "estado": fila["estado"],
            "fin": fila["fin"],
            "celdas_modificadas": fila["celdas_modificadas"],
            "celdas_borradas": fila["celdas_borradas"],
            "respaldo_disponible": bool(fila["backup_path"]),
            "detalle": None,
        })
        anterior = fila["source_hash_after"]

    if anterior is not None and anterior != hash_actual:
        segmentos.append({
            "tipo": PROCEDENCIA_EXTERNA,
            "desde_hash": anterior,
            "hasta_hash": hash_actual,
            "operation_id": None,
            "usuario": None,
            "detalle": (
                "El archivo cambio DESPUES del ultimo guardado registrado. Se guardo fuera de "
                "GTG.BIDATA."
            ),
        })
    return segmentos


# --------------------------------------------------------------------------
# ACTUALIZAR DATA: plan inmutable
# --------------------------------------------------------------------------

def insert_update_data_plan(conn: sqlite3.Connection, detalle: list[dict], /, **fields: Any) -> None:
    """Guarda el plan y sus celdas en UNA transaccion.

    `detalle` es posicional-only a proposito: el propio plan tiene una clave
    `celdas` (el contador), y con un parametro homonimo `**fields` chocaba con
    ella.

    Las dos cosas van juntas a proposito: un plan sin sus celdas seria un plan
    vacio con aspecto de plan valido, y ese es justo el objeto que no puede
    existir.
    """
    columnas = ", ".join(fields)
    marcas = ", ".join("?" for _ in fields)
    conn.execute(f"INSERT INTO update_data_plans ({columnas}) VALUES ({marcas})", tuple(fields.values()))
    conn.executemany(
        "INSERT INTO update_data_plan_cells (plan_id, clave, modelo, sku, excel_row, campo, "
        "valor_actual, valor_propuesto, clasificacion, politica_vacio, incluida, motivo_exclusion) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (fields["plan_id"], c["clave"], c["modelo"], c.get("sku"), c["excel_row"], c["campo"],
             c.get("valor_actual"), c.get("valor_propuesto"), c["clasificacion"], c["politica_vacio"],
             1 if c.get("incluida", True) else 0, c.get("motivo_exclusion"))
            for c in detalle
        ],
    )


def get_update_data_plan(conn: sqlite3.Connection, plan_id: str) -> Optional[sqlite3.Row]:
    cur = conn.execute("SELECT * FROM update_data_plans WHERE plan_id = ?", (plan_id,))
    return cur.fetchone()


def get_update_data_plan_cells(
    conn: sqlite3.Connection, plan_id: str, *, solo_incluidas: bool = False
) -> list[sqlite3.Row]:
    sql = "SELECT * FROM update_data_plan_cells WHERE plan_id = ?"
    if solo_incluidas:
        sql += " AND incluida = 1"
    return list(conn.execute(sql + " ORDER BY excel_row, campo", (plan_id,)))


# --------------------------------------------------------------------------
# ACTUALIZAR DATA: dry-run aislado por modo
# --------------------------------------------------------------------------

def insert_update_data_dryrun(conn: sqlite3.Connection, /, **fields: Any) -> None:
    columnas = ", ".join(fields)
    marcas = ", ".join("?" for _ in fields)
    conn.execute(f"INSERT INTO update_data_dryruns ({columnas}) VALUES ({marcas})", tuple(fields.values()))


def get_update_data_dryrun(conn: sqlite3.Connection, operation_id: str) -> Optional[sqlite3.Row]:
    cur = conn.execute("SELECT * FROM update_data_dryruns WHERE operation_id = ?", (operation_id,))
    return cur.fetchone()


def list_update_data_dryruns(conn: sqlite3.Connection, plan_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(
        "SELECT * FROM update_data_dryruns WHERE plan_id = ? ORDER BY creado_at ASC", (plan_id,)
    ))


# --------------------------------------------------------------------------
# Procesamiento de fondo de imágenes (fase 2026-08-29)
# --------------------------------------------------------------------------

def insert_image_background_derivative(conn: sqlite3.Connection, /, **fields: Any) -> int:
    columnas = ", ".join(fields)
    marcas = ", ".join("?" for _ in fields)
    cur = conn.execute(
        f"INSERT INTO image_background_derivatives ({columnas}) VALUES ({marcas})", tuple(fields.values())
    )
    return int(cur.lastrowid)


def get_latest_image_background_derivative(conn: sqlite3.Connection, sku: str) -> Optional[sqlite3.Row]:
    """La fila MÁS RECIENTE para este SKU (id más alto) -- nunca se
    actualiza `hash_original` de una fila existente, así que "la última"
    siempre es la vigente."""
    cur = conn.execute(
        "SELECT * FROM image_background_derivatives WHERE sku = ? ORDER BY id DESC LIMIT 1", (sku,)
    )
    return cur.fetchone()


def get_image_background_derivative(conn: sqlite3.Connection, derivative_id: int) -> Optional[sqlite3.Row]:
    cur = conn.execute("SELECT * FROM image_background_derivatives WHERE id = ?", (derivative_id,))
    return cur.fetchone()


def update_image_background_decision(
    conn: sqlite3.Connection, derivative_id: int, *, estado_revision: str, revisado_por: str, revisado_at: str
) -> None:
    conn.execute(
        "UPDATE image_background_derivatives SET estado_revision = ?, revisado_por = ?, revisado_at = ? "
        "WHERE id = ?",
        (estado_revision, revisado_por, revisado_at, derivative_id),
    )


# --------------------------------------------------------------------------
# Ficha técnica TOGroup + Copilot (fase 2026-09-02)
# --------------------------------------------------------------------------

def create_togroup_batch(conn: sqlite3.Connection, /, **fields: Any) -> None:
    columnas = ", ".join(fields)
    marcas = ", ".join("?" for _ in fields)
    conn.execute(f"INSERT INTO togroup_batches ({columnas}) VALUES ({marcas})", tuple(fields.values()))


def update_togroup_batch(conn: sqlite3.Connection, batch_id: str, **fields: Any) -> None:
    if not fields:
        return
    set_clause = ", ".join(f"{k} = :{k}" for k in fields)
    fields["batch_id"] = batch_id
    conn.execute(f"UPDATE togroup_batches SET {set_clause} WHERE batch_id = :batch_id", fields)


def get_togroup_batch(conn: sqlite3.Connection, batch_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM togroup_batches WHERE batch_id = ?", (batch_id,)).fetchone()


def batch_en_curso_existe(conn: sqlite3.Connection) -> bool:
    """Un solo lote puede estar en `RESOLVIENDO`/`SCRAPEANDO` a la vez en toda
    la app -- un solo Chrome de TOGroup posible en esta PC."""
    fila = conn.execute(
        "SELECT 1 FROM togroup_batches WHERE estado IN ('RESOLVIENDO', 'SCRAPEANDO') LIMIT 1"
    ).fetchone()
    return fila is not None


def insert_togroup_batch_items(conn: sqlite3.Connection, batch_id: str, items: list[dict]) -> None:
    conn.executemany(
        "INSERT INTO togroup_batch_items (batch_id, codigo_ingresado, modelo_resuelto, estado, "
        "observacion_resolucion, actualizado_at) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (batch_id, it["codigo_ingresado"], it.get("modelo_resuelto"), it["estado"],
             it.get("observacion_resolucion"), it["actualizado_at"])
            for it in items
        ],
    )


def update_togroup_batch_item(
    conn: sqlite3.Connection, batch_id: str, codigo_ingresado: str, **fields: Any
) -> None:
    if not fields:
        return
    set_clause = ", ".join(f"{k} = :{k}" for k in fields)
    fields["batch_id"] = batch_id
    fields["codigo_ingresado"] = codigo_ingresado
    conn.execute(
        f"UPDATE togroup_batch_items SET {set_clause} "
        "WHERE batch_id = :batch_id AND codigo_ingresado = :codigo_ingresado",
        fields,
    )


def list_togroup_batch_items(conn: sqlite3.Connection, batch_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(
        "SELECT * FROM togroup_batch_items WHERE batch_id = ? ORDER BY rowid ASC", (batch_id,)
    ))


def get_togroup_batch_item(conn: sqlite3.Connection, batch_id: str, codigo_ingresado: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM togroup_batch_items WHERE batch_id = ? AND codigo_ingresado = ?",
        (batch_id, codigo_ingresado),
    ).fetchone()


#: Una ficha de otras marcas nunca pasó por el scraper (2026-12-03): sus fuentes y su
#: medida no valen para reusar ni cuentan como "ya scrapeado".
_SIN_OTRAS_MARCAS = "batch_id NOT IN (SELECT batch_id FROM togroup_batches WHERE modo = 'otras_marcas')"


def list_togroup_items_scrapeados_por_modelo(conn: sqlite3.Connection, modelo: str) -> list[sqlite3.Row]:
    """Ocurrencias, en cualquier lote y estado, de un modelo que ya pasó por el
    scraper de TOGroup (tiene `medida`, que solo escribe `_finalizar_scraping`),
    la MÁS RECIENTE primero. Base de `armar_lote_desde_packing`: de la primera
    salen medida/peso; de la más reciente con especificaciones, el respaldo."""
    return list(conn.execute(
        "SELECT * FROM togroup_batch_items WHERE UPPER(modelo_resuelto) = UPPER(?) "
        f"AND medida IS NOT NULL AND {_SIN_OTRAS_MARCAS} ORDER BY rowid DESC",
        (modelo,),
    ))


def list_togroup_items_con_fuentes(conn: sqlite3.Connection, *, limite: int = 200) -> list[sqlite3.Row]:
    """Ítems de CUALQUIER lote que ya tienen `fuentes_json` guardado (fase
    2B.3) -- catálogo para reutilizar sin volver a scrapear TOGroup. Más
    reciente primero (`rowid DESC`); `togroup_pipeline_service.
    listar_items_con_fuentes` deduplica por modelo quedándose con el
    primero que encuentra."""
    return list(conn.execute(
        f"SELECT * FROM togroup_batch_items WHERE fuentes_json IS NOT NULL AND {_SIN_OTRAS_MARCAS} "
        "ORDER BY rowid DESC LIMIT ?",
        (limite,),
    ))


def list_togroup_batches_activos(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Lotes en una etapa que implica un hilo/worker corriendo de verdad
    (`RESOLVIENDO`/`SCRAPEANDO`) -- la base de la recuperación de huérfanos
    (corte 1.1). `ESPERANDO_COPILOT` NO cuenta como activo acá: es un estado
    del LOTE que persiste mientras sus items pasan, cada uno por su cuenta,
    por la etapa Copilot (fase 2B) -- ver `list_togroup_items_copilot_activos`
    para la recuperación de huérfanos de ESA etapa, que es por ITEM, no por lote."""
    return list(conn.execute(
        "SELECT * FROM togroup_batches WHERE estado IN ('RESOLVIENDO', 'SCRAPEANDO')"
    ))


def get_ultimo_togroup_batch(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    """El lote más reciente por `creado_at`, para que la pestaña abierta en
    frío (sin `?batch=` en la URL) adopte el último lote sin que el usuario
    tenga que buscarlo."""
    return conn.execute(
        "SELECT * FROM togroup_batches WHERE modo <> 'otras_marcas' ORDER BY creado_at DESC LIMIT 1"
    ).fetchone()


# --------------------------------------------------------------------------
# Bridge Selenium de Copilot (fase 2B)
# --------------------------------------------------------------------------

def item_copilot_activo_existe(conn: sqlite3.Connection) -> bool:
    """Un solo item en ENVIANDO_COPILOT/PROCESANDO_COPILOT a la vez en TODA
    la app, sin importar el lote -- un solo navegador Copilot posible."""
    fila = conn.execute(
        "SELECT 1 FROM togroup_batch_items WHERE estado IN ('ENVIANDO_COPILOT', 'PROCESANDO_COPILOT') LIMIT 1"
    ).fetchone()
    return fila is not None


def get_togroup_item_copilot_activo(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM togroup_batch_items WHERE estado IN ('ENVIANDO_COPILOT', 'PROCESANDO_COPILOT') LIMIT 1"
    ).fetchone()


def list_togroup_items_copilot_activos(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Items que un reinicio del backend deja a medio camino en la etapa
    Copilot -- nunca se sabe con certeza si el mensaje llegó a enviarse, así
    que se recuperan a ERROR_REQUIERE_REVISION (nunca INTERRUMPIDO, que
    sugeriría que es seguro reintentar solo) al arrancar (ver
    `copilot_bridge_service.recuperar_copilot_interrumpidos`)."""
    return list(conn.execute(
        "SELECT * FROM togroup_batch_items WHERE estado IN ('ENVIANDO_COPILOT', 'PROCESANDO_COPILOT')"
    ))


def insert_togroup_item_audit(
    conn: sqlite3.Connection, *, batch_id: str, codigo_ingresado: str, modelo: str,
    pregunta: str, preguntado_en: str,
) -> int:
    cur = conn.execute(
        "INSERT INTO togroup_item_audits "
        "(batch_id, codigo_ingresado, modelo, pregunta, preguntado_en, estado) "
        "VALUES (?, ?, ?, ?, ?, 'PENDIENTE')",
        (batch_id, codigo_ingresado, modelo, pregunta, preguntado_en),
    )
    return int(cur.lastrowid)


def get_togroup_item_audit_pendiente(
    conn: sqlite3.Connection, batch_id: str, codigo_ingresado: str,
) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM togroup_item_audits WHERE batch_id = ? AND codigo_ingresado = ? "
        "AND estado = 'PENDIENTE' ORDER BY id DESC LIMIT 1",
        (batch_id, codigo_ingresado),
    ).fetchone()


def responder_togroup_item_audit(
    conn: sqlite3.Connection, audit_id: int, *, respuesta: str, respondido_en: str,
) -> None:
    conn.execute(
        "UPDATE togroup_item_audits SET respuesta = ?, respondido_en = ?, estado = 'RESPONDIDA' WHERE id = ?",
        (respuesta, respondido_en, audit_id),
    )


def list_togroup_item_audits(conn: sqlite3.Connection, batch_id: str, codigo_ingresado: str) -> list[sqlite3.Row]:
    return list(conn.execute(
        "SELECT * FROM togroup_item_audits WHERE batch_id = ? AND codigo_ingresado = ? ORDER BY id ASC",
        (batch_id, codigo_ingresado),
    ))


# --------------------------------------------------------------------------
# Coordinador de cola no bloqueante (fase 2B.1)
# --------------------------------------------------------------------------

def get_togroup_item_lista_para_reanudar(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    """El item `LISTA_PARA_REANUDAR` más antiguo de CUALQUIER lote activo --
    prioridad 1 del coordinador. `copilot_queue_enabled` es redundante en la
    práctica para este estado (solo se llega a él desde
    `enviar_respuesta_auditoria`, que lo enciende), pero se exige igual para
    que el criterio de selección sea uniforme y auditable."""
    return conn.execute(
        "SELECT i.* FROM togroup_batch_items i JOIN togroup_batches b ON b.batch_id = i.batch_id "
        "WHERE i.estado = 'LISTA_PARA_REANUDAR' AND i.copilot_queue_enabled = 1 "
        "AND b.estado NOT IN ('CANCELADO', 'INTERRUMPIDO') "
        "ORDER BY i.copilot_queued_at ASC, i.rowid ASC LIMIT 1"
    ).fetchone()


def get_togroup_item_esperando_copilot_mas_antiguo(
    conn: sqlite3.Connection, *, prompt_version_autorizada: str,
) -> Optional[sqlite3.Row]:
    """El item `ESPERANDO_COPILOT` más antiguo elegible -- prioridad 2 del
    coordinador. Exige simultáneamente: habilitación explícita
    (`copilot_queue_enabled=1`, nunca encendida por una migración ni por
    llegar a este estado por sí solo -- ver `_TOGROUP_BATCH_ITEMS_NUEVAS_COLUMNAS`),
    prompt preparado con la versión autorizada, fuentes válidas
    (`fuentes_json` no nulo), ausencia de ejecución incierta previa
    (`copilot_intentos = 0` y `copilot_execution_token IS NULL` -- el único
    intento real que existiría ya movería el item fuera de ESPERANDO_COPILOT,
    ver `copilot_bridge_service`), y lote no cancelado ni interrumpido."""
    return conn.execute(
        "SELECT i.* FROM togroup_batch_items i JOIN togroup_batches b ON b.batch_id = i.batch_id "
        "WHERE i.estado = 'ESPERANDO_COPILOT' AND i.copilot_queue_enabled = 1 "
        "AND i.prompt_preparado = 1 AND i.prompt_version = ? AND i.fuentes_json IS NOT NULL "
        "AND i.copilot_intentos = 0 AND i.copilot_execution_token IS NULL "
        "AND b.estado NOT IN ('CANCELADO', 'INTERRUMPIDO') "
        "ORDER BY i.copilot_queued_at ASC, i.rowid ASC LIMIT 1",
        (prompt_version_autorizada,),
    ).fetchone()


def contar_togroup_items_en_cola(conn: sqlite3.Connection, *, prompt_version_autorizada: str) -> dict[str, int]:
    """Conteos de solo lectura para `GET /status` -- mismos filtros que
    `get_togroup_item_lista_para_reanudar`/
    `get_togroup_item_esperando_copilot_mas_antiguo`, nunca toca nada."""
    lista_para_reanudar = conn.execute(
        "SELECT COUNT(*) FROM togroup_batch_items i JOIN togroup_batches b ON b.batch_id = i.batch_id "
        "WHERE i.estado = 'LISTA_PARA_REANUDAR' AND i.copilot_queue_enabled = 1 "
        "AND b.estado NOT IN ('CANCELADO', 'INTERRUMPIDO')"
    ).fetchone()[0]
    esperando_copilot = conn.execute(
        "SELECT COUNT(*) FROM togroup_batch_items i JOIN togroup_batches b ON b.batch_id = i.batch_id "
        "WHERE i.estado = 'ESPERANDO_COPILOT' AND i.copilot_queue_enabled = 1 "
        "AND i.prompt_preparado = 1 AND i.prompt_version = ? AND i.fuentes_json IS NOT NULL "
        "AND i.copilot_intentos = 0 AND i.copilot_execution_token IS NULL "
        "AND b.estado NOT IN ('CANCELADO', 'INTERRUMPIDO')",
        (prompt_version_autorizada,),
    ).fetchone()[0]
    return {"lista_para_reanudar": int(lista_para_reanudar), "esperando_copilot": int(esperando_copilot)}


def desencolar_togroup_items_esperando_copilot(conn: sqlite3.Connection, *, ahora: str) -> int:
    """Pedido 2026-10-28 ("Vaciar cola"): saca de la cola del coordinador
    todos los items ESPERANDO_COPILOT encolados. Un solo UPDATE: un item que
    el coordinador ya tomó dejó de estar en ESPERANDO_COPILOT y no se toca.
    Nunca cambia `estado`, prompt ni fuentes -- se pueden volver a encolar."""
    return conn.execute(
        "UPDATE togroup_batch_items SET copilot_queue_enabled = 0, copilot_queued_at = NULL, actualizado_at = ? "
        "WHERE estado = 'ESPERANDO_COPILOT' AND copilot_queue_enabled = 1",
        (ahora,),
    ).rowcount


def insert_togroup_reprocess_log(
    conn: sqlite3.Connection, *, batch_id: str, codigo_ingresado: str, usuario: str,
    ejecutado_en: str, resultado_tipo: str, resultado_resumen: Optional[str],
) -> int:
    cur = conn.execute(
        "INSERT INTO togroup_reprocess_log "
        "(batch_id, codigo_ingresado, usuario, ejecutado_en, resultado_tipo, resultado_resumen) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (batch_id, codigo_ingresado, usuario, ejecutado_en, resultado_tipo, resultado_resumen),
    )
    return int(cur.lastrowid)


def list_togroup_reprocess_log(conn: sqlite3.Connection, batch_id: str, codigo_ingresado: str) -> list[sqlite3.Row]:
    return list(conn.execute(
        "SELECT * FROM togroup_reprocess_log WHERE batch_id = ? AND codigo_ingresado = ? ORDER BY id ASC",
        (batch_id, codigo_ingresado),
    ))


def _tabla_plantilla(repuestos: bool, otras_marcas: bool = False) -> str:
    if otras_marcas:
        return "togroup_prompt_otras_marcas_template"
    return "togroup_prompt_repuestos_template" if repuestos else "togroup_prompt_custom_template"


def get_togroup_prompt_custom_template(
    conn: sqlite3.Connection, *, repuestos: bool = False, otras_marcas: bool = False,
) -> Optional[sqlite3.Row]:
    return conn.execute(f"SELECT * FROM {_tabla_plantilla(repuestos, otras_marcas)} WHERE id = 1").fetchone()


def set_togroup_prompt_custom_template(
    conn: sqlite3.Connection, *, texto: str, usuario: str, ahora: str, repuestos: bool = False,
    otras_marcas: bool = False,
) -> None:
    conn.execute(
        f"INSERT INTO {_tabla_plantilla(repuestos, otras_marcas)} (id, texto, actualizado_at, actualizado_por) "
        "VALUES (1, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET "
        "texto = excluded.texto, actualizado_at = excluded.actualizado_at, actualizado_por = excluded.actualizado_por",
        (texto, ahora, usuario),
    )


def get_ficha_otras_marcas(conn: sqlite3.Connection, packing_id: str, modelo: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM fichas_otras_marcas WHERE packing_id = ? AND modelo = ?", (packing_id, modelo),
    ).fetchone()


def guardar_ficha_otras_marcas(
    conn: sqlite3.Connection, packing_id: str, modelo: str, *, usuario: str, ahora: str, **campos: Any,
) -> None:
    """Crea la fila o cambia SOLO los campos dados (columnas fijas del servicio, nunca del cliente)."""
    campos = {**campos, "actualizado_por": usuario, "actualizado_at": ahora}
    columnas = ", ".join(("packing_id", "modelo", *campos))
    marcas = ", ".join("?" for _ in range(len(campos) + 2))
    cambios = ", ".join(f"{c} = excluded.{c}" for c in campos)
    conn.execute(
        f"INSERT INTO fichas_otras_marcas ({columnas}) VALUES ({marcas}) "
        f"ON CONFLICT(packing_id, modelo) DO UPDATE SET {cambios}",
        (packing_id, modelo, *campos.values()),
    )


def get_togroup_pipeline_dir_override(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM togroup_pipeline_dir_override WHERE id = 1").fetchone()


def set_togroup_pipeline_dir_override(conn: sqlite3.Connection, *, ruta: str, usuario: str, ahora: str) -> None:
    conn.execute(
        "INSERT INTO togroup_pipeline_dir_override (id, ruta, actualizado_at, actualizado_por) "
        "VALUES (1, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET "
        "ruta = excluded.ruta, actualizado_at = excluded.actualizado_at, actualizado_por = excluded.actualizado_por",
        (ruta, ahora, usuario),
    )


def get_ia_cerebro(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ia_cerebro WHERE id = 1").fetchone()


def set_ia_cerebro(conn: sqlite3.Connection, *, cerebro: str, usuario: str, ahora: str) -> None:
    conn.execute(
        "INSERT INTO ia_cerebro (id, cerebro, actualizado_at, actualizado_por) VALUES (1, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET cerebro = excluded.cerebro, "
        "actualizado_at = excluded.actualizado_at, actualizado_por = excluded.actualizado_por",
        (cerebro, ahora, usuario),
    )


def get_ia_gemini_modelo(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ia_gemini_modelo WHERE id = 1").fetchone()


def set_ia_gemini_modelo(conn: sqlite3.Connection, *, modelo: str, usuario: str, ahora: str) -> None:
    conn.execute(
        "INSERT INTO ia_gemini_modelo (id, modelo, actualizado_at, actualizado_por) VALUES (1, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET modelo = excluded.modelo, "
        "actualizado_at = excluded.actualizado_at, actualizado_por = excluded.actualizado_por",
        (modelo, ahora, usuario),
    )


def get_ia_mascota_modelo(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ia_mascota_modelo WHERE id = 1").fetchone()


def set_ia_mascota_modelo(conn: sqlite3.Connection, *, modelo: str, usuario: str, ahora: str) -> None:
    conn.execute(
        "INSERT INTO ia_mascota_modelo (id, modelo, actualizado_at, actualizado_por) VALUES (1, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET modelo = excluded.modelo, "
        "actualizado_at = excluded.actualizado_at, actualizado_por = excluded.actualizado_por",
        (modelo, ahora, usuario),
    )


def get_togroup_vista(conn: sqlite3.Connection, usuario: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM togroup_vista WHERE usuario = ?", (usuario,)).fetchone()


def set_togroup_vista(conn: sqlite3.Connection, *, usuario: str, estado_json: str, ahora: str) -> int:
    conn.execute(
        "INSERT INTO togroup_vista (usuario, estado_json, version, actualizado_at) VALUES (?, ?, 1, ?) "
        "ON CONFLICT(usuario) DO UPDATE SET estado_json = excluded.estado_json, "
        "version = togroup_vista.version + 1, actualizado_at = excluded.actualizado_at",
        (usuario, estado_json, ahora),
    )
    return get_togroup_vista(conn, usuario)["version"]


def get_bigdata_captura_lock(conn: sqlite3.Connection, modelo: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM bigdata_captura_locks WHERE modelo = ?", (modelo,)).fetchone()


def tomar_bigdata_captura_lock(
    conn: sqlite3.Connection, *, modelo: str, device_id: str, captura_ts: str, ahora: str,
) -> sqlite3.Row:
    """INSERT puro con `ON CONFLICT DO NOTHING` -- NUNCA pisa la fila de otro
    dispositivo. Un `SELECT` previo (ver `foto_fuentes_service.tomar_candado`)
    no basta para descartar la carrera: dos dispositivos pueden pasarlo a la
    vez (el SELECT no toma lock), así que quien decide de verdad es este
    INSERT -- con `DO UPDATE` el segundo en llegar pisaba al primero. El
    llamador SIEMPRE debe releer la fila devuelta y comparar `device_id`
    contra el suyo: esta función nunca decide sola si el candado es tuyo.
    El camino "forzar" no pasa por acá -- pasa por `liberar_bigdata_captura_lock`
    primero."""
    conn.execute(
        "INSERT INTO bigdata_captura_locks (modelo, device_id, captura_ts, tomado_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(modelo) DO NOTHING",
        (modelo, device_id, captura_ts, ahora),
    )
    return get_bigdata_captura_lock(conn, modelo)


def liberar_bigdata_captura_lock(conn: sqlite3.Connection, *, modelo: str) -> None:
    conn.execute("DELETE FROM bigdata_captura_locks WHERE modelo = ?", (modelo,))
