# Backend BD_MEJORADA — Etapas 2 a 9 + fase PWA + fase UX remota (API con autenticación real + guardado seguro deshabilitado por configuración)

> **Historia por etapas (agosto de 2026), no el estado de hoy.** Donde diga que la escritura real está
> deshabilitada, ya no es así. Estado actual: `../README.md`, `../CLAUDE.md` y
> `../docs/MANUAL_TECNICO_GTG_BIDATA.md`.

**Fase de mejora UX/rendimiento remoto (2026-08-06, no consume número de Etapa)** agregó `GET /api/dashboard/complete` (`app/api/routes/dashboard.py` + `dashboard_service.calcular_completo`): resumen + agrupaciones por marca/familia/subfamilia/línea de negocio en una sola respuesta, una sola pasada sobre `_iter_evaluated_products` (antes 5 llamadas independientes repetían ese cálculo, ~18.4s en total; ahora ~3.9s sin caché, ~9ms con la nueva caché de proceso invalidada por huella corta de origen XLSM+ZK). Los 5 endpoints anteriores (`/summary`, `/by-brand`, `/by-family`, `/by-subfamily`, `/by-business-line`) se conservan por compatibilidad; desde 2026-08-20 ya no calculan nada por su cuenta -- derivan del mismo resultado canonico cacheado que sirve `/complete` y estan marcados `deprecated=True`. Ver `../docs/DASHBOARD_REMOTE_OPTIMIZATION.md`. **20 pruebas nuevas** (`tests/test_dashboard_api.py` + ampliación de `tests/test_dashboard_service.py`). Ningún endpoint de escritura se tocó.

**Fase PWA / origen único (2026-08-05, no consume número de Etapa)** agregó `app/core/static_frontend.py` (sirve `frontend/dist` bajo el mismo origen que `/api/*`, fallback SPA para React Router, nunca intercepta `/api/*` ni sirve archivos fuera de `frontend/dist`), `app/core/security_headers.py` (CSP/nosniff/Referrer-Policy/Permissions-Policy/X-Frame-Options/Cache-Control en toda respuesta), y dos rutas públicas nuevas `GET /api/health/live`/`GET /api/health/ready` (sin sesión, sin hash ni ruta absoluta -- para un monitor externo futuro). Config nueva: `FRONTEND_DIST_DIR` (opcional, no bloquea el arranque si falta), `API_DOCS_ENABLED` (apaga `/docs`/`/redoc`/`/openapi.json` para una publicación futura). Ver `../docs/SINGLE_ORIGIN_ARCHITECTURE.md` y `../docs/PWA_SECURITY_MODEL.md`. **Ningún endpoint de escritura se agregó ni se habilitó** — `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` siguen en `false`.

**Etapa 9 (2026-08-05)** agregó `app/services/image_service.py`: resolución segura de la imagen de producto por SKU para la vista previa de ficha técnica (`GET /api/products/{sku}/image`, binario; `GET /api/products/{sku}/image/status`, metadato ENCONTRADA/NO_ENCONTRADA/VACIA/ILEGIBLE/AMBIGUA). Nunca indexa los repositorios completos en memoria (resolución directa `{sku}.png`/`.jpg`, confirmada como la única convención real por auditoría), nunca consulta `_backup_originales`, valida el SKU estrictamente (solo numérico) antes de tocar el sistema de archivos, y nunca revela rutas locales. Rutas configurables vía `PRODUCT_IMAGES_SAFARI_DIR`/`PRODUCT_IMAGES_AUTOPARTES_DIR` (`.env`, nunca en `.env.example`). 39 pruebas nuevas, **466 pruebas de backend en total, todas en verde**. Ver `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md`.

Backend FastAPI sobre `Información de datos técnicos.xlsm` (hoja `BD_PRODUCTOS`) y `ZK_ORDENAMIENTO.xlsx` (hoja `TOTAL_ZK`). **Ningún endpoint puede reemplazar el XLSM original en esta etapa** — el pipeline de guardado seguro (Etapa 5) existe y está probado, pero `WRITE_ENABLED=false`/`ALLOW_ORIGINAL_REPLACEMENT=false` por configuración; `POST /api/save/commit` siempre responde `503 WRITE_DISABLED`. Ver `docs/AUDITORIA_EXCEL.md` y `docs/REGLAS_NEGOCIO.md` en la raíz del proyecto para el contexto de negocio completo, `docs/SAFE_SAVE_PIPELINE.md` para el detalle del guardado seguro, y `docs/AUTHENTICATION.md` para la autenticación real de la Etapa 6.

**Etapa 7 (2026-08-05)** no agregó endpoints nuevos: extendió `scripts/create_admin.py` (raíz del proyecto) con subcomandos `create`/`reset-password`/`deactivate`/`activate`/`status` sobre `auth_service` (ver `docs/ADMIN_MANAGEMENT.md`), agregó scripts operativos de PowerShell (`scripts/start_development.ps1`, `stop_development.ps1`, `check_status.ps1`, `run_acceptance.ps1`, ver `docs/LOCAL_RUN_GUIDE.md`) y validó con un administrador de fixture (`qa_etapa7`, creado y eliminado en la misma sesión) el flujo real completo login→dashboard→búsqueda→edición→auditoría previa→dry-run→historial, contra el backend real levantado en `127.0.0.1:8000`. **422 pruebas automatizadas totales** (409 de Etapas 2-6 + 13 nuevas de Etapa 7: CLI de administrador + guardias de `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`), todas en verde. Ver `docs/ETAPA7_ACCEPTANCE_REPORT.md` para el reporte de aceptación completo.

**Etapa 6 (2026-08-04)** agregó autenticación real (`app/services/auth_service.py`, `app/api/deps.py`, `app/api/routes/auth.py` -- ver `docs/AUTHENTICATION.md`) y protegió con `Depends(require_admin)` todos los routers salvo `"/"` y las rutas públicas de `auth`. Agregó endpoints de listado paginado de productos (`app/services/listing_service.py`), consulta del historial externo (`app/services/history_query_service.py`), estado técnico (`app/api/routes/status.py`) y diagnóstico de encabezados TSV (`POST /api/audit/parse-tsv`). Corrigió dos riesgos reales de concurrencia encontrados al ejercitar el dashboard desde el frontend: `excel_reader.get_bd_productos_cache` no tenía lock (contienda de E/S bajo carga concurrente), y `vigente_service.get_zk_cache` hacía la recarga fuera del lock (mismo problema) -- ver `docs/RESPONSIVE_DESIGN.md` sección 7. **409 pruebas automatizadas totales** (340 de Etapas 2-5 + 69 nuevas de Etapa 6), todas en verde.

**Etapa 5 (2026-08-04)** agregó: `app/services/safe_save_service.py` (orquestador), `lock_service.py` (bloqueo entre procesos), `preview_service.py` (preview inmutable), `temp_verification_service.py`, `replace_service.py` (reemplazo atómico + rollback, solo probado sobre fixtures/copias aisladas), `history_db.py` (historial externo SQLite, sucesor de LOG_GESTION), `retention_service.py` (listado de candidatos de retención, sin borrar nada). También corrigió el riesgo de concurrencia documentado en `vigente_service.py` (caché por ruta en vez de un único slot global). Endpoints nuevos: `POST /api/save/prepare`, `POST /api/save/dry-run` (ambos verificados a no modificar `Información de datos técnicos.xlsm`), `POST /api/save/commit` (deshabilitado). Ver `docs/SAFE_SAVE_PIPELINE.md`.

**Etapa 3 (2026-08-04)** agregó: auditoría previa en memoria (EDIT/ADD/HYBRID), detección de cambios, parser TSV, clasificación híbrida, y el diseño (solo probado con fixtures) de los futuros servicios de respaldo y archivo temporal. También se ejecutó una prueba de round-trip del `.xlsm` cuyo resultado (**RECHAZADO**, ver `docs/ROUNDTRIP_XLSM.md`) determina que la escritura real no puede implementarse con `openpyxl.save()` directo.

**Etapa 4 (2026-08-04)** agregó `app/services/xlsm_xml_writer.py`: un escritor XML quirúrgico (sustituye texto dentro del ZIP del `.xlsm`, nunca llama `openpyxl.save()`) probado y **APROBADO** para actualizar celdas, borrar celdas, editar filas y agregar productos preservando VBA/botón/gráficos byte a byte — ver `docs/XML_WRITER_PROTOTYPE.md`. El mismo día se confirmó además la decisión de arquitectura pendiente: **AVANCE/VIGENTE/FT.WEB migran a ser columnas calculadas por la aplicación y almacenadas como valor de texto** (sin fórmula) para toda fila editada o agregada — ver `docs/REGLAS_NEGOCIO.md` sección 18. **No está conectado a ningún endpoint** todavía; se invoca solo desde `scripts/test_xlsm_xml_writer.py` y desde las pruebas automatizadas, siempre sobre copias en `temp/`.

## Entorno virtual

Se usa un entorno virtual local en `backend/.venv` (no se toca el Python global del sistema). Ya está creado; para recrearlo o en otra máquina:

```
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
```

`backend/.venv/` está excluido de Git por el patrón `.venv/` ya presente en `.gitignore` de la raíz.

## Configuración

Copiar `.env.example` (raíz del proyecto) a `.env` y ajustar si hace falta. El backend lee la configuración desde variables de entorno vía `app/core/config.py` (pydantic-settings) — nunca hay rutas absolutas sueltas en el código.

## Ejecutar el servidor de desarrollo

```
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --reload --app-dir backend --host 127.0.0.1 --port 8000
```

Documentación interactiva: `http://127.0.0.1:8000/docs`

## Ejecutar las pruebas

```
backend/.venv/Scripts/python.exe -m pytest backend/tests -v
```

Las pruebas de integración que solo LEEN abren los dos Excel reales en modo solo lectura (`read_only=True`, nunca `.save()`). Las pruebas de integración de Etapa 4 que SÍ escriben (el escritor XML quirúrgico) lo hacen exclusivamente sobre copias creadas en `tmp_path` (fixture de pytest, aislado por prueba) — nunca abren `Información de datos técnicos.xlsm` en modo escritura. Las pruebas de Etapa 5 que ejercitan el pipeline completo (`test_safe_save_service.py`, `test_save_api.py`) usan siempre una copia aislada como destino de reemplazo (`isolated_settings`/`DRY_RUN_TARGET_PATH`) — **nunca el XLSM original como destino de un reemplazo real**; las que solo prueban `prepare()`/`dry-run()` contra el original lo hacen exclusivamente en modo lectura + generación de respaldo/temporal, verificado explícitamente por hash antes/después. Las pruebas unitarias de reglas de negocio (Campo/Valor, AVANCE, FT.WEB, normalización, auditoría previa, utilidades XML, lock, historial SQLite, preview inmutable, retención) usan datos sintéticos en memoria o fixtures en `tmp_path`. **340 pruebas en total** (94 de Etapa 2 + 85 de Etapa 3 + 91 de Etapa 4 + 70 de Etapa 5), todas en verde.

## Ejecutar la prueba de round-trip del XLSM (Etapa 3)

```
backend/.venv/Scripts/python.exe ../scripts/test_xlsm_roundtrip.py --source "../Información de datos técnicos.xlsm" --temp-dir ../temp --reports-dir ../reports --keep-files --verbose
```

Nunca toca el original; trabaja sobre una copia dentro de `temp/`. Ver `docs/ROUNDTRIP_XLSM.md` para el resultado y su interpretación completa (resultado: **RECHAZADO**).

## Ejecutar el prototipo de escritor XML quirúrgico (Etapa 4)

```
backend/.venv/Scripts/python.exe ../scripts/test_xlsm_xml_writer.py --source "../Información de datos técnicos.xlsm" --zk "../ZK_ORDENAMIENTO.xlsx" --temp-dir ../temp --reports-dir ../reports --keep-files --verbose
```

Ejecuta las 5 pruebas (UPDATE, CLEAR, edición de fila, alta de producto, lote mixto) sobre copias nuevas del original en `temp/`. Nunca toca el original ni el ZK real (el alta de productos usa una fixture de ZK generada por el propio script). Ver `docs/XML_WRITER_PROTOTYPE.md` para el resultado (**APROBADO**, con una limitación documentada en su sección 13).

## Endpoints de auditoría previa (Etapa 3)

`POST /api/audit/preview-edit`, `/preview-add`, `/preview-hybrid` — 100% en memoria, no crean respaldos, no escriben nada sobre el Excel. Reciben `{"filas": [...]}` (objetos con columnas lógicas) o `{"texto_pegado": "..."}` (TSV crudo). Desde la Etapa 5, cada llamada también persiste un preview inmutable en `data/bd_mejorada_meta.sqlite3` y devuelve su `preview_id` en `metadata` (el cuerpo `data` no cambia). Ver `docs/REGLAS_NEGOCIO.md` sección 16 para la clasificación de cambios.

## Endpoints de guardado seguro (Etapa 5)

`POST /api/save/prepare` — valida el preview + construye el plan de escritura, pero se detiene ANTES de cualquier E/S de escritura real mientras `WRITE_ENABLED=false` (siempre en esta etapa). `POST /api/save/dry-run` — ejercita el pipeline COMPLETO (lock → respaldo → temporal → escritor XML → verificación) sobre `DRY_RUN_TARGET_PATH` (una copia aislada de configuración, nunca el original ni una ruta del usuario); solo disponible con `APP_ENV=development|test` y `WRITE_ENABLED=false`; siempre termina en `REPLACE_DISABLED`. `POST /api/save/commit` — **siempre responde `503 WRITE_DISABLED`**, contrato documentado para una etapa futura, no habilitado. Ver `docs/SAFE_SAVE_PIPELINE.md` para el detalle completo.

## Endpoints de autenticación (Etapa 6)

`POST /api/auth/login` (público), `POST /api/auth/logout` (público, no-op sin sesión), `GET /api/auth/me` (protegido), `GET /api/auth/status` (público, nunca expone username), `POST /api/auth/change-password` (protegido). Ver `docs/AUTHENTICATION.md`. Bootstrap del administrador inicial: `python scripts/create_admin.py create --username admin` (contraseña oculta, nunca por argumento) — subcomandos adicionales (`reset-password`/`deactivate`/`activate`/`status`) en `docs/ADMIN_MANAGEMENT.md` (Etapa 7).

## Endpoints nuevos para el frontend (Etapa 6)

- `GET /api/products` — listado paginado/filtrado (marca, familia, subfamilia, línea de negocio, FT.WEB actual, VIGENTE actual, con errores Campo/Valor, texto libre). `GET /api/products/facets` — valores únicos para los filtros.
- `GET /api/history/operations` — historial paginado/filtrado (usuario, estado, Modelo, SKU, fechas), sucesor consultable de `LOG_GESTION`. `GET /api/history/operations/{operation_id}` — detalle con transiciones/cambios/errores/advertencias.
- `GET /api/status/technical` — estado técnico administrativo (WRITE_ENABLED, ALLOW_ORIGINAL_REPLACEMENT, commit deshabilitado, disponibilidad de fuentes, locks activos) -- **nunca** devuelve hash completo ni ruta absoluta, solo nombre de archivo y prefijo de hash.
- `POST /api/audit/parse-tsv` — diagnóstico de encabezados (reconocidos/desconocidos/duplicados/faltantes) reutilizando `tsv_parser_service` (Etapa 3), sin persistir ni modificar nada -- usado por Agregar productos/Modo híbrido antes de correr la auditoría completa.

**Todos los endpoints anteriores (Etapas 2-5) más los nuevos de esta sección quedan protegidos por sesión de administrador** (`Depends(require_admin)`, registrado por router en `app/main.py`) -- incluida la salud detallada (`GET /api/health`, con hashes) y los metadatos del libro (`GET /api/metadata/workbook`, con la ruta completa del Excel). Público únicamente: `GET /` (ping mínimo, sin datos sensibles, o el shell de la SPA si `frontend/dist` existe -- ver `../docs/SINGLE_ORIGIN_ARCHITECTURE.md`), las rutas de `auth` ya descritas, y desde la fase PWA `GET /api/health/live`/`GET /api/health/ready` (solo booleanos, sin hash ni ruta -- ver `../docs/PWA_SECURITY_MODEL.md` sección 8).

## Fondo de imágenes de producto (2026-08-29)

`GET/POST /api/products/{sku}/image/background...` y `GET
/api/products/{sku}/image?variant=original|derived|derived_preview`
clasifican y procesan localmente el fondo de la fotografía de un SKU. Única
dependencia nueva del backend: **Pillow** (`requirements.txt`) -- no había
ninguna librería de imágenes instalada antes. Detalle completo en
`../docs/PRODUCT_IMAGE_BACKGROUND_PROCESSING.md`.

## Estructura

```
backend/
  app/
    main.py              # app FastAPI, registro de rutas y manejadores de excepción
    core/
      config.py           # Settings (pydantic-settings) leído desde variables de entorno -- incluye WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT (Etapa 5)
      exceptions.py        # Excepciones de dominio -> respuestas HTTP consistentes -- incluye WriteDisabledError/DryRunNotAllowedError (Etapa 5)
      logging.py           # Logging a logs/backend.log (RotatingFileHandler, stdlib)
    models/                # Esquemas Pydantic de request/response (audit.py, preview.py -- Etapa 3; xml_write_plan.py -- Etapa 4; safe_save.py -- Etapa 5)
    services/               # Lógica de negocio y acceso a Excel (sin FastAPI adentro)
      audit_service.py        # orquestador EDIT/ADD/HYBRID -- Etapa 3
      change_detection_service.py  # SIN_CAMBIO/MODIFICADO/BORRADO/NUEVO_VALOR -- Etapa 3
      hybrid_service.py         # clasificación + reserva provisional de Nº ORDEN -- Etapa 3
      tsv_parser_service.py      # parser de texto pegado -- Etapa 3
      backup_service.py           # respaldo binario verificado por hash -- Etapa 3, conectado en Etapa 5
      temp_file_service.py         # archivo temporal seguro -- Etapa 3, conectado en Etapa 5
      xlsm_xml_writer.py            # escritor XML quirúrgico -- Etapa 4, conectado en Etapa 5
      preview_service.py             # preview INMUTABLE (persistencia + validación) -- Etapa 5
      lock_service.py                 # bloqueo de aplicación entre procesos -- Etapa 5
      temp_verification_service.py     # verificación exhaustiva del temporal -- Etapa 5
      replace_service.py                # reemplazo atómico + rollback -- Etapa 5, solo fixtures/copias aisladas
      history_db.py                      # historial externo SQLite (sucesor de LOG_GESTION) -- Etapa 5; tablas users/sessions/login_attempts añadidas en Etapa 6
      retention_service.py                # listado de candidatos de retención, sin borrar nada -- Etapa 5
      safe_save_service.py                 # ORQUESTADOR del guardado seguro -- Etapa 5
      auth_service.py                       # hash/verificación de contraseña, sesiones, bloqueo por fuerza bruta -- Etapa 6
      listing_service.py                     # listado paginado/filtrado de productos -- Etapa 6
      history_query_service.py                # consulta paginada del historial externo -- Etapa 6
    utils/                  # normalización de búsqueda + mapeo de columnas por encabezado
      editable_columns.py     # catálogo de columnas editables/calculadas -- Etapa 3
      xlsx_package.py, worksheet_xml.py, shared_strings.py, table_xml.py  # edición quirúrgica del ZIP/XML -- Etapa 4
    api/
      deps.py                  # get_current_user/require_authenticated_user/require_admin -- Etapa 6
      routes/              # Routers FastAPI (solo llaman a services/): audit.py -- Etapa 3; save.py -- Etapa 5;
                             # auth.py, history.py, status.py -- Etapa 6; listado agregado a products.py -- Etapa 6
  tests/
```

## Restricción vigente

Ningún archivo de este backend llama a `Workbook.save()`, `save_as()` (verificado también por prueba automatizada `test_no_usa_openpyxl_save`). Todos los endpoints HTTP son `GET` o `POST` — **cero endpoints PUT/PATCH/DELETE**, verificado por prueba. El pipeline de guardado seguro (Etapa 5) puede escribir sobre COPIAS/fixtures (probado exhaustivamente), pero **el reemplazo de `Información de datos técnicos.xlsm` original permanece deshabilitado por un doble candado de configuración** (`WRITE_ENABLED=false` + `ALLOW_ORIGINAL_REPLACEMENT=false`), y `POST /api/save/commit` (el único endpoint que en el futuro podría reemplazarlo) siempre responde `503`. Ver `docs/PLAN_PRUEBAS.md`, `docs/ROUNDTRIP_XLSM.md`, `docs/XML_WRITER_PROTOTYPE.md` y `docs/SAFE_SAVE_PIPELINE.md` para el detalle completo de qué mecanismo de escritura se rechazó, cuál se aprobó, y qué falta para autorizar escritura real sobre el original.

Desde la Etapa 6, además: todos los endpoints de negocio requieren sesión de administrador válida (`Depends(require_admin)`); ningún endpoint devuelve contraseña ni hash de contraseña; `GET /api/status/technical` nunca devuelve hash completo ni ruta absoluta. Ver `docs/AUTHENTICATION.md`.

Desde la fase de Tailscale Funnel (2026-08-06): `app/core/rate_limit.py` (limitador en memoria por recurso+identidad), `TrustedHostMiddleware` (`ALLOWED_HOSTS`), cookie `Secure` dinámica según `request.url.scheme` (`app/api/routes/auth.py::_is_https`), y `--proxy-headers --forwarded-allow-ips=127.0.0.1` en el arranque remoto de uvicorn para que ese esquema refleje `X-Forwarded-Proto` real. Ver `docs/TAILSCALE_FUNNEL_SECURITY.md`.

## Migración global CJ/CK/CL (2026-08-24)

- `services/global_calculated_columns_migration_service.py` — resolución
  dinámica del layout (hoja y tabla **por relación**, columnas **por
  encabezado**, última fila leída de la hoja), auditoría de solo lectura de las
  7.622 filas, escritura quirúrgica del rango en una sola pasada lineal,
  verificación exhaustiva de la copia, reportes y orquestación de la operación
  administrativa. **No redefine ninguna regla**: llama a `avance_service`,
  `vigente_service` y `ft_web_service`.
- `api/routes/global_migration.py` — `/api/admin/global-migration/*`, solo
  ADMINISTRADOR, con límites de tasa propios. Ningún endpoint acepta una ruta,
  una fórmula ni un valor calculado del usuario. **No existe endpoint de
  commit**; `test_no_existe_ningun_endpoint_que_reemplace_produccion` lo
  verifica enumerando el esquema OpenAPI.
- `models/global_migration.py` — modelos de la API y catálogo de estados.
- `scripts/run_global_cjckcl_migration.py` — ejecución desde consola contra las
  rutas reales (`--audit-only` para no generar copia). No contiene ninguna ruta
  literal: las lee de `.env` vía `get_settings()`.

Por qué una pasada lineal y no `worksheet_xml.find_cell_span` por celda: ese
camino barre el documento **completo** cada vez, y 7.622 filas × ~90 columnas
son ~686.000 barridos de un texto de 14 MB. Aquí se recorren los bloques
`<row>` una vez y las celdas se buscan solo dentro de su propia fila.

`tests/conftest_global_migration.py` construye XLSM sintéticos a mano
(`zipfile` + XML de texto) porque las pruebas necesitan justo lo que openpyxl
no sabe escribir y es lo que la migración debe resolver: fórmulas compartidas
con maestra y seguidoras, celdas ausentes, `calcChain.xml` y un
`vbaProject.bin` que debe salir intacto.

## Conciliación administrativa (2026-08-24)

Servicios nuevos:

- `services/file_availability_service.py` — precheck NO destructivo de
  disponibilidad (sonda `O_RDWR` sin escribir). Distingue *abierto en Excel*,
  *sin permisos*, *red caída* e *inexistente*, que el `WinError 5` de
  `os.replace()` confundía en uno solo.
- `services/save_error_catalog.py` — taxonomía única de errores de guardado:
  código estable, mensaje al usuario, **qué NO ocurrió**, severidad, si se
  puede reintentar, si exige conciliación y la acción recomendada.
- `services/reconciliation_service.py` — `diagnose()` (solo lectura,
  idempotente) y `resolve()` (única escritura, solo en la base auxiliar).
- `api/routes/reconciliation.py` — `/api/admin/reconciliation/*`, solo
  ADMINISTRADOR, con límites de tasa propios.

Endpoint nuevo: `POST /api/save/check-availability` (solo lectura).
Endpoint **retirado**: `POST /api/save/reconciliar` — cerraba una conciliación
sin diagnóstico, sin reautenticación y firmando con el nombre que viniera en
el cuerpo. `safe_save_service.mark_reconciled()` sigue disponible como función
de servicio para scripts locales.

`safe_save_service.execute()` llama al precheck en tres puntos (antes de
iniciar, antes del respaldo y antes del reemplazo) y aborta con el estado
nuevo `FILE_IN_USE` sin crear artefactos.

Pruebas: `test_file_availability_service.py`, `test_reconciliation_service.py`,
`test_reconciliation_api.py`.

## Saneamiento de calcChain (2026-08-24)

Módulos nuevos:

- `app/utils/calc_chain.py` -- auditoría de solo lectura de
  `xl/calcChain.xml` contra las hojas reales (herencia del atributo `i`,
  celdas autocontenidas, referencias huérfanas).
- `app/services/calcchain_sanitization_service.py` -- operación
  administrativa `CALCCHAIN_SANITIZATION`, separada de EDIT/ADD/HYBRID:
  backup, precheck triple, saneamiento quirúrgico (nunca
  `openpyxl.save()`), verificación exhaustiva, reemplazo atómico, rollback.

`xlsm_xml_writer.write_plan` corregido: la eliminación de `calcChain.xml` ya
no depende de si la operación agrega filas -- se aplica siempre que la parte
exista en el origen. `temp_verification_service.verify_temp` audita la
coherencia de la cadena antes de aprobar cualquier temporal.

Bloqueo administrativo nuevo, independiente de la reconciliación:
`safe_save_service.lock_for_maintenance` / `check_maintenance_lock` /
`release_maintenance`, estado `BLOCKED_FOR_MAINTENANCE`.

Ver `docs/CALCCHAIN_SANITIZATION.md`. Pruebas: `test_calc_chain.py`,
`test_xlsm_xml_writer_calcchain.py`.

## Escritor XML por lote (2026-08-27)

`xlsm_xml_writer` tiene **dos** escritores, con el mismo modelo de entrada
(`XmlWritePlan`) y las mismas reglas:

- `write_plan` — celda a celda. Es el escritor de **todo reemplazo productivo
  real** y no cambió. Un guardado normal toca una fila y cuesta ~1 s.
- `write_plan_batch` — carga la hoja una vez, la indexa por filas, aplica cada
  celda sobre el texto local de su fila y serializa una vez. Lo usa sólo el
  ensayo aislado de ACTUALIZAR DATA. **11,5×** más rápido (119,03 s → 10,37 s
  para 491 celdas), con paquetes byte a byte idénticos entrada por entrada.

Equivalencia probada en `tests/test_xlsm_xml_writer_batch.py` (18 pruebas).

### Scripts de medición y ensayo

```bash
# Compara los dos escritores sobre el libro real (solo lectura; copia local).
# --escritor celda con muchas celdas tarda horas a proposito.
python scripts/benchmark_escritores.py --celdas 491 --escritor ambos --memoria

# Ensayo aislado de los TRES modos, cada uno con su plan y su copia.
python scripts/dryrun_tres_modos.py
```

Los dos son de solo lectura sobre producción, escriben en copias descartables y
verifican al terminar que el XLSM y el ZK productivos no cambiaron.

Detalle: `docs/UPDATE_DATA_BATCH_XML_WRITER.md`,
`docs/UPDATE_DATA_PERFORMANCE.md`.
