# Informe completo del proyecto BD_MEJORADA / GTG.BIDATA

Documento de contexto para un orquestador externo (GitHub Copilot). Resume el estado real del proyecto a 2026-08-06. Fuente primaria: `CLAUDE.md` (raíz), `ESTADO_PROYECTO.md` (histórico detallado por etapa) y `docs/*.md`. Ante cualquier duda, esos archivos son la autoridad — este documento es un resumen, no los reemplaza.

---

## 1. Identidad y propósito

- **Nombre técnico interno** (carpetas, módulos, tablas, variables, bases SQLite): `BD_MEJORADA`. No se renombra.
- **Nombre visible en la interfaz** (confirmado 2026-08-06): **GTG.BIDATA** ("GTG" = "Glory To God"). Aplicado en login, sidebar/barra superior, PWA (manifest/título/instalación), mensajes de servidor. Frases "Cogito, ergo sum" / "Datos que se comprenden antes de transformarse." se mantienen en login y pie del sidebar. Ninguna de las dos frases ni "GTG"/"Glory To God" aparece dentro de la ficha técnica comercial reproducida — solo en la interfaz de la app.
- **Objetivo:** interfaz web responsive (PC + celular) para administrar la información técnica de productos hoy almacenada en Excel, sustituyendo progresivamente la lógica de hojas/macros por una aplicación real, sin sacrificar el Excel como fuente de datos hasta que se decida lo contrario.
- **Ruta local de desarrollo:** `C:\Users\Intel\Documents\BD_MEJORADA`. No es repositorio git.
- **Ruta futura de producción (red):** `\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA` (no usada todavía).

## 2. Las dos fuentes de datos Excel (siguen siendo la única fuente oficial)

| Archivo | Contenido | Hojas |
|---|---|---|
| `Información de datos técnicos.xlsm` | Libro principal, BD_PRODUCTOS + proyecto VBA | 9 hojas: BD_PRODUCTOS, Hoja1 (verificador manual de duplicados, no documentado originalmente por el usuario), FILTRO_PK, LOG_GESTION, AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD, INSTRUCCIONES_DASH, COMPLETITUD |
| `ZK_ORDENAMIENTO.xlsx` | Fuente de la columna VIGENTE | CONSULTA, SISTEMAS, TOTAL_ZK |

- **BD_PRODUCTOS** es la tabla maestra: tabla estructurada `data`, `A1:CL7572`, 90 columnas + 3 columnas vacías fuera de tabla (CM:CN:CO). 7,571 filas de productos reales.
- **Hash de integridad verificado idéntico en TODAS las sesiones hasta la fecha** (ninguna escritura real jamás sobre los originales):
  - `Información de datos técnicos.xlsm`: `8EF09F3F00730AD06E56A4A828EB528F0BF336847DE8AC7D687D2130DA9B2E10`
  - `ZK_ORDENAMIENTO.xlsx`: `14233C2DC11558358F0EAE921319602B6BF507935EBAF60F9BFCCF8716DD3A36`
- **Meta final confirmada (2026-08-04, NO ejecutada todavía):** al terminar el proyecto, el `.xlsm` conservará únicamente BD_PRODUCTOS; las otras 8 hojas se eliminan en una migración final independiente y auditable, con equivalente funcional ya definido en la app (detalle en `docs/ARQUITECTURA_PROPUESTA.md` sección 21).

## 3. Reglas de negocio clave (ya auditadas e implementadas en el backend)

- **Campo/Valor (columnas N:BW, 31 parejas):** Campo con contenido + Valor vacío = error bloqueante. Valor con contenido + Campo vacío = error bloqueante. Ambos vacíos = válido. Al menos una pareja completa es obligatoria por producto. Hueco intermedio = advertencia, no bloqueante.
- **Carac/Valor (BX:CH):** estructura distinta, campos fijos que la ficha web usa para reconocer secciones (Accesorio/Medida/Peso/Empaque + Carac5 casi sin uso, Carac6 sin uso). No exige textos literales, solo que el Valor exista.
- **AVANCE (CJ):** la fórmula legacy de Excel (uniforme en el 100% de filas) solo revisa K, L, M, el primer par N/O, BY, CA, CC, CE — **no las 31 parejas**. Limitación confirmada por observación directa. La app ya implementa la regla correcta con las 31 parejas (`avance_service.py`), documentada pero no migrada de vuelta al Excel todavía.
- **VIGENTE:** `VLOOKUP(Modelo, ZK_ORDENAMIENTO.xlsx!TOTAL_ZK, columna 9, 0)`, clave `TOTAL_ZK.CODIGO`. Si no se puede determinar, la carga futura debe **bloquearse**, nunca inventar un valor (confirmado con un producto ficticio de prueba en Etapa 3). La ruta externa cacheada en el Excel no coincide con la ruta UNC de producción — requiere reconfiguración explícita al migrar.
- **FT.WEB (CL):** AUTOPARTES/MAQUINARIA → SI si AVANCE vacío, NO si no. MERCHANDISING/OTROS/REPUESTOS → siempre SI. **No consulta VIGENTE** (decisión confirmada por el usuario: se mantiene así, sin cambios — es posible tener FT.WEB=SI con VIGENTE=DESCONTINUADO).
- **Nº ORDEN (CI):** se asigna como **máximo actual + 1** al agregar un producto nuevo (confirmado). La columna `ORDEN` (J) es distinta y NO es identificador; su función real sigue **pendiente de confirmación**.
- **VBA inspeccionado** (con `oletools`, solo lectura, autorizado): 10 módulos, 8 vacíos (incluye `ThisWorkbook`, sin auto-ejecución), 2 macros benignas (`FiltrarMasivo`, `FiltrarMasivoExacto`) que aplican `AdvancedFilter` — confirmó que **FILTRO_PK** es un prototipo manual de la futura función "Editar productos".

## 4. Arquitectura técnica

### 4.1 Backend (`backend/`, FastAPI, Python)

- Entorno virtual propio `backend/.venv` (nunca el Python global). Dependencias: `fastapi`, `uvicorn`, `pydantic`/`pydantic-settings`, `openpyxl`, `pytest`, `httpx` — sin ORM ni dependencias extra no justificadas.
- **Estructura:** `app/main.py`, `app/core/` (config, exceptions, logging, response, static_frontend, security_headers, rate_limit), `app/models/`, `app/services/` (~27 servicios), `app/utils/`, `app/api/routes/` (audit, auth, dashboard, health, history, metadata, products, save, status, validation).
- **Todo endpoint de negocio protegido con `require_admin`** salvo `"/"`, `POST /api/auth/login`, `GET /api/auth/status`, `GET /api/health/live`, `GET /api/health/ready`.
- **Caché en memoria de proceso** para BD_PRODUCTOS y ZK (`excel_reader.py`, `vigente_service.py`), invalidada por tamaño+fecha de archivo + TTL (1800 s), con "double-checked locking" para evitar recargas concurrentes redundantes (bug real corregido en Etapa 6).
- **Mapeo de columnas por encabezado real, nunca por letra fija** (`column_mapping.py`) — si la estructura de BD_PRODUCTOS cambia, falla explícito (`IncompatibleHeadersError`) en vez de continuar en silencio.
- **Escritura real del Excel: NUNCA vía `openpyxl.save()`** (round-trip RECHAZADO en Etapa 3: pierde el botón "FILTRAR" y todo valor cacheado de fórmula). En su lugar, **edición quirúrgica de XML dentro del ZIP** (`xlsm_xml_writer.py` + utilidades), que sustituye solo texto de celdas/filas concretas preservando VBA/gráficos/vínculos byte a byte — prototipo APROBADO en Etapa 4, con 5/5 pruebas de fidelidad.
- **Pipeline de guardado seguro** (Etapa 5, `safe_save_service.py`): preview inmutable (SQLite) → integridad → lock de recurso → backup con timestamp → temporal → escritor XML → verificación exhaustiva → reemplazo atómico (`os.replace()`) → historial externo → liberación de lock, con rollback automático ante fallo.
- **Historial externo:** SQLite estándar sin ORM, `data/bd_mejorada_meta.sqlite3` (sucesor de LOG_GESTION), también aloja `users`/`sessions`/`login_attempts` (autenticación real) y `previews`.
- **Autenticación real** (Etapa 6): `scrypt` + sal por usuario (nunca texto plano), sesiones opacas de alta entropía (nunca JWT, servidor solo guarda `sha256(secret:token)`), bloqueo temporal tras intentos fallidos. Cookie de sesión con `Secure` dinámico según `X-Forwarded-Proto` real (soporta HTTP local y HTTPS remoto sin tocar `.env`).
- **Rutas configurables:** ninguna ruta absoluta en código; todo sale de `.env`/`.env.example` (variables listadas en sección 6).
- **Interruptores de seguridad activos, sin excepción hasta la fecha:**
  - `WRITE_ENABLED=false`
  - `ALLOW_ORIGINAL_REPLACEMENT=false`
  - `POST /api/save/commit` responde siempre `401`/`503` (nunca `200`) — endpoint real, contrato documentado, pero deliberadamente inoperante.
  - `POST /api/save/dry-run` sí ejecuta el pipeline completo, pero solo sobre una copia aislada (`DRY_RUN_TARGET_PATH`), nunca el original.

### 4.2 Frontend (`frontend/`)

- **Stack:** React 19 + TypeScript + Vite 8 + React Router 7 + TanStack Query 5 + React Hook Form/Zod + Tailwind CSS v4.
- **Estructura por features** (`frontend/src/features/`): `add`, `audit`, `auth`, `dashboard`, `help`, `history`, `hybrid`, `products`, `search`, `settings` (más `api/`, `app/`, `components/`, `hooks/`, `styles/`, `types/`, `utils/`).
- **Páginas/flujos principales:** login, dashboard consolidado, búsqueda individual + masiva (workspace persistente), listado de solo lectura, edición de un producto (`ProductEditPage`), edición en grilla tipo Excel (`ProductExcelGrid`, AG Grid Community, en `/productos-grilla`), agregar productos (TSV + vista de grilla), modo híbrido, panel de auditoría previa reutilizable, dry-run, historial, ayuda, estado técnico.
- **Grilla tipo Excel Nivel 2:** AG Grid Community (MIT) cubre edición de celda/navegación/Supr/deshacer-rehacer/columnas fijadas/virtualización de forma nativa; **selección de rango y portapapeles avanzado NO están en la edición Community** (son de pago) — implementados a mano (`useRangeSelection.ts`, `useGridClipboard.ts`), sin dependencias comerciales. Columnas calculadas (Nº ORDEN/AVANCE/VIGENTE/FT.WEB) siempre de solo lectura. En celular (<768px) la grilla se oculta a favor de enlaces al editor de un producto y a la búsqueda. Carga con `React.lazy` (bundle principal ~142 KB gzip).
- **Vista previa de ficha técnica** (Etapa 9): componente único `TechnicalSheetPreview.tsx`, reutilizado por Editar/Grilla/Agregar/Híbrido/Auditoría — nunca copiado. Capa de revisión (`PreviewReviewOverlay`, `TechnicalSpecificationList` con `revisionActiva`) marca errores Campo/Valor exactos con "Ir al campo" (foco real), separada del documento comercial (nunca se inyecta un mensaje de error dentro de la ficha reproducida). Sin logotipo gráfico SAFARI (decisión del usuario), solo pie textual.
- **Workspace de búsqueda + edición persistente** (`searchWorkspace.ts`, espejado en `sessionStorage`, nunca `localStorage` ni datos sensibles): sobrevive a navegar fuera y volver; `ProductEditPage` remontado por `key={modelo}` para Anterior/Siguiente sin heredar estado.
- **PWA instalable, no funcional offline para datos:** `vite-plugin-pwa`, `NetworkOnly` estricto para toda `/api/*`, deshabilitada en `npm run dev`.
- **Identidad visual:** paleta marfil/azul petróleo/verde azulado(válido)/ámbar(pendiente)/rojo(error)/morado(calculado)/gris carbón, con glassmorphism moderado solo en superficies de navegación/identidad (login, header, sidebar) — **nunca en AG Grid ni en la ficha técnica comercial**.

### 4.3 Producción local de un solo origen

- `backend/app/core/static_frontend.py` sirve `frontend/dist` bajo el mismo host:puerto que `/api/*` (`http://127.0.0.1:8000`), sin CORS entre ambos, con fallback SPA para React Router.
- `backend/app/core/security_headers.py`: CSP/nosniff/Referrer-Policy/Permissions-Policy/X-Frame-Options en toda respuesta (CSP exenta en `/docs`/`/redoc` por incompatibilidad con Swagger UI).
- Config: `FRONTEND_DIST_DIR` (opcional), `API_DOCS_ENABLED` (para apagar documentación pública).

### 4.4 Publicación remota (prueba real ejecutada, luego desactivada)

- **Tailscale Funnel** (2026-08-06): solución elegida para acceso remoto gratuito, sin dominio propio ni Cloudflare ni puertos de router abiertos. Backend detrás de proxy real (`uvicorn --proxy-headers --forwarded-allow-ips=127.0.0.1`), `TrustedHostMiddleware` con hostname real inyectado en runtime (nunca a mano), rate limiting en memoria (`rate_limit.py`), HSTS condicional, CSRF cubierto por `SameSite=Lax` (Funnel no introduce un segundo origen).
- **Prueba remota real completada de punta a punta** (URL HTTPS pública real, certificado válido, Playwright real contra la URL pública) y **Funnel desactivado limpiamente al terminar**. No es un estado persistente — para reactivar remoto hay que correr `INICIAR_GTG_BIDATA_REMOTO.cmd` de nuevo.
- **Limitación real de Funnel documentada:** el túnel serializa fuertemente streams HTTP/2 concurrentes — 4 llamadas paralelas del dashboard tardaban ~16s cada una en vez de resolverse casi juntas. Mitigado del lado de la app con `GET /api/dashboard/complete` (ver 4.5).
- Un puerto Tailscale Serve preexistente y ajeno a este proyecto (5443) fue detectado y **nunca tocado**.

### 4.5 Optimización de rendimiento del dashboard

`GET /api/dashboard/complete` reemplaza 4 llamadas paralelas que recorrían las 7,571 filas cada una de forma independiente (~18.4s secuencial total) por una sola pasada agregada (~3.9s sin caché, ~9ms con caché), con el mismo patrón de invalidación por huella de origen que el resto de las cachés. Endpoints anteriores conservados por compatibilidad.

## 5. Estado de las pruebas (última cifra conocida, 2026-08-06)

- **Backend:** 549 pruebas totales, 548 en verde, 1 flake preexistente y ajeno confirmado (`test_retention_service.py`, intermitente, no relacionado con ningún cambio reciente). Comando: `backend/.venv/Scripts/python.exe -m pytest backend/tests -v`.
- **Frontend:** 179 pruebas Vitest/RTL, todas en verde (1 prueba de `ProductExcelGrid.test.tsx` documentada como flaky en jsdom por timing de AG Grid — investigada a fondo en la Fase E, causa raíz confirmada como limitación de `userEvent`+jsdom, no defecto de producción).
- **E2E Playwright:** múltiples specs (login/dashboard/búsqueda/edición/grilla/ficha técnica/workspace/routing/remoto), multi-proyecto desktop 1440px / móvil 390px. Todos en verde tras el ajuste de navegación por URL en `workspace.spec.ts`. Un problema real y preexistente confirmado (no de ninguna fase reciente): `search.spec.ts` falla en el proyecto `mobile-390` porque su `beforeEach` hace clic en un enlace que vive dentro de un drawer cerrado en móvil — deuda documentada, no corregida (fuera de alcance de la sesión que la encontró).
- Lint y typecheck de frontend: limpios (0 errores, 6 advertencias preexistentes). Build de producción reproducible.

## 6. Configuración (`.env`, ver `.env.example` — sin credenciales reales en el repo)

Grupos de variables relevantes: rutas de Excel/directorios de trabajo (`EXCEL_PATH`, `ZK_PATH`, `BACKUP_DIR`, `TEMP_DIR`, `LOG_DIR`, `REPORT_DIR`); backend (`CORS_ORIGINS`, `EXCEL_CACHE_TTL_SECONDS=1800`, `MAX_BULK_SEARCH_ITEMS`); guardado seguro (`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`, `DRY_RUN=true`, `DRY_RUN_TARGET_PATH`, `LOCK_*`, `PREVIEW_EXPIRE_MINUTES`); retención (`BACKUP_RETENTION_*`, `TEMP_RETENTION_HOURS`, `FAILED_ARTIFACT_RETENTION_DAYS`); rutas de producción/red (`PRODUCTION_ROOT`, `PRODUCTION_ZK_PATH`, no usadas todavía); autenticación (`AUTH_ENABLED`, `SESSION_SECRET` — vacío en dev/test, obligatorio fuera de eso, `SESSION_EXPIRE_MINUTES`, `AUTH_COOKIE_*`, `MAX_LOGIN_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES`); imágenes de producto (`PRODUCT_IMAGES_SAFARI_DIR`/`PRODUCT_IMAGES_AUTOPARTES_DIR`, opcionales — no bloquean el arranque a diferencia de `EXCEL_PATH`/`ZK_PATH`); origen único/PWA (`FRONTEND_DIST_DIR`, `API_DOCS_ENABLED`); remoto (`ALLOWED_HOSTS`, `TRUSTED_PROXY_IPS`, `RATE_LIMIT_ENABLED` — el hostname real de Funnel nunca se escribe a mano, lo inyecta el script en runtime).

## 7. Scripts operativos (raíz del proyecto)

- **Producción local (`.cmd`, sin PowerShell):** `CONSTRUIR_FRONTEND.cmd`, `INICIAR_BD_MEJORADA_PRODUCCION.cmd`, `ESTADO_BD_MEJORADA_PRODUCCION.cmd`, `DETENER_BD_MEJORADA_PRODUCCION.cmd`.
- **Desarrollo (`.cmd`):** `INICIAR_BD_MEJORADA.cmd`, `ESTADO_BD_MEJORADA.cmd`, `DETENER_BD_MEJORADA.cmd`.
- **Remoto (`.cmd`, usan `scripts/tailscale_remote_helper.py`):** `DIAGNOSTICAR_GTG_BIDATA_REMOTO.cmd` (solo lectura), `INICIAR_GTG_BIDATA_REMOTO.cmd`, `ESTADO_GTG_BIDATA_REMOTO.cmd`, `DETENER_GTG_BIDATA_REMOTO.cmd`.
- **Administrador:** `CREAR_ADMINISTRADOR.cmd` (envoltorio de `scripts/create_admin.py create|reset-password|deactivate|activate|status` — contraseña siempre oculta en terminal, nunca por argumento).
- **PowerShell equivalentes (Etapa 7):** `scripts/start_development.ps1`, `stop_development.ps1`, `check_status.ps1`, `run_acceptance.ps1`.
- Todos los scripts descubren PID vía `netstat -ano` (nunca WMIC/PowerShell para eso) y solo detienen procesos que ellos mismos iniciaron (registrados en `logs/*.pid`).

## 8. Restricciones permanentes (aplican a cualquier sesión futura, incluida esta)

- Nunca modificar, guardar, mover ni renombrar los Excel sin autorización explícita del usuario para esa acción concreta.
- Nunca escribir en las rutas de red/producción sin autorización explícita.
- Nunca ejecutar macros ni usar COM de Excel sin autorización.
- Nunca convertir XLSM a XLSX ni arriesgar el proyecto VBA.
- Nunca eliminar hojas del Excel sin autorización explícita y sin confirmar ausencia de dependencias VBA.
- Nunca normalizar/compactar/"limpiar" datos de producción sin pedido explícito.
- Nunca inventar reglas de negocio: lo no confirmado se marca `PENDIENTE DE CONFIRMACIÓN`.
- Nunca guardar contraseñas reales en código, `.env.example`, documentación, logs o reportes.
- Política de respaldos obligatoria para cualquier escritura real futura: backup con timestamp → temporal → verificación → reemplazo atómico → registro con la ruta del backup.
- Política de auditoría obligatoria: previa (mostrada al usuario) y posterior (registrada) para toda escritura futura.
- Ninguna ruta absoluta se escribe directamente en componentes de la app — todo sale de configuración centralizada.

## 9. Preguntas de negocio aún abiertas (no bloquean desarrollo)

1. Función real de la columna `ORDEN` (J) — distinta de Nº ORDEN, valores bajos muy repetidos, no es identificador.
2. Si `Hoja1` y/o `FILTRO_PK` (función ya conocida: prototipo de filtrado) se conservan, migran o descartan en la limpieza final del Excel.
3. Cruce informativo "FT.WEB=SI ∩ errores Campo/Valor en Campo2..31" — dato base ya extraído, cálculo final no ejecutado (no bloqueante, FT.WEB se mantiene sin cambios por decisión ya tomada).

## 10. Lo que NUNCA ha ocurrido hasta la fecha (invariantes verificados en cada sesión)

- Ningún endpoint ha reemplazado el `.xlsm` o `.xlsx` original — `POST /api/save/commit` jamás respondió `200`.
- Ninguna macro se ha ejecutado.
- `openpyxl.save()`/`save_as()` nunca se usó en código de producción (solo en scripts de prueba, sobre copias en `temp/`).
- Los hashes SHA-256 de ambos Excel son idénticos desde la primera sesión (2026-08-04) hasta la más reciente (2026-08-06), verificados en cada fase.
- Nunca se accedió a `\\192.168.2.30\...` (ruta de producción).
- Tailscale Funnel, cuando se activó, quedó desactivado al cerrar cada sesión — no hay exposición pública persistente.

## 11. Próximo paso lógico (según el propio historial documentado, no una recomendación nueva)

El proyecto tiene ya: lectura completa, auditoría previa, edición quirúrgica de XML probada, pipeline de guardado seguro diseñado y probado en dry-run, autenticación real, frontend completo (incluida grilla tipo Excel y ficha técnica), PWA/producción local de un solo origen, y una prueba de publicación remota exitosa. El paso que falta y que todavía no se ha autorizado es **habilitar `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` para el primer commit real** sobre una copia de producción — decisión pendiente exclusivamente del usuario, no técnica.

---

*Generado el 2026-08-06 a partir de `CLAUDE.md` y `ESTADO_PROYECTO.md` del propio proyecto. Para el detalle exhaustivo de cualquier sección, consultar el documento `docs/*.md` referenciado en cada punto.*
