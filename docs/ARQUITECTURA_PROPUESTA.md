# ARQUITECTURA_PROPUESTA.md

Propuesta de arquitectura. No implementada en esta etapa — solo documentación de decisiones, riesgos y alternativas.

## 1. Diagrama general

```mermaid
flowchart TB
    subgraph Cliente
        Web["Frontend React + TypeScript\n(responsive: escritorio + celular)"]
    end
    subgraph Servidor
        API["Backend FastAPI (Python)"]
        SVC_R["Servicio de lectura Excel"]
        SVC_V["Servicio de validación"]
        SVC_A["Servicio de auditoría"]
        SVC_B["Servicio de respaldo"]
        SVC_VIG["Servicio de vigencia (ZK)"]
        AUTH["Autenticación"]
    end
    subgraph Almacenamiento
        XLSM["Información de datos técnicos.xlsm\n(fuente maestra)"]
        ZK["ZK_ORDENAMIENTO.xlsx\n(fuente de VIGENTE)"]
        AUXDB["Almacenamiento auxiliar\n(usuarios, sesiones, config, historial tecnico, lotes)"]
        BK["backups/"]
    end

    Web <--> API
    API --> SVC_R --> XLSM
    API --> SVC_V
    API --> SVC_A --> AUXDB
    API --> SVC_B --> BK
    API --> SVC_VIG --> ZK
    API --> AUTH --> AUXDB
```

## 2. Componentes

- **Frontend:** React + TypeScript. Componentes reutilizables (grilla editable, formulario por producto, panel de auditoría previa/posterior, dashboard). Grilla debe aceptar pegado multi-celda desde Excel (evento `paste` sobre un `<textarea>`/grilla, parseo por tabulaciones y saltos de línea — no requiere librería nueva, cubre YAGNI del pegado básico; si se necesita edición tipo Excel avanzada más adelante, evaluar una librería de grilla ya instalada antes de sumar una nueva).
- **Backend:** Python + FastAPI. Servicios separados por responsabilidad (lectura, validación, auditoría, respaldo, vigencia) para poder testear cada uno de forma aislada y para que "guardar" nunca dependa de un único bloque monolítico.
- **Procesamiento de Excel:** `openpyxl` (ya instalado, confirmado en esta auditoría: v3.1.5), con `keep_vba=True` al leer/escribir el `.xlsm` para no perder el proyecto VBA, preservando tablas, nombres definidos y formato en la medida en que `openpyxl` lo soporta de forma nativa. **Limitación conocida a documentar:** `openpyxl` no preserva gráficos ni ciertos elementos de formato avanzado al reescribir un libro que ya los tiene si se reconstruye desde cero — la estrategia de escritura debe ser **modificar celdas del libro cargado**, nunca reconstruirlo, y nunca tocar las hojas de gráficos (DASHBOARD) desde este servicio.
- **Fuente principal:** el Excel. No se sustituye BD_PRODUCTOS por una base de datos sin autorización posterior, según instrucción explícita del usuario.
- **Almacenamiento auxiliar (propuesto, no maestro de productos):** SQLite o Postgres para usuarios, sesiones, configuración, historial técnico ampliado y lotes de carga. Se documenta aquí y se declara explícitamente que **nunca reemplaza a BD_PRODUCTOS** como fuente de productos.

## 3. Servicio Excel (lectura/escritura)

- Lectura: `openpyxl.load_workbook(path, data_only=True, keep_vba=True)` para valores; `data_only=False` cuando se necesite inspeccionar fórmulas (auditoría, no operación normal).
- Escritura: nunca sobre el archivo original directamente. Ver "Guardado seguro" (sección 8).
- Configuración de rutas: **nunca hardcodeadas en componentes**. Se leen desde variables de entorno (`EXCEL_PATH`, `ZK_PATH`, etc., ver `.env.example`) a través de un módulo único de configuración centralizada (p. ej. `backend/config.py` usando `pydantic-settings` u `os.environ` simple — evaluar si ya hay una dependencia de settings antes de sumar una nueva). Deben soportar rutas locales de Windows, rutas UNC, espacios y caracteres acentuados (ya verificado en esta auditoría: la ruta actual con "Información" y espacios se leyó sin problema con `pathlib`/`open` nativos de Python).

## 4. Servicio de validación

Implementa las reglas de `REGLAS_NEGOCIO.md` sección 5 (bloqueantes) y sección 6 (advertencias). Debe ser una función pura por fila/producto (entrada: diccionario de campos; salida: lista de errores y advertencias), para poder testearla sin abrir ningún Excel (ver `PLAN_PRUEBAS.md`).

## 5. Servicio de auditoría

- **Auditoría previa** (antes de guardar): calcula, para el lote pegado/editado, cuántos productos son nuevos/actualizados/sin cambios/conflictivos/inválidos, qué celdas cambian (valor anterior → nuevo), y cómo cambiarían AVANCE/VIGENTE/FT.WEB recalculados. Se muestra al usuario antes de permitir el guardado — no se implementa el cálculo real todavía, solo se define su contrato de datos aquí.
- **Auditoría posterior** (después de guardar): registra usuario, fecha/hora, modelo, SKU, descripción, tipo de operación, campo, valor anterior/nuevo, identificador de lote, resultado, ruta del respaldo y archivo afectado — ver estructura propuesta también en `PLAN_PRUEBAS.md` y en la ampliación de LOG_GESTION (`MAPA_DEPENDENCIAS.md`).

## 6. Servicio de vigencia (VIGENTE)

Encapsula exactamente la lógica observada en la fórmula actual (`AUDITORIA_EXCEL.md` sección 9): buscar Modelo en `TOTAL_ZK.CODIGO` (comparación insensible a mayúsculas, con conversión numérico↔texto), devolver `TOTAL_ZK.ESTADO`. Si `ZK_ORDENAMIENTO.xlsx` no está accesible o el modelo no se encuentra: **bloquear la operación**, no inventar un valor — regla confirmada por el usuario.

## 7. Autenticación — **IMPLEMENTADA en la Etapa 6** (2026-08-04)

Las decisiones que esta sección proponía quedaron resueltas así (ver `docs/AUTHENTICATION.md` para el detalle completo):

- Un solo rol inicial: `ADMINISTRADOR`, con columna `role` en `users` desde el día uno -- confirmado, sin migración necesaria para agregar roles futuros.
- Hash de contraseña: **`hashlib.scrypt`** (librería estándar, no `bcrypt`/`argon2`) -- evita sumar una dependencia nueva, con sal aleatoria de 16 bytes por usuario.
- Sesiones: **tokens opacos de alta entropía, no JWT** -- el servidor guarda solo `sha256(SESSION_SECRET:token)`, nunca el token crudo ni un JWT firmado. Cierre de sesión = borrar la fila de `sessions` del lado servidor (invalidación real, no solo expiración del lado cliente).
- Protección de rutas: dependencias FastAPI (`get_current_user`/`require_authenticated_user`/`require_admin` en `app/api/deps.py`), aplicadas por router con `dependencies=[Depends(require_admin)]` -- no un middleware global (más explícito por router, más fácil de auditar qué queda público).
- Auditoría del usuario: el campo `usuario` ya existía en el historial externo desde la Etapa 5 (`operations.usuario`); ahora se puebla con el usuario de la sesión real en vez de un valor pasado libremente por el llamador.
- Nunca contraseñas en texto plano -- confirmado también en el código: ningún endpoint devuelve `password_hash`/`password_salt`, verificado por prueba automatizada (`test_status_technical_nunca_expone_hash_completo_ni_ruta_absoluta` y la categoría de seguridad de `backend/tests/test_authorization.py`).

## 8. Flujo de edición ("Editar productos")

1. Usuario pega columna(s) de Modelos/SKU.
2. Frontend parsea el texto pegado (tabulaciones = columnas, saltos de línea = filas).
3. Usuario presiona "Filtrar".
4. Backend busca esas filas en BD_PRODUCTOS (por Modelo y/o SKU).
5. Se devuelven las filas encontradas con las ~90 columnas.
6. Frontend las muestra editables (grilla en escritorio, formulario por producto o vista por secciones en celular).
7. Celda vacía en la edición = borra el valor anterior de esa celda (regla confirmada).
8. Antes de guardar: se ejecuta el servicio de auditoría previa (sección 5) y se muestra al usuario.
9. Errores bloqueantes impiden continuar; advertencias permiten continuar con confirmación explícita.
10. Al confirmar: solo se sobrescriben las filas seleccionadas, nunca el resto del archivo (ver "Guardado seguro").

## 9. Flujo de alta ("Agregar productos")

Independiente de Editar. Usuario pega una tabla completa (varias filas y columnas) desde otro Excel. Backend valida encabezados contra los esperados de BD_PRODUCTOS. El usuario normalmente no pega Nº ORDEN/AVANCE/VIGENTE/FT.WEB — la app los calcula:

- **Nº ORDEN:** propuesta (no confirmada) = máximo actual + 1 por fila nueva, en el orden de llegada del lote. Marcado `PENDIENTE DE CONFIRMACIÓN` en `REGLAS_NEGOCIO.md` porque no hay evidencia de fórmula o confirmación explícita del usuario sobre esta regla exacta.
- **AVANCE:** se calcula con la nueva regla completa (31 pares, no solo el primero) una vez definida y aprobada por el usuario — no implementada todavía.
- **VIGENTE:** se calcula con el servicio de vigencia (sección 6) contra ZK_ORDENAMIENTO.xlsx.
- **FT. WEB:** se calcula reproduciendo la fórmula observada (L.NEGOCIO + AVANCE), a decidir si también debe incorporar VIGENTE (hallazgo pendiente de confirmar con el usuario, `AUDITORIA_EXCEL.md` sección 10).

## 10. Flujo híbrido (clasificación al pegar)

Reglas propuestas por el usuario, tal cual (ver `REGLAS_NEGOCIO.md` sección 1): búsqueda por Modelo y por SKU; EXISTENTE si ambos coinciden en la misma fila; NUEVO si ninguno existe; CONFLICTIVO si Modelo y SKU apuntan a filas distintas (bloqueante, no se sobrescribe automáticamente); DUPLICADO EN LA CARGA si se repite dentro del mismo lote pegado; casos de coincidencia parcial (solo Modelo o solo SKU) se muestran para auditoría detallada, no se resuelven automáticamente.

**Casos límite a probar** (ver también `PLAN_PRUEBAS.md`): Modelo existente + SKU nuevo; Modelo nuevo + SKU existente (de otro producto); dos filas del lote con el mismo Modelo pero SKU distinto; Modelo con espacios/mayúsculas distintas al ya existente (dado que hoy la comparación exacta no encontró duplicados, pero una comparación normalizada podría revelar casos "casi duplicados" no vistos en esta auditoría).

## 11. Guardado seguro

Flujo obligatorio (tal como lo definió el usuario, sección 27 de sus instrucciones): validar existencia/permisos/bloqueo del archivo → validar acceso a ZK → validar datos → auditoría previa → confirmación del usuario → backup → escritura en archivo temporal → reapertura del temporal en modo lectura para verificar hojas/tablas/fórmulas/VBA/estructura → comparar registros esperados → reemplazo atómico del archivo principal → registrar la operación → conservar la ruta del respaldo.

**Riesgos documentados** (sin mitigación implementada todavía): corte eléctrico o de red durante el reemplazo, archivo abierto en Excel por otro usuario en el momento de guardar, dos usuarios guardando simultáneamente (requiere bloqueo optimista o cola de escritura — a diseñar), corrupción del XLSM, pérdida del proyecto VBA si algún paso usa una librería que no preserva macros, falta de espacio en disco para el temporal + backup, antivirus bloqueando el reemplazo del archivo (ya observado como riesgo real en entornos Windows corporativos).

### 11.1 Actualización de Etapa 3 (2026-08-04): el paso "escritura en archivo temporal" NO puede ser `openpyxl.save()` directo

Se ejecutó una prueba controlada de round-trip (`scripts/test_xlsm_roundtrip.py`, detalle completo en `docs/ROUNDTRIP_XLSM.md`) que abrió una **copia** del archivo real con `openpyxl.load_workbook(keep_vba=True)` y la volvió a guardar sin cambios deliberados. Resultado: **RECHAZADO**. Confirmado con evidencia:

- El proyecto VBA (código de los 10 módulos) se conserva **perfectamente**, byte a byte.
- Mismas 9 hojas, mismas 5 tablas, mismo texto lógico de fórmulas, mismos 6 gráficos, mismos 2 vínculos externos.
- **Pero:** el botón "FILTRAR" (vinculado a la macro `FiltrarMasivoExacto`, en la hoja FILTRO_PK) **desaparece por completo** del paquete guardado.
- **Y:** el valor cacheado de **toda** celda con fórmula se pierde (`<v>` vacío tras guardar) — afecta a CJ/CK/CL de las 7,571 filas y a todos los indicadores de AUX_DASHBOARD/RESUMEN_DASH/COMPLETITUD/DASHBOARD. Un lector automatizado (incluido nuestro propio `excel_reader.py`, que lee con `data_only=True`) vería estas columnas vacías hasta que un humano abra el archivo en Excel y fuerce un recálculo.

**Consecuencia directa para el paso "escritura en archivo temporal" de este flujo:** no puede implementarse como `wb = openpyxl.load_workbook(...); wb.save(temp_path)`. Alternativas a evaluar en una etapa futura, en orden de preferencia (ver `docs/ROUNDTRIP_XLSM.md` sección 18 para el detalle):

1. Edición quirúrgica del XML dentro del paquete ZIP (modificar solo las celdas necesarias en `xl/worksheets/sheetN.xml`, preservando byte a byte todo lo demás).
2. Automatización controlada vía Microsoft Excel/COM (`win32com`) — el propio Excel abre, edita, recalcula y guarda, garantizando preservación total. Solo viable en Windows con Excel instalado. **Propuesta documentada, no implementada.**

Este hallazgo **bloquea** el avance a un guardado real hasta que se elija e implemente una de estas alternativas.

### 11.2 Etapa 4 (2026-08-04): prototipo de edición quirúrgica del XML — APROBADO

Se implementó y probó la alternativa 1 de la sección 11.1: `backend/app/services/xlsm_xml_writer.py` (+ utilidades `xlsx_package.py`, `worksheet_xml.py`, `shared_strings.py`, `table_xml.py`). Nunca llama `openpyxl.save()`; sustituye texto XML de celdas/filas concretas dentro de `xl/worksheets/sheet1.xml` (y, solo al agregar filas, `xl/tables/table1.xml` + `xl/workbook.xml`), copiando byte a byte todo lo demás del paquete ZIP.

**Resultado: APROBADO** para las 5 operaciones probadas (actualizar celda, borrar celda, editar fila con Campo/Valor, alta de producto con extensión de tabla, lote mixto con bloqueos) — ver `docs/XML_WRITER_PROTOTYPE.md` para el detalle completo, con evidencia y clasificación. En cada prueba, el ÚNICO componente del paquete que cambió fue `xl/worksheets/sheet1.xml` (más `xl/tables/table1.xml`/`xl/workbook.xml` al agregar filas, y la eliminación deliberada de `xl/calcChain.xml` en ese caso) — VBA, botón "FILTRAR", 6 gráficos, `sharedStrings.xml`, `printerSettings`, `customXml` y vínculos externos quedaron **byte a byte idénticos**. Comparar contra el resultado de la Etapa 3 (1,132,254 diferencias de celda, pérdida del botón, pérdida sistemática de valores cacheados).

**Limitación real, no resuelta:** al actualizar una fila existente, el escritor recalcula AVANCE/FT.WEB con la regla PROPUESTA de 31 parejas (no con la fórmula legacy que permanece en `<f>`, que solo revisa el primer par) — genera una inconsistencia fórmula↔caché si Excel recalcula después (`Ctrl+Alt+F9`). Detalle completo, con las alternativas consideradas, en `docs/XML_WRITER_PROTOTYPE.md` sección 13.

**Consecuencia para el flujo de guardado seguro de esta sección:** el paso "escritura en archivo temporal" YA tiene un mecanismo viable y probado (edición quirúrgica de XML). COM de Excel permanece como Plan B, no implementado.

### 11.4 Etapa 5 (2026-08-04): flujo de guardado seguro conectado -- APROBADO sobre fixtures/copias aisladas

El flujo completo descrito en esta sección (validar → auditoría previa → confirmación → backup → temporal → verificación → reemplazo atómico → registro) está **implementado** en `backend/app/services/safe_save_service.py`, con todos sus componentes (`lock_service.py`, `preview_service.py`, `temp_verification_service.py`, `replace_service.py`, `history_db.py`) probados (340 pruebas automatizadas totales). **El reemplazo del XLSM original permanece deshabilitado por configuración** (`WRITE_ENABLED=false`, `ALLOW_ORIGINAL_REPLACEMENT=false`) -- el reemplazo atómico y el rollback solo se ejercitaron contra fixtures y una copia aislada del XLSM real, nunca contra `Información de datos técnicos.xlsm`. Detalle completo, incluyendo los dos bugs reales encontrados y corregidos durante esta etapa, en `docs/SAFE_SAVE_PIPELINE.md`.

### 11.3 Decisión de arquitectura confirmada (2026-08-04, mismo día): AVANCE/VIGENTE/FT.WEB pasan a ser calculados por la aplicación

Resuelve la limitación de la sección 11.2: **CJ (AVANCE), CK (VIGENTE) y CL (FT.WEB) migran a ser columnas calculadas por BD_MEJORADA y almacenadas como valor de texto en BD_PRODUCTOS, no como fórmula de Excel.** No se implementa ningún replicador de la fórmula legacy — descartado explícitamente por el usuario. Reglas exactas: AVANCE cubre las 31 parejas Campo/Valor + Aplicación/Recomendaciones/Observaciones/Accesorios/Medidas/Peso/Empaque (`avance_service`, ya construido desde la Etapa 2); VIGENTE sigue consultándose desde `ZK_ORDENAMIENTO.xlsx`, bloqueando si no se determina; FT.WEB mantiene la regla ya confirmada, sin condición por VIGENTE. Al editar/agregar un producto, la app recalcula siempre CJ/CK/CL de esa fila; Nº ORDEN solo se calcula para productos nuevos (máximo+1), se conserva sin tocar en productos existentes.

**Transición controlada, no una migración completa todavía:** en esta etapa, `xlsm_xml_writer.py` solo recalcula y reescribe CJ:CL de las filas efectivamente tocadas (editadas o agregadas) — las demás ~7,571 filas conservan su fórmula legacy intacta. **La migración global de CJ:CL para todos los productos existentes queda fuera de alcance de esta etapa: será una etapa independiente, auditable y reversible.** Detalle de implementación y pruebas en `docs/XML_WRITER_PROTOTYPE.md` sección 0 y 13 (actualizada).

### 11.5 Fase de endurecimiento previo a producción SMB (2026-08-06, propuesta B: incorporar el archivo nuevo dentro de BD_MEJORADA -- preparación, no ejecutada)

Tras la primera prueba controlada sobre SMB (ver `CLAUDE.md` sección
correspondiente), el usuario confirmó la ubicación productiva definitiva:
`\\192.168.2.30\Productos SAFARI - Informacion\BD_MEJORADA\Información de
datos técnicos.xlsm` -- un archivo **nuevo e independiente**, nunca el
legacy que ya vive fuera de `BD_MEJORADA` y sigue en uso activo real por el
equipo SAFARI. Esta sección documenta el endurecimiento implementado antes
de esa incorporación (que sigue sin ejecutarse -- ver
`docs/PRIMER_DESPLIEGUE_PRODUCCION.md` para el runbook completo).

**Barrera centralizada de rutas** (`backend/app/services/production_path_guard.py`):
único validador -- ningún servicio reimplementa esta lógica por su cuenta.
Rechaza incondicionalmente el archivo legacy (`settings.LEGACY_EXCEL_PATH`,
si está configurado), extensiones distintas de `.xlsm`, nombres con forma
de archivo intermedio del propio pipeline (`_backup_`/`_tmp_`/
`_defectuoso_`/`_rollback_`) como destino oficial, y reparse points/
junctions inesperados. La regla "el EXCEL_PATH oficial debe vivir dentro de
`PRODUCTION_ROOT`" requiere el interruptor explícito
`ENFORCE_PRODUCTION_PATH_GUARD=true` -- **hallazgo real encontrado durante
esta misma fase**: `PRODUCTION_ROOT` ya vivía en el `.env` real desde una
fase anterior como referencia informativa ("no usar todavía"); activar la
barrera solo por su presencia habría bloqueado la aplicación real de
inmediato (`EXCEL_PATH` sigue siendo local). Wired en los tres puntos de
entrada reales: `audit_service._run_preview`, `safe_save_service.prepare`,
`safe_save_service.execute`.

**Auditoría de cachés por ruta:** además de `excel_reader.py` (corregido en
la fase de prueba SMB anterior), esta fase encontró y corrigió el MISMO
patrón de riesgo en `dashboard_service._complete_cache` (clave era solo
huella de contenido mtime+tamaño, sin la ruta -- una copia hecha con
`shutil.copy2` preserva el mtime, así que dos archivos DISTINTOS podían
compartir huella) e `image_service._cache` (clave no incluía qué carpetas
`PRODUCT_IMAGES_*_DIR` se usaron para resolver). `listing_service._items_cache`
se revisó y se confirmó ya seguro por diseño (clave = `id()` del objeto de
`BDProductosCache`, que ya cambia correctamente por ruta desde que
`excel_reader` se corrigió). Cada corrección con su propia prueba de
regresión reproduciendo la colisión real.

**Modelo de estados ante fallos SMB inciertos:** `OperationStatus` ganó tres
valores nuevos -- `UNCERTAIN_REQUIRES_RECONCILIATION` (el resultado real de
`os.replace()`/rollback no puede darse por sabido, p. ej. desconexión de red
justo en la llamada al sistema operativo -- nunca se reintenta
automáticamente), `BLOCKED_PENDING_RECONCILIATION` (nuevo commit rechazado
mientras exista una operación incierta sin reconciliar para ese
`EXCEL_PATH`) y `RECONCILED` (marca administrativa explícita que desbloquea).
`replace_service.ReplaceUncertainError` distingue este caso de un
`ReplaceError` normal (que siempre ocurre ANTES de tocar el destino).
`safe_save_service.check_pending_reconciliation`/`mark_reconciled` cierran
el ciclo. **Bug real encontrado durante la propia prueba de este mecanismo**:
la primera versión buscaba "la última operación de cualquier tipo" para
decidir el bloqueo -- como cada intento BLOQUEADO genera su propia fila más
reciente con estado `BLOCKED_PENDING_RECONCILIATION` (que no es
`UNCERTAIN_REQUIRES_RECONCILIATION`), el bloqueo se autolevantaba después
del primer intento rechazado. Corregido filtrando la consulta a solo los dos
estados que representan un desenlace genuino
(`history_db.get_latest_reconciliation_marker`).

**Precheck productivo de solo lectura** (`production_readiness_service.py`,
`GET /api/status/production-readiness`, `scripts/production_readiness_check.py`,
`PREPARAR_GTG_BIDATA_PRODUCCION.cmd`): ~20 comprobaciones (configuración,
integridad estructural del XLSM, VIGENTE/ZK, directorios operativos,
atomicidad TEMP_DIR/EXCEL_PATH, espacio en disco, locks, frontend/dist,
autenticación, interruptores de escritura, Tailscale) clasificadas en 4
niveles (`LISTO_PARA_SOLO_LECTURA`/`LISTO_PARA_DRY_RUN`/
`LISTO_TECNICAMENTE_PARA_COMMIT_PERO_NO_AUTORIZADO`/`BLOQUEADO`). Nunca
escribe nada -- la "posibilidad de escribir" se prueba creando y borrando de
inmediato un archivo minúsculo con nombre inequívoco.

## 12. Manejo de concurrencia

**Implementado en la Etapa 5** (`backend/app/services/lock_service.py`): bloqueo de archivo por lote, con lock file creado atómicamente (`O_CREAT|O_EXCL`), TTL configurable y reclamo de locks obsoletos conservando evidencia -- exactamente la primera alternativa propuesta aquí. El riesgo adicional de `vigente_service` (caché global de un solo slot compartido entre operaciones concurrentes, documentado en la Etapa 4) también se corrigió: ahora es un diccionario indexado por ruta ZK, protegido por `threading.Lock`. Ver `docs/SAFE_SAVE_PIPELINE.md` secciones 7 y 9. Sigue pendiente, para una etapa posterior: control de concurrencia probado sobre más de un administrador real simultáneo en producción (hoy solo se probó con locks simulados en pruebas automatizadas).

## 13. Manejo de errores

Cada servicio devuelve errores tipados y en español (ver mensajes propuestos en `REGLAS_NEGOCIO.md` sección 8), nunca expone trazas internas de Python al frontend. Todo error de guardado debe dejar rastro en `logs/` y, si ocurrió después de crear el backup, debe indicar la ruta del backup para permitir restauración manual.

## 14. Configuración de rutas y migración local → red

`.env` (no versionado) define `EXCEL_PATH`/`ZK_PATH` para desarrollo y `PRODUCTION_ROOT`/`PRODUCTION_ZK_PATH` para producción (ver `.env.example`). El cambio de entorno debe requerir **solo** cambiar `APP_ENV` y las rutas en `.env`, sin tocar código fuente — ningún componente debe tener una ruta absoluta escrita directamente.

**Hallazgo relevante de esta auditoría:** la ruta externa que el propio Excel tiene cacheada para ZK_ORDENAMIENTO.xlsx (`AUDITORIA_EXCEL.md` sección 3) **no es una ruta UNC válida** y no coincide con `PRODUCTION_ZK_PATH`. Al migrar a producción, la configuración de la app debe ser la fuente de verdad de la ruta — no asumir que el vínculo interno de Excel se resolverá solo.

## 15. Diseño responsive

- **Escritorio:** grilla amplia, ~90 columnas visibles con scroll horizontal, encabezados fijos, edición inline.
- **Celular:** vista por secciones o formulario por producto (no la grilla completa), desplazamiento horizontal controlado donde sea imprescindible, encabezados fijos, controles táctiles de tamaño adecuado, acceso rápido a la lista de errores/advertencias antes de guardar.

## 16. Seguridad

Autenticación obligatoria (sección 7), protección de rutas del backend, validación de entrada en todos los endpoints (los ~90 campos son texto libre proveniente de pegado — tratar siempre como no confiable), sin ejecución de macros ni de contenido pegado, backups antes de cualquier escritura, logs sin datos sensibles.

## 17. Rendimiento

BD_PRODUCTOS tiene 7,571 filas × 93 columnas (~700K celdas) — volumen manejable en memoria con `openpyxl`, pero cargar el libro completo en cada request sería lento; se recomienda cachear en memoria del proceso backend con invalidación al guardar, no releer el Excel en cada GET. AUX_DASHBOARD/RESUMEN_DASH (lógica a migrar) deben calcularse en Python sobre estructuras en memoria (listas/diccionarios o `pandas`, ya instalado), no reimplementando 189,475 fórmulas de hoja de cálculo.

## 18. Riesgos generales de la arquitectura propuesta

- Preservar VBA y formato exacto del `.xlsm` con `openpyxl` tiene límites conocidos (gráficos, algunos formatos condicionales complejos) — se recomienda una prueba dedicada de "round-trip" (abrir, no tocar nada, guardar como copia, comparar) antes de dar por buena la estrategia de escritura, ver `PLAN_PRUEBAS.md`.
- El vínculo externo a ZK depende de que el archivo esté accesible por ruta de archivo (no solo por Excel abierto); el backend deberá leerlo directamente con `openpyxl`, no depender del cacheo de Excel.

## 19. Alternativas técnicas consideradas

- **Base de datos como fuente principal en vez de Excel:** descartada para esta etapa por instrucción explícita del usuario.
- **Librería de grilla de terceros para "Editar productos":** no se agrega en esta etapa (ladder: primero cubrir con parseo de pegado + tabla HTML propia; evaluar librería solo si la necesidad de UX supera lo que un `<table>`/grid CSS nativo puede dar).
- **Power Query / conexión en vivo Excel↔Excel:** no se detectó su uso actual (auditoría confirmó ausencia de conexiones de datos); no se propone introducirlo.

## 20. Fases sugeridas (a alto nivel, no comprometidas como cronograma)

1. Auditoría y documentación (Etapa 1 — completada).
2. Backend de solo lectura de BD_PRODUCTOS + servicio de vigencia + autenticación básica (Etapa 2 — completada).
3. Frontend (listado, filtro, ficha de producto, dashboard nuevo) — **completado en la Etapa 6** (2026-08-04), junto con autenticación real. Ver `docs/FRONTEND_ARCHITECTURE.md`. Alcance: lectura, búsqueda, edición/alta/híbrido en memoria, auditoría previa y dry-run -- sin guardado real (sigue deshabilitado por configuración).
4. Edición de productos con auditoría previa/posterior (Etapa 3 — completada en memoria) y guardado seguro (prototipo de escritura Etapa 4 — completado; **orquestador conectado y probado en Etapa 5**, reemplazo del original deshabilitado por configuración).
5. Alta de productos + modo híbrido — prototipado en Etapa 4 (`xlsm_xml_writer.py`), **integrado al orquestador de guardado seguro en Etapa 5** (`safe_save_service.build_plan_from_payload`), probado end-to-end con un Modelo real de ZK ausente de BD_PRODUCTOS.
6. ~~Migración de AVANCE a la regla completa de 31 pares~~ — **hecho** en Etapa 4 para AVANCE/VIGENTE/FT.WEB de toda fila que la aplicación edite o agregue (ver sección 11.3); las filas no tocadas siguen con la fórmula legacy hasta la Fase 7.
7. **Migración final: reducir el Excel a únicamente BD_PRODUCTOS**, con equivalencias completas en la aplicación para las 8 hojas restantes — objetivo final confirmado por el usuario el 2026-08-04, detallado en la sección 21. **No iniciada** — solo documentada como meta; ninguna hoja, macro, botón, gráfico ni vínculo se ha tocado todavía.

## 21. Arquitectura objetivo final: Excel reducido a únicamente BD_PRODUCTOS (confirmado 2026-08-04)

**Meta confirmada por el usuario, no implementada todavía.** Al final del proyecto, `Información de datos técnicos.xlsm` conservará **exclusivamente la hoja BD_PRODUCTOS** (sin fórmulas entre hojas, sin macros, sin vínculos externos para VIGENTE). Toda la lógica hoy repartida en las otras 8 hojas se ejecuta en el backend/frontend de BD_MEJORADA. Esta sección documenta la meta y sus condiciones de entrada — **no autoriza ejecutar ningún paso de esta migración**.

### 21.1 Equivalencias obligatorias (hoja Excel → componente de la aplicación)

| Hoja a eliminar (futuro) | Sustituida por |
|---|---|
| Hoja1 | Validación automática de duplicados (backend) |
| FILTRO_PK (+ macros `FiltrarMasivo`/`FiltrarMasivoExacto`) | Búsqueda masiva por Modelo/SKU (ya existe en Etapa 2: `search_service`) |
| LOG_GESTION | Historial de la aplicación (sucesor ampliado, ver sección 5) |
| AUX_DASHBOARD | Servicios de validación y completitud del backend (`validation_service`, `avance_service`, ya existen) |
| RESUMEN_DASH | Agregaciones dinámicas del backend (a construir, sobre estructuras en memoria — ver sección 17) |
| DASHBOARD | Página principal responsive del frontend (no iniciada) |
| INSTRUCCIONES_DASH | Sección de ayuda de la aplicación |
| COMPLETITUD | Módulo de productos pendientes (a construir, corrigiendo de paso el rango fijo obsoleto ya documentado en la Etapa 1) |

### 21.2 BD_PRODUCTOS final

Conserva sus columnas actuales hasta CL (90 columnas de la tabla `data`, A:CL). CI (Nº ORDEN), CJ (AVANCE), CK (VIGENTE) y CL (FT. WEB) son columnas **calculadas por la aplicación y almacenadas como valor de texto**, no como fórmula — mecanismo ya implementado y probado en la Etapa 4 (`xlsm_xml_writer.py`) para filas tocadas; la migración global de las filas restantes es parte de esta Fase 7, no de la Etapa 4.

### 21.3 El Excel final NO debe depender de

Fórmulas entre hojas; DASHBOARD; AUX_DASHBOARD; RESUMEN_DASH; COMPLETITUD; LOG_GESTION; vínculos externos para calcular VIGENTE (la app seguirá consultando `ZK_ORDENAMIENTO.xlsx`, pero desde el backend — el Excel final no necesita conservar el vínculo externo ni su caché); macros para buscar o filtrar productos.

### 21.4 Condiciones de entrada — nada de esto se ejecuta todavía

1. **No se elimina ninguna hoja del Excel original en esta etapa.** No se elimina VBA, drawings ni vínculos.
2. **Antes de eliminar cada hoja debe existir una prueba de equivalencia** que confirme que su funcionalidad ya está cubierta por la aplicación — ver `docs/PLAN_PRUEBAS.md` sección 27 (pendiente de escribir en detalle cuando se inicie esta fase; por ahora solo se enuncia el requisito).
3. **La migración final se ejecutará sobre una copia temporal**, nunca sobre el original — mismo principio ya aplicado en toda la Etapa 4.
4. **Verificación de resultado obligatoria** antes de considerar la migración exitosa:
   - El archivo resultante contiene **únicamente** la hoja BD_PRODUCTOS.
   - BD_PRODUCTOS conserva: todas sus filas; sus 90 columnas de la tabla `data`; sus encabezados; sus estilos relevantes; la tabla `data` en sí; Modelo y SKU; Nº ORDEN; AVANCE; VIGENTE; FT. WEB.
5. **Limpieza de dependencias obsoletas**, también parte de esta migración final (no antes): proyecto VBA (si deja de ser necesario — a confirmar, ya que hoy solo contiene las 2 macros de FILTRO_PK); botones; dibujos; gráficos; `externalLinks`; `calcChain.xml`; nombres definidos asociados a hojas eliminadas (p. ej. el `_xlnm._FilterDatabase` de AUX_DASHBOARD); relaciones huérfanas; objetos y componentes sin uso.
6. Esta migración es una **etapa independiente, auditable y reversible** (mismo principio ya aplicado a la migración de CJ:CL, sección 11.3) — no se ejecuta como parte del trabajo actual.

## 22. ACTUALIZAR DATA (implementado 2026-08-07)

### 22.1 Principio: no hay un segundo pipeline de escritura

La decisión de arquitectura más importante de este módulo es que **ACTUALIZAR DATA no
escribe**. Solo produce las `filas` que alimentan el modo EDIT que ya existía desde la
Etapa 3:

```
  analizar()                       zk_consulta_service + excel_reader (solo lectura)
      │
      ▼
  build_rows_from_selection()      producto existente COMPLETO
      │                             + los campos seleccionados sustituidos por ZK
      ▼
  audit_service.preview_edit()     ── pipeline existente, sin una sola variante ──
      │
      ▼
  preview_service.create_preview() preview INMUTABLE en SQLite
      │
      ▼
  POST /api/save/dry-run  ó  /api/save/commit
      │
      ▼
  safe_save_service.execute()      integridad → lock → backup → temporal →
                                    xlsm_xml_writer → verificación → reemplazo
                                    atómico → historial → rollback/reconciliación
```

Todo el guardado seguro se hereda sin duplicar una línea. No existe ningún endpoint de
escritura propio de ACTUALIZAR DATA.

### 22.2 La fila enviada es siempre completa, nunca parcial

`change_detection_service` compara **columna a columna**. Si se enviara una fila con solo
los nueve campos, todas las demás columnas se detectarían como `BORRADO` y **se vaciarían
en el Excel**. Por eso `build_rows_from_selection` parte de la fila actual completa (~86
columnas editables) y solo sustituye los campos elegidos.

Es la clase de error que no da síntomas hasta que ya destruyó datos, así que está cubierto
por una prueba dedicada (`test_seleccion_produce_la_fila_completa_no_solo_los_campos_elegidos`)
y verificado en cada ciclo real por la aserción `celdas_borradas == 0`.

### 22.3 Doble barrera de columnas autorizadas

`ensure_only_authorized_fields` se comprueba en **cada** frontera (selección del usuario y
construcción de filas), no una sola vez. Es lo único que impide que esta función toque
`Modelo`, `Nº ORDEN`, `AVANCE`, `VIGENTE`, `FT.WEB`, `Campo/Valor` o `Carac/Valor`.
Además, las cuatro columnas calculadas se eliminan explícitamente de cada fila antes de
enviarla, aunque `audit_service` ya las ignoraría.

### 22.4 Revalidación de fuentes en dos niveles

1. `build_rows_from_selection` compara los hashes de XLSM y ZK contra el momento del
   análisis y falla con `PREVIEW_SOURCE_CHANGED` — así un análisis viejo no llega
   siquiera a convertirse en preview.
2. `preview_service.validate_preview` vuelve a compararlos en el commit, como siempre.

### 22.5 Caché del análisis

El resultado se guarda en memoria de proceso indexado por `analisis_id` para poder paginar
sin recalcular (~10 s por análisis completo). **Nunca se persiste**: el objeto persistente
es el preview inmutable, creado después y solo con lo seleccionado. `zk_consulta_service`
usa el mismo patrón de caché que `excel_reader`/`vigente_service`: clave por **ruta
resuelta**, invalidación por mtime + tamaño + TTL, y double-checked locking.

## 23. Estado productivo (desde 2026-08-07)

`EXCEL_PATH`/`ZK_PATH` apuntan a `\192.168.2.30\Productos SAFARI -
Informacion\BD_MEJORADA\`, con `ENFORCE_PRODUCTION_PATH_GUARD=true`. El código, el
SQLite, los logs y los respaldos siguen **siempre locales**.

`TEMP_DIR` vive en una subcarpeta **dentro** de la carpeta productiva
(`_TEMPORAL_GTG_BIDATA`): `os.replace()` solo es un rename atómico dentro del mismo
volumen, así que el temporal debe compartir recurso SMB con el destino. `BACKUP_DIR` y
`LOCK_DIR` no tienen ese requisito (son copias, nunca destino de un rename) y quedan
locales y separados.

`POST /api/save/commit` quedó conectado al pipeline real, **protegido por el doble candado
de configuración**: con `WRITE_ENABLED` o `ALLOW_ORIGINAL_REPLACEMENT` en false responde
503 sin tocar nada. El destino nunca viene del cuerpo de la petición. Endpoint nuevo
`POST /api/save/reconciliar` para el cierre administrativo de una operación
`UNCERTAIN_REQUIRES_RECONCILIATION`.

Detalle completo del despliegue, con hallazgos y defectos corregidos, en
`docs/ACTUALIZAR_DATA.md` sección 14.

---

## Migración global de CJ/CK/CL: el paso que cierra la sección 21 (2026-08-24)

La arquitectura objetivo (sección 21) pedía un Excel que no dependiera de
fórmulas entre hojas, de vínculos externos para VIGENTE ni de cachés de
fórmula. Dos de los tres pasos ya estaban dados:

1. **Una sola hoja** — hecho el 2026-08-07
   (`docs/MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md`). Consecuencia práctica: donde
   este documento y el encargo dicen «9 hojas», el estado real es **una**.
2. **CI:CL calculadas por la aplicación** — la regla estaba confirmada desde el
   2026-08-04, pero solo se aplicaba a las filas efectivamente editadas
   (`REGLAS_NEGOCIO.md` §18, «transición controlada»).
3. **La migración global** — esta fase. Convierte las 7.622 filas de una vez,
   con auditoría y copia de validación previa.

### Qué queda del vínculo externo

Con CK convertida a valor, **ninguna fórmula del libro consulta ya
`[2]TOTAL_ZK`**. Pero las dos partes `xl/externalLinks/` siguen en el paquete
(una cachea ~18.000 filas de `TOTAL_ZK`) y la migración **no las toca a
propósito**: eliminarlas es una operación distinta, con su propia auditoría y su
propia validación manual, no algo que se hace de paso mientras se migran
columnas. Queda registrado en `docs/EXCEL_EXPORT_IMPORT_FUTURO.md` §3.

La consulta a ZK no desaparece: se mueve del Excel al backend
(`vigente_service`), que es exactamente lo que esta sección proponía.

### El precio de convertir una caché en dato

Un `VLOOKUP` se actualiza solo cuando Excel recalcula; un valor no. Eso es una
mejora — el valor deja de mentir sobre cuándo se calculó — pero traslada la
responsabilidad de refrescar a la aplicación. La contraparte necesaria es el
**refresco global de VIGENTE/FT. WEB desde ZK** descrito en
`docs/EXCEL_EXPORT_IMPORT_FUTURO.md` §2, que reutiliza la misma maquinaria
parametrizada, no una copia de ella.

Hasta que exista, el camino que ya funciona sigue siendo el de siempre: editar
un producto recalcula sus CJ/CK/CL contra ZK en ese momento.
