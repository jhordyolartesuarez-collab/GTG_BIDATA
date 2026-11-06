# Guía completa de GTG.BIDATA para Claude

Mapa del aplicativo para una sesión de Claude que llega sin contexto. Sacado del código el
2026-11-06 (master `efd29ca`): rutas de `frontend/src/app/router.tsx`, menú de
`components/layout/navItems.ts`, routers de `backend/app/main.py` y `app/api/routes/*.py`.

**Cómo usarla:** leer solo la sección que haga falta. Es un mapa, no la verdad: antes de afirmar
algo, confirmarlo en el código (graphify primero, ver §9) y el estado real con
`git status`/`git log`. Las reglas que no se rompen están en `CLAUDE.md` §1 y en
`docs/REGLAS_ANTES_DE_CADA_PROMPT.md`; esta guía no las reemplaza.

---

## 1. Qué es

Aplicación web interna de SAFARI para mantener la base de productos (fichas técnicas) que vive en un
**Excel con macros** (`BD_PRODUCTOS`) y su catálogo de identidad (**ZK**, `ZK_ORDENAMIENTO.xlsx`).
El equipo busca, edita, da de alta, completa fichas con TOGroup + Copilot, controla la calidad de
los packings con fotos y lleva el almacén de repuestos.

| Pieza | Dónde | Nota |
|---|---|---|
| Backend | FastAPI, `backend/app`, puerto 8000 en la PC servidora | Sirve también el frontend compilado (`frontend/dist`): un solo origen |
| Frontend | React + Vite + AG Grid, `frontend/src` | `npm run build` = **desplegar** (lo sirve el backend). Verificar con `npm run typecheck`, nunca con build |
| XLSM productivo | `EXCEL_PATH` del `.env` | Fuente de verdad. Hoy en `C:\GTG_BIDATA_DATOS` (local), **no** en el recurso SMB que todavía describe `CLAUDE.md` §3 (`MOVER_DATOS_A_LOCAL.cmd`) |
| ZK | `ZK_PATH` del `.env` | Solo lectura salvo "Importar ZK" |
| Base auxiliar | SQLite `META_DB_PATH` (`data/bd_mejorada_meta.sqlite3`) | Usuarios, sesiones, operaciones, borradores, lotes TOGroup, casos, almacén... Nunca editar a mano |
| Archivos de la app | `DATA_DIR` (`data/`) | Fotos de fuentes, importaciones de packing, cachés |
| Acceso local | `http://127.0.0.1:8000` | |
| Acceso remoto | Tailscale Funnel `https://desktop-qsrknno.tail7a3fb3.ts.net` | Dos relays públicos; probar cada uno (ver §8) |
| Netlify | `https://gtg-bidata.netlify.app` (`netlify.toml`) | Frontend + proxy de `/api/*` al Funnel. Si la PC no responde, modo solo lectura con Supabase |
| Supabase | `SUPABASE_URL` del `.env` | Reflejo de lectura (`supabase_sync`, `supabase_lectura`) y buzón (`supabase_buzon`). Nunca bloquea un guardado (regla 15) |
| Bot TOGroup | `TOTAL_JADEVER_UI/bot_togroup.py`, **fuera del repo y sin git** | Scraping de togroup/AMS que lanza el pipeline TOGroup |
| Chromes de Selenium | Perfiles propios: Copilot (`COPILOT_CHROME_PROFILE_DIR`), recolector de repuestos (`REPUESTOS_CHROME_PROFILE_DIR`), bot TOGroup | Un perfil no se puede abrir dos veces |

## 2. Roles, permisos y sesión

- **Roles** (`users.role`):
  - `ADMINISTRADOR`: todo.
  - `CONTROL_CALIDAD`: Control Packing UL, Casos, Buscar, ficha en lectura, almacén y Ayuda.
  - `SOLICITANTE`: solo el almacén.
- **Pantalla de inicio por rol:** `rutaBasePorRol` en `features/auth/rutas.ts`. ADMINISTRADOR va a `/`, CONTROL_CALIDAD a `/fotos-fuentes` y SOLICITANTE a `/almacen`.
- **Candados del backend** (`app/api/deps.py`):
  - `require_admin`;
  - `require_calidad_o_admin`;
  - `require_usuario` (los tres roles);
  - `require_permiso(<permiso>)`;
  - `require_device_admin` (solo desde el dispositivo principal).
  - Todos pasan por `require_sesion` (cookie + dispositivo aprobado).
  - La barrera real es siempre el backend. `ProtectedRoute` solo evita pantallas vacías. Si no lleva `roles`, `ProtectedRoute` asume solo ADMINISTRADOR.
- **Permisos funcionales** (tabla `permisos_funcionales`, catálogo cerrado `permisos_service.PERMISOS`):

  | Permiso | Quién lo tiene | Qué permite |
  |---|---|---|
  | `AUTORIDAD_CASOS` | EVENTURA | Decisión final de los casos |
  | `INFORMES_OT` | JSERNA | Informes y OT de los casos |
  | `ALMACEN_REPUESTOS` | JSERNA | Encargado del almacén |
  | `MASCOTA` | JOLARTE | Ver la mascota (piloto) |
  | `MASCOTA_CLAUDE` | JOLARTE | Chat con Claude dentro de la mascota |

  JOLARTE es administrador pero **no** tiene la autoridad final de los casos. Los permisos se otorgan con `OTORGAR_*.cmd`.
- **Dispositivos:** `DEVICE_APPROVAL_REQUIRED=false` por defecto, así que con credenciales correctas el dispositivo queda aprobado. En `/dispositivos` se revoca. Detalle en `docs/DEVICE_AUTHORIZATION.md`.
- **Contraseña temporal:** con `users.debe_cambiar_password`, el backend responde 403 `CAMBIO_DE_CONTRASENA_REQUERIDO` a todo salvo `/me`, `/change-password` y `/logout`. La única pantalla alcanzable es `/cuenta/contrasena`.
- **Lectura para el Excel de diseño:** `POST /api/lectura/productos` usa su propio `Bearer LECTURA_DISENO_TOKEN`. Sin token configurado responde 404.

## 3. Pantallas (menú → ruta → quién → código)

| Menú (grupo) | Ruta | Roles | Frontend (`features/`) | API principal |
|---|---|---|---|---|
| Dashboard | `/` | ADMIN | `dashboard/DashboardPage` | `/api/dashboard` |
| Productos › Buscar productos | `/buscar` | ADMIN, CALIDAD | `products/SearchPage` | `/api/products` |
| Productos › Lista de productos | `/productos` | ADMIN | `products/ProductsListPage` | `/api/products` |
| (desde la lista) Editor de ficha | `/productos/editar?modelo=[&pendiente=]` (`utils/productRoutes.ts`) | ADMIN | `products/ProductEditPage` | `/api/audit/preview-edit` → `/api/save/*` |
| (desde buscar) Ficha técnica | `/ficha?modelo=` | ADMIN, CALIDAD (lectura) | `products/TechnicalSheetPage` | `/api/products/by-model` |
| Productos › Editar en grilla | `/productos-grilla` | ADMIN | `products/EditGridPage` (AG Grid) | `/api/audit/*`, `/api/save/*` |
| Productos › Agregar productos | `/agregar` | ADMIN | `add/AddProductsPage` | `/api/audit/preview-add` |
| (desde agregar/TOGroup) Alta desde ZK | `/productos/nuevo-desde-zk` | ADMIN | `products/CreateFromZkPage` (`?modelo=` repetido) | `/api/products/zk-identidad` |
| (desde packing) Revisión completa | `/productos/packing-revision-completa` | ADMIN | `products/PackingRevisionCompletaPage` | altas + ediciones juntas |
| Productos › Historial | `/historial`, `/historial/:operationId` | ADMIN | `history` | `/api/history` |
| Productos › Fichas TOGroup | `/administracion/fichas-togroup` | ADMIN | `togroup-pipeline/TogroupPipelinePage` | `/api/admin/togroup-pipeline`, `/api/admin/copilot` |
| Control de calidad › Control Packing UL | `/fotos-fuentes` (+ `/fotos-fuentes/plantilla` en ventana propia) | ADMIN, CALIDAD | `fotos-fuentes` | `/api/fotos-fuentes` |
| Control de calidad › Casos | `/fotos-fuentes/casos[/:id][/ventana]` | ADMIN, CALIDAD | `casos` | `/api/casos` (+ SSE `/stream`) |
| Repuestos › Almacén / Solicitudes / Kardex e I/O | `/almacen`, `/almacen/solicitudes[/nueva\|/:id]`, `/almacen/kardex/:codigo`, `/almacen/io` | los 3 roles | `almacen` | `/api/almacen` |
| Avanzado › Modo híbrido | `/hibrido` | ADMIN | `hybrid` | `/api/audit/preview-hybrid` |
| Avanzado › Actualizar DATA | `/administracion/actualizar-data` | ADMIN | `actualizar-data` | `/api/actualizar-data` |
| Avanzado › Importar ZK | `/administracion/importar-zk` | ADMIN | `zk` | `/api/admin/zk/importar` (palabra IMPORTAR) |
| Avanzado › Conciliación | `/administracion/conciliacion[/:operationId]` | ADMIN | `reconciliation` | `/api/admin/reconciliation` |
| Avanzado › Migración CJ/CK/CL | `/administracion/migracion-columnas-calculadas` | ADMIN | `global-migration` | `/api/admin/global-migration` |
| Avanzado › Dispositivos | `/dispositivos` | ADMIN (+ dispositivo principal) | `devices` | `/api/devices` |
| Avanzado › Estado técnico | `/estado` | ADMIN | `settings/StatusPage` | `/api/status`, `/api/health` |
| Cuenta y tema | `/cuenta/contrasena` | los 3 roles | `auth/ChangePasswordPage` | `/api/auth/change-password` |
| Ayuda | `/ayuda` | ADMIN, CALIDAD | `help/HelpPage.tsx` (ayuda in-app para humanos) | — |

Todas las pantallas comparten la **lista de trabajo** (`features/search/searchWorkspace.ts`) y los **borradores en servidor** (`useDraftsSync`, `/api/drafts`, sondeo cada 5 s). La **mascota** (`components/mascota/Mascota.tsx`) avisa de errores de API reales: cualquier status 0 o ≥ 500, y los 4xx salvo 401 en métodos que no son GET. No inventa nada.

## 4. API (prefijo, candado, endpoints)

Generado de `app/api/routes/*.py`. Candado = dependencia al registrar el router en `main.py`.

- `auth` `/api/auth` (sin candado): login, device-recovery, logout, me, status, change-password.
- `health` `/api` (público): `GET /health/live`, `/health/ready`. `GET /health` exige admin.
- `devices` `/api/devices` (su propia lógica de dispositivo principal): listar, aprobar, rechazar, revocar, promover-principal, PATCH, eventos.
- `products` `/api/products` (calidad o admin): listado, facets, by-model, by-sku, zk-identidad, search-bulk, vigente, preview-calculations, imagen y fondo. `validation` `/api/products/{modelo}/validation` (admin).
- `dashboard` `/api/dashboard` (admin): complete, filtros, pendientes, campo-valor-detalle, summary, by-*.
- `audit` `/api/audit` (admin): parse-tsv, preview-edit, preview-add, preview-hybrid. **Todo cambio empieza en un preview inmutable.**
- `save` `/api/save` (admin): check-availability, prepare, dry-run, commit.
- `history` `/api/history` (admin): operations, operations/{id}.
- `drafts` `/api/drafts` (admin): GET, POST /{modelo}, /{modelo}/descartar.
- `notifications` `/api/notifications` (los 3 roles): listar, leer, descartar, push.
- `exports` `/api/exports` (admin): products/xlsx, import/xlsx.
- `metadata` `/api/metadata/workbook` (admin). `status` `/api/status` (admin): production-readiness, technical.
- `actualizar_data` `/api/actualizar-data` (admin, 16 endpoints): campos → analizar → resumen/productos/solo-en-zk/seleccionables → preview → plan → revalidar → dry-run → exportar.
- `zk_import` `/api/admin/zk/importar` (admin).
- `reconciliation` `/api/admin/reconciliation` (admin): pending, {id}, diagnose, reauthenticate, resolve.
- `global_migration` `/api/admin/global-migration` (admin): audit, rows, report, candidate.
- `togroup_pipeline` `/api/admin/togroup-pipeline` (admin, 40 endpoints):
  - lotes: `batches`, `desde-packing`, `desde-modelos`, `ultimo`, `stream`, `cancel`, `export.xlsx`;
  - por item: fuentes, prompt, preparar, copilot start/reintentar-manual/corregir, reprocesar;
  - lote completo: `preparar`, `copilot/encolar`, `audit-answer`;
  - `repuestos-total/generar|recolectar[/parar]`;
  - `items-con-fuentes[/reutilizar|-lote]`;
  - `descripciones` (WhatsApp);
  - `plantilla-personalizada[?repuestos=true]`;
  - rutas configurables: `packing-source`, `specs-lineas-source`, `pipeline-dir-source`.
- `copilot` `/api/admin/copilot` (admin): profile open/close, status, status/workers, coordinator start/stop, cola/vaciar.
- `fotos_fuentes` `/api/fotos-fuentes` (calidad o admin, 45 endpoints):
  - packing: estado, importación, catálogo, informes (calidad, marketing con vista previa, opciones), vivo/revisando, chat, pesos-medidas;
  - por modelo: `/{modo}/{modelo}/...` con veredicto, medidas, observaciones, fotos por tipo (subir, eliminar, mover, original, miniatura, corregida), VIDEO, MAN/pdf, ESPEC/nota;
  - candado por modelo, control de packings, importaciones/excel, gnrl-corregido.
- `casos` `/api/casos` (calidad o admin): listar, crear, detalle, datos, acciones/{accion}, comentarios, presencia, evidencias, `GET /stream` (SSE), estados/catalogo.
- `almacen_repuestos` `/api/almacen` (los 3 roles; las acciones exigen `ALMACEN_REPUESTOS`): catálogos, repuestos, kardex, movimientos (ingresos, salidas, ajustes, anular), solicitudes con acciones y mensajes, push.
- `mascota` `/api/mascota/claude` (admin + `MASCOTA_CLAUDE`): estado, sesion, turno, trabajos.
- `lectura_diseno` `/api/lectura/productos` (token propio).

## 5. Flujos clave

### 5.1 Editar y guardar (el corazón)

1. **Preview inmutable:** `POST /api/audit/preview-edit|add|hybrid` (`preview_service`, `audit_service`). Valida con `validation_service`, `pending_flags.evaluar()` (fuente única de pendientes) y calcula CJ/CK/CL con `avance_service`, `vigente_service` y `ft_web_service`.
2. **`/api/save/check-availability`** (`file_availability_service`) → **`prepare`** → **`dry-run`** sobre una copia aislada.
3. **`commit`** (`safe_save_service.execute(..., allow_replace=True)`) en este orden:
   1. revalidar el preview;
   2. integridad;
   3. lock;
   4. respaldo (`backup_service`);
   5. temporal en `TEMP_DIR`;
   6. `xlsm_xml_writer.write_plan_batch`;
   7. verificación (`temp_verification_service`, calcChain);
   8. reemplazo atómico (`replace_service`);
   9. `operations` en la base auxiliar;
   10. rollback si algo falla.
4. Candados:
   - Doble interruptor `WRITE_ENABLED` + `ALLOW_ORIGINAL_REPLACEMENT`: si falta alguno, 503.
   - `production_path_guard` fija el destino. Siempre es `settings.EXCEL_PATH`, nunca el cuerpo de la petición.
   - Con reconciliación pendiente, bloqueado.
5. Si el resultado queda **incierto**, la operación queda `UNCERTAIN_REQUIRES_RECONCILIACION` y solo se resuelve en `/administracion/conciliacion` (`reconciliation_service`), con reautenticación, token de un solo uso y la palabra CONCILIAR. Nunca forzar.
6. Producto bloqueado solo por Campo/Valor incompleto: se puede guardar escribiendo `REVISADO` (`revisado` en save; regla en `docs/REGLAS_NEGOCIO.md` §16).
7. El docstring de cabecera de `safe_save_service.py` está **desactualizado**: dice que `commit()` no existe. Manda `api/routes/save.py`.
8. Verificar el estado productivo por hash real contra `operations.source_hash_after` (`replacement_performed=1`). El subagente `auditor-hash` lo hace.

### 5.2 Altas

- **Agregar** (`/agregar`, `preview-add`).
- **Alta desde ZK** (`add_from_zk_service.resolver_identidad_zk`): nunca elige entre duplicados.
- **Modo híbrido** (`hybrid_service`, `preview-hybrid`).
- **Reimportar XLSX/TSV** (`tsv_parser_service.parse_matriz` + `preview-hybrid`, comparación de tres vías, `xlsx_import_guard`).

### 5.3 ACTUALIZAR DATA (ZK → XLSM en masa)

- Archivos: `update_data_fields.py` (catálogo), `update_data_plan_service.py` (plan inmutable, `plan_id` = `preview_id`), `update_data_dryrun_service.py` (ensayo aislado) y `actualizar_data_service.py`.
- Columna CI (N ORDEN): **nunca** se toca.
- Docs: `docs/UPDATE_DATA_ARCHITECTURE.md`, `UPDATE_DATA_USER_GUIDE.md`.

### 5.4 Fichas TOGroup + Copilot

1. **Lote** (`togroup_pipeline_service.crear_lote`), por lista de Modelo/SKU (resuelve contra ZK) o por packing. Estados del lote: `RESOLVIENDO → SCRAPEANDO → ESPERANDO_COPILOT → COMPLETADO / CANCELADO / ERROR`.
2. **Scraping:** `_ejecutar_lote` lanza `bot_togroup.py` (fuera del repo), que baja texto, medidas, manual y fotos. Log en `logs/togroup_batch_<id>.log`. La configuración del bot está en `TOTAL_JADEVER_UI/config.json`.
3. **Preparar:** `preparar_fuentes_y_prompt` arma el prompt con `togroup_prompt_builder` y la plantilla. La cola solo acepta la plantilla **custom**, que se edita en la UI y vive en la base, en `togroup_prompt_custom_template`. Los repuestos usan `togroup_prompt_repuestos_template`.
4. **Copilot:**
   - `copilot_bridge_service` + `copilot_selenium_driver` sobre el perfil de Copilot;
   - `togroup_copilot_coordinator` + workers;
   - candado interproceso `app.core.copilot_process_lock`;
   - alternativa sin navegador: `gemini_api_driver`.
5. **Respuesta:** `togroup_response_normalizer` quita el encabezado de razonamiento y separa las etiquetas pegadas, incluida `DESCRIPCION`. Después `togroup_prompt_parser` reconoce:
   - `AUDITORIA:` (pregunta, que va a ESPERANDO_AUDITORIA);
   - la ficha con 6 etiquetas: ESPECIFICACIONES, APLICACION, RECOMENDACION, OBSERVACION, ACCESORIOS, EMPAQUE, más `DESCRIPCION` opcional;
   - cualquier otra cosa como inválida.
6. Estados de un item: `ESPERANDO_COPILOT`, `ENVIANDO_COPILOT`, `PROCESANDO_COPILOT`, `ESPERANDO_AUDITORIA`, `LISTA_PARA_REANUDAR`, `LISTO`, `ERROR`, `ERROR_REQUIERE_REVISION`, `INTERRUMPIDO`.
7. **Descripción corregida:** queda en `descripcion_corregida` y genera una solicitud para WhatsApp (`descripcion_solicitud_service`). Nunca toca ZK.
8. **Repuestos `-SP-`:** con "Mandar repuestos (-SP-) a Copilot" marcado, `_preparar_repuestos` corre el **recolector** (`repuestos_total_recolector` + `repuestos_total_dom.js`), que lee AMS + togroup con Selenium en su propio perfil. Después `repuestos_total_service.datos_para_copilot` le pasa esos datos a Copilot. "Armar desde scrapeados" **no** corre el recolector; solo "Iniciar lote" lo hace. Docs: `docs/REPUESTOS_TOTAL_FICHA.md`.
9. De LISTO a producción siempre con un clic humano: revisar y "Guardado real" (§5.1).

### 5.5 Control Packing UL (fotos de fuentes) y casos

- `foto_fuentes_service`:
  - modos `PACKING` / `INDEPENDIENTE`;
  - tipos `MAN`, `ESPEC`, `ALLI`, más `OBS` y VIDEO;
  - veredictos `CONFORME` / `OBSERVACION`;
  - candado por modelo.
- Informes: `informe_calidad_service`, `informe_marketing_service` (vista previa editable; lo editado nunca se guarda) e `informe_peso`. Las fotos van a tamaño original y no se recomprimen.
- Packings: `descarga_contenedores_service` importa el Excel DESCARGA CONTENEDORES a `DATA_DIR/importaciones` y nunca escribe el original. `control_packing_service` + `IMPORTAR_CONTROL_PACKING.cmd`.
- **Casos** (`casos_service`, fuente única `ACCIONES`/`CAMPOS`):
  - nacen de una observación;
  - estados: `REPORTADO`, `EN_REVISION`, `REQUIERE_INFORMACION`, `SOLUCION_MISMA_SEDE`, `MOVIMIENTO_SOLICITADO`/`APROBADO`/`RECHAZADO`, `EN_EJECUCION`, `INFORME_PENDIENTE`, `PENDIENTE_VISTO_BUENO`, `APROBADO`, `CERRADO`;
  - conflicto de versión: 409 `CASO_CAMBIO_ENTRE_TANTO`;
  - tiempo real por SSE (`casos_tiempo_real`).
- Docs: `docs/CAPTURA_FUENTES_EQUIPO.md`, `CASOS_FOTOS_FUENTES.md`, `DESCARGA_CONTENEDORES.md`.

### 5.6 Almacén de repuestos

- `almacen_repuestos_service`, todo en la base auxiliar (nunca XLSM ni ZK).
- El stock es la suma del kardex. Kardex, chat y código de repuesto están protegidos por triggers.
- Solicitudes: `ENVIADA → APROBADA / RECHAZADA → ENTREGADA`, o `CANCELADA`.
- Carga inicial: `CARGAR_ALMACEN_REPUESTOS.cmd`. Docs: `docs/ALMACEN_REPUESTOS.md`.

### 5.7 Mascota

- Piloto con permiso `MASCOTA`. Lee la pantalla (`role="alert"`, `aria-invalid`, `data-mascota-aviso`) y los errores de API.
- Modo Claude (`mascota_claude_service`, permiso `MASCOTA_CLAUDE`, `MASCOTA_CLAUDE=true` en `.env`): lee y **propone** al borrador del editor. No tiene un camino de escritura propio.
- Docs: `docs/MASCOTA.md`.

## 6. Operación

- **Despliegue (único camino):** rama → PR → merge en GitHub → `ACTUALIZAR_DESDE_GITHUB.cmd` en la PC servidora. Hace `git merge --ff-only`, crea la rama `respaldo-<commit>`, copia la base auxiliar, construye el frontend, **reinicia** el backend y vuelve atrás si el build falla. Lo corre Jhordy. Nunca replicarlo a mano ni reiniciar sin su autorización.
- **Arranque:**
  - `ARRANCAR_GTG.cmd` (local + Funnel) o `GTG.cmd` (menú: iniciar, estado, detener, remoto, fuentes);
  - `INICIAR_GTG_BIDATA_REMOTO.cmd` / `DETENER_GTG_BIDATA_REMOTO.cmd` (orden: Funnel OFF primero) / `ESTADO_...` / `DIAGNOSTICAR_...`;
  - **INICIAR lo corre siempre Jhordy**: un uvicorn lanzado desde la shell de Claude muere con la sesión.
- **Otros `.cmd`:**
  - de solo lectura: `INSPECTOR_CONEXION.cmd` (monitor), `MEDIR_RENDIMIENTO_GTG.cmd`, `PREPARAR_GTG_BIDATA_PRODUCCION.cmd`, `PROBAR_SUPABASE.cmd`;
  - para crear usuarios y dar permisos: `CREAR_ADMINISTRADOR.cmd`, `CREAR_USUARIO_EVENTURA.cmd`, `OTORGAR_*.cmd`;
  - el resto: `ACTUALIZAR_FUENTES_PRODUCTIVAS.cmd`, `CARGAR_A_SUPABASE.cmd`, `SUBIR_A_GITHUB.cmd`, `MOVER_DATOS_A_LOCAL.cmd`.
- **Logs (`logs/`):**
  - `backend.log`, solo con el logger `bd_mejorada` (ver §8);
  - `tiempos_peticiones.log`: una línea por petición, `fecha hora MÉTODO ruta STATUS ...`. Sirve para contar 5xx de verdad;
  - `togroup_batch_<id>.log`;
  - `chromedriver_*.log`;
  - `inspector_conexion.log`.
- **Salud:** `GET /api/health/live` (público). Por la entrada **pública** (regla 6), probar cada relay con `curl --resolve host:443:<ip>`. Las IP se obtienen con `nslookup <host> 8.8.8.8`.
- **Verificar un cambio:**
  - backend: `pytest` del área. Los tests exigen `EXCEL_PATH`/`ZK_PATH` existentes; en un worktree, pasar archivos vacíos de mentira;
  - frontend: `npm run typecheck`, `npm run lint` y `npm test`;
  - nunca `npm run build`;
  - subagentes `verificador`, `revisor` y `auditor-hash`.
- **Bitácora:** cada cambio agrega una línea en `docs/BITACORA_CAMBIOS.md` en el mismo commit. Si dos PR la tocan a la vez, hay conflicto: resolverlo conservando las dos líneas.

## 7. Reglas que no se rompen (resumen; texto completo en CLAUDE.md §1)

1. La carpeta `Documents\BD_MEJORADA` **es producción**:
   - siempre en `master` y limpia;
   - se trabaja en un `git worktree` aparte, con su rama y su PR;
   - git, desde Bash: en PowerShell da "Acceso denegado".
2. Nunca escribir en el XLSM ni en el ZK fuera del pipeline de guardado. No agregar fórmulas. No editar SQLite a mano. Nada de `reset --hard` ni `clean`.
3. CJ/CK/CL salen solo de sus tres servicios. Si falta el dato, el resultado es `BLOCKED_BY_ZK`: nunca inventar.
4. Conciliación: sin forzar, sin ignorar, sin restaurar automáticamente.
5. Configuración nueva en `.env`: apagada por defecto. Las claves solo van en el `.env` del servidor y nunca se imprimen.
6. Copilot: no reintentar en bucle un item que falló por el mismo motivo.
7. Credenciales de humanos: nunca las escribe Claude. Captchas y verificación de dispositivo (togroup), tampoco: se le piden al usuario.

## 8. Trampas conocidas (verificadas)

- **Falso OK del Funnel:** desde la PC servidora, el nombre `.ts.net` se resuelve dentro de Tailscale. Hay que probar cada relay público por separado. El 2026-11-06, el relay `199.38.181.54` falló de forma intermitente mientras `209.177.145.137` respondía: la mitad de las conexiones de los celulares fallaban.
- **"Error 500" de la mascota sin 5xx en el backend:** viene de Netlify o del Funnel. Contar con `tiempos_peticiones.log` (campo 5) antes de buscar el fallo en el código.
- **Logs perdidos:** `app/core/logging.py` pone el handler de archivo solo en el logger `bd_mejorada`, con `propagate=False`. Los módulos que usan `logging.getLogger(__name__)` (por ejemplo `repuestos_total_recolector` y `togroup_pipeline_service`) **no escriben en `backend.log`**.
- **AMS** (recolector): cada inicio de sesión de la cuenta compartida abre "Change Password (first login)". Se cierra con Cancel (`amsCerrarAvisoClave`), nunca con OK.
- **togroup** en un perfil nuevo: pide captcha + código a calidad@safari.com.pe ("Confiar en este dispositivo 30 días"). Se hace a mano una vez por perfil.
- **Selectores de togroup y AMS:**
  - en la página de equipo de togroup, los inputs de fila son **cantidades de pedido**: nunca escribir en `.r-table-row`;
  - las credenciales del recolector son `REPUESTOS_{TOGROUP,AMS}_{USUARIO,PASSWORD}` y las del bot están en su `config.json`; deben coincidir.
- **Tests que escriben en la base real:** un fixture de settings sin `META_DB_PATH` aislado escribe en la base de producción.
- **Docstrings y documentos viejos:** el estado productivo de `CLAUDE.md` §3 (ruta SMB, tabla A1:CL7623) ya no es el actual. Hoy los datos están en `C:\GTG_BIDATA_DATOS` y la base tiene unos 8200 productos según el log. Siempre comprobar con el `.env`, los logs y los hashes reales.
- **Memoria de la PC (7,8 GB):** con varios Chrome de Selenium abiertos queda menos de 1 GB libre, y Claude Code puede matar los procesos en segundo plano.

## 9. Cómo explorar el código sin gastar tokens

1. **graphify primero.** El grafo está en `C:\Users\Intel\Documents\GTG_GRAPHIFY`, un clon de master hecho solo con AST.
   - Si su `HEAD` ≠ `origin/master`: `git pull --ff-only && GRAPHIFY_BACKEND=none ~/.local/bin/graphify update .`
   - Luego `graphify query "<pregunta>" --budget 1200` (o las herramientas MCP `mcp__graphify__*`).
   - Nunca leer `GRAPH_REPORT.md` entero.
2. Después, grep puntual en el archivo indicado. Para un mapa por área, `docs/INDEX.md` (una línea por documento).
3. Historia: `docs/HISTORIAL_TECNICO_2026.md` y `docs/BITACORA_CAMBIOS.md`. Leer solo el fragmento que haga falta.
