# TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md — Plan e implementación de la vista previa de ficha técnica

**Estado: IMPLEMENTADO (Etapa 9, 2026-08-05).** Este documento se escribió originalmente como plan puro (sección histórica conservada abajo, ver secciones 1-12) y esa misma fecha se ejecutó la implementación real descrita como plan. `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT`/`VITE_ENABLE_REAL_SAVE` siguen en `false`; ningún Excel se modificó; no se genera PDF ni impresión.

## 0. Resumen de lo realmente construido

**Backend** (`backend/app/`): `services/image_service.py` (resolución segura de imagen por SKU, sin índice completo en memoria, caché ligera de metadatos con invalidación por mtime/tamaño), `models/product_image.py`, endpoints `GET /api/products/{sku}/image` (binario, con `Cache-Control`/`ETag`/soporte `If-None-Match`→304, 404 estructurado) y `GET /api/products/{sku}/image/status` (metadato ENCONTRADA/NO_ENCONTRADA/VACIA/ILEGIBLE/AMBIGUA, siempre 200), ambos protegidos por `require_admin`. Configuración nueva en `core/config.py`: `PRODUCT_IMAGES_SAFARI_DIR`, `PRODUCT_IMAGES_AUTOPARTES_DIR`, `PRODUCT_IMAGE_EXTENSIONS`, `PRODUCT_IMAGE_CACHE_SECONDS` (`.env`/`.env.example` actualizados). 39 pruebas nuevas (`test_image_service.py`, `test_products_image_api.py`) + 1 endpoint agregado a `test_authorization.py`; **466 pruebas de backend en total, todas en verde**.

**Frontend** (`frontend/src/`): `utils/technicalSheetMapping.ts` (adaptador único de datos, ver sección 0.1), `api/images.ts`, y `components/technical-sheet/` con `TechnicalSheetPreview`, `TechnicalSheetDocument` (+ `.css`), `ProductImage`, `TechnicalSpecificationList`, `TechnicalSheetDescriptionSections`, `TechnicalSheetFooterCharacteristics`, `PreviewReviewOverlay`, `PreviewToolbar`, `PreviewProductSelector`, `useZoom`, `useElementSize`. Integrado en `ProductEditPage`, `ProductExcelGrid` (botón de barra de herramientas + prop `onOpenTechnicalSheet`), `EditGridPage`, `AddProductsPage`, `HybridPage`, y `AuditPreviewPanel` (botón "Ver ficha propuesta"). 42 pruebas Vitest nuevas + 7 escenarios Playwright (capturas en `reports/frontend/technical-sheet-preview/`); **119 pruebas Vitest de frontend en total, todas en verde**.

### 0.1 Por qué un solo adaptador de datos, sin duplicar por página

`GridRow.original`/`useGridEditState.getEffectiveValue` (grilla) y `effectiveForm`/`initialForm` (`ProductEditPage`) ya usaban el mismo vocabulario de **nombres lógicos** (`modelo`, `sku`, `campo1..31`, `valor1..31`, `carac1..6`, `valorpunto1..5`) antes de esta etapa. `buildTechnicalSheetData(getValue: (logical) => string)` en `technicalSheetMapping.ts` es la única función que construye el view-model de la ficha, a partir de un getter de ese vocabulario -- cada página solo provee su propio getter (`(l) => row.original[l]`, `(l) => editState.getEffectiveValue(rowId, l)`, `(l) => effectiveForm[l]`, etc.), sin reimplementar el mapeo. Esto es lo que permite cumplir "no crear una copia de estado divergente": la vista previa siempre lee directamente del mismo estado de edición que ya usa cada página, nunca una copia paralela.

## 1. Componentes propuestos (plan histórico, ver sección 0 para los nombres reales usados)

## 1. Componentes propuestos

| Componente | Responsabilidad | Basado en |
|---|---|---|
| `TechnicalSheetPreview` | Contenedor raíz, arma el layout A4 de 2 columnas + encabezado + pie, recibe los datos de un producto (actual o propuesto) | Sección 5-6 de `TECHNICAL_SHEET_TEMPLATE_SPEC.md` |
| `ProductImage` | Resuelve y muestra la imagen por SKU vía el futuro endpoint seguro (sección 20 del encargo), maneja el estado "sin imagen" | `docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md` secciones 12-13 |
| `TechnicalSpecificationList` | Lista de una columna de las parejas Campo/Valor completas (omite las vacías, no muestra filas rotas) | Sección 19 de la especificación |
| `TechnicalSheetDescriptionSections` | Renderiza Aplicación/Recomendaciones/Observaciones como cajas de altura variable, en ese orden | Sección 16-18 de la especificación |
| `TechnicalSheetFooterCharacteristics` | Accesorio/Medida/Peso/Empaque + Marca, usando el contenido real de Carac1-4 como etiqueta | Sección 20-21 de la especificación |
| `PreviewErrorOverlay` | Capa de revisión de BD_MEJORADA (badges/bordes/tooltip) para campos incompletos — **nunca** dentro del documento reproducido | Sección 21 del encargo, sección 23-24 de la especificación |
| `PreviewToolbar` | Selector actual/propuesta, volver a la grilla, ir al campo con error | Sección 22 del encargo |

## 2. Selector actual/propuesta

Propuesta: un control de dos posiciones ("Original" / "Con mis cambios") sobre el mismo `TechnicalSheetPreview`, reutilizando el patrón ya existente de `AuditPreviewPanel` (valores anterior/propuesto ya calculados por `change_detection_service.py`, sin duplicar esa lógica en el frontend). Comparación lado a lado se descarta como primera fase (dos fichas A4 completas no caben lado a lado en una pantalla típica sin reducir demasiado el tamaño de letra) — el selector con un solo documento visible a la vez es más fiel al "documento real" que se está revisando. Actualización en tiempo real: sí, ligada al estado ya existente de edición en memoria (`useGridEditState`/estado local de `ProductEditPage`), sin persistencia adicional.

## 3. Integración con Editar / Agregar / Híbrido

- **Editar (`ProductEditPage` y `EditGridPage`):** botón "Vista previa de ficha" junto a "Generar auditoría previa" — abre `TechnicalSheetPreview` en un panel lateral ancho o página completa (ver sección 5), con el selector actual/propuesta.
- **Agregar (`AddProductsPage`):** disponible por fila, desde la sección "Corregir en grilla" ya existente — solo aplicable a filas con Modelo/SKU/datos suficientes para renderizar algo coherente.
- **Híbrido (`HybridPage`):** igual que Agregar, pero también disponible para filas clasificadas EXISTENTE (comparar contra el producto real).
- Ningún flujo nuevo de auditoría/guardado — la vista previa es puramente de lectura sobre datos ya en memoria del cliente o ya devueltos por `preview-edit`/`preview-add`/`preview-hybrid`; no dispara nuevas llamadas de escritura.

## 4. Endpoint futuro de imagen

`GET /api/products/{sku}/image` (nombre propuesto) — resuelve el SKU a un archivo dentro de `safari`/`autopartes` (con la lógica de prioridad documentada como PROPUESTA en `docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md` sección 11), devuelve la imagen con `Content-Type` correcto o `404` si no existe (nunca un placeholder genérico confuso desde el backend — el frontend decide cómo mostrar "sin imagen", ver `ProductImage`). Protegido por `require_admin`, igual que el resto de la API. Validación de SKU numérico antes de tocar el sistema de archivos (sección 13 del documento de auditoría de imágenes). Antes de construir el endpoint, hace falta el cruce completo BD_PRODUCTOS ↔ repositorio de imágenes mencionado en la sección 10 de `PRODUCT_IMAGE_REPOSITORY_AUDIT.md` (hoy pendiente).

## 5. Caché

Caché HTTP estándar (`Cache-Control: private, max-age=...` + `ETag` basado en hash/fecha de archivo) en el endpoint de imagen — las fotos de producto cambian con muy poca frecuencia. Sin caché de aplicación adicional en esta fase (YAGNI — el volumen real por sesión de un administrador es bajo, no se anticipa necesidad de una capa extra sobre la caché HTTP del navegador).

## 6. Seguridad

Ver `docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md` sección 13 (lista completa: sin rutas Windows en el cliente, sin `file://`, validación de SKU, lista blanca de extensión, sin listar directorios, sesión de administrador obligatoria).

## 7. Pruebas propuestas

- Unitarias: `TechnicalSpecificationList` con 0/1/31 parejas completas; `TechnicalSheetDescriptionSections` con texto vacío/corto/largo; `ProductImage` con SKU sin imagen (mock del endpoint en 404).
- Integración: `TechnicalSheetPreview` completo contra un producto real de solo lectura (p. ej. Modelo 8100B-S/24 mismo, ya validado en esta auditoría) vía Vitest + React Testing Library, siguiendo el patrón ya usado en `frontend/src/components/audit/AuditPreviewPanel.test.tsx`.
- E2E (Playwright): abrir la vista previa desde Editar/Agregar/Híbrido en ambos proyectos (`desktop-1440`, `mobile-390`), siguiendo el patrón de `frontend/e2e/grid.spec.ts`.

## 8. Capturas y pixel diff (propuesta, sin instalar nada ahora)

- Reutilizar Playwright (ya instalado y configurado en el proyecto, `frontend/e2e/`) para capturar screenshots de `TechnicalSheetPreview` renderizado — Playwright ya soporta comparación de capturas (`expect(page).toHaveScreenshot()`) sin instalar una librería nueva.
- Captura de referencia: no existe un PDF-como-imagen para comparar directamente (sin rasterizador disponible, ver limitación en `TECHNICAL_SHEET_VISUAL_AUDIT.md` sección 4) — **si se necesita pixel-diff contra el PDF real**, la opción más simple sin instalar nada nuevo permanentemente sería una herramienta de conversión PDF→imagen usada puntualmente y de forma autorizada explícitamente por el usuario en ese momento (fuera del alcance de esta auditoría, que debía trabajar sin instalar librerías). Mientras tanto, el pixel-diff práctico es HTML-vs-HTML entre iteraciones de desarrollo (detectar regresiones propias), no HTML-vs-PDF.
- Umbral propuesto: ≤0.1% de píxeles distintos para considerarse "sin regresión visual" entre iteraciones — valor de partida razonable, no confirmado por el usuario.
- Casos a capturar: escritorio y celular; texto extenso en las 3 secciones; producto sin imagen; producto con errores Campo/Valor; producto con muchas especificaciones (31 llenas, sujeto a poder construir un caso de prueba sintético ya que no existe un ejemplo real confirmado con las 31 llenas).

## 9. Fases propuestas

1. **Cruce de datos:** BD_PRODUCTOS ↔ repositorio de imágenes (qué SKU tienen imagen real, cuántos caen en "sin imagen") — desbloquea decisiones informadas para las fases siguientes.
2. **Confirmación de decisiones pendientes:** ver lista completa en `docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md` sección 28 (tipografías sustitutas, logotipo final, comportamiento con 31 especificaciones llenas, estrategia responsive en celular, tolerancias de fidelidad).
3. **Endpoint de imagen** (backend, sección 4-6 de este plan) — aislado, sin dependencia de UI.
4. **Componentes de presentación** (`TechnicalSheetPreview` y sus hijos) contra datos estáticos/mock, sin conectar aún a Editar/Agregar/Híbrido — permite iterar la fidelidad visual sin arriesgar los flujos ya estables.
5. **Capa de revisión** (`PreviewErrorOverlay`) reutilizando `change_detection_service`/validaciones ya existentes del backend, sin duplicar reglas de negocio en el cliente.
6. **Integración** en Editar/Agregar/Híbrido (`PreviewToolbar`, selector actual/propuesta).
7. **Responsive + pruebas E2E** en ambos tamaños de referencia del proyecto (1440px/390px).
8. **Capturas base para pixel-diff futuro** (una vez estabilizado el componente, no antes).

## 10. Dependencias

- Ninguna librería nueva de terceros identificada como necesaria — Tailwind (ya en el proyecto) cubre el layout de 2 columnas + `aspect-ratio`; Playwright (ya en el proyecto) cubre capturas/pixel-diff futuro. Confirma el principio "reutilizar antes que reinventar" ya aplicado en el resto de BD_MEJORADA.
- Depende del cruce de datos de la fase 1 y de las decisiones pendientes de la fase 2 antes de comprometerse al detalle fino de fidelidad visual.

## 11. Riesgos

- **Fidelidad sin renderizador de referencia:** sin poder rasterizar el PDF original, cualquier comparación pixel-diff futura contra el documento real requerirá una herramienta adicional autorizada explícitamente en su momento — riesgo bajo pero real de desviación visual no detectada automáticamente hasta entonces.
- **Un solo ejemplo de referencia:** varias reglas (comportamiento con 31 especificaciones, textos muy largos, producto sin imagen) están documentadas como PENDIENTE DE CONFIRMACIÓN por falta de un segundo PDF de referencia con esas características — riesgo de tener que ajustar la plantilla tras ver más ejemplos reales.
- **Logotipo de baja resolución:** el candidato más apto (`sg_safari/logo.jpg`) es 200x100px, suficiente para pantalla pero limitado si se necesita a mayor tamaño o calidad de impresión más adelante.
- **Rendimiento en celular:** una plantilla A4 fiel es intrínsecamente densa (90 columnas de datos técnicos concentradas visualmente) — mismo riesgo ya identificado y mitigado en `docs/EXCEL_LIKE_EDITING_PLAN.md` para la grilla, aplica aquí también.

## 12. Criterios de aceptación (propuestos)

- El orden y la posición relativa de Aplicación/Recomendaciones/Observaciones coinciden con la plantilla de referencia (sección 6 de la especificación).
- Las especificaciones Campo/Valor se muestran en una sola columna, sin reordenar, omitiendo únicamente las parejas vacías.
- Ningún dato de Nº ORDEN/AVANCE/VIGENTE/FT.WEB/historial/estado técnico aparece en la ficha (decisión #9 ya confirmada).
- La imagen se resuelve por SKU vía el endpoint seguro, con manejo explícito del caso "sin imagen".
- Los errores de campos incompletos se muestran únicamente en la capa de revisión, nunca dentro del documento reproducido.
- Selector actual/propuesta funcional, actualización en tiempo real sin llamadas de escritura nuevas.
- Pruebas unitarias + al menos una prueba E2E por tamaño de referencia (1440px/390px) en verde antes de considerar la fase de integración completa.
