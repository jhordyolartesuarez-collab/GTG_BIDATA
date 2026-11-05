# REGLAS_NEGOCIO.md

Reglas separadas estrictamente por origen. No se mezclan hechos confirmados por el usuario con inferencias del análisis.

## 1. Reglas confirmadas por el usuario

- BD_PRODUCTOS es la hoja/tabla maestra y única fuente oficial de datos de productos.
- El Excel seguirá siendo la fuente principal; no se sustituirá por una base de datos externa sin autorización posterior.
- Al final del proyecto, el Excel solo conservará la hoja BD_PRODUCTOS (las demás se migran a la app). **No implementado todavía.**
- Diferencia Campo/Valor vs Carac/Valor: son estructuras distintas, la ficha web usa Carac/Valor para reconocer secciones específicas.
- No se exige que BX/BZ/CB/CD contengan literalmente "Accesorio/Medida/Peso/Empaque"; la validación futura se enfoca en BY/CA/CC/CE.
- Regla Campo/Valor: Campo con contenido y Valor vacío = error bloqueante. Valor con contenido y Campo vacío = error bloqueante. Ambos vacíos = pareja válida. Debe existir al menos una pareja completa por producto. No se debe alterar el orden ingresado ni compactar especificaciones en esta etapa.
- Hueco intermedio = advertencia (no bloqueante), definido como: pareja(s) completa(s) → pareja completamente vacía → pareja con contenido más adelante.
- VIGENTE debe seguir consultándose desde ZK_ORDENAMIENTO.xlsx. Si no puede determinarse correctamente, la futura carga debe **bloquearse** (no inventar/asumir un valor).
- La opción "Editar productos" acepta pegado desde Excel, filtra, muestra ~90 columnas editables; celda vacía en la nueva información borra el valor anterior; auditoría previa obligatoria antes de guardar; solo se sobrescriben filas seleccionadas; se genera respaldo y se registra el cambio.
- La opción "Agregar productos" es independiente de Editar; el usuario normalmente no pegará CI/CJ/CK/CL — la app los calculará.
- Modo híbrido al pegar filas: clasificación en EXISTENTE / NUEVO / CONFLICTIVO / DUPLICADO EN LA CARGA / INVÁLIDO, con reglas de comparación por Modelo y SKU (detalladas en `ARQUITECTURA_PROPUESTA.md`).
- Un solo rol inicial: ADMINISTRADOR. Arquitectura debe permitir roles futuros. No contraseñas en texto plano, ni en código, `.env.example`, documentación, logs o reportes. **Implementado en la Etapa 6** (2026-08-04): columna `role` en la tabla `users` desde el día uno, hash de contraseña con `hashlib.scrypt` + sal por usuario, sesiones server-side (nunca JWT). Ver `docs/AUTHENTICATION.md`.
- Nunca se escribe directamente sobre el Excel principal sin el flujo de guardado seguro (backup → temporal → verificación → reemplazo controlado).
- **Nº ORDEN (CI) se asigna como máximo actual + 1** para cada producto nuevo agregado. Confirmado por el usuario el 2026-08-04, en línea con el patrón observado (secuencia 1–7,579 casi continua, sin fórmula, sin duplicados — ver `AUDITORIA_EXCEL.md` sección 19). Ya no está pendiente de confirmación.
- **FT. WEB mantiene su fórmula actual sin cambios**, incluso para productos con VIGENTE="DESCONTINUADO" (no se agrega una condición basada en VIGENTE). Confirmado por el usuario el 2026-08-04. La futura aplicación debe reproducir exactamente: AUTOPARTES/MAQUINARIA → SI si AVANCE vacío, NO si no; MERCHANDISING/OTROS/REPUESTOS → siempre SI; sin consultar VIGENTE.
- **Se autorizó instalar `oletools`** (análisis estático de solo lectura, sin ejecutar macros) para inspeccionar el proyecto VBA. Confirmado por el usuario el 2026-08-04. Resultado de la inspección: `AUDITORIA_EXCEL.md` sección 3.

## 2. Reglas observadas directamente en el Excel

- AVANCE (fórmula real, uniforme en 100% de las 7,571 filas): revisa K, L, M, el primer par N/O únicamente, BY, CA, CC, CE. **No revisa Campo2..Campo31 / Valor2..Valor31.**
- VIGENTE (fórmula real, uniforme en 100% de las filas): `VLOOKUP` de Modelo (A) contra `ZK_ORDENAMIENTO.xlsx!TOTAL_ZK!$A:$I`, columna 9 (ESTADO), con reintento vía `TEXT(A2,"0")` si falla el primer intento.
- FT. WEB (fórmula real, uniforme en 100% de las filas): para L.NEGOCIO ∈ {AUTOPARTES, MAQUINARIA} → SI si AVANCE está vacío, NO en caso contrario. Para L.NEGOCIO ∈ {MERCHANDISING, OTROS, REPUESTOS} → siempre SI. Para cualquier otro valor de L.NEGOCIO (no observado en los datos actuales) → cadena vacía.
- FT. WEB **no consulta VIGENTE** en su fórmula actual.
- 0 duplicados de Modelo, SKU, o combinación Modelo+SKU en los 7,571 productos actuales.
- Nº ORDEN: 100% poblado, numérico, sin duplicados, sin fórmula (valor manual), secuencia 1–7,579 con 8 huecos.
- ORDEN (columna J) no es un identificador — valores bajos muy repetidos, 230 filas con un espacio en blanco como valor.
- TOTAL_ZK (en ZK_ORDENAMIENTO.xlsx) no tiene CODIGO duplicados; 100% de los Modelos de BD_PRODUCTOS tienen coincidencia (comparación insensible a mayúsculas).
- LOG_GESTION valida la columna `Accion` solo con la lista `AGREGADO, ACTUALIZADO` (data validation tipo lista).
- COMPLETITUD y parte de RESUMEN_DASH usan rangos fijos (`$D$2:$D$7542`) más cortos que los datos reales de AUX_DASHBOARD (hasta fila 7,580).
- **FILTRO_PK es el rango de criterios de dos macros VBA** (`FiltrarMasivo`, `FiltrarMasivoExacto`) que aplican `AdvancedFilter` sobre BD_PRODUCTOS: el usuario pega Modelos en su columna A y filtra la base en vivo. Confirmado por inspección de código VBA (`AUDITORIA_EXCEL.md` sección 3.3), ya no es una función inferida.
- El proyecto VBA tiene 10 módulos, 8 vacíos (incluido `ThisWorkbook`, sin auto-ejecución), y solo 2 macros con código, ambas relacionadas a FILTRO_PK/BD_PRODUCTOS, sin llamadas peligrosas (`Shell`, `CreateObject`, red, etc.).

## 3. Reglas inferidas (lectura razonada, no confirmada por el usuario ni por fórmula explícita)

- CODIGO FAMILIA/CODIGO SUB-FAMILIA vacíos en 2.71% de filas mientras FAMILIA/SUB-FAMILIA están 100% llenos sugiere que el código a veces no se registró aunque sí el nombre — posible deuda de datos histórica, no necesariamente un error a bloquear.
- Hoja1 (no listada por el usuario) parece ser una herramienta de verificación manual de duplicados de Modelo construida ad hoc por el usuario, sin relación con el flujo de negocio de BD_PRODUCTOS. Confirmado por VBA que ninguna macro la referencia.

## 4. Reglas pendientes de confirmación

Resueltas el 2026-08-04 (ver historial más abajo): regla de Nº ORDEN, alcance de VBA, y regla de FT.WEB vs VIGENTE. Función de FILTRO_PK también resuelta (sección 2).

- PENDIENTE DE CONFIRMACIÓN: función real de la columna ORDEN (J).
- PENDIENTE DE CONFIRMACIÓN: si Hoja1 y/o FILTRO_PK deben conservarse, migrarse o descartarse en la limpieza final del Excel (su función ya se conoce; falta decidir su destino).
- PENDIENTE DE CONFIRMACIÓN: formatos/unidades exactos aceptados para medidas (CA), peso (CC) y empaque (CE) — hoy son texto libre sin normalizar (ej. "950 g" vs "2.3 kg").

### Historial de resoluciones

| Fecha | Pregunta | Resolución |
|---|---|---|
| 2026-08-04 | ¿Nº ORDEN = máximo+1? | SÍ — confirmado por el usuario (sección 1). |
| 2026-08-04 | ¿Instalar oletools para VBA? | SÍ — confirmado, VBA inspeccionado en `AUDITORIA_EXCEL.md` sección 3. |
| 2026-08-04 | ¿FT.WEB debe considerar VIGENTE? | NO — se mantiene la fórmula actual sin cambios (sección 1). |

## 5. Validaciones bloqueantes (propuesta, no implementada)

- Modelo vacío.
- SKU vacío.
- Cualquier CampoX con contenido y ValorX vacío (X=1..31).
- Cualquier ValorX con contenido y CampoX vacío (X=1..31).
- Ausencia total de especificaciones completas (0 pares Campo/Valor completos).
- Conflicto Modelo/SKU en modo híbrido (Modelo y SKU apuntan a filas distintas).
- Duplicado dentro de la misma carga (mismo Modelo o SKU repetido en el lote pegado).
- Imposibilidad de determinar VIGENTE (ZK inaccesible, sin coincidencia, o coincidencias ambiguas).
- Error al crear el respaldo antes de guardar.
- Archivo Excel bloqueado (abierto por otro proceso) al momento de guardar.
- Pérdida de acceso a la ruta (local o red) durante el guardado.
- Error al verificar el archivo temporal antes de reemplazar el original.
- Encabezados incompatibles al importar una tabla externa (Agregar productos).

## 6. Advertencias (no bloqueantes)

- Hueco intermedio en la secuencia Campo/Valor.
- CODIGO FAMILIA o CODIGO SUB-FAMILIA vacío mientras el nombre correspondiente sí existe.
- Carac presente con Valor.N vacío (BX/BY, BZ/CA, CB/CC, CD/CE) — hoy ocurre en 728/2,650/866/535 productos respectivamente.
- Nº ORDEN con huecos en la secuencia (informativo, no bloqueante salvo que se confirme como identificador estricto).

## 7. Casos límite detectados en los datos actuales

- Fila 2643 (Modelo `PMST02B`): tiene simultáneamente Campo4 sin Valor4 **y** Valor3 sin Campo3 — dos anomalías Campo/Valor en el mismo producto.
- Modelo con tipo numérico (35 filas) conviviendo con Modelo tipo texto (7,536 filas) en la misma columna — cualquier comparación exacta de tipos debe normalizar antes de comparar (la fórmula VIGENTE ya lo hace vía `TEXT(A2,"0")`).
- 230 filas con ORDEN = `" "` (espacio) en vez de vacío real o número — a considerar si se valida ORDEN en el futuro.
- Carac5/Valor.5 y Carac6 son casi o completamente inertes (2, 1 y 0 filas respectivamente) — cualquier regla futura sobre ellos afectaría a un volumen mínimo de productos.

## 8. Mensajes recomendados (propuesta en español, no implementados)

- "Modelo vacío: la fila {n} no tiene Modelo." (bloqueante)
- "SKU vacío: la fila {n} no tiene SKU." (bloqueante)
- "Especificación incompleta: {CampoX} tiene contenido pero {ValorX} está vacío (fila {n})." (bloqueante)
- "Especificación incompleta: {ValorX} tiene contenido pero {CampoX} está vacío (fila {n})." (bloqueante)
- "Sin especificaciones: el producto no tiene ninguna pareja Campo/Valor completa." (bloqueante)
- "Hueco en especificaciones: existen parejas completas después de una pareja vacía (fila {n})." (advertencia)
- "No se pudo determinar VIGENTE para el Modelo {modelo}: no se encontró en ZK_ORDENAMIENTO.xlsx." (bloqueante)
- "Conflicto de identificación: el Modelo {modelo} y el SKU {sku} pertenecen a productos distintos ya existentes." (bloqueante)

## 9. Reglas de carga (propuesta, no implementada)

Ver `ARQUITECTURA_PROPUESTA.md` sección "Flujo híbrido" y "Guardado seguro".

## 10. Reglas de auditoría (propuesta, no implementada)

Ver `ARQUITECTURA_PROPUESTA.md` sección "Servicio de auditoría".

## 11. Reglas de respaldo (propuesta, no implementada)

Ver `ARQUITECTURA_PROPUESTA.md` sección "Guardado seguro".

## 12. Reglas de VIGENTE

Ver secciones 1 y 2 de este documento y `AUDITORIA_EXCEL.md` sección 9.

## 13. Reglas de FT. WEB

Ver secciones 1 y 2 de este documento y `AUDITORIA_EXCEL.md` sección 10.

## 14. Reglas de AVANCE

Ver secciones 1 y 2 de este documento y `AUDITORIA_EXCEL.md` sección 8. La futura regla deberá cubrir las 31 parejas Campo/Valor completas (no solo la primera), manteniendo Aplicación/Recomendaciones/Observaciones/Accesorios/Medidas/Peso/Empaque como hoy, más detección de errores CampoX/ValorX y huecos intermedios como advertencia. **No implementada todavía — solo documentada.**

## 15. Reglas de identificación

Ver sección 2 de este documento (0 duplicados Modelo/SKU) y Bloque 5 de `DICCIONARIO_DATOS.md` (Nº ORDEN).

## 16. Reglas de la auditoría previa (Etapa 3, 2026-08-04)

**Confirmadas/aplicadas por el usuario:**
- Celda vacía en edición = borrar el contenido anterior; el valor final propuesto queda vacío, no se conserva automáticamente el anterior.
- Nº ORDEN, AVANCE, VIGENTE y FT. WEB nunca se aceptan de la entrada del usuario: si llegan en una carga (pegado o JSON), se ignoran con advertencia y siempre se recalculan.
- Modo EDIT no admite productos nuevos (Modelo/SKU inexistentes) — rechazado con error.
- Modo ADD no admite productos existentes (Modelo/SKU ya existen) — rechazado con error.
- Modo HYBRID admite ambos, con la clasificación completa de la sección 20 del encargo (EXISTENTE/NUEVO/CONFLICTIVO/DUPLICADO_EN_CARGA/INVALIDO/SIN_CAMBIOS).
- Conflictos (Modelo y SKU no corresponden al mismo producto, o solo uno de los dos existe) siempre bloquean — nunca se sobrescriben automáticamente.
- Nº ORDEN para altas: máximo actual + 1, consecutivo por orden de entrada del lote, sin reutilizar huecos, **provisional** (no se reserva de forma permanente hasta que exista escritura real).

**Interpretación aplicada (documentada por no ser 100% explícita en el encargo original) — clasificación de cambios de columna:**
- `SIN_CAMBIO`: valor anterior y propuesto iguales (incluye ambos vacíos), comparación insensible a espacios externos.
- `NUEVO_VALOR`: anterior vacío, propuesto con contenido (se llena un campo que estaba vacío).
- `MODIFICADO`: anterior y propuesto con contenido, pero distintos.
- `BORRADO`: anterior con contenido, propuesto vacío.

**Observado en la ejecución real (Etapa 3):** un producto nuevo (Modelo ficticio) **siempre** falla la determinación de VIGENTE, porque ZK_ORDENAMIENTO.xlsx solo contiene códigos que ya pasaron por el sistema de ordenamiento.

**CONFIRMADO por el usuario (respuesta a la pregunta pendiente de Etapa 3):** la alta de un producto nuevo se **bloquea hasta que su Modelo aparezca en ZK_ORDENAMIENTO.xlsx**. No es un caso a resolver de otra forma (por ejemplo, permitir el alta sin VIGENTE determinado) — es el comportamiento deseado. El registro en TOTAL_ZK es un prerrequisito externo al flujo de BD_MEJORADA; la aplicación no lo genera ni lo asume, solo lo consulta y bloquea si no está. Esto **ya es exactamente** el comportamiento implementado en `audit_service.py`/`vigente_service.py` desde la Etapa 3 (sin cambios de código necesarios) — queda formalmente confirmado como regla de negocio, no solo como comportamiento observado.

**CONFIRMADO por el usuario (2026-11-05): Campo/Valor incompleto se puede guardar con REVISADO.** Un producto
**existente** cuyo único bloqueante es la regla Campo/Valor (`validar_campo_valor`: sin pareja completa, pareja 1
vacía, Campo sin Valor, Valor sin Campo, huecos) se guarda si quien guarda escribe **REVISADO** en el panel de
guardado real (además de la casilla y GUARDAR de siempre). La auditoría lo sigue mostrando como BLOQUEADO; el
servidor solo lo incluye con `revisado="REVISADO"` en `/api/save/commit` y deja constancia en las advertencias de
la operación. No se salta ningún otro bloqueante (VIGENTE indeterminado, conflicto, duplicado, modo incorrecto), y
las **altas** sin Campo/Valor siguen bloqueadas (el escritor de filas nuevas las revalida).

## 17. Regla técnica confirmada por evidencia: estrategia de escritura futura

La prueba de round-trip (Etapa 3, `docs/ROUNDTRIP_XLSM.md`) demostró que `openpyxl.load_workbook(...).save(...)` **no es seguro** como mecanismo de escritura real sobre `Información de datos técnicos.xlsm`: pierde un objeto de dibujo vinculado a una macro y todos los valores cacheados de fórmulas. **Regla aplicada de aquí en adelante: ningún endpoint de escritura real se implementará usando ese mecanismo** hasta que se adopte una alternativa (edición quirúrgica de XML o automatización COM de Excel, ambas documentadas en `ARQUITECTURA_PROPUESTA.md` sección 11.1).

**Actualización de Etapa 4 (2026-08-04):** la alternativa de edición quirúrgica de XML fue prototipada y probada (`backend/app/services/xlsm_xml_writer.py`, `docs/XML_WRITER_PROTOTYPE.md`) — resultado **APROBADO** para actualizar celdas, borrar celdas, editar filas y agregar productos, preservando VBA/botón/gráficos/vínculos externos byte a byte. **Sigue sin autorizarse ningún endpoint de escritura real.** COM de Excel sigue como Plan B, no implementado.

**Decisión de arquitectura confirmada, mismo día:** AVANCE (CJ), VIGENTE (CK) y FT.WEB (CL) migran a ser columnas **calculadas por BD_MEJORADA y almacenadas como valor de texto**, no como fórmula de Excel — ver sección 18 más abajo para la regla exacta. Resuelve la limitación que había quedado documentada (inconsistencia fórmula↔caché); no se implementó ningún replicador de la fórmula legacy, descartado explícitamente.

## 18. Regla confirmada (2026-08-04): AVANCE/VIGENTE/FT.WEB como columnas calculadas por la aplicación

- **CJ (AVANCE):** calculado por `avance_service` (31 parejas Campo/Valor completas + Aplicación/Recomendaciones/Observaciones/Accesorios/Medidas/Peso/Empaque). Se almacena como valor de texto, nunca como fórmula.
- **CK (VIGENTE):** se sigue consultando desde `ZK_ORDENAMIENTO.xlsx`. Se almacena como valor de texto. Si no se puede determinar, la operación (edición o alta) se bloquea por completo — no se escribe nada.
- **CL (FT. WEB):** calculado por `ft_web_service` con la regla ya confirmada (sección 1), sin condición por VIGENTE. Se almacena como valor de texto.
- Al editar o agregar un producto, la aplicación recalcula siempre CJ/CK/CL de esa fila; cualquier valor de CI:CL recibido del usuario se ignora/rechaza.
- Nº ORDEN (CI) solo se calcula para productos nuevos (máximo actual + 1); en productos existentes se conserva sin tocar.
- **Transición controlada, no una migración completa:** por ahora solo se recalculan CJ:CL de las filas efectivamente editadas o agregadas; las demás filas conservan temporalmente su fórmula legacy actual. **La migración global de CJ:CL para todos los productos existentes será una etapa independiente, auditable y reversible** — no ejecutada todavía.
- No se autoriza escritura sobre el Excel original; todas las pruebas de esta regla se ejecutaron exclusivamente sobre copias temporales.

### 18.1 Migración global de CJ:CL (2026-08-24) — fase 1 ejecutada sobre una copia

La etapa independiente que anunciaba el punto anterior está **implementada y
auditada**, y se detuvo antes de tocar producción. Reglas confirmadas al
ejecutarla:

- **La fórmula legacy no se replica.** Solo revisaba `Campo1`/`Valor1`;
  `avance_service` revisa las 31 parejas. Los 15 productos que eso reclasifica
  son una **mejora intencional de regla**, no un error del libro.
- **Una diferencia no es un error por defecto.** La auditoría clasifica cada una
  por su naturaleza: mejora de redacción (2.785 celdas), mejora de regla más
  estricta (15), dato desactualizado respecto de ZK (3), consecuencia del nuevo
  AVANCE (15).
- **`DESCONTINUADO` sigue sin forzar `FT. WEB = NO`**, confirmado sobre los 200
  productos descontinuados reales.
- **Nunca se inventa un valor.** Modelo ausente de ZK, ambiguo o fuente caída →
  fila `BLOCKED_BY_ZK` y **no se genera copia candidata**. En el libro real:
  0 bloqueadas, los 7.622 Modelos resuelven.
- **CI (`Nº ORDEN`) no se toca**, y se verifica celda por celda antes y después.
- **`READY_FOR_MANUAL_VALIDATION` es el final de la fase.** No existe endpoint,
  botón ni script capaz de reemplazar producción; una prueba lo verifica
  enumerando el esquema OpenAPI. Aplicarla sobre el archivo productivo requiere
  autorización explícita aparte.

Cifras y evidencia: `docs/GLOBAL_CJ_CK_CL_AUDIT.md`. Mecánica:
`docs/GLOBAL_CALCULATED_COLUMNS_MIGRATION.md`.

## 19. Regla confirmada (2026-08-04): arquitectura objetivo final — Excel reducido a únicamente BD_PRODUCTOS

El objetivo final de BD_MEJORADA es que el Excel conserve **exclusivamente la hoja BD_PRODUCTOS**; toda la lógica de las demás 8 hojas se ejecuta en el backend/frontend. Detalle completo (equivalencias hoja→componente, condiciones de entrada, checklist de verificación) en `docs/ARQUITECTURA_PROPUESTA.md` sección 21. Resumen de la regla:

- Hojas que eventualmente se eliminan: Hoja1, FILTRO_PK, LOG_GESTION, AUX_DASHBOARD, RESUMEN_DASH, DASHBOARD, INSTRUCCIONES_DASH, COMPLETITUD — cada una con su equivalente ya definido en la aplicación (ver tabla en `ARQUITECTURA_PROPUESTA.md` sección 21.1).
- BD_PRODUCTOS final conserva sus columnas actuales hasta CL (90 columnas de la tabla `data`); CI/CJ/CK/CL calculadas por la aplicación y almacenadas como valor de texto (regla ya confirmada en la sección 18).
- El Excel final no depende de fórmulas entre hojas, DASHBOARD, AUX_DASHBOARD, RESUMEN_DASH, COMPLETITUD, LOG_GESTION, vínculos externos para VIGENTE, ni macros de búsqueda/filtrado. La app sigue consultando `ZK_ORDENAMIENTO.xlsx` para VIGENTE, pero desde el backend.
- **Confirmado explícitamente por el usuario: esto es una meta documentada, no una autorización para actuar ahora.** No se elimina ninguna hoja, macro, botón, dibujo, gráfico ni vínculo en esta etapa. La eliminación ocurrirá en una **migración final independiente**, sobre una copia temporal, solo después de que exista una prueba de equivalencia por cada hoja que confirme que su funcionalidad ya está cubierta por la aplicación, y con una limpieza posterior de dependencias obsoletas (VBA si deja de ser necesario, botones, dibujos, gráficos, `externalLinks`, `calcChain.xml`, nombres definidos huérfanos, relaciones huérfanas).

## 20. Reglas confirmadas (2026-08-04): guardado seguro, concurrencia e historial externo (Etapa 5)

- **El reemplazo del XLSM original requiere doble candado de configuración**: `WRITE_ENABLED=true` Y `ALLOW_ORIGINAL_REPLACEMENT=true` simultáneamente. Ambos parten en `false` y ningún llamador real de esta etapa los activa contra `Información de datos técnicos.xlsm` — el reemplazo real y el rollback solo se probaron contra fixtures/copias aisladas.
- **Un preview es inmutable y se consume una sola vez.** Se invalida si: expira (`PREVIEW_EXPIRE_MINUTES`, 30 min por defecto), el hash del Excel cambia, el hash de ZK cambia, o ya fue consumido por otra operación. No puede alterarse después de creado — un guardado real siempre reconstruye su plan a partir del payload persistido, nunca de datos nuevos enviados en el momento de guardar.
- **El lock de aplicación bloquea toda operación de guardado concurrente sobre el mismo archivo.** Un lock activo (no expirado) rechaza cualquier segunda adquisición; un lock vencido se reclama conservando evidencia; nunca se elimina un lock ajeno activo.
- **Si el origen cambia durante la operación (fuera del control de BD_MEJORADA), la operación se aborta sin reemplazar nada** (`CONCURRENT_SOURCE_CHANGE`) — nunca se sobrescriben cambios externos, ni se asume que el cambio es benigno. Ver el incidente documentado en `ESTADO_PROYECTO.md` (posible OneDrive/Excel tocando el archivo).
- **Toda verificación crítica del temporal debe pasar antes de considerar un reemplazo.** Si falla, el temporal y el respaldo se conservan como evidencia y no se reemplaza nada.
- **El rollback se decide por si el reemplazo YA OCURRIÓ, no por el tipo de error.** Cualquier fallo posterior a un reemplazo real dispara una restauración desde el respaldo verificado.
- **El historial externo (SQLite, sucesor de LOG_GESTION) nunca reemplaza a BD_PRODUCTOS como fuente maestra de productos** — solo registra identificadores, campos efectivamente modificados y resultados calculados afectados, nunca las 90 columnas completas de un producto sin cambios.
- Ver `docs/SAFE_SAVE_PIPELINE.md` y `docs/EXTERNAL_AUDIT_LOG.md` para el detalle técnico completo.

## 21. Reglas confirmadas (2026-08-07): ACTUALIZAR DATA

Confirmadas por el usuario tras presentarle la auditoría de fuentes con las cifras de
impacto. La inspección había disparado la regla de detención por diferencias que cambian
la regla de negocio; estas tres decisiones la resolvieron. Detalle y evidencia en
`docs/ACTUALIZAR_DATA_AUDITORIA_FUENTES.md` y `docs/ACTUALIZAR_DATA.md`.

### 21.1 Origen de cada campo (CONSULTA usa DOS tablas, no una)

Verificado contra los valores cacheados reales de la hoja CONSULTA: **0 discrepancias en
los 9 campos**.

| Campo de BD_PRODUCTOS | Origen real en ZK |
|---|---|
| `Sku` | `TOTAL_ZK.SKU` |
| `Descripción Corta` | `TOTAL_ZK.NOMBRE` |
| `Marca` | `TOTAL_ZK.MARCA` |
| `CODIGO FAMILIA` | **`SISTEMAS.Cod_Familia`** |
| `FAMILIA` | `TOTAL_ZK.FAMILIA` |
| `CODIGO SUB-FAMILIA` | **`SISTEMAS.CodSub`** |
| `SUB-FAMILIA` | `TOTAL_ZK.SUB-FAMILIA` |
| `L.NEGOCIO` | **`TOTAL_ZK.MAQUINARIA`** (el nombre no coincide; la posición sí) |
| `ORDEN` | `TOTAL_ZK.ORDEN` |

Un producto presente en `TOTAL_ZK` y ausente de `SISTEMAS` **no puede** resolver
`CODIGO FAMILIA` ni `CODIGO SUB-FAMILIA`.

### 21.2 Comparación textual estricta

`187` (número en BD_PRODUCTOS) y `'0187'` (texto en ZK) son **valores distintos**. ZK es
la autoridad de formato y el cero inicial se recupera. Afecta a `CODIGO FAMILIA`,
`CODIGO SUB-FAMILIA` y `ORDEN`.

Evidencia que respalda la decisión: BD_PRODUCTOS ya contenía residuos del procedimiento
manual con el formato de ZK (fila 7540 con `'0184'`/`'14'` como texto; 231 celdas de
`ORDEN` como texto).

### 21.3 ORDEN vacío en ZK se escribe como espacio literal

La fórmula real de CONSULTA es `IF(VLOOKUP(...)="", " ", VLOOKUP(...))`: devuelve un
**espacio**, no vacío. Se reproduce fiel. 230 filas de BD_PRODUCTOS ya lo contienen.

Es el único campo con esta semántica.

### 21.4 Un vacío de ZK nunca borra un valor existente

Se clasifica `DATOS_ZK_INCOMPLETOS`, se muestra el valor actual junto al vacío de ZK, y
la celda **no es seleccionable**. No se puede forzar el borrado desde esta función.

La condición es «ZK no aporta valor» (`None`), **no** «el valor propuesto está en
blanco»: el espacio de la regla 21.3 no es un vacío y debe poder proponerse.

### 21.5 Normalización de la clave

`BD_PRODUCTOS.Modelo ↔ ZK.CODIGO`, con `normalize_modelo`: texto preservando ceros
iniciales, guiones, puntos y barras; recorta espacios exteriores; **compara sin
distinguir mayúsculas**, igual que `VLOOKUP` de Excel. Verificado: 0 colisiones de
normalización en las tres fuentes.

### 21.6 Columnas que ACTUALIZAR DATA puede y no puede tocar

**Puede**: los nueve de 21.1.

**No puede, nunca**: `Modelo`, `Nº ORDEN`, `AVANCE`, `VIGENTE`, `FT. WEB`, cualquier
pareja `Campo/Valor`, cualquier `Carac/Valor`, y toda otra columna.

**`ORDEN` (columna J) recibe el `ORDEN` de ZK durante ACTUALIZAR DATA.**
**`Nº ORDEN` (columna CI) no participa**: sigue siendo «máximo actual + 1» solo para
productos nuevos, y esta función nunca crea productos nuevos.

`AVANCE`/`VIGENTE`/`FT.WEB` se recalculan por el pipeline para toda fila tocada (regla 18
ya vigente); VIGENTE sigue bloqueando la operación si no puede determinarse.

### 21.7 Clasificaciones y qué bloquean

`COINCIDENTE_SIN_CAMBIOS` · `COINCIDENTE_CON_CAMBIOS` (seleccionable campo a campo) ·
`SOLO_EN_BD_PRODUCTOS` (no se borra ni se vacía nada) · `SOLO_EN_ZK` (no se agrega
automáticamente; se lista para «Agregar productos») · `DUPLICADO_EN_BD_PRODUCTOS`
(bloquea todas las filas de esa clave) · `DUPLICADO_EN_ZK` (bloquea la clave; **nunca se
elige la primera ni la última coincidencia**, a diferencia de `VLOOKUP`) ·
`CONFLICTO_DE_NORMALIZACION` (bloquea) · `DATOS_ZK_INCOMPLETOS` (conserva y advierte) ·
`ERROR_DE_FUENTE` (bloquea).
