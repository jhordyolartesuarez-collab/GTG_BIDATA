# TECHNICAL_SHEET_TEMPLATE_SPEC.md — Especificación de la plantilla de ficha técnica (2026-08-05)

Esta especificación describe **lo observado en la plantilla actual**. `TechnicalSheetPreview` ya está **implementado** (Etapa 9, 2026-08-05) siguiendo esta especificación — ver `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md` para el detalle de la implementación real. Fuente de todas las cifras: `docs/TECHNICAL_SHEET_VISUAL_AUDIT.md` y `reports/technical_sheet/pdf_visual_metrics.json`.

**Corrección de fidelidad aplicada durante la implementación (2026-08-05):** las secciones 5, 6, 20 y 21 de este documento ubicaban Accesorio/Medida/Peso/Empaque/Marca en la columna izquierda. Se detectó el error al recontrastar contra las coordenadas X reales del PDF (`x≈312pt`, dentro de la columna derecha) y se corrigió abajo — ver también `docs/TECHNICAL_SHEET_VISUAL_AUDIT.md`.

## 1. Fuente de referencia

`24928.pdf`, InDesign 15.0 / Ghostscript 9.55.0, página única A4 vertical. Analizado por extracción directa de estructura interna (`pypdf`), sin rasterizador disponible — ver limitación documentada en `TECHNICAL_SHEET_VISUAL_AUDIT.md` sección 4.

## 2. Producto de referencia

SKU 24928, Modelo 8100B-S/24, Marca TILER, "CORTA MAYOLICA SEMI PROF 60CM BASE-AL+ABS MAX:12MM" — validado exacto contra el PDF (sección 2 del documento de auditoría).

## 3. Mapeo de columnas

Igual al confirmado en el encargo (sección 6): A=Modelo, B=Sku, C=Descripción Corta, D=Marca, K=Aplicación, L=Recomendaciones, M=Observaciones, N:BW=Campo1..31/Valor1..31, BX:CH=Carac1..6/Valor.1..6. Sin cambios ni suposiciones adicionales.

## 4. Tamaño y orientación

A4 vertical, 595.28 x 841.89pt (210 x 297mm). EXACTO (mediabox).

## 5. Estructura completa

Diseño de 2 columnas debajo de un encabezado de ancho completo:
- **Encabezado** (ancho completo, banda blanca): título "FICHA TÉCNICA".
- **Columna izquierda** (~43% del ancho, x=28.3-285.5pt): descripción/título comercial →
  **"SKU: {valor}" → "MODELO: {valor}"** → banda "ESPECIFICACIONES" + lista Campo/Valor de
  una columna.
- **Columna derecha** (~44% del ancho, x=303.6-566.9pt): imagen del producto (cuadrada) arriba, 3 cajas de fondo gris apiladas (Aplicación/Recomendaciones/Observaciones), y **Accesorio/Medida/Peso/Empaque/Marca sobre fondo blanco inmediatamente debajo** (corregido).
- **Pie de página** (ancho completo, franja inferior): contacto SAFARI en texto.

### Corrección de composición (2026-08-07)

Este documento declaraba antes que la posición Y del SKU "no era reconstruible" con el método
de extracción disponible (ver sección 12 de `TECHNICAL_SHEET_VISUAL_AUDIT.md`), y por esa
limitación se le había colocado **cerca del pie de página**. Una **imagen de referencia
aportada por el usuario** resolvió la ambigüedad: SKU va **inmediatamente antes de MODELO**,
en líneas consecutivas, dentro del bloque superior de la columna izquierda.

La misma imagen corrigió un segundo punto: la **descripción/título comercial no ocupa el
ancho completo** de la página, sino el de la columna izquierda. La versión anterior la ponía
en el encabezado a ancho completo, y por eso una descripción larga empujaba hacia abajo toda
la fila de dos columnas — y con ella la imagen del producto. En la columna izquierda solo
puede crecer hacia abajo, así que la imagen queda en una posición fija.

## 6. Orden de elementos

Resumen: Título "FICHA TÉCNICA" → (columna izquierda: Descripción → **SKU → MODELO** →
Especificaciones ‖ columna derecha: Imagen → Aplicación → Recomendaciones → Observaciones →
Accesorio/Medida/Peso/Empaque/Marca) → pie.

## 7. Medidas

| Elemento | Posición (pt, origen inferior-izquierdo) | Tamaño (pt) | Exactitud |
|---|---|---|---|
| Página | — | 595.28 x 841.89 | Exacta |
| Banda superior | x=0, y=786.5 | 595.3 x 55.4 | Exacta |
| Banda MODELO | x=28.3, y=671.6 | 239.5 x 10.8 | Exacta |
| Banda ESPECIFICACIONES | x=28.3, y=634.9 | 257.2 x 22.5 | Exacta |
| Imagen de producto | x=311.5, y=532.5 | 247.8 x 247.8 | Exacta |
| Caja Aplicación | x=303.6, y=412.4 | 263.3 x 115.9 | Exacta |
| Caja Recomendaciones | x=303.6, y=285.7 | 263.3 x 131.0 | Exacta |
| Caja Observaciones | x=303.6, y=147.0 | 263.3 x 136.5 | Exacta |
| Accento superior derecho | x=545.7, y=798.9 | 4.0 x 18.0 | Exacta |

## 8. Márgenes

- Izquierdo: 28.3pt (≈10mm). Derecho (respecto a la imagen): 36.0pt (≈12.7mm). Superior (respecto a la imagen): 61.6pt (≈21.7mm). — todos EXACTOS (derivados de rectángulos reales).
- Gutter entre columnas: 18.1pt (≈6.4mm). EXACTO.
- Márgenes inferiores exactos no determinados (el pie de página no tiene un rectángulo de referencia claro) — APROXIMADO, ver sección 12 del documento de auditoría.

## 9. Colores

Ver tabla completa en `TECHNICAL_SHEET_VISUAL_AUDIT.md` sección 5 y `reports/technical_sheet/template_tokens.json`. Resumen: fondo blanco `#FFFFFF`, azul primario `#02509D`, gris de caja `#F6F6F6`, texto negro `#000000`. El amarillo `#FFE500` está presente en el PDF pero su uso visual no está confirmado.

## 10. Tipografías

EurostileLTStd-Bold (título, 20.5pt), Arial-BoldMT (etiquetas/encabezados), ArialMT (valores/cuerpo), DIN-Light y HelveticaLTStd-LightCond (pie de página, ~8pt). Todas subconjuntadas (normal en exportación InDesign). Alternativas web para EurostileLTStd-Bold y DIN-Light quedan **PENDIENTE DE CONFIRMACIÓN** (sin equivalente libre exacto) — Arial/ArialMT no necesita sustituto (fuente de sistema). Ver tabla de alternativas propuestas en `reports/technical_sheet/pdf_visual_metrics.json`.

## 11. Encabezado

Banda blanca de ancho completo (595.3 x 55.4pt) conteniendo el título "FICHA TÉCNICA" en azul (`#02509D`), 20.5pt, EurostileLTStd-Bold. **No contiene un logotipo gráfico SAFARI** — hallazgo confirmado, ver sección 6 del documento de auditoría. Pequeño accento decorativo gris (4x18pt) en la esquina superior derecha, función visual no confirmada.

**Candidatos de logotipo SAFARI localizados** (fuera del PDF, en el repositorio de marcas, no en el propio PDF):

| Candidato | Ruta (relativa, interna) | Tamaño | Formato | Color de tinta aprox. |
|---|---|---|---|---|
| `sg_safari/logo.jpg` | `imagenes/marca/sg_safari/logo.jpg` | 200x100px, 4,145 bytes | JPG, sin transparencia | ~#306EAD (azul, promedio con antialiasing) |
| `sg_safari-e1721234940976/logo.jpg` | `imagenes/marca/sg_safari-e1721234940976/logo.jpg` | 200x100px, 4,357 bytes | JPG, sin transparencia | ~#3D76AE (azul, muy similar al anterior, posible duplicado/recorte alternativo) |
| `sg_safari-gold/logo.jpg` | `imagenes/marca/sg_safari-gold/logo.jpg` | 200x100px, 5,433 bytes | JPG, sin transparencia | mixto (sub-marca "SAFARI GOLD AIR COMPRESSOR", no el wordmark genérico) |

**Decisión final del usuario (2026-08-05, fase de implementación): NO se agrega ningún logotipo gráfico.** La ficha conserva únicamente el pie textual observado en el PDF de referencia. Los 3 candidatos de la tabla anterior quedan documentados como referencia histórica de la auditoría, pero **no se usan, no se copiaron al proyecto, y `TechnicalSheetPreview` no los carga** (verificado con una prueba automatizada dedicada, ver `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md` sección "Pruebas").

## 12. Imagen

Ver sección 7 del documento de auditoría. Cuadrada 247.8x247.8pt, fondo transparente (SMask), columna derecha superior. Fuente real en repositorio: PNG 1000x1000px RGBA (`safari/24928.png`).

## 13. Título

"FICHA TÉCNICA", EurostileLTStd-Bold, 20.5pt, azul `#02509D`, banda superior blanca.

## 14. SKU

Texto "SKU: {valor}", Arial-BoldMT (etiqueta) + ArialMT (valor), 12pt.

**Posición (corregida el 2026-08-07):** en el bloque superior de la **columna izquierda**,
**inmediatamente antes de la fila MODELO** y en una línea distinta de ella, debajo de la
descripción/título comercial. La ubicación anterior ("cerca del pie de página") venía de una
limitación declarada del método de extracción del PDF, no de una medición; la imagen de
referencia aportada por el usuario la resolvió. Cubierto por pruebas en
`frontend/src/components/technical-sheet/TechnicalSheetDocument.test.tsx`
(«SKU aparece ANTES de MODELO», «SKU y MODELO están en líneas distintas»).

## 15. Modelo

Texto "MODELO: {valor}", misma tipografía/tamaño que SKU, sobre banda de fondo blanca propia (28.3-267.8 x 671.6-682.4pt).

## 16. Aplicación

Caja de fondo gris `#F6F6F6`, columna derecha, debajo de la imagen. Encabezado "Aplicación:" en negrita 11pt. Cuerpo en ArialMT 8pt. Altura de caja variable según contenido (115.9pt en el ejemplo). Ver sección 9 del documento de auditoría para el análisis de comportamiento con texto extenso.

## 17. Recomendaciones

Misma estructura que Aplicación, inmediatamente debajo (altura 131.0pt en el ejemplo — mayor porque el texto es más largo).

## 18. Observaciones

Misma estructura, inmediatamente debajo de Recomendaciones (altura 136.5pt — el bloque más largo del ejemplo).

## 19. Especificaciones Campo/Valor

Una sola columna (confirma decisión #6), columna izquierda, bajo banda "ESPECIFICACIONES" (gris `#F6F6F6`). Etiqueta en negrita + valor en regular, misma línea. 7 filas visibles en el ejemplo, de 31 posibles — comportamiento con muchas más filas llenas **PENDIENTE DE CONFIRMACIÓN** (no observable con este único ejemplo). Sin evidencia de compactación ni reordenamiento (coherente con la regla de negocio ya confirmada de no alterar el orden).

## 20. Características web

Accesorio/Medida/Peso/Empaque (BX/BZ/CB/CD como etiquetas reales, BY/CA/CC/CE como valores) en la **columna derecha**, inmediatamente debajo de la caja de Observaciones, sobre fondo blanco (corregido en la sesión de implementación — ver nota al inicio de este documento). Formato "Etiqueta: valor" en la misma línea. Las etiquetas del ejemplo coinciden con los nombres típicos, pero **la plantilla debe usar el contenido real de cada Carac como etiqueta**, nunca un texto fijo (regla de negocio ya confirmada).

## 21. Marca

Texto plano "TILER", columna derecha, junto al bloque Medida/Peso/Empaque (confirma decisión #5; posición de columna corregida).

## 22. Pie

Franja inferior de ancho completo, texto de contacto SAFARI (`@SafariGroupPeru`, `www.safari.com.pe`, `@safarigroupperu`, `@safari.group`), DIN-Light/HelveticaLTStd-LightCond ~8pt. **Sin logotipo gráfico.** Posibles pequeños íconos vectoriales no confirmados visualmente.

## 23. Reglas de contenido vacío (PROPUESTA para la vista previa, no implementada)

- Aplicación/Recomendaciones/Observaciones vacías: la ficha reproducida no debe mostrar la caja gris con un mensaje comercial falso — mostrar la caja vacía (altura mínima) es más fiel que inventar texto; el aviso de "falta contenido" debe vivir en la capa de revisión de BD_MEJORADA (badge/borde), nunca dentro del documento reproducido. Ver sección 21 del encargo original y `TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md`.
- Accesorio/Medida/Peso/Empaque vacíos: mismo principio — omitir la línea o mostrarla vacía dentro de la ficha, marcar aparte en la capa de revisión.
- Imagen inexistente: ver `docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md` sección "Imagen faltante" — mismo tamaño de recuadro, icono neutral, texto "Imagen no disponible para el SKU {sku}", advertencia fuera del contenido público.

## 24. Reglas de errores (PROPUESTA)

Campo-sin-Valor / Valor-sin-Campo: no deben aparecer como fila rota en la ficha reproducida (fidelidad) — la fila con el error se omite de la ficha visual y se señala en la capa de revisión (panel de errores/badge), consistente con la distinción exigida en la sección 21 del encargo: "la ficha no debe incorporar permanentemente mensajes como parte del documento comercial".

## 25. Reglas responsive (PROPUESTA)

- Escritorio: contenedor con `aspect-ratio` fijo (0.7072, equivalente A4), ancho máximo proporcional, scroll vertical si el contenido excede el alto natural (p. ej. muchas especificaciones o texto muy largo — caso no cubierto por este único ejemplo).
- Celular (390px): reproducir la plantilla A4 completa a 390px de ancho la haría ilegible (columnas de ~28-44% del ancho de una página que ya en pantalla completa mide 595pt ≈ 210mm) — se requiere una decisión: zoom/ajustar-al-ancho con scroll horizontal controlado, o una reflow controlada (no reordenar secciones, ver instrucción explícita de la tarea). **PENDIENTE DE DECISIÓN del usuario** — ver `TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md` para las opciones evaluadas.

## 26. Criterios de fidelidad (PROPUESTA de tolerancia, no confirmada)

| Aspecto | Tolerancia propuesta |
|---|---|
| Posición de bloques | ±4px respecto a la proporción calculada |
| Color | diferencia perceptual mínima (ΔE < 5 aprox.), mismo valor hex cuando la fuente es EXACTA |
| Tipografía | fuente exacta si está disponible como fuente web; si no, sustituto aprobado explícitamente (nunca una elección no documentada) |
| Tamaño de fuente | ±1px tras la conversión pt→px |
| Márgenes | ±4px |
| Imagen | proporción exacta (1:1 en este ejemplo), posición dentro de ±4px |

Estos valores son una propuesta razonable de ingeniería, **no confirmados por el usuario** — deben validarse con un segundo ejemplo de producto antes de fijarse como estándar (un solo PDF de referencia no permite distinguir qué es "siempre así" de qué es "así en este caso").

## 27. Casos límite

- Solo se auditó un ejemplo (7 de 31 parejas Campo/Valor llenas, 3 cajas de texto de longitud moderada, con imagen). **No se pudo observar**: comportamiento con las 31 parejas llenas, textos mucho más largos, producto sin imagen, producto sin ninguna especificación, orientación horizontal (todas las fichas de la empresa parecen usar el mismo formato vertical, pero esto no se verificó con un segundo documento).
- Todos estos casos quedan **PENDIENTE DE CONFIRMACIÓN** — no se debe asumir su comportamiento a partir de un único ejemplo.

## 28. Decisiones pendientes

**Resueltas durante la implementación (Etapa 9, 2026-08-05):**
- ~~Candidato final de logotipo SAFARI~~ → **decisión del usuario: ningún logotipo gráfico, solo pie textual.**
- ~~Estrategia responsive para celular~~ → conservar la composición A4 completa con zoom/"ajustar al ancho" (implementado, `useZoom`/`useElementSize`), sin reflow ni reordenamiento de secciones.
- ~~Alternativa tipográfica~~ → Arial/Helvetica de sistema para todo el documento en esta primera implementación (EurostileLTStd-Bold/DIN-Light exactas no disponibles legalmente; ver `TechnicalSheetDocument.css`), documentado como decisión de bajo riesgo dado que Arial ya se usaba para el resto del contenido en el PDF real.

**Siguen pendientes (no bloquean lo ya implementado):**
1. Comportamiento de la lista de especificaciones con las 31 parejas llenas frente a un ejemplo real con esa cantidad (la implementación ya soporta renderizar las 31, pero no se validó contra un segundo PDF real con tantas parejas).
2. Tolerancias de fidelidad visual definitivas (sección 26) — sin pixel-diff contra el PDF rasterizado todavía.
3. Uso real (o no) del color amarillo `#FFE500` — no se usó en la implementación (no se encontró evidencia de un elemento pintado con él).
4. Formato exacto de las líneas divisorias finas (continuo/punteado) en la lista de especificaciones — se implementó una línea sólida de 0.5pt como aproximación razonable.
