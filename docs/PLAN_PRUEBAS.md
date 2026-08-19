# PLAN_PRUEBAS.md

Plan de pruebas para las futuras etapas de desarrollo. Ninguna prueba destructiva se ejecutó en esta auditoría — este documento es la planificación, no la ejecución.

## 1. Pruebas unitarias

- Servicio de validación Campo/Valor: dado un diccionario de fila, detecta correctamente CampoX-sin-Valor, ValorX-sin-Campo, huecos intermedios, y ausencia total de especificaciones — usando como casos base los ejemplos reales extraídos en esta auditoría (fila 280 Campo4 sin Valor4, fila 2643 con doble anomalía, etc., ver `AUDITORIA_EXCEL.md` sección 6).
- Servicio de clasificación híbrida (EXISTENTE/NUEVO/CONFLICTIVO/DUPLICADO EN LA CARGA/INVÁLIDO).
- Cálculo de Nº ORDEN propuesto (máximo + 1) — pendiente de confirmación de la regla antes de escribir la prueba definitiva.

## 2. Pruebas de lectura Excel

- Abrir `Información de datos técnicos.xlsm` con `openpyxl` y confirmar que se detectan exactamente las hojas presentes hoy (9, incluyendo `Hoja1`), sin asumir una lista fija — para detectar si en producción aparece una estructura distinta.
- Confirmar que la tabla `data` de BD_PRODUCTOS se lee con 90 columnas (A:CL) y que CM:CO existen pero vacías.
- Confirmar lectura correcta de encabezados con tildes/eñes (`Descripción`, `Aplicación`) sin corrupción de codificación.

## 3. Pruebas XLSM

- Abrir con `keep_vba=True` y confirmar que `xl/vbaProject.bin` sigue presente en el zip resultante tras cualquier operación de guardado de prueba (sobre una copia, nunca sobre el original).
- Confirmar que el tamaño del `vbaProject.bin` no cambia tras un ciclo abrir→guardar-como-copia→cerrar (round-trip), como indicador indirecto de que el proyecto VBA no se corrompió.

## 4. Pruebas de preservación de VBA

- Round-trip: copiar el `.xlsm` a `temp/`, abrirlo, no modificar nada, guardarlo con otro nombre en `temp/`, comparar hash del `vbaProject.bin` extraído de ambos (original vs copia guardada). Si difiere, `openpyxl` no es seguro para escritura directa sobre este archivo y se necesita una estrategia alternativa (edición quirúrgica del XML sin pasar por un guardado completo de `openpyxl`, o herramienta adicional).
- Esta prueba es **bloqueante** antes de implementar cualquier escritura real sobre el archivo de producción.

### 4.1 EJECUTADA en Etapa 3 (2026-08-04) — Resultado: RECHAZADO

Ejecutada con `scripts/test_xlsm_roundtrip.py` sobre el archivo real (detalle completo en `docs/ROUNDTRIP_XLSM.md`). El hash de `xl/vbaProject.bin` **sí coincidió** (idéntico, 37,376 bytes) — la prueba original tal como estaba planteada arriba habría dado "aprobado". Pero la comparación más profunda hecha en Etapa 3 (paquete ZIP completo + celda por celda, no solo el hash de VBA) encontró dos problemas reales que la prueba mínima original no habría detectado:

1. El botón "FILTRAR" (objeto de dibujo vinculado a la macro `FiltrarMasivoExacto`) se pierde por completo.
2. Los valores cacheados de **todas** las celdas con fórmula se pierden.

**Lección para pruebas futuras**: comparar solo el hash de `vbaProject.bin` es **necesario pero no suficiente** para certificar que un round-trip es seguro — hay que comparar también objetos de dibujo/drawings y valores cacheados, tal como se hizo en Etapa 3. Se confirma que esta prueba es bloqueante: **no se avanzará a escritura real sobre el archivo hasta resolver ambos hallazgos** (ver `docs/ARQUITECTURA_PROPUESTA.md` sección 11.1 para las alternativas propuestas).

### 4.2 EJECUTADA en Etapa 4 (2026-08-04) — edición quirúrgica de XML — Resultado: APROBADO

Ejecutada con `scripts/test_xlsm_xml_writer.py` (5 pruebas: UPDATE, CLEAR, edición de fila, alta de producto, lote mixto), reutilizando y ampliando la infraestructura de comparación de `scripts/test_xlsm_roundtrip.py`. Detalle completo con evidencia en `docs/XML_WRITER_PROTOTYPE.md`. Resultado: las 5 pruebas PASS, cero componentes del paquete perdidos o cambiados fuera de lo esperado, VBA/botón/gráficos/vínculos externos/`sharedStrings.xml` byte a byte idénticos en todos los casos, hashes de `Información de datos técnicos.xlsm` y `ZK_ORDENAMIENTO.xlsx` intactos tras la corrida completa.

**Limitación encontrada y RESUELTA el mismo día por decisión de arquitectura:** al actualizar una fila existente, el valor cacheado de AVANCE/FT.WEB que el escritor calculaba usaba la regla PROPUESTA de 31 parejas, no la fórmula legacy que permanecía en la celda — inconsistencia fórmula↔caché si Excel recalculaba después. El usuario confirmó que AVANCE/VIGENTE/FT.WEB migran a ser columnas calculadas por la aplicación y almacenadas como valor de texto (sin fórmula), eliminando la inconsistencia de raíz. Reejecutadas las 5 pruebas del script contra este comportamiento — siguen PASS. Ver `docs/XML_WRITER_PROTOTYPE.md` sección 0 y 13 (actualizadas) y `docs/REGLAS_NEGOCIO.md` sección 18.

## 5. Pruebas de respaldo

- Confirmar que antes de cada escritura simulada se crea un archivo en `backups/` con timestamp y que su hash coincide con el del archivo original antes de la escritura.
- Confirmar que un respaldo puede reabrirse sin errores.

## 6. Pruebas de archivo temporal

- Confirmar que la escritura ocurre primero en `temp/`, nunca directamente sobre el archivo de producción.
- Confirmar que si la verificación post-escritura falla (estructura inesperada), el archivo de producción **no se reemplaza**.

## 7. Pruebas Campo sin Valor

- Caso real: fila 280, Campo4="Si", Valor4 vacío → debe marcarse bloqueante.
- Caso sintético: las 31 posiciones, una por una, para confirmar que la regla se aplica de forma genérica y no solo a las primeras columnas.

## 8. Pruebas Valor sin Campo

- Caso real: fila 2643, Valor3="Material", Campo3 vacío → debe marcarse bloqueante.

## 9. Pruebas sin especificaciones

- Caso real: usar uno de los 11 productos detectados sin ninguna especificación completa (ver `reports/audit_bd_productos_raw.json`) → debe marcarse bloqueante si la regla de "al menos una especificación completa" se activa.

## 10. Pruebas de huecos intermedios

- No se encontró ningún caso real de hueco intermedio en los datos actuales (0 detectados) — la prueba deberá usar un **caso sintético construido a mano** (ej. Campo1/Valor1 completo, Campo2/Valor2 vacío, Campo3/Valor3 completo) para verificar que el detector lo marca como advertencia.

## 11. Pruebas de Modelo/SKU

- Modelo vacío → bloqueante.
- SKU vacío → bloqueante.
- Modelo con espacios extra (" ABC123 ") comparado contra "ABC123" existente → debe evaluarse tras normalización (ningún caso real de esto se detectó en los 7,571 productos actuales, pero la regla debe sostenerse ante datos futuros).
- Modelo numérico vs. Modelo texto equivalente (ej. `241208` vs `"241208"`) — caso real: existen 35 Modelos numéricos hoy; probar que no colisionan falsamente ni se pierden en comparaciones de tipo.

## 12. Pruebas de duplicados

- Dataset actual como caso base: 0 duplicados Modelo, 0 duplicados SKU, 0 duplicados Modelo+SKU — la prueba de regresión más simple es "correr el detector sobre BD_PRODUCTOS actual y confirmar 0 duplicados", útil como canario si el detector se rompe.
- Caso sintético: dos filas con el mismo Modelo pero SKU distinto → debe reportarse como conflicto, no como duplicado simple.

## 13. Pruebas de modo híbrido

- Lote con una fila EXISTENTE (Modelo+SKU coinciden con una fila real), una NUEVA (ninguno existe), una CONFLICTIVA (Modelo de un producto real + SKU de otro producto real distinto), y dos filas duplicadas entre sí dentro del mismo lote → verificar las 5 clasificaciones posibles en un solo test.

## 14. Pruebas de celdas borradas

- Al editar una fila existente, dejar una celda de la nueva información vacía → debe borrar el valor anterior de esa celda (regla confirmada), y debe reflejarse en la auditoría previa como "celda borrada", no como "sin cambios".

## 15. Pruebas de AVANCE

- Reproducir la fórmula actual (K, L, M, N/O, BY, CA, CC, CE) contra una muestra de filas reales y comparar el resultado con el valor cacheado en el Excel (ej. fila con "Falta medidas, ") — confirma que la reimplementación en Python es fiel antes de ampliarla a las 31 parejas.
- Una vez definida la regla ampliada (con aprobación del usuario), probar que detecta los 26+1 errores Campo/Valor que la fórmula actual no ve.

## 16. Pruebas de VIGENTE

- Reproducir el `VLOOKUP` contra TOTAL_ZK para una muestra de Modelos reales (incluyendo los 35 Modelos numéricos, para probar la rama `TEXT(A2,"0")`) y comparar contra el valor cacheado en BD_PRODUCTOS.
- Caso "Modelo no encontrado en ZK" (sintético, ya que hoy la cobertura es 100%) → debe bloquear, no devolver vacío ni "DESCONTINUADO" por defecto.

## 17. Pruebas de FT. WEB

- Reproducir la fórmula actual para las 5 combinaciones de L.NEGOCIO observadas y confirmar igualdad con el valor cacheado.
- Caso L.NEGOCIO fuera de las 5 categorías conocidas (sintético) → confirmar que el comportamiento (cadena vacía) es intencional y no un bug antes de replicarlo.

## 18. Pruebas con ZK inaccesible

- Simular `ZK_ORDENAMIENTO.xlsx` movido/renombrado/bloqueado → la carga debe bloquearse con mensaje claro, nunca continuar con VIGENTE vacío o inventado.

## 19. Pruebas con archivo abierto

- Simular `Información de datos técnicos.xlsm` abierto en Excel por otra persona al momento de guardar → el guardado seguro debe detectar el bloqueo y abortar sin corromper nada, informando al usuario.

## 20. Pruebas con pérdida de acceso

- Simular pérdida de conectividad a la ruta de red de producción durante una lectura o escritura → debe fallar de forma controlada, sin dejar el archivo en un estado intermedio.

## 21. Pruebas de auditoría

- Confirmar que la auditoría previa refleja exactamente los cambios que luego se aplican (no debe haber discrepancia entre lo mostrado y lo escrito).
- Confirmar que la auditoría posterior registra todos los campos requeridos por el usuario (usuario, fecha/hora, modelo, SKU, descripción, acción, campo, valor anterior/nuevo, tipo de operación, tipo de carga, lote, resultado).

## 22. Pruebas de historial

- Confirmar que el historial ampliado (sucesor de LOG_GESTION) sigue siendo consultable por Modelo/SKU tal como hoy lo hace `LOG_GESTION` vía VLOOKUP, sin perder esa capacidad de trazabilidad.

## 23. Pruebas de escritorio

- Grilla de ~90 columnas: scroll horizontal funcional, encabezados fijos, edición inline sin perder la fila de referencia.

## 24. Pruebas de celular

- Formulario por producto: todos los ~90 campos accesibles sin pérdida de datos, validación de errores visible sin necesidad de scroll horizontal extenso.

## 25. Pruebas de grandes cargas

- Lote de pegado con volumen similar al histórico observado (LOG_GESTION tiene 444 registros históricos; probar con lotes de 500-1000 filas) para medir tiempo de respuesta del filtrado y de la auditoría previa antes de comprometerse a un límite de UX.

## 26. Pruebas de restauración desde backup

- Confirmar que un backup generado por el flujo de guardado seguro puede restaurarse manualmente (copiar sobre el archivo de producción) y que el resultado abre correctamente en Excel, incluyendo el proyecto VBA.

## 27. Pruebas de equivalencia previas a eliminar cada hoja (futuro — NO ejecutadas todavía)

Requisito confirmado por el usuario (2026-08-04, ver `docs/ARQUITECTURA_PROPUESTA.md` sección 21): **ninguna hoja se elimina sin una prueba de equivalencia previa** que confirme que su funcionalidad ya está cubierta por la aplicación. Una por hoja, a implementar cuando arranque esa fase (no en esta etapa):

- **Hoja1** (verificador de duplicados): la validación automática de duplicados del backend debe detectar los mismos casos que la fórmula `COUNTIF` de Hoja1 sobre el mismo conjunto de datos (hoy 0 duplicados reales — usar casos sintéticos para la prueba real).
- **FILTRO_PK**: la búsqueda masiva por Modelo/SKU (`search_service`, ya construido en Etapa 2) debe devolver el mismo conjunto de filas que `AdvancedFilter` con la misma lista de Modelos pegada en FILTRO_PK.
- **LOG_GESTION**: el historial de la aplicación debe poder responder, para un Modelo/SKU dado, al menos lo mismo que hoy responde el `VLOOKUP` de LOG_GESTION (trazabilidad no debe perderse), además de los campos ampliados ya definidos (usuario, valor anterior/nuevo, lote, resultado).
- **AUX_DASHBOARD**: los servicios de validación/completitud del backend (`validation_service`, `avance_service`) deben reproducir, para los 7,571 productos reales, las mismas 16 columnas calculadas de AUX_DASHBOARD (Pendientes, Estado_Completitud, Nro_Faltantes, Faltante_Principal, Estado, FT.WEB, fechas, 8 columnas "Falta X") — ya validado parcialmente en Etapa 2 (reproduce exactamente 26/1/0/11 de la auditoría).
- **RESUMEN_DASH**: las agregaciones dinámicas del backend deben reproducir los mismos totales por marca/familia/subfamilia/línea de negocio/estado que hoy calculan las fórmulas `COUNTIF`/`COUNTIFS`/`SUM` de RESUMEN_DASH.
- **DASHBOARD**: la página principal responsive debe mostrar los mismos 6 indicadores/gráficos (o su equivalente funcional) que hoy muestra DASHBOARD, alimentados por el backend en vez de por RESUMEN_DASH.
- **INSTRUCCIONES_DASH**: la sección de ayuda debe contener, como mínimo, el mismo contenido informativo (comparación de texto, no de fórmula).
- **COMPLETITUD**: el módulo de productos pendientes debe reproducir el % de completitud por marca, corrigiendo de paso el rango fijo obsoleto ya documentado (`$D$2:$D$7542` vs. 7,580 filas reales de AUX_DASHBOARD).

## 28. Pruebas de la migración final del Excel (futuro — NO ejecutadas todavía)

Solo cuando las 8 pruebas de equivalencia de la sección 27 estén aprobadas. Migración siempre sobre una **copia temporal**, nunca sobre el original (mismo principio que toda la Etapa 4). Verificación obligatoria del resultado:

- El archivo resultante contiene **únicamente** la hoja BD_PRODUCTOS (0 hojas adicionales).
- BD_PRODUCTOS conserva: las 7,571 filas de datos; las 90 columnas de la tabla `data`; los encabezados de fila 1; los estilos relevantes; la tabla `data` en sí (nombre, `ref`); Modelo y SKU sin alteración; Nº ORDEN; AVANCE; VIGENTE; FT. WEB.
- Limpieza de dependencias obsoletas verificada componente por componente: proyecto VBA (si deja de ser necesario), botones, dibujos, gráficos, `xl/externalLinks/*`, `xl/calcChain.xml`, nombres definidos asociados a hojas eliminadas (p. ej. `_xlnm._FilterDatabase` de AUX_DASHBOARD), relaciones huérfanas en cualquier `.rels`, y cualquier otro objeto/componente sin uso tras la eliminación.
- Reutilizar y ampliar la infraestructura de comparación de paquete ya construida (`scripts/test_xlsm_roundtrip.py`, `scripts/test_xlsm_xml_writer.py`) para confirmar que nada se pierde por accidente además de lo deliberadamente eliminado.
- Esta migración es una **etapa independiente, auditable y reversible** — no se ejecuta como parte del trabajo actual, solo queda planificada aquí.

## Nota (Etapa 1)

No se ejecutó ninguna prueba destructiva en esta etapa, conforme a la instrucción explícita del usuario. Este plan queda listo para implementarse cuando arranque el desarrollo del backend.

## Actualización de Etapa 8 (2026-08-05) — grilla tipo Excel (ProductExcelGrid)

**77 pruebas Vitest de frontend** (37 de Etapas 6-7 + 40 nuevas): `gridColumnMapping.test.ts` (9, mapeo de encabezado→lógico/grupo, orden real preservado), `cellState.test.ts` (11, deriveCellState + evaluateCampoValorPairs incluyendo hueco intermedio), `useGridEditState.test.ts` (10, overlay/undo/redo/restoreCell/restoreRow/clearAll/ceros iniciales, vía `renderHook`), `ProductExcelGrid.test.tsx` (9, montaje real de AG Grid sobre jsdom con polyfills de `ResizeObserver`/`offsetWidth` en `tests/setup.ts`: render de columnas con acentos/ceros iniciales, columna calculada no editable, edición de celda end-to-end, `getPayloadRows()` del ref, deshacer, Supr con protección de Modelo/SKU, selector de columnas, rechazo de Modelo vacío). **Limitación honesta:** una de las 9 pruebas de `ProductExcelGrid.test.tsx` (deshacer después de una edición de texto) es ocasionalmente flaky en jsdom por la interacción asíncrona real del editor de celda de AG Grid con `userEvent` -- mitigado con reintentos explícitos, documentado en el propio archivo de prueba; la funcionalidad de deshacer en sí queda cubierta de forma determinista por `useGridEditState.test.ts` (puro) y por la prueba de Borrar+Deshacer (vía teclado, sin editor de texto).

**E2E Playwright nuevo** (`e2e/grid.spec.ts`, 4 pruebas × 2 proyectos): buscar+editar con teclado+auditoría+dry-run real (sin tocar el Excel), selector de columnas, protección de columnas calculadas en Agregar, y el mensaje de "pantalla más ancha" en celular. **Ejecutado en aislamiento 3 veces independientes: 4/4 en desktop-1440 y 1/1 aplicable en mobile-390 (3 omitidas por diseño) las 3 veces, sin fallos.** Al correrlo como parte de la suite E2E completa (8 specs, ~15 min seguidos) aparecieron fallos de login distribuidos en TODOS los specs por igual, incluidos varios que esta etapa no tocó -- diagnosticado como degradación del servidor de desarrollo Vite bajo corridas sostenidas en este entorno, no como un defecto de la grilla (detalle completo, con la investigación paso a paso, en `ESTADO_PROYECTO.md` sección "ETAPA 8"). Ejecutado contra backend+frontend reales (`reuseExistingServer: true`), con el usuario E2E desechable existente (`e2e_playwright_admin`).

**Backend:** ningún endpoint nuevo, ninguna prueba nueva de reglas de negocio -- `preview-edit`/`preview-add`/`preview-hybrid` y `GET /api/metadata/workbook` ya existían y ya estaban probados (Etapas 2-3); la grilla los consume tal cual. Se corrió la suite completa de backend como regresión (ver `ESTADO_PROYECTO.md` sección "ETAPA 8" para las cifras exactas de la corrida).

## Actualización de Etapa 6 (2026-08-04) — autenticación real y frontend

**409 pruebas de backend automatizadas totales, todas en verde** (340 de Etapas 2-5 + 69 nuevas): `test_auth_service.py` (15, unitarias: hash/verificación, bootstrap, bloqueo por fuerza bruta, ciclo de vida de sesión, pepper distinto no resuelve), `test_auth_api.py` (11, integración vía TestClient sobre configuración AISLADA: login/logout/lockout/change-password/status nunca expone username), `test_authorization.py` (19: endpoints públicos vs protegidos, 401 sin sesión, 403 con rol distinto de ADMINISTRADOR, commit sigue 503, WRITE_ENABLED sigue false), `test_listing_api.py` (9: paginación, filtros, orden, con_errores contra los 7,571 productos reales), `test_history_api.py` (7: paginación/filtros del historial sobre base aislada, sucesor del VLOOKUP de LOG_GESTION), `test_status_api.py` (3: nunca expone hash completo ni ruta absoluta), 2 pruebas nuevas de `POST /api/audit/parse-tsv` en `test_audit_api.py`, `test_excel_reader_concurrency.py` (2, nuevo) y una prueba nueva en `test_vigente_service_concurrency.py` -- estas últimas tres son regresión de los dos bugs de concurrencia reales encontrados al ejercitar el dashboard desde el frontend (ver `docs/RESPONSIVE_DESIGN.md` sección 7 y `CLAUDE.md`).

**Frontend:** 35 pruebas Vitest + React Testing Library (comportamiento, no snapshots) cubriendo `api/client.ts` (401 de sesión vs. 401 de credenciales, 403, 409/422/503, fallo de red, query params), `describeApiError`/`ErrorBanner`/`EmptyState`, `LoginPage` (validación, mostrar/ocultar contraseña, credenciales incorrectas, cuenta bloqueada, fallo de conexión), `ProtectedRoute` (redirección/acceso), `AuditPreviewPanel` (resumen, ocultar SIN_CAMBIO, BLOQUEADO) y `DryRunPanel` (checkbox obligatorio, botón de guardado real siempre deshabilitado, "Original modificado: NO"). E2E con Playwright (`frontend/e2e/`, proyectos `desktop-1440` y `mobile-390`): login correcto/incorrecto, ruta protegida, logout, dashboard con datos reales, navegación desde indicadores, búsqueda individual/masiva, editar producto + auditoría previa + dry-run real sin tocar el Excel, borrado de celda, producto nuevo bloqueado por ZK, análisis de encabezados TSV, modo híbrido con filtro por categoría, historial con detalle de operación, navegación responsive (sidebar vs. drawer), sin desbordamiento horizontal. Usuario E2E desechable (`e2e_playwright_admin`) creado/destruido por `frontend/e2e/global-setup.ts`/`global-teardown.ts` contra la base auxiliar local -- nunca contra el Excel real. Resultado de la corrida más reciente en `docs/ESTADO_PROYECTO.md` sección "ETAPA 6".

**Hallazgo real durante la ejecución (no un defecto de las pruebas, un defecto real que las pruebas expusieron):** el primer intento de correr la suite E2E completa contra el backend real falló en 14 de 16 pruebas porque el ayudante de login esperaba a que el DASHBOARD terminara de cargar (dato pesado, recalculado sobre 7,571 productos + 18,013 filas de ZK) como señal de "login exitoso" -- con la caché fría, esa carga superaba el timeout de 20s. La causa raíz no era el login (que sí funcionaba, confirmado por el `error-context.md` de Playwright mostrando la barra de navegación ya renderizada) sino dos bugs reales de concurrencia del backend (`excel_reader`/`vigente_service` sin lock alrededor de la recarga) que la propia suite E2E ayudó a encontrar por ser la primera vez que se generaron 4 requests concurrentes reales desde un navegador contra el backend real. Corregidos ambos (ver `CLAUDE.md`), y el ayudante de login se corrigió para esperar solo la señal de sesión establecida (la barra de navegación), no la carga completa del dashboard -- cada prueba que sí necesita datos del dashboard los espera explícitamente con su propio timeout.

## Actualización de Etapa 7 (2026-08-05) — CLI de administrador, scripts operativos, validación local end-to-end

**422 pruebas de backend automatizadas totales, todas en verde** (409 de Etapas 2-6 + 13 nuevas): `backend/tests/test_manage_admin_cli.py` (10: crear/duplicado rechazado/contraseña corta/confirmación no coincide/reset-password requiere usuario existente/cambia el hash/activar-desactivar/usuario inexistente/`status` nunca expone hash ni sal — importa `scripts/create_admin.py` como módulo, monkeypatcheando `getpass`, contra una base `Settings` aislada en `tmp_path`, nunca la base real), `backend/tests/test_write_guard.py` (3: `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` siguen `false` en el `.env` REAL del proyecto — no una fixture — y los valores por defecto de la clase `Settings` sin ningún `.env` son seguros por sí mismos).

**Frontend: 37 pruebas Vitest** (35 de Etapa 6 + 2 nuevas): `AppShell.test.tsx` (el aviso "MODO DE PRUEBA — EL EXCEL ORIGINAL NO SERÁ MODIFICADO" está siempre presente) y `DryRunPanel.test.tsx` (el dry-run se ejecuta asociado al `username` de la sesión autenticada, no a un valor fijo).

**Validación end-to-end real** (no solo pytest/Vitest): con backend y frontend reales levantados en `127.0.0.1:8000`/`127.0.0.1:5173` y un administrador de fixture desechable (`qa_etapa7`, creado vía `auth_service` directamente, nunca vía la interfaz de registro porque no existe, eliminado al cierre de la etapa), se ejercitaron por HTTP real y por navegador real (Playwright, capturas en `reports/frontend/etapa7/`): login correcto, login incorrecto, bloqueo tras 5 intentos fallidos consecutivos, `GET /api/auth/me`, ruta protegida sin sesión (401 `NO_AUTENTICADO`), ruta protegida con sesión (200), logout + sesión invalidada, dashboard con datos reales (7,571 productos), búsqueda individual (encontrado/no encontrado), búsqueda masiva (encontrado/no encontrado/duplicado), `preview-edit` de un producto real con un único campo modificado (marcado explícitamente `PRUEBA-ETAPA7`), `preview-add` de un Modelo ficticio bloqueado por VIGENTE `NO_ENCONTRADO`, `POST /api/save/dry-run` completo (`PREVIEW_CREATED → ... → REPLACE_DISABLED`, `original_modified=false`, `replacement_performed=false`), el historial mostrando esa operación asociada a `qa_etapa7`, y `POST /api/save/commit` respondiendo `503` con sesión válida. Detalle completo, con las cifras exactas de esta corrida y las capturas generadas, en `docs/ETAPA7_ACCEPTANCE_REPORT.md`.

**Playwright automatizado (`frontend/e2e/`):** ver `docs/ETAPA7_ACCEPTANCE_REPORT.md` sección 33 para el resultado exacto de esta corrida (aprobadas/fallidas/no ejecutadas con causa) — a diferencia de la Etapa 6, esta vez el backend y el frontend ya estaban corriendo de antemano (`reuseExistingServer: true`), reduciendo la causa de contención de recursos identificada entonces.

## Actualización de Etapa 5 (2026-08-04) — guardado seguro, concurrencia e historial externo

**340 pruebas automatizadas totales, todas en verde** (270 de Etapas 2-4 + 70 nuevas de Etapa 5: `test_lock_service.py`, `test_history_db.py`, `test_preview_service.py`, `test_replace_service.py`, `test_temp_verification_service.py`, `test_vigente_service_concurrency.py`, `test_safe_save_service.py`, `test_save_api.py`, `test_retention_service.py`). Detalle completo del pipeline en `docs/SAFE_SAVE_PIPELINE.md`.

Categorías cubiertas de las secciones 22 y 25-26 del encargo de Etapa 5:

- **Integridad**: hash correcto/modificado, cambio del origen entre checkpoints (`CONCURRENT_SOURCE_CHANGE`, inyectado vía monkeypatch sobre el respaldo real).
- **Lock**: adquisición/liberación, dos solicitudes simultáneas (solo una tiene éxito), recursos distintos no se bloquean entre sí, lock obsoleto reclamado con evidencia, no se libera un lock ajeno, heartbeat.
- **VIGENTE concurrente**: dos fuentes sin contaminación, invalidación por ruta específica, invalidación por cambio de mtime/tamaño, 20 hilos concurrentes sobre la misma fuente sin error.
- **Respaldo**: copia exacta, hash idéntico, colisión de nombre resuelta, falta de espacio simulada (Etapa 3, sigue vigente), directorio inválido.
- **Temporal**: nombre único, path traversal bloqueado, extensión inválida rechazada, no sobrescribe.
- **Verificación**: copia idéntica pasa todo, ZIP inválido falla, hoja BD_PRODUCTOS faltante falla, componente protegido alterado se detecta como diferencia crítica, integración real con el escritor XML de la Etapa 4.
- **Reemplazo/rollback (fixture)**: reemplazo atómico exitoso, falla si el hash del destino/temporal cambió, rollback restaura exactamente, rollback rechaza respaldo con hash incorrecto, evidencia del archivo defectuoso conservada.
- **Reemplazo real (solo sobre copia aislada)**: `test_execute_reemplazo_real_sobre_fixture_completa` (COMPLETED, hash del respaldo coincide con el original antes del cambio) y `test_rollback_si_la_verificacion_posterior_al_reemplazo_falla` (ROLLED_BACK, contenido restaurado byte a byte) — **nunca contra `Información de datos técnicos.xlsm`**.
- **Historial**: operación creada, eventos en orden, cambios con Modelo/SKU, consulta por Modelo (sucesor de `LOG_GESTION`), política de truncamiento de textos largos, preview consumido una sola vez, preview inmutable.
- **API**: `prepare`, `dry-run` (contra el XLSM real vía `DRY_RUN_TARGET_PATH`, con verificación explícita de que los hashes no cambian), `commit` siempre 503, rechazo de `dry-run` fuera de development/test, con `WRITE_ENABLED=true`, sin `DRY_RUN_TARGET_PATH`, o apuntando al original; sin PUT/PATCH/DELETE bajo `/api/save`.
- **Integración controlada**: EDIT de un producto real (fila completa), ADD de un Modelo real presente en ZK y ausente de BD_PRODUCTOS, lote de 10 registros reales, preview sin cambios aplicables (`SIN_CAMBIOS` → `VALIDATION_FAILED`, no `FAILED` genérico).
- **Regresión**: las 270 pruebas de Etapas 2-4 siguen pasando sin cambios de comportamiento; los hashes de ambos Excel reales se verificaron idénticos antes y después de toda la corrida.

Dos bugs reales encontrados y corregidos durante la ejecución de estas pruebas (no defectos de las pruebas, defectos reales del orquestador que las pruebas expusieron): ver `docs/SAFE_SAVE_PIPELINE.md` sección 23.

## Actualización de Etapa 3 (2026-08-04) — estado de ejecución

De las categorías de este plan, ya están **implementadas y ejecutadas** (179 pruebas automatizadas totales, todas en verde):

- Sección 4 (preservación de VBA): ejecutada vía `scripts/test_xlsm_roundtrip.py` — ver 4.1 arriba. Resultado: RECHAZADO, con hallazgos documentados.
- Categorías B (change detection), C (alta simulada), D (híbrido), E (parser TSV), F (API), G (backup/temporal con fixtures) del encargo de Etapa 3: implementadas en `backend/tests/test_change_detection_service.py`, `test_hybrid_service.py`, `test_audit_service.py`, `test_tsv_parser_service.py`, `test_audit_api.py`, `test_backup_temp_services.py`.
- Pendientes de una etapa futura: pruebas de escritura real (secciones 26 restauración desde backup contra un archivo real, grandes cargas de 500-1000 filas, escritorio/celular con frontend) — requieren, respectivamente, resolver el hallazgo de la sección 4.1 y construir el frontend.

## Actualización de Etapa 9 (2026-08-05) — vista previa de ficha técnica

**Backend** (`backend/tests/test_image_service.py`, `test_products_image_api.py`, 39 pruebas nuevas): SKU válido/inválido, path traversal (`../`, `..\`, rutas absolutas, comodines), PNG/JPG encontrados, imagen ausente, imagen de 0 bytes, archivo con firma binaria inválida (ilegible), preferencia `safari`/`autopartes` según L.NEGOCIO, fallback entre carpetas, exclusión explícita de `_backup_originales`, ambigüedad (SKU presente en ambas carpetas) sin bloquear la respuesta, `Content-Type` correcto, `ETag`/`If-None-Match`→304, `Cache-Control`, autenticación obligatoria (401 sin sesión), no exposición de ruta local en ningún cuerpo de respuesta ni cabecera, sin endpoint de listado de directorio, invalidación de caché por cambio de mtime/tamaño, caché separada por (SKU, línea de negocio), 20 resoluciones concurrentes sin corrupción de resultado. Todas contra carpetas sintéticas en `tmp_path`, nunca los repositorios reales de OneDrive. **466 pruebas de backend en total, todas en verde** (regresión completa incluida).

**Frontend** (`technicalSheetMapping.test.ts`, `TechnicalSheetDocument.test.tsx`, `TechnicalSheetPreview.test.tsx`, 42 pruebas nuevas): mapeo de datos con el producto de referencia 24928, 31 especificaciones siempre presentes en el view-model, Carac6 sin Valor, título/Modelo/SKU/Marca/Descripción, orden Aplicación→Recomendaciones→Observaciones, características web con etiqueta real (no asumida), ausencia total de Nº ORDEN/AVANCE/VIGENTE/FT.WEB/"Cogito, ergo sum" en el documento reproducido y en la vista previa completa, ausencia de cualquier `<img>` de logotipo, presencia del pie textual real, Campo-sin-Valor omitido del documento y mostrado como error en la capa de revisión, texto extenso sin truncar/sin ellipsis, imagen encontrada con URL del backend (nunca ruta local), imagen ausente/vacía con mensaje "Imagen no disponible", selector Actual/Propuesta con actualización inmediata, aviso "sin diferencias", selector de producto anterior/siguiente (ausente con un solo producto), Escape/botón Cerrar. **119 pruebas Vitest de frontend en total, todas en verde**.

**Playwright** (`e2e/technical-sheet-preview.spec.ts`, 7 escenarios): apertura desde `ProductEditPage` con producto real, selector Actual/Propuesta en tiempo real, controles de zoom, Escape, panel de errores con Campo-sin-Valor real, apertura desde `ProductExcelGrid` con el SKU de referencia 24928 (imagen real servida por el endpoint), vista móvil con "Ajustar al ancho". Capturas en `reports/frontend/technical-sheet-preview/`. **Hallazgo de estabilidad** (no un defecto de la funcionalidad, ver `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md`): en una corrida larga de 6-7 pruebas E2E secuenciales en un solo worker, 1-2 de ellas pueden fallar en el paso de login por timeout; **cada escenario pasa de forma consistente cuando se ejecuta aislado o en grupos pequeños** -- mismo patrón de sensibilidad a carga ya documentado para el resto de la suite (`docs/RESPONSIVE_DESIGN.md` sección 7, caché fría de BD_PRODUCTOS/ZK).

**Hallazgo real encontrado y corregido durante esta etapa (no relacionado con la funcionalidad en sí):** el proceso `uvicorn` de desarrollo ya llevaba corriendo desde antes de agregar `PRODUCT_IMAGES_SAFARI_DIR`/`PRODUCT_IMAGES_AUTOPARTES_DIR` a `.env` -- como `pydantic-settings` solo lee `.env` una vez por proceso y `--reload` no vigila cambios en `.env` (solo `.py`), el proceso viejo nunca vio la configuración nueva y la imagen del SKU 24928 no se encontraba en pruebas E2E reales hasta reiniciar el proceso (mismo puerto/comando). Ya no es un problema de la implementación, es una característica conocida de cómo se recarga la configuración en desarrollo -- documentado aquí para la próxima sesión.

## Actualización (2026-08-05) — corrección de enrutamiento para Modelos con "/"

**Backend** (`backend/tests/test_api.py`, 20 pruebas nuevas + `test_authorization.py`, 1 fila nueva en `PROTECTED_GET_ENDPOINTS`): reproducción del 404 crudo de ASGI para `GET /api/products/by-model/{modelo}` con Modelo `8100B-S/24` (evidencia del defecto); `GET /api/products/by-model?modelo=...` encuentra el mismo Modelo real (SKU 24928, TILER, fila 4743), equivalente al resultado de la variante de path para un Modelo sin caracteres reservados, 422 si falta el parámetro o llega vacío, 401 sin sesión, sin ruta local en la respuesta de "no encontrado", y 13 Modelos parametrizados (barra, espacios, `+`, `#`, `?`, `%`, `&`, paréntesis, guion, guion bajo, acentos, numérico, ceros iniciales) que confirman ausencia de error 500 para cualquier carácter reservado. **487 pruebas de backend en total** (466 previas + 21 nuevas), 486 en verde -- la única falla (`test_retention_service.py`) es un flake ya confirmado ajeno a esta corrección (pasa aislado, ver hallazgo abajo).

**Frontend** (`frontend/src/utils/productRoutes.test.ts`, 12 pruebas nuevas): codificación de `/`, espacios, `+`, `#`, `?`, `%`, `&`; `parseProductEditSearch` con parámetro presente/ausente/vacío; ida y vuelta completa para el Modelo real `8100B-S/24`. **131 pruebas Vitest de frontend en total, todas en verde** (119 previas + 12 nuevas).

**Playwright** (`frontend/e2e/product-routing.spec.ts`, 4 escenarios, validado en `desktop-1440` y `mobile-390`): flujo completo con el Modelo real `8100B-S/24` (buscar → editor → URL segura → ficha técnica con imagen real → recarga directa → logout), flujo alternativo por SKU 24928 llegando al mismo editor, redirección de la ruta antigua `/productos/241208` hacia `/productos/editar?modelo=241208`, y mensaje claro (sin ruta local) cuando falta el parámetro `modelo`. **8/8 en verde**, validado primero aislado y luego junto a los specs relacionados (`edit-audit-dryrun`, `search`, `history`, `auth`).

**Hallazgo operativo de esta sesión (no relacionado con la corrección en sí):** al ejecutar varias rondas de Playwright seguidas para validar el arreglo, un proceso `uvicorn` anterior terminó abruptamente (el teardown de `webServer` de Playwright no le dio tiempo de llegar al `finally` que libera el lock de aplicación) y dejó un lock huérfano en `locks/` apuntando a `temp/dry_run_target.xlsm` (nunca al Excel real) -- las siguientes ejecuciones de dry-run fallaban con "recurso ya bloqueado" hasta que expiró su TTL de 300s. Se confirmó con una consulta directa de solo lectura al historial real (`operations.error`) y se limpió el archivo de lock huérfano (artefacto de esta sesión de pruebas, no dato de producción). Con el lock despejado, el propio pipeline de dry-run terminó exitosamente (`estado=REPLACE_DISABLED`) pero tardó 36-57s bajo la carga sostenida de esta sesión (varias cargas en frío de BD_PRODUCTOS/ZK + 500+ pruebas pytest + múltiples corridas Playwright en ~30 minutos) -- por encima del `timeout: 30_000` fijo de `edit-audit-dryrun.spec.ts`/`history.spec.ts`. Confirmado con evidencia (no una suposición): la propia operación queda registrada como exitosa en el historial real, solo el `expect()` del lado del test expiró primero. Mismo patrón de sensibilidad a carga ya documentado en la Etapa 9. No se modificó el timeout de esas pruebas preexistentes (fuera del alcance autorizado de esta corrección).

## 29. Fase PWA / origen único (2026-08-05)

**Backend, nuevo (`backend/tests/test_static_frontend.py`, `test_security_headers.py`, `test_health_live_ready.py`, más 2 casos agregados a `test_authorization.py`):** asset existente/inexistente bajo `/assets/*`, `index.html` en raíz, fallback SPA para una ruta desconocida de React Router, `/api/*` inexistente sigue siendo 404 sin envoltorio (nunca `index.html`), intento de path traversal, `frontend/dist` inexistente (no registra rutas) y existente-sin-`index.html` (503 `FRONTEND_NO_COMPILADO`), archivos sensibles (`.env`, `data/`, `backups/`, `temp/`, `logs/`, ambos Excel) nunca servidos como binario real, cabeceras de seguridad (nosniff/Referrer-Policy/Permissions-Policy/X-Frame-Options/CSP), CSP ausente en `/docs` (excepción documentada), `Cache-Control: no-store` por defecto en `/api/*` (sin pisar el que ya fija la imagen de producto), `/api/health/live`/`/api/health/ready` públicos y sin hash/ruta, `/api/health` sigue protegido, `docs_kwargs(True/False)` (decisión pura de habilitar/deshabilitar documentación).

**Frontend, nuevo:** `useInstallPrompt.test.ts` (estado instalable, `beforeinstallprompt`, `appinstalled`, modo standalone ya detectado), `InstallPwaButton.test.tsx` (oculto por defecto, aparece y dispara `prompt()`), `UpdatePrompt.test.tsx` (con `virtual:pwa-register/react` mockeado -- sin aviso/con aviso, actualiza directo sin cambios locales, pide confirmación con cambios locales, cancelar no actualiza, "más tarde" descarta sin actualizar), `ServerUnavailableScreen.test.tsx` (mensaje según `navigator.onLine`, botón Reintentar, estado deshabilitado mientras reintenta), `AuthContext.test.tsx` (nuevo -- servidor inalcanzable vs. 401 normal, reintento sale de la pantalla si el servidor vuelve a responder), `unsavedChanges.test.ts` (pub/sub agregado de varias fuentes).

**Manual, contra el build de producción real** (`docs/LOCAL_PRODUCTION_BUILD.md`): login/sesión persistente/logout bajo un solo origen, Modelo `8100B-S/24` (SKU 24928) vía navegación directa con recarga dura, ficha técnica con imagen real (1000×1000, `complete: true`), grilla AG Grid con ambos productos (incluido el Modelo con "/"), vista móvil (390×844), banner de actualización real (con el bug de `images.ts` encontrado y corregido en el camino), `POST /api/save/commit` sigue `401`/`503` según sesión, hashes de ambos Excel verificados idénticos antes/después de toda la sesión.

**Hallazgo preexistente encontrado, no corregido (fuera de alcance):** `e2e\search.spec.ts` ("búsqueda masiva clasifica encontrados/no encontrados/duplicados") tiene una ambigüedad de localizador preexistente y ajena a esta corrección -- `getByText('Encontradas: 1')` (substring, sin distinguir mayúsculas por defecto en Playwright) también matchea el texto "No encontradas: 1" de la fila de abajo. No se tocó `SearchPage.tsx` en esa sección (solo el `to=` de los enlaces "Ver / editar") ni el propio spec. Documentado aquí para una sesión futura, no corregido por no ser parte del alcance autorizado de esta corrección de enrutamiento.

## 30. Fase Tailscale Funnel (2026-08-06)

**Backend, nuevo (`backend/tests/test_remote_security.py`, 16 pruebas):** host permitido/rechazado por `TrustedHostMiddleware`, `Settings.allowed_hosts_list` parsea lista separada por comas, `_is_https()` (cookie Secure dinámica: http sin forzar, https, forzado por config), login real sobre HTTPS pone `Secure` en la cookie, rate limit devuelve 429+`Retry-After` al exceder, ventana se reinicia tras expirar, identidades distintas no comparten balde, el único administrador no queda bloqueado por uso normal (5 logins seguidos), `docs_kwargs` deshabilitado/habilitado, CORS origen permitido/no permitido/sin Origin.

**Bug real encontrado y corregido durante esta fase (no en el diseño, en las pruebas nuevas):** dos de las pruebas de `test_remote_security.py` sobreescribían `fastapi_app.dependency_overrides[get_current_user]` con `.pop()` para ejercitar login real, pero no lo restauraban en su bloque `finally` -- como la fixture `client` (sesión completa) solo fija esa sobreescritura la primera vez que se usa, dejarla eliminada rompía en cascada `test_save_api.py`/`test_status_api.py` (401 en vez de 200) cuando corrían DESPUÉS en la misma sesión de pytest (orden alfabético de archivos). Corregido guardando y restaurando `previous_user` igual que el patrón ya usado en `conftest.py::auth_client`/`real_data_auth_client`.

**Nota operativa de esta fase:** la suite completa debe ejecutarse con cwd en la RAÍZ del proyecto (`backend/.venv/Scripts/python.exe -m pytest backend/tests`, como ya documentaba `CLAUDE.md`), no dentro de `backend/` -- varias pruebas de `test_xlsm_xml_writer.py` usan `zk_path=Path("ZK_ORDENAMIENTO.xlsx")` relativo a propósito, que solo resuelve contra el ZK real si el cwd es la raíz. No es un defecto introducido en esta fase, solo una confirmación práctica del comando ya documentado.

**Frontend:** identidad visible `BD_MEJORADA` -> `GTG.BIDATA` en `LoginPage.tsx`, `AppShell.tsx`, `ServerUnavailableScreen.tsx`, `UpdatePrompt.tsx`, `InstallPwaButton.tsx`, `StatusPage.tsx`, `AddProductsPage.tsx`, `index.html`, `vite.config.ts` (manifest) y las 4 variables `VITE_APP_NAME` (`.env.example`, `.env.local`, `.env.production` de frontend); pruebas existentes actualizadas al mismo texto (`AuthContext.test.tsx`, `UpdatePrompt.test.tsx`, `ServerUnavailableScreen.test.tsx`, `e2e/auth.spec.ts`) -- ninguna prueba nueva, 156 pruebas Vitest siguen en verde sin cambio de cantidad.

**Cifras finales, lint, typecheck, build, Playwright remoto y resultado de las pruebas manuales remotas:** ver el reporte de cierre de esta fase en `ESTADO_PROYECTO.md`.

## 31. Diagnóstico forense de la edición en AG Grid (Fase E, 2026-08-06)

Causa raíz demostrada por trazas reales (no supuesta) de la única prueba inestable heredada (`ProductExcelGrid.test.tsx` > "restaurar celda revierte...") -- ver `docs/AG_GRID_EDIT_DIAGNOSTIC.md` para el flujo completo, la instrumentación y las trazas comparadas. Rama A aplicada: sustitución del valor tecleado en las 3 pruebas de edición de texto de un valor de 10 caracteres a uno de 1 carácter (mismo contrato de producción, sin la ventana de carrera entre caracteres que demostraron las trazas), sin tocar ningún archivo de producción. Prueba objetivo 20/20 aislada, archivo completo 5/5, Vitest completo 2/2 (188 pruebas), Playwright completo 2/2 en ambos proyectos (68 passed/8 skipped/0 failed cada corrida), lint/typecheck/build limpios. Backend no se tocó, su suite no se ejecutó (regla de la fase).

## 30. Fase de mejora UX/rendimiento remoto (2026-08-06)

549 pruebas de backend (20 nuevas: `test_dashboard_api.py` + ampliación de `test_dashboard_service.py` para `/api/dashboard/complete`), 548 en verde, 1 flake preexistente ajeno confirmado (`test_retention_service.py`). 179 pruebas de frontend (33 nuevas: `searchWorkspace.test.ts`, `DashboardPage.test.tsx`, ampliación de `TechnicalSheetPreview.test.tsx` y `technicalSheetMapping.test.ts`), todas en verde (1 prueba preexistente de `ProductExcelGrid.test.tsx` confirmada flaky en jsdom, ya documentada). Playwright: `e2e/workspace.spec.ts` (nuevo, 3 pruebas × 2 proyectos) y `e2e/technical-sheet-preview.spec.ts` (1 prueba reescrita con más cobertura de la capa de revisión) -- todas en verde en escritorio y móvil. Verificación manual adicional en navegador real vía Playwright MCP contra los servidores de desarrollo (login, dashboard, búsqueda masiva, edición con Anterior/Siguiente, auditoría conjunta, ficha con error marcado) -- capturas en `reports/frontend/ux-improvements/`. Lint (0 errores) y typecheck limpios. Build de producción reproducible. Hashes de ambos Excel verificados idénticos al inicio y al final. Detalle completo en `ESTADO_PROYECTO.md` (sección "FASE DE MEJORA UX/RENDIMIENTO REMOTO").

## 32. ACTUALIZAR DATA + primer despliegue productivo (2026-08-07)

### Pruebas nuevas de backend: 95

| Archivo | Nº | Qué cubre |
|---|---|---|
| `test_zk_consulta_service.py` (nuevo) | 21 | Los 9 campos y su hoja de origen real, trazabilidad hoja:fila, espacio literal de ORDEN, clave ausente vs. celda vacía, ceros iniciales, espacios exteriores, insensibilidad a mayúsculas (como `VLOOKUP`), Modelo numérico, duplicados, colisiones de normalización, encabezado/hoja faltantes, aislamiento de caché por ruta, integración con el ZK real |
| `test_actualizar_data_service.py` (nuevo) | 45 | Las 9 clasificaciones, comparación textual estricta, vacío que no borra, **una prueba por cada uno de los 9 campos** (parametrizada), resumen, análisis que no escribe, fila completa (no parcial), columnas calculadas excluidas, **11 columnas prohibidas** (parametrizada), campo sin cambio, campo con ZK vacío, producto bloqueado, selección múltiple, XLSM/ZK cambiados, y 2 ciclos de escritura real sobre copia aislada |
| `test_actualizar_data_api.py` (nuevo) | 25 | Los 7 endpoints sin sesión → 401, estructura, paginado, filtros, búsqueda, límite acotado, preview, columnas prohibidas, fuente cambiada, exportación CSV |
| `test_save_api.py` | +3 | `/commit` exige `preview_id`, no acepta ruta destino del cuerpo; `/reconciliar` exige usuario y nota |
| `test_production_readiness_service.py` | +1 | Los interruptores de escritura son informativos, nunca críticos (regresión del defecto real) |

Además se actualizaron sin debilitar: `test_api.py` (guardia de POST permitidos, con la
justificación de por qué los 3 nuevos no son destructivos) y las 9 pruebas que afirmaban
que la escritura estaba deshabilitada leyendo el `.env` real (ver más abajo).

### Total

**696 pruebas de backend recolectadas** (601 previas + 91 de ACTUALIZAR DATA + 4 del
despliegue). **218 de frontend** (209 + 9 de `CommitPanel.test.tsx`).

### Validación en copias aisladas (Etapa 3 del encargo)

Ciclo completo sobre una copia íntegra del XLSM real, con los interruptores habilitados
**solo en un `Settings` en memoria**: análisis → preview → dry-run (`REPLACE_DISABLED`,
hash intacto) → commit (`COMPLETED`, 12 transiciones) → fidelidad ZIP/XML (**solo
`sheet1.xml` cambió**, VBA byte a byte) → valores escritos como texto con ceros iniciales,
Modelo y Nº ORDEN intactos → 4 negativas (columna prohibida, campo sin cambio, fuente
alterada, preview consumido) → restauración desde backup verificada por hash.

### Validación productiva

Solo lectura, dry-run y primer commit real sobre las fuentes de red, cada uno verificado
de forma **independiente** (releyendo desde la red, no confiando en la salida del propio
script). Detalle completo en `docs/ACTUALIZAR_DATA.md` sección 14.

### Pruebas que cambiaron al habilitar la escritura

Nueve pruebas afirmaban `WRITE_ENABLED=false`/`ALLOW_ORIGINAL_REPLACEMENT=false` leyendo
el `.env` real. **No se debilitaron: se hicieron independientes del despliegue**, que es
lo correcto para una prueba unitaria. Ahora fuerzan el estado que quieren probar con
`Settings` explícitos y verifican el **contrato del doble candado**:

- `test_save_api.py`: fixture `client_bloqueado` (fuerza ambos interruptores en false).
- `test_production_path_guard.py`: `_CAMPOS_CONTROLADOS` neutraliza
  `PRODUCTION_ROOT`/`LEGACY_EXCEL_PATH`/`ENFORCE_PRODUCTION_PATH_GUARD` por defecto.
- `test_write_guard.py`: de «el `.env` real tiene false» a «ambos interruptores están
  declarados» + «hacen falta los dos».
- `test_authorization.py`: fuerza el estado bloqueado; prueba nueva de que el 401 por
  falta de sesión ocurre **antes** de evaluar los interruptores.
- `test_status_api.py`: los hashes fijos se sustituyeron por comparaciones antes/después,
  y los valores esperados se derivan de la configuración en vez de fijarse.

### Cómo ejecutar la suite con la configuración productiva

Con `EXCEL_PATH`/`ZK_PATH` en SMB la suite es **impracticable**: se midió un proceso con
47 min de reloj y solo 441 s de CPU (casi todo es espera de I/O de red). La forma correcta
es apuntar la corrida a **copias locales de los archivos productivos**, con el hash
verificado idéntico, vía variables de entorno (tienen prioridad sobre el `.env`):

```
EXCEL_PATH=…\temp\suite_local\Información de datos técnicos.xlsm \
ZK_PATH=…\temp\suite_local\ZK_ORDENAMIENTO.xlsx \
TEMP_DIR=…\temp \
ENFORCE_PRODUCTION_PATH_GUARD=false \
  pytest backend/tests
```

Trampas confirmadas en la práctica (los 3 fallos de la primera corrida completa fueron
exactamente estas, **no defectos** — los tres pasan con la configuración real):

- **No pasar `PRODUCTION_ROOT=` vacío**: una variable de entorno vacía no equivale a
  `None` y rompe las pruebas que distinguen entorno local de productivo.
- **No sobrescribir `TEMP_DIR` a una ruta incompatible con el dry-run.**
- `ENFORCE_PRODUCTION_PATH_GUARD=false` sí es necesario: el `EXCEL_PATH` de prueba vive
  fuera de `PRODUCTION_ROOT`.

Nunca ejecutar dos lotes en paralelo: se contienden sobre el mismo recurso y ambos se
degradan.

## 33. La suite E2E (Playwright) también debe correr contra un Excel LOCAL (2026-08-07)

Lo documentado en la sección 32 para `pytest` vale igual para Playwright, y hasta ahora no
estaba registrado.

Con el backend apuntando al archivo productivo en SMB, **3 specs fallan por timeout** sin que
haya ninguna regresión:

| Spec | Paso que expira (timeout 15 s) |
|---|---|
| `technical-sheet-preview.spec.ts` (grilla) | la página queda en «Cargando estructura de columnas…» esperando `/api/metadata/workbook` |
| `workspace.spec.ts` | «Auditoría previa (EDIT)» tras `POST /api/audit/preview-edit` |
| `grid.spec.ts` (móvil) | el mensaje «pantalla más ancha», que depende de la misma metadata |

Apuntando el backend a una **copia local hash-idéntica** de los archivos productivos, esos
mismos pasos tardan **1,5–2,6 s** y la suite completa da **68 passed / 0 failed / 8 skipped**.
Verificado en ambos sentidos en la sesión de cierre, no supuesto.

**Cómo ejecutarla**, con el backend arrancado así (mismas variables de la sección 32):

```
EXCEL_PATH=<copia local>\Información de datos técnicos.xlsm
ZK_PATH=<copia local>\ZK_ORDENAMIENTO.xlsx
TEMP_DIR=C:\Users\Intel\Documents\BD_MEJORADA\temp
ENFORCE_PRODUCTION_PATH_GUARD=false
```

`playwright.config.ts` usa `reuseExistingServer: true`, así que basta dejar ese backend
escuchando en `127.0.0.1:8000` antes de lanzar `npx playwright test`.

Dos matices reales observados, ninguno indicativo de un defecto:

- La **primera** ejecución que toca `/productos-grilla` es lenta aunque el Excel sea local:
  el servidor de desarrollo de Vite transforma bajo demanda el chunk de AG Grid (~1,1 MB).
  Una segunda ejecución del mismo test pasa en ~12 s.
- No ejecutar `pytest` completo y Playwright a la vez en este equipo (ya documentado).

## 34. Migración del XLSM a una sola hoja

`backend/tests/test_sheet_migration_service.py` — 18 pruebas. Cubren auditoría sin
bloqueantes, preservación byte a byte de BD_PRODUCTOS y del VBA, ausencia de partes /
relaciones / `Override` / nombres definidos huérfanos, XML bien formado, apertura con
`openpyxl` en ambos modos, `remove_vba` (apagado por defecto, y su resultado sigue siendo un
`.xlsm` válido), los criterios de detención, y la idempotencia. Detalle en
`docs/MIGRACION_XLSM_SOLO_BD_PRODUCTOS.md` sección 7.

`test_temp_verification_service.py` ganó `test_temporal_que_elimina_una_hoja_es_rechazado`:
la invariante de un guardado pasó de «el libro tiene 9 hojas» a «el temporal tiene la misma
composición de hojas que su origen» — la primera habría hecho fallar todos los commits tras
la migración.
