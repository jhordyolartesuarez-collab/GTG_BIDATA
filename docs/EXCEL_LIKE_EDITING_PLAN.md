# EXCEL_LIKE_EDITING_PLAN.md — Plan de experiencia de edición tipo Excel

**Este documento se escribió el 2026-08-05 como análisis puro (nada implementado en ese momento).** Más tarde el mismo día se ejecutó la implementación real descrita aquí como plan -- ver `docs/FRONTEND_ARCHITECTURE.md` sección 7-bis y `docs/EXCEL_GRID_USER_GUIDE.md` para el resultado construido, y `CLAUDE.md` sección "ETAPA 8" para el resumen. El contenido original de este plan se conserva sin editar abajo como registro histórico de la decisión; las secciones marcadas PROPUESTO/PENDIENTE DE DECISIÓN en el texto original ya se resolvieron (AG Grid Community, confirmado y usado; ningún hallazgo obligó a cambiar de librería).

## 1. Estado actual del frontend frente al objetivo (CONFIRMADO, por inspección directa del código el 2026-08-05)

`docs/FRONTEND_ARCHITECTURE.md` sección 7 ya documenta la desviación de alcance de la Etapa 6: **el editor es de un producto a la vez** (`ProductEditPage`), no una grilla multi-fila. Esto sigue siendo así hoy — no cambió en la Etapa 7. Detalle punto por punto contra los requisitos de "experiencia tipo Excel" (sección 10 del encargo):

### 1.1 Ya existe (aunque no en formato grilla multi-fila)

- Las 31 parejas Campo/Valor completas, con detección temprana de Campo-sin-Valor/Valor-sin-Campo (`ProductEditPage`).
- Carac/Valor.
- Columnas calculadas de solo lectura, etiquetadas "CALCULADO AUTOMÁTICAMENTE".
- Indicador de campo modificado, con "Restaurar" individual y "Descartar cambios" global — esto es, en esencia, un deshacer local por campo, ya construido.
- Auditoría previa con errores Campo/Valor visibles antes de continuar.
- Flujo completo hasta dry-run sobre un producto.
- En el listado (`ProductsListPage`): tabla con encabezado fijo (`table-sticky-header`) y **columna Modelo fija** (`table-sticky-col`) al hacer scroll horizontal — esto ya cubre, parcialmente y solo para lectura/navegación (no edición), "Modelo y SKU congelados" + "scroll horizontal".
- Backend: `preview-edit` ya acepta `filas: [...]` de longitud N (`docs/FRONTEND_ARCHITECTURE.md` sección 7: "el backend ya soporta el caso multi-fila hoy, la limitación es solo de UI") — el trabajo pendiente es de interfaz, no de reglas de negocio nuevas.

### 1.2 Parcial

- Selección/edición: existe para un producto, no para un rango de celdas ni múltiples filas.
- Pegado: el "Agregar productos" (TSV) ya parsea texto pegado con tabulaciones/saltos de línea por encabezado real (`tsv_parser_service.py`) — pero es un flujo de **alta masiva**, no de edición inline sobre una grilla visible. El mecanismo de parseo de pegado ya existe y es reutilizable; falta conectarlo a una grilla editable en vivo.
- Colores de estado: existen badges de estado (`StatusBadge`, paleta semántica ya definida) para VIGENTE/FT.WEB/errores, pero no hay todavía una convención visual de "celda modificada" vs "celda borrada" a nivel de grilla (sí existe a nivel de campo individual en el editor de un producto).

### 1.3 Falta por completo

- Grilla tabular editable con **múltiples filas simultáneas** visibles y editables a la vez.
- Navegación por teclado estilo hoja de cálculo (Enter/Tab/flechas moviendo el foco entre celdas).
- Tecla Supr para vaciar una celda seleccionada.
- Selección de múltiples celdas (rango rectangular) con el mouse o teclado (Shift+flechas).
- Copiar/pegar de **rangos** (no solo una lista de una columna) directamente sobre la grilla en pantalla.
- Deshacer/rehacer a nivel de lote completo (hoy el "Descartar cambios" es por producto, no por sesión de edición multi-fila).
- Columnas ocultables + selector de columnas.
- Reordenamiento **visual** de columnas sin alterar el orden real de escritura en el Excel (el backend ya nunca depende del orden de UI para escribir — ver `docs/REGLAS_NEGOCIO.md`: "no alterar el orden ni compactar" es una regla sobre el Excel, no sobre la presentación).
- Virtualización de filas (necesaria recién cuando se muestren muchas filas editables a la vez — hoy `ProductsListPage` pagina en servidor con máximo 500 por página, así que la virtualización de cliente no resuelve un problema real todavía, tal como ya documentó `docs/FRONTEND_ARCHITECTURE.md` sección 3).
- Vista resumida de grilla en celular (existe la alternativa de tarjetas para lectura, no para edición en lote).

## 2. Librería de grilla: qué se usa hoy y evaluación de alternativas

**Hoy: ninguna.** `frontend/package.json` no tiene AG Grid, TanStack Table, Glide Data Grid, Handsontable ni ninguna otra — confirmado por inspección directa. La tabla del listado es HTML nativo (`<table>`) con `overflow-x`/`position: sticky` vía CSS, decisión ya documentada y correcta para el caso de uso de **lectura** (`docs/ARQUITECTURA_PROPUESTA.md` sección 19, `docs/FRONTEND_ARCHITECTURE.md` sección 3).

Para **edición** tipo Excel (Nivel 2, ver sección 3 más abajo), una tabla HTML nativa hecha a mano deja de ser "gratis" — replicar navegación por teclado, selección de rango, copiar/pegar de rangos y deshacer/rehacer correctamente (con accesibilidad, sin bugs de foco) es, en la práctica, reconstruir una librería de grilla desde cero. Aquí sí se justifica evaluar una dependencia:

| Librería | Licencia | Tamaño aprox. | Pegado de rangos | Navegación teclado | Virtualización | Curva de integración con TanStack Query | Riesgo de accesibilidad | Costo |
|---|---|---|---|---|---|---|---|---|
| **AG Grid Community** | MIT (Community); Enterprise es de pago | ~500 KB-1 MB según features | Sí, nativo | Sí, completo | Sí, nativa | Media (API propia, no usa `<table>` semántico por defecto) | Media — requiere configuración explícita de ARIA, la propia AG Grid la ofrece pero no es automática | Gratis en Community; **Enterprise (rango de celdas avanzado, algunos exports) es de pago** — a verificar exactamente qué features de "tipo Excel" caen en Enterprise antes de comprometerse |
| **TanStack Table** (headless) | MIT | Pequeño (~15 KB, sin UI) | No — solo da la lógica de tabla, hay que construir selección/pegado/navegación a mano encima | No, hay que construirlo | Se integra con `@tanstack/react-virtual` aparte | Alta (ya se usa TanStack Query en el proyecto, misma familia) | Buena si se construye sobre HTML semántico propio | Gratis, pero el trabajo de "tipo Excel" recae casi entero en código propio — vuelve al problema original |
| **Glide Data Grid** | MIT | Pequeño-medio, renderizado en canvas | Sí (soporta rangos) | Sí | Sí, nativa (por diseño, renderiza en canvas) | Buena documentación de accesibilidad, pero renderizado en canvas es intrínsecamente más difícil de hacer 100% accesible que HTML real (lectores de pantalla) | Riesgo medio, requiere verificación dedicada | Gratis (MIT) |
| **Handsontable** | Licencia comercial (gratis solo para no-comercial/evaluación) | Grande | Sí, muy completo (el más "tipo Excel" de la lista, literalmente inspirado en Excel) | Sí, completo | Sí | Media | Buena (usa DOM real) | **De pago para uso comercial** — descartado por eso mismo, salvo que el usuario autorice explícitamente un gasto de licencia |

### Recomendación (PROPUESTO)

**AG Grid Community** para la grilla multi-fila del Nivel 2. Razones: es la única de la lista con pegado de rangos + navegación de teclado + virtualización **ya construidas** (no hay que ensamblarlas desde piezas), su tier gratuito (Community, MIT) cubre exactamente lo pedido en la sección 10 del encargo (no se identificó ninguna función solicitada — copiar, pegar, selección múltiple, Supr, navegación — que esté exclusivamente en Enterprise; **a confirmar con una prueba de concepto acotada antes de comprometerse**, ya que el catálogo de AG Grid cambia de versión a versión). Handsontable se descarta por costo de licencia. TanStack Table se descarta como base única porque obligaría a reconstruir exactamente el trabajo que se busca evitar (viola la lógica de "reutilizar antes que reinventar" ya aplicada en todo el proyecto). Glide Data Grid queda como alternativa de segunda preferencia si la accesibilidad de AG Grid resultara insuficiente en la prueba de concepto.

**Riesgo de rendimiento:** bajo para el volumen real de BD_MEJORADA (lotes de 100-500 filas editables a la vez, no las 7,571 filas completas de golpe — el patrón ya establecido de paginación server-side se mantiene). AG Grid Community maneja virtualización de miles de filas sin problema; el volumen aquí es mucho menor.

**Riesgo de accesibilidad:** medio, requiere configuración explícita (roles ARIA de grilla, navegación por teclado anunciada) — no es automático solo por elegir la librería, debe verificarse con una prueba dedicada antes de dar por cumplido el requisito (el proyecto ya reconoce, en `ESTADO_PROYECTO.md` Etapa 6 sección L, que no se ha hecho una auditoría de accesibilidad automatizada — este sería el momento de sumarla si se avanza con una grilla nueva).

**Costo del cambio:** ninguna licencia nueva que pagar (Community es MIT); el costo real es tiempo de integración (estimado en la sección de complejidad de `docs/INFRASTRUCTURE_DECISION_RECORD.md`), no dinero.

## 3. Los tres niveles

### Nivel 1 — Apariencia tabular similar a Excel

Encabezados, filas, columnas, bordes, scroll — **ya prácticamente logrado hoy** en `ProductsListPage` para lectura. Para edición, requiere la librería de grilla (sección 2) mostrando las filas en modo editable, con Modelo/SKU fijos — trabajo principalmente visual/de integración, bajo riesgo.

### Nivel 2 — Edición operativa similar a Excel (el objetivo confirmado del proyecto)

Copiar/pegar de rangos, navegación de teclado, selección múltiple, Supr, validación en vivo, deshacer — esto es lo que AG Grid Community resuelve de forma nativa. El trabajo real de BD_MEJORADA no es "construir una grilla" sino **conectar** esa grilla a los servicios ya existentes:

- `change_detection_service.py` (SIN_CAMBIO/MODIFICADO/BORRADO/NUEVO_VALOR) — ya calcula exactamente lo que una grilla necesita para colorear celdas modificadas/borradas, **reutilizable sin cambios**.
- `tsv_parser_service.py` / `hybrid_service.py` — ya parsean pegado tabular con encabezados reales, **reutilizables** para el pegado de rangos dentro de la grilla (la grilla captura el evento `paste`, delega el texto crudo al backend, que ya sabe interpretarlo).
- `audit_service.py` (`preview-edit` con `filas: [...]`) — **ya acepta N filas**, sin cambios de backend necesarios para el caso multi-fila.
- `AuditPreviewPanel`/`DryRunPanel` — ya son componentes reutilizables independientes del número de productos (`docs/FRONTEND_ARCHITECTURE.md` sección 7 ya lo señala como el punto de partida preparado).

**Lo que sí falta construir:** el componente de grilla en sí (envolver AG Grid con los tipos de `types/api.ts`), el manejo de selección de columnas visibles/orden visual (estado de UI, no de negocio — nunca debe tocar el orden real de escritura en Excel, que sigue gobernado por `column_mapping.py`/`editable_columns.py` del backend, sin cambios), y el manejo de deshacer a nivel de lote completo (hoy solo existe por producto individual).

### Nivel 3 — Clon completo de Excel

Fórmulas, hojas, macros, gráficos, motor de cálculo — **explícitamente fuera de alcance**, confirmado por el propio encargo ("No necesitamos el Nivel 3"). No se evalúa más allá de descartarlo aquí. **DESCARTADO.**

## 4. Viabilidad, dependencias, riesgos del Nivel 2

- **Viabilidad:** alta — no depende de ningún cambio de reglas de negocio, solo de una capa de presentación nueva sobre servicios de backend que ya existen y ya están probados (`change_detection_service`, `tsv_parser_service`, `audit_service`, todos con cobertura de pruebas ya en verde).
- **Dependencias:** AG Grid Community (nueva dependencia de frontend, evaluación de licencia recomendada antes de comprometerse formalmente); ninguna dependencia de backend nueva.
- **Riesgos:** accesibilidad (mitigable, ver sección 2); rendimiento en dispositivos móviles de gama baja si se intenta mostrar la grilla completa en celular (por eso la sección 5 mantiene el formulario por producto en celular, no la grilla); tiempo de desarrollo (estimado en fases, no un solo bloque monolítico).
- **Qué debe permanecer en el backend:** toda regla de validación, cálculo de AVANCE/VIGENTE/FT.WEB, clasificación híbrida, bloqueo por VIGENTE no determinado — **sin excepción**, mismo principio ya vigente en todo el proyecto (`docs/FRONTEND_ARCHITECTURE.md` sección 1: "el frontend nunca duplica reglas de negocio").
- **Qué puede residir en el frontend:** estado puramente visual y no autoritativo — qué celdas se ven seleccionadas, qué columnas están visibles/ocultas, el orden visual de columnas, el resaltado de "modificado localmente antes de generar auditoría previa" (una previsualización optimista, siempre confirmada después por la auditoría previa real del servidor, nunca sustituyéndola).

## 5. Experiencia en celular (sección 10 del encargo, columna derecha)

El patrón actual (formulario por producto con secciones colapsables, `ProductEditPage`, ya responsive) **se mantiene como la experiencia principal en celular** — no se propone forzar la grilla completa de 90 columnas en una pantalla de celular, algo que ninguna librería de grilla resuelve bien de por sí (es un problema de espacio físico, no de tecnología). Se propone añadir: navegación anterior/siguiente entre productos de un lote (nuevo, pequeño), una vista resumida de solo lectura de la grilla completa para consulta rápida (reutilizando el patrón de tarjetas ya existente en `ProductsListPage`), y permitir pegar una lista/tabla cuando sea viable usando el mismo `tsv_parser_service` ya construido — sin intentar replicar la edición de rango completo en una pantalla táctil pequeña, que sería una mala experiencia incluso si fuera técnicamente posible.

## 6. Fases propuestas (sin comprometer fechas, ver estimación de complejidad en `docs/INFRASTRUCTURE_DECISION_RECORD.md`)

1. Prueba de concepto acotada de AG Grid Community contra 2-3 columnas y 10 filas sintéticas, para confirmar licencia/accesibilidad/integración con TanStack Query antes de comprometerse al resto.
2. Construir el componente de grilla real conectado a `preview-edit` multi-fila (ya soportado por el backend).
3. Selector/reordenamiento visual de columnas + columnas ocultables.
4. Colores de modificación/borrado a nivel de celda (reutilizando `change_detection_service`).
5. Deshacer/rehacer a nivel de lote completo.
6. Auditoría de accesibilidad dedicada sobre la grilla ya construida.

## 7. Pruebas necesarias

Backend: ninguna nueva de reglas de negocio (ya cubiertas); sí una prueba de regresión que confirme que `preview-edit` sigue aceptando y clasificando correctamente lotes de 100+ filas reales (ya hay pruebas con volumen similar en `test_audit_service.py`, extender si el volumen real de uso lo justifica). Frontend: pruebas de integración de la grilla (selección, pegado, navegación de teclado) con Vitest + Testing Library, más una prueba E2E dedicada de "pegar un rango de Excel real y confirmar que la auditoría previa coincide" — el caso de uso central del Nivel 2.
