# BD_MEJORADA

Interfaz web responsive (en construcción progresiva) para administrar la información técnica de productos hoy almacenada en Excel. El Excel sigue siendo la fuente oficial de datos durante todo este desarrollo.

## Estado actual

**Fase de mejora UX/rendimiento remoto (2026-08-06, no consume número de Etapa).** Corrige 4 problemas reales detectados por el usuario probando vía Tailscale Funnel: (1) dashboard lento -- nuevo endpoint consolidado `GET /api/dashboard/complete` (una sola pasada sobre los 7.571 productos en vez de 5 llamadas independientes: ~18.4s → ~3.9s sin caché → ~9ms con caché de proceso, ver `docs/DASHBOARD_REMOTE_OPTIMIZATION.md`); (2) la ficha propuesta ahora señala la fila Campo/Valor exacta con error, apagable, sin alterar la plantilla comercial (`docs/TECHNICAL_SHEET_ERROR_REVIEW.md`); (3) workspace de búsqueda masiva + edición persistente en memoria de sesión -- ya no se pierde la lista/selección al editar un producto y volver, con Anterior/Siguiente y auditoría conjunta de cambios acumulados (`docs/SEARCH_EDIT_WORKSPACE.md`); (4) rediseño visual con glassmorphism moderado en login/AppShell, nunca sobre AG Grid ni la ficha técnica (`docs/GTG_BIDATA_VISUAL_SYSTEM.md`). Checklist de aceptación en `docs/REMOTE_UX_ACCEPTANCE_CHECKLIST.md`. **Escritura real sigue deshabilitada** (`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `POST /api/save/commit` sigue `503`/`401`); ningún Excel se modificó.

Fase PWA / origen único (histórica, 2026-08-05). BD_MEJORADA es ahora una PWA instalable (manifest, service worker restringido al cascarón, `NetworkOnly` para toda `/api/*`, aviso de actualización controlada) y puede correr en modo "producción local de un solo origen": FastAPI sirve el frontend compilado (`frontend/dist`) bajo el mismo host:puerto que la API (`http://127.0.0.1:8000`, sin CORS entre ambos). Scripts `.cmd` nuevos (sin PowerShell): `CONSTRUIR_FRONTEND.cmd`, `INICIAR_BD_MEJORADA_PRODUCCION.cmd`, `ESTADO_BD_MEJORADA_PRODUCCION.cmd`, `DETENER_BD_MEJORADA_PRODUCCION.cmd`, más los equivalentes de desarrollo (`INICIAR_BD_MEJORADA.cmd`, `ESTADO_BD_MEJORADA.cmd`, `DETENER_BD_MEJORADA.cmd`) y `CREAR_ADMINISTRADOR.cmd`. **No se instaló Cloudflare, no se abrió ningún puerto público, no se accedió a producción, `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` siguen en `false`.** Ver `docs/PWA_IMPLEMENTATION.md`, `docs/SINGLE_ORIGIN_ARCHITECTURE.md`, `docs/LOCAL_PRODUCTION_BUILD.md`, `docs/PWA_SECURITY_MODEL.md`, `docs/PWA_INSTALLATION_GUIDE.md` y `docs/FUTURE_CLOUDFLARE_PREREQUISITES.md`.

Etapa 9 (histórica): vista previa de ficha técnica. `TechnicalSheetPreview` (componente único, reutilizado por Editar, la grilla, Agregar, Híbrido y Auditoría previa) reproduce visualmente la ficha técnica comercial (fiel al PDF de referencia, sin logotipo gráfico SAFARI -- decisión confirmada, solo pie textual) a partir de datos en memoria, con selector Actual/Propuesta, zoom, panel de errores separado del documento, y la imagen del producto servida de forma segura por SKU desde `GET /api/products/{sku}/image` (nunca expone rutas locales). Ver `docs/TECHNICAL_SHEET_PREVIEW_USER_GUIDE.md` (guía de uso) y `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md` (arquitectura). **Escritura real sigue deshabilitada.**

Etapa 8 (histórica): experiencia de edición tipo Excel Nivel 2 (grilla multi-fila). Grilla editable (`ProductExcelGrid`, AG Grid Community 36.1.0 MIT) integrada en "Editar en grilla" (`/productos-grilla`, nueva) y como vista secundaria en Agregar/Híbrido -- navegación de teclado, copiar/pegar de rangos (implementado a mano, sin funciones de pago), Supr/deshacer/rehacer, selector de columnas, filtros, columnas calculadas protegidas y resaltado de errores Campo/Valor. Ver `docs/EXCEL_GRID_USER_GUIDE.md` (manual de uso) y `docs/FRONTEND_ARCHITECTURE.md` sección 7-bis (arquitectura). **Escritura real sigue deshabilitada.** Detalle completo en `ESTADO_PROYECTO.md` sección "ETAPA 8".

Etapa 7 (histórica): creación segura del administrador real, validación local de la interfaz y preparación operativa. CLI de administrador ampliado (`scripts/create_admin.py`: `create`/`reset-password`/`deactivate`/`activate`/`status`, ver `docs/ADMIN_MANAGEMENT.md`), scripts operativos de PowerShell para iniciar/detener/verificar la app (`scripts/start_development.ps1`, `stop_development.ps1`, `check_status.ps1`, `run_acceptance.ps1`, ver `docs/LOCAL_RUN_GUIDE.md`), y validación end-to-end real (login, dashboard, búsqueda, edición, auditoría previa, dry-run, historial) con un administrador de fixture desechable. Checklist de aceptación manual en `docs/LOCAL_ACCEPTANCE_CHECKLIST.md`, reporte completo en `docs/ETAPA7_ACCEPTANCE_REPORT.md`.

Etapa 6 (histórica): autenticación real de administrador + frontend responsive. Backend con login/sesiones/bloqueo por fuerza bruta (`docs/AUTHENTICATION.md`) protegiendo todos los endpoints de negocio; frontend React + TypeScript + Vite completo (dashboard, búsqueda, edición, alta, modo híbrido, auditoría previa, dry-run, historial, ayuda, estado técnico -- `docs/FRONTEND_ARCHITECTURE.md`, `docs/RESPONSIVE_DESIGN.md`). **El guardado real sobre el Excel sigue deshabilitado** (`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `POST /api/save/commit` siempre `503`) -- el frontend solo usa lectura, auditoría previa y dry-run sobre copias aisladas. Ver `ESTADO_PROYECTO.md` (sección "ETAPA 7") para el detalle completo, `backend/README.md` para la API, y `frontend/README.md` para la interfaz.

Etapas previas: guardado seguro/concurrencia/historial externo (Etapa 5, `docs/SAFE_SAVE_PIPELINE.md`, `docs/EXTERNAL_AUDIT_LOG.md`), prototipo de edición quirúrgica del XML (Etapa 4, **APROBADO** — `docs/XML_WRITER_PROTOTYPE.md`), round-trip del XLSM con `openpyxl.save()` (**RECHAZADO** — `docs/ROUNDTRIP_XLSM.md`) y servicio de auditoría previa (EDIT/ADD/HYBRID) en memoria (Etapa 3).

**Arquitectura objetivo final confirmada (2026-08-04), NO ejecutada:** el Excel conservará al final del proyecto **exclusivamente la hoja BD_PRODUCTOS**; las 8 hojas restantes (Hoja1, FILTRO_PK, LOG_GESTION, AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD, INSTRUCCIONES_DASH, COMPLETITUD) se eliminarán en una migración final independiente, cada una con su equivalente ya definido en la aplicación. Ninguna hoja, macro, botón, gráfico ni vínculo se ha tocado todavía — ver `docs/ARQUITECTURA_PROPUESTA.md` sección 21 para el detalle completo y las condiciones de entrada.

## Estructura del repositorio

```
BD_MEJORADA/
├── Información de datos técnicos.xlsm   # libro principal (fuente oficial, NO tocar sin autorización)
├── ZK_ORDENAMIENTO.xlsx                  # fuente de VIGENTE (NO tocar sin autorización)
├── backend/        # API FastAPI (Etapas 2-6, con autenticación real) -- ver backend/README.md
├── frontend/        # interfaz React + TypeScript + Vite (Etapa 6) -- ver frontend/README.md
├── backups/         # respaldos generados por la app
├── logs/            # logs de la app
├── temp/            # archivos temporales de escritura segura
├── docs/            # documentación técnica y de negocio (ver abajo)
├── scripts/         # scripts de auditoría de solo lectura
├── reports/         # salidas JSON de los scripts de auditoría
├── CLAUDE.md         # contexto permanente para asistentes IA
├── ESTADO_PROYECTO.md # estado de la última ejecución
├── .env.example
└── .gitignore
```

## Documentación

- `docs/TECHNICAL_SHEET_INLINE_EDITING.md` — edición directa desde la ficha técnica (2026-08-29): solo PROPUESTA, sin estado duplicado.
- `docs/PRODUCT_IMAGE_BACKGROUND_PROCESSING.md` — clasificación y procesamiento local del fondo de imágenes de producto (2026-08-29).
- `docs/GRID_EXPORT_ACTIONS.md` — exportar/editar-en-grilla reutilizable desde cualquier listado (2026-08-29).
- `docs/UPDATE_DATA_ARCHITECTURE.md` — vista de conjunto de ACTUALIZAR DATA: capas, modos, plan inmutable, comparación de tres vías.
- `docs/UPDATE_DATA_BATCH_XML_WRITER.md` — escritor XML por lote (`write_plan_batch`), su algoritmo y su equivalencia byte a byte con el escritor celda a celda.
- `docs/UPDATE_DATA_PERFORMANCE.md` — mediciones reales: 11,5× en el escritor, los tres modos a escala real y qué NO se midió.
- `docs/UPDATE_DATA_SECURITY.md` — barreras de ACTUALIZAR DATA: por qué no hay vía de escritura a producción.
- `docs/DASHBOARD_REMOTE_OPTIMIZATION.md` — causa real de la lentitud del dashboard y el endpoint consolidado que la corrige, con mediciones.
- `docs/TECHNICAL_SHEET_ERROR_REVIEW.md` — capa de revisión de errores Campo/Valor exactos dentro de la ficha propuesta.
- `docs/SEARCH_EDIT_WORKSPACE.md` — workspace de búsqueda masiva + edición persistente en memoria de sesión.
- `docs/GTG_BIDATA_VISUAL_SYSTEM.md` — sistema visual con glassmorphism moderado (login/AppShell), tokens y límites.
- `docs/REMOTE_UX_ACCEPTANCE_CHECKLIST.md` — checklist de aceptación de la fase UX remota.
- `docs/PWA_IMPLEMENTATION.md` — implementación real de la PWA (manifest, iconos provisionales, service worker, actualización controlada).
- `docs/SINGLE_ORIGIN_ARCHITECTURE.md` — cómo FastAPI sirve el frontend compilado bajo el mismo origen que la API.
- `docs/LOCAL_PRODUCTION_BUILD.md` — build de producción, scripts `.cmd`, hallazgo y corrección real de esta fase.
- `docs/PWA_SECURITY_MODEL.md` — política de caché, cabeceras de seguridad, servidor no disponible, health público/protegido.
- `docs/PWA_INSTALLATION_GUIDE.md` — instalación en escritorio/Android/iPhone.
- `docs/FUTURE_CLOUDFLARE_PREREQUISITES.md` — requisitos para una publicación futura (nada ejecutado).
- `docs/AUDITORIA_EXCEL.md` — hallazgos completos de la auditoría de ambos Excel.
- `docs/DICCIONARIO_DATOS.md` — diccionario de datos de BD_PRODUCTOS, columna por columna.
- `docs/REGLAS_NEGOCIO.md` — reglas confirmadas, observadas, inferidas y pendientes.
- `docs/ARQUITECTURA_PROPUESTA.md` — arquitectura técnica propuesta (no implementada).
- `docs/PLAN_PRUEBAS.md` — plan de pruebas para las próximas etapas.
- `docs/MAPA_DEPENDENCIAS.md` — dependencias entre hojas y orden de migración recomendado.
- `docs/ROUNDTRIP_XLSM.md` — prueba controlada de round-trip del `.xlsm` (Etapa 3): resultado RECHAZADO, con evidencia completa.
- `docs/XML_WRITER_PROTOTYPE.md` — escritor XML quirúrgico (Etapa 4): resultado APROBADO, con evidencia completa.
- `docs/SAFE_SAVE_PIPELINE.md` — flujo de guardado seguro (Etapa 5): estados, integridad, lock, respaldo, verificación, reemplazo atómico, rollback, dry-run.
- `docs/EXTERNAL_AUDIT_LOG.md` — historial externo SQLite (Etapa 5), sucesor de LOG_GESTION.
- `docs/AUTHENTICATION.md` — autenticación real de administrador (Etapa 6): contraseñas, sesiones, bloqueo por fuerza bruta, endpoints, bootstrap.
- `docs/FRONTEND_ARCHITECTURE.md` — arquitectura del frontend (Etapa 6): tecnologías, estructura, cliente HTTP, decisiones documentadas (p. ej. por qué no hay librería de grilla).
- `docs/RESPONSIVE_DESIGN.md` — diseño responsive (Etapa 6): puntos de referencia probados, layout, hallazgo de rendimiento del dashboard.
- `docs/USER_GUIDE.md` — guía de usuario final de la aplicación web (Etapa 6).
- `docs/ADMIN_MANAGEMENT.md` — gestión del administrador vía CLI (Etapa 7): crear, consultar, cambiar contraseña, activar/desactivar, recuperación.
- `docs/LOCAL_RUN_GUIDE.md` — guía paso a paso para levantar y probar la app en local (Etapa 7).
- `docs/LOCAL_ACCEPTANCE_CHECKLIST.md` — checklist de aceptación manual (Etapa 7).
- `docs/ETAPA7_ACCEPTANCE_REPORT.md` — reporte de aceptación de la Etapa 7.

## Requisitos ya verificados en el entorno

- Python 3.10.11, con `openpyxl` 3.1.5 y `pandas` 2.3.3 ya instalados.
- `oletools` 0.60.2 instalado con autorización del usuario (2026-08-04) para inspección de solo lectura del proyecto VBA (no ejecuta macros).
- Git 2.55.0 disponible, pero **esta carpeta no es todavía un repositorio Git** (no se inicializó, según indicación de no hacerlo sin necesidad).

## Cómo ejecutar la auditoría (solo lectura, no modifica los Excel)

```
python scripts/audit_workbook.py "Información de datos técnicos.xlsm" --json reports/audit_workbook_raw.json
python scripts/audit_bd_productos.py "Información de datos técnicos.xlsm" --json reports/audit_bd_productos_raw.json
python scripts/audit_zk_vigente.py "Información de datos técnicos.xlsm" "ZK_ORDENAMIENTO.xlsx" --json reports/audit_zk_vigente_raw.json
```

Ninguno de estos scripts llama `.save()` sobre los libros.

## Cómo levantar el backend

```
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --reload --app-dir backend --host 127.0.0.1 --port 8000
backend/.venv/Scripts/python.exe -m pytest backend/tests -v
```

Documentación interactiva en `http://127.0.0.1:8000/docs`. Detalle completo en `backend/README.md`.

## Cómo levantar el frontend

```
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

**Usa `127.0.0.1` en ambos (backend y frontend), no `localhost`** — de lo contrario el navegador trata ambos orígenes como sitios distintos y la cookie de sesión no viaja entre ellos (ver `docs/AUTHENTICATION.md` sección 3). Antes de iniciar sesión, crea el administrador inicial:

```
backend\.venv\Scripts\python.exe scripts\create_admin.py create --username admin
```

O, más simple, usa los scripts operativos de la Etapa 7 (validan entorno, arrancan ambos servidores, guardan PID, nunca matan procesos ajenos):

```
.\scripts\start_development.ps1
.\scripts\check_status.ps1
.\scripts\stop_development.ps1
```

Detalle completo en `frontend/README.md` y `docs/LOCAL_RUN_GUIDE.md`.

## Producción local (un solo origen, PWA) — sin PowerShell

```
CONSTRUIR_FRONTEND.cmd
INICIAR_BD_MEJORADA_PRODUCCION.cmd
ESTADO_BD_MEJORADA_PRODUCCION.cmd
DETENER_BD_MEJORADA_PRODUCCION.cmd
```

Sirve el frontend compilado y la API bajo `http://127.0.0.1:8000` (un solo proceso, un solo puerto, bind exclusivo a `127.0.0.1`). Ver `docs/LOCAL_PRODUCTION_BUILD.md` para el detalle paso a paso. Los equivalentes de desarrollo (`INICIAR_BD_MEJORADA.cmd`/`ESTADO_BD_MEJORADA.cmd`/`DETENER_BD_MEJORADA.cmd`) y de administrador (`CREAR_ADMINISTRADOR.cmd`) también son `.cmd` puro, sin PowerShell.

## Prueba remota (Tailscale Funnel) — sin PowerShell

```
DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd
INICIAR_GTG_BIDATA_REMOTO.cmd
ESTADO_GTG_BIDATA_REMOTO.cmd
DETENER_GTG_BIDATA_REMOTO.cmd
```

Publica `http://127.0.0.1:8000` a través de una URL HTTPS pública de Tailscale Funnel (`https://<dispositivo>.<tailnet>.ts.net`), sin abrir puertos del router, sin dominio propio y sin Cloudflare. Escritura real permanece deshabilitada. Ver `docs/TAILSCALE_FUNNEL_DEPLOYMENT.md`, `docs/TAILSCALE_FUNNEL_SECURITY.md`, `docs/TAILSCALE_FUNNEL_OPERATIONS.md`, `docs/REMOTE_TEST_CHECKLIST.md` y `docs/REMOTE_INCIDENT_RESPONSE.md`. Funnel se apaga siempre al terminar la prueba, nunca queda activo entre sesiones sin autorización explícita.

## Restricciones vigentes

No modificar, guardar, mover, renombrar ni convertir los dos archivos Excel sin autorización explícita para esa acción concreta. No escribir en las rutas de red de producción. Ver `CLAUDE.md` para la lista completa.

## Conciliación administrativa y precheck de guardado (2026-08-24)

Si el XLSM productivo está abierto en Microsoft Excel, el guardado se detiene
**antes** de crear respaldo o archivo temporal (`FILE_IN_USE`) y la interfaz
ofrece **Comprobar nuevamente** — no queda nada que reconciliar.

Cuando aun así una operación no puede confirmar en qué estado quedó el
archivo, se resuelve desde `/administracion/conciliacion` (responsive, apta
para celular): diagnóstico determinista sobre hashes y celdas reales →
veredicto → reautenticación → confirmación escrita. Sin CMD, sin SQLite, sin
acceso al servidor.

- `docs/FILE_LOCK_PRECHECK.md` — la comprobación y por qué `WinError 5` no
  significaba falta de permisos.
- `docs/ADMINISTRATIVE_RECONCILIATION.md` — clasificador, evidencia y reglas.
- `docs/SMART_ERROR_HANDLING.md` — taxonomía de errores y recomendaciones.
- `docs/RECONCILIATION_USER_GUIDE.md` — guía para el administrador.
- `docs/RECONCILIATION_INCIDENT_RUNBOOK.md` — runbook para `INDETERMINATE`.

**No existe ningún botón ni endpoint de "forzar", "ignorar" o "desbloquear".**
Un diagnóstico indeterminado permanece bloqueado hasta revisión técnica.

## Migración global CJ/CK/CL (2026-08-24)

AVANCE, VIGENTE y FT. WEB pasan de **fórmula heredada** a **valor calculado por
GTG.BIDATA** en las 7.622 filas. Con eso, las tres columnas dejan de depender de
`BUSCARV`, del vínculo externo a `ZK_ORDENAMIENTO.xlsx` y de que Excel
recalcule: pasan a ser datos. `Nº ORDEN` no se toca.

Se ejecuta desde `/administracion/migracion-columnas-calculadas` (responsive,
apta para celular): auditar → revisar diferencias → generar una **copia** para
validar en Excel. **Esta fase no modifica producción y no puede hacerlo**: no
existe endpoint, botón ni script de reemplazo, y una prueba lo verifica
enumerando el esquema OpenAPI.

Las reglas no se redefinen: CJ sale de `avance_service`, CK de
`vigente_service` y CL de `ft_web_service`, los mismos módulos que ya usa el
guardado de una fila. La fórmula legacy **no se replica**: solo revisaba
`Campo1`/`Valor1` y la regla aprobada revisa las 31 parejas. Las diferencias que
eso produce se clasifican por su naturaleza (mejora de redacción, mejora de
regla, dato desactualizado), nunca como errores indistintos.

- `docs/GLOBAL_CALCULATED_COLUMNS_MIGRATION.md` — mecánica, garantías y API.
- `docs/GLOBAL_CJ_CK_CL_AUDIT.md` — cifras reales de la auditoría del 2026-08-24.
- `docs/GLOBAL_CJ_CK_CL_MANUAL_VALIDATION.md` — qué revisar en Excel.
- `docs/EXCEL_EXPORT_IMPORT_FUTURO.md` — exportación XLSX y refresco desde ZK,
  documentados y **no implementados**.

## Saneamiento de calcChain (2026-08-24)

Un guardado real correcto dejó tres entradas obsoletas en la caché de cálculo
del XLSM productivo (`xl/calcChain.xml`), y Microsoft Excel lo reparó
automáticamente al abrirlo -- sin pérdida de datos. Se corrigió el escritor
(la eliminación de esa caché ya no depende del modo de la operación), se
añadió una auditoría de coherencia como red de seguridad antes de cualquier
reemplazo, y se saneó el archivo productivo tras validar una copia y
confirmarla manualmente en Excel.

- `docs/CALCCHAIN_INCIDENT_20260824.md` -- diagnóstico forense completo.
- `docs/CALCCHAIN_SANITIZATION.md` -- el mecanismo y la corrección permanente.

**Hash productivo verificado actual:**
`17720BECB3CC270DDE1F6CACA96DFBD143229ED6F64256A5476992D0D12A7299`.
