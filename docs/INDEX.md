# Indice de docs/

Mapa de esta carpeta, una linea por documento. Empezar por `CLAUDE.md` (raiz);
aqui solo se busca el detalle de un area. Consultar el fragmento necesario, no
el archivo completo.

- [[BITACORA_CAMBIOS]] -- una linea por cambio: commit, desplegado, pendiente
- [[DECISIONES_ACTIVAS]] -- detalle de cada decision vigente y pendiente (era la seccion 4 de CLAUDE.md)
- [[SOPORTE_SIN_JHORDY]] -- soporte cuando Jhordy no esta: arrancar/detener, sintoma -> que hacer, actualizar, volver atras, cuando escalar

## Guardado, respaldo y estado productivo
- [[SAFE_SAVE_PIPELINE]] -- guardado seguro (Etapa 5)
- [[SMART_ERROR_HANDLING]] -- manejo de errores de guardado
- [[FILE_LOCK_PRECHECK]] -- precheck de archivo abierto o bloqueado
- [[ROUNDTRIP_XLSM]] -- ida y vuelta del XLSM
- [[XML_WRITER_PROTOTYPE]] -- prototipo del escritor XML
- [[ACTUALIZACION_FUENTES_PRODUCTIVAS]] -- actualizar los dos Excel hacia la carpeta productiva
- [[MIGRACION_XLSM_SOLO_BD_PRODUCTOS]] -- migracion a una sola hoja
- [[CONVIVENCIA_LEGACY_Y_GTG_BIDATA]] -- archivo legacy vs administrado
- [[EXTERNAL_LINKS_REMOVAL]] -- eliminacion de vinculos externos
- [[EXTERNAL_AUDIT_LOG]] -- historial externo auxiliar
- [[PRIMER_DESPLIEGUE_PRODUCCION]] -- runbook del primer despliegue

## Conciliacion (estado incierto)
- [[ADMINISTRATIVE_RECONCILIATION]] -- diseno
- [[RECONCILIATION_USER_GUIDE]] -- guia de usuario
- [[RECONCILIATION_INCIDENT_RUNBOOK]] -- runbook de incidente

## Columnas calculadas y calcChain
- [[CALCCHAIN_SANITIZATION]] -- saneamiento de calcChain
- [[CALCCHAIN_INCIDENT_20260824]] -- incidente
- [[GLOBAL_CALCULATED_COLUMNS_MIGRATION]] -- migracion CJ/CK/CL
- [[GLOBAL_CJ_CK_CL_AUDIT]] -- auditoria global
- [[GLOBAL_CJ_CK_CL_MANUAL_VALIDATION]] -- validacion manual

## ACTUALIZAR DATA
- [[ACTUALIZAR_DATA]] -- descripcion general
- [[UPDATE_DATA_ARCHITECTURE]] -- arquitectura
- [[UPDATE_DATA_FIELD_MAPPING]] -- mapeo de campos
- [[UPDATE_DATA_AUDIT]] -- auditoria y procedencia
- [[ACTUALIZAR_DATA_AUDITORIA_FUENTES]] -- auditoria de fuentes (etapa 1)
- [[UPDATE_DATA_DRYRUN]] -- dry-run aislado
- [[UPDATE_DATA_BATCH_XML_WRITER]] -- escritor por lote
- [[UPDATE_DATA_PERFORMANCE]] -- rendimiento
- [[UPDATE_DATA_SECURITY]] -- seguridad
- [[UPDATE_DATA_USER_GUIDE]] -- guia de usuario
- [[UPDATE_DATA_REPORTE_FINAL]] -- reporte final fases 3 a 6
- [[ADD_FROM_ZK]] -- alta de producto desde ZK
- [[ZK_INTEGRIDAD]] -- CODIGO como clave unica en ZK

## Importacion y exportacion
- [[PRODUCT_XLSX_EXPORT]] -- exportacion XLSX
- [[XLSX_EXPORT_SECURITY]] -- seguridad de la exportacion
- [[PRODUCT_XLSX_IMPORT]] -- reimportacion, comparacion de tres vias
- [[REPORTE_REIMPORTACION_XLSX_20260826]] -- reporte final
- [[EXCEL_EXPORT_IMPORT_FUTURO]] -- fases futuras
- [[GRID_EXPORT_ACTIONS]] -- acciones de exportacion en cada listado

## Datos y reglas de negocio
- [[DICCIONARIO_DATOS]] -- diccionario de datos
- [[REGLAS_NEGOCIO]] -- reglas de negocio
- [[AUDITORIA_EXCEL]] -- auditoria del Excel
- [[MAPA_DEPENDENCIAS]] -- mapa de dependencias
- [[PRODUCT_IMAGE_BACKGROUND_PROCESSING]] -- procesamiento de fondo de imagenes
- [[PRODUCT_IMAGE_REPOSITORY_AUDIT]] -- auditoria de repositorios de imagenes

## Copilot, TOGroup y notificaciones
- [[CAPTURA_FUENTES_EQUIPO]] -- fotos del equipo (MAN/ESPEC/ALLI) por packing o independiente, spec 2026-09-22
- [[OPERACIONES]] -- rol OPERACIONES: tablero, agenda y registro de descargas de contenedores (reloj en el celular), calidad de datos de importaciones, cajas pesadas; «Sin PC»: cómo trabaja con la PC apagada
- [[DESCARGA_CONTENEDORES]] -- importar el Excel de importaciones desde la web, datos por packing, GNRL corregido
- [[CASOS_FOTOS_FUENTES]] -- QUITADOS 2026-12-01 (reemplazados por [[OT_GARANTIAS]]; historia): casos desde una observacion: estados, quien decide (EVENTURA/JSERNA), OT opcional, auditoria, menciones, tiempo real (SSE), ventana propia
- [[OT_GARANTIAS]] -- OT real en Garantias desde una observacion de packing: como guarda Garantias, decisiones (Calidad, SF/IE, collage), OT de prueba; menciones al crearla, control /ot-garantias y estado leido de Garantias (avisos, anulada = otra OT)
- [[PLAN_PACKING88_DESCRIPCIONES_OBSERVACIONES_20260929]] -- imagen de nuevos por scrapeo, descripciones a WhatsApp, chips de observacion + sugerencias de camara
- [[COPILOT_BRIDGE_2B2]] -- bridge de Copilot
- [[COPILOT_PROCESS_LOCK_2C]] -- candado interproceso
- [[AISTUDIO_CEREBRO]] -- Google AI Studio como cerebro alternativo: por API (Gemini, gratis, PDF comprimidos) sí; por navegador Google lo bloquea. Selector en Estado tecnico
- [[FICHAS_OTRAS_MARCAS]] -- fichas de marcas que no son TOTAL ni JADEVER: nota por packing + fotos escogidas, sin scraping
- [[REPUESTOS_TOTAL_FICHA]] -- ficha de repuestos TOTAL (AMS + togroup) en FICHAS TOGROUP
- [[NOTIFICATIONS]] -- notificaciones in-app + push
- [[CHATS]] -- chats con aspecto de WhatsApp: lista, fotos y archivos, personalización por chat, reacciones, citas, reenviar, destacar, leído por, tarjetas y menciones con @
- [[APP_ANDROID]] -- APK con el logo, firma y cómo repartirlo

## Autenticacion y dispositivos
- [[AUTHENTICATION]] -- autenticacion de administrador
- [[ADMIN_MANAGEMENT]] -- gestion del administrador
- [[DEVICE_AUTHORIZATION]] -- autorizacion de dispositivos
- [[USUARIO_EVENTURA]] -- usuario EVENTURA: rol CONTROL_CALIDAD + permiso funcional AUTORIDAD_CASOS, contrasena temporal obligatoria de cambiar

## Frontend, grilla y ficha tecnica
- [[MASCOTA]] -- mascota que revisa cada pantalla, explica los errores y entiende pedidos escritos («Escríbeme»: Gemini con reglas de respaldo; todos los usuarios; nunca guarda)
- [[PLAN_MASCOTA_SIN_CLAUDE]] -- plan en 4 fases del bot de texto que reemplazó al modo Claude (fase 1 hecha)
- [[FRONTEND_ARCHITECTURE]] -- arquitectura del frontend
- [[RESPONSIVE_DESIGN]] -- diseno responsive
- [[GTG_BIDATA_VISUAL_SYSTEM]] -- sistema visual
- [[GTG_BIDATA_MOTION_SYSTEM]] -- sistema de movimiento: las 17 animaciones, el ajuste «Animaciones» y sus reglas
- [[VISUAL_IDENTITY_PROPOSAL]] -- propuesta de identidad visual
- [[SEARCH_EDIT_WORKSPACE]] -- workspace de busqueda y edicion
- [[DASHBOARD_PENDING_FILTERS]] -- filtros de pendientes
- [[DASHBOARD_REMOTE_OPTIMIZATION]] -- optimizacion del dashboard remoto
- [[RENDIMIENTO_FASE2]] -- rendimiento 2026-10-06: causas medidas, antes/despues, herramientas de medicion (Server-Timing, log de tiempos, Medir mi conexion)
- [[EXCEL_LIKE_EDITING_PLAN]] -- plan de edicion tipo Excel
- [[EXCEL_GRID_ADVANCED_INTERACTIONS]] -- interacciones avanzadas de la grilla
- [[EXCEL_GRID_USER_GUIDE]] -- guia de la grilla
- [[AG_GRID_EDIT_DIAGNOSTIC]] -- diagnostico de edicion en AG Grid
- [[TECHNICAL_SHEET_INLINE_EDITING]] -- edicion directa desde la ficha
- [[TECHNICAL_SHEET_ERROR_REVIEW]] -- revision de errores Campo/Valor
- [[TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN]] -- plan de la vista previa
- [[TECHNICAL_SHEET_PREVIEW_USER_GUIDE]] -- guia de la vista previa
- [[TECHNICAL_SHEET_TEMPLATE_SPEC]] -- especificacion de la plantilla
- [[TECHNICAL_SHEET_VISUAL_AUDIT]] -- auditoria visual de la ficha
- [[USER_GUIDE]] -- guia de usuario general

## PWA y origen unico
- [[PWA_IMPLEMENTATION]] -- implementacion
- [[PWA_INSTALLATION_GUIDE]] -- instalacion
- [[PWA_SECURITY_MODEL]] -- modelo de seguridad
- [[PWA_AND_NATIVE_APP_OPTIONS]] -- PWA vs app seminativa
- [[SINGLE_ORIGIN_ARCHITECTURE]] -- arquitectura de un solo origen

## Acceso remoto (hoy: Cloudflare, ver [[ENTRADA_CLOUDFLARE]])
- [[ENTRADA_CLOUDFLARE]] -- `app.gtgbidata.org`: cómo funciona, puesta en marcha, pasar al equipo, volver atrás
- [[TAILSCALE_FUNNEL_DEPLOYMENT]] -- HISTORICO (el Funnel ya no se usa): publicacion
- [[TAILSCALE_FUNNEL_OPERATIONS]] -- HISTORICO: operacion
- [[TAILSCALE_FUNNEL_SECURITY]] -- HISTORICO: seguridad
- [[REMOTE_INCIDENT_RESPONSE]] -- respuesta a incidentes
- [[REMOTE_TEST_CHECKLIST]] -- checklist de prueba
- [[REMOTE_ACCESS_AND_DEPLOYMENT_OPTIONS]] -- opciones evaluadas
- [[FUTURE_CLOUDFLARE_PREREQUISITES]] -- requisitos de una publicacion futura
- [[INFRASTRUCTURE_DECISION_RECORD]] -- decision de infraestructura
- [[MIGRACION_SUPABASE_PLAN]] -- plan (propuesta) para que Supabase reemplace al Excel
- [[PLAN_BUZON_SUPABASE]] -- Supabase como buzon cuando la PC esta apagada: que esta en uso (productos, Operaciones) y que se retiro (Calidad)

## Ejecucion local y aceptacion
- [[LOCAL_PRODUCTION_BUILD]] -- build y arranque de produccion local
- [[LOCAL_RUN_GUIDE]] -- guia de ejecucion local
- [[LOCAL_ACCEPTANCE_CHECKLIST]] -- checklist de aceptacion
- [[REMOTE_UX_ACCEPTANCE_CHECKLIST]] -- aceptacion UX remota
- [[ETAPA7_ACCEPTANCE_REPORT]] -- reporte de la Etapa 7
- [[PLAN_PRUEBAS]] -- plan de pruebas (grande: leer por rangos)

## Arquitectura e historial

- [[MANUAL_TECNICO_GTG_BIDATA]] -- MANUAL TECNICO para TI y Claude: arquitectura con diagramas, que pasa si se apaga, encender/verificar/detener, diagnostico de caidas, catalogo de errores, emergencias, usuarios, respaldos, despliegue, riesgos y migracion al servidor
- [[ENTREGA_FASES_1_A_4]] -- entrega 2026-10-06: diagnostico, lentitud (antes/despues), EVENTURA, casos, matriz de permisos, pruebas, commits, rollback
- [[GUIA_ACTUALIZAR_PC]] -- paso a paso para llevar la rama a la PC servidora (respaldo, merge, build, usuarios, verificacion, volver atras)
- [[ARQUITECTURA_PROPUESTA]] -- arquitectura propuesta
- [[HISTORIAL_TECNICO_2026]] -- historial fase por fase (grande: leer por rangos)
- [[INFORME_PARA_ORQUESTADOR]] -- informe completo del proyecto
- [[INCIDENTE_POWER_QUERY_20260819]] -- incidente Power Query
- [LECTURA_DISENO.md](LECTURA_DISENO.md) — endpoint de solo lectura con token para el Excel de diseño (Power Query).
- [REGLAS_ANTES_DE_CADA_PROMPT.md](REGLAS_ANTES_DE_CADA_PROMPT.md) — reglas obligatorias antes de tocar produccion (nacen de 5 caidas).

## Almacen de repuestos
- [[ALMACEN_REPUESTOS]] -- consulta, kardex, I/O y solicitudes con chat; carga inicial desde los Excel
