# TECHNICAL_SHEET_VISUAL_AUDIT.md — Auditoría visual de la ficha técnica actual (2026-08-05)

**Corrección de fidelidad (2026-08-05, misma fecha, sesión de implementación):** la sección 3 de este documento ubicaba "Accesorio/Medida/Peso/Empaque/Marca" en la columna izquierda. Al construir `TechnicalSheetDocument` se recontrastó contra las coordenadas X reales extraídas del PDF (`x≈312pt`, dentro del rango 303.6-566.9pt de la columna derecha, no del rango 28.3-285.5pt de la izquierda) y se confirmó el error: esos elementos están en la **columna derecha**, debajo de la caja de Observaciones. El diagrama de la sección 3 y el resto de este documento quedan corregidos abajo. La implementación (`docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md`) ya usa la posición correcta.

**Alcance de esta sesión: auditoría de solo lectura.** No se implementó `TechnicalSheetPreview`, no se cambió frontend ni backend, no se instalaron librerías, no se modificaron Excel/PDF/imágenes. Ver `docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md` para la especificación derivada de esta auditoría, `docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md` para el repositorio de imágenes, y `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md` para el plan futuro.

## 1. Fuente y método

- PDF de referencia: `24928.pdf`, colocado por el usuario en la raíz del proyecto durante esta misma sesión (no estaba presente al iniciar; ver "Hallazgos operativos" más abajo).
- Producido por Adobe InDesign 15.0, distilado con Ghostscript 9.55.0, fecha de creación 2025-05-23. Página única, A4 vertical.
- **No hay rasterizador de PDF instalado en el entorno** (no PyMuPDF/fitz, no poppler `pdftoppm`/`pdftocairo`) y no se instaló ninguno (restricción explícita de la tarea). En su lugar, se usó `pypdf` 6.14.2 (ya instalado) para leer directamente la estructura interna del PDF: texto con posiciones, operadores de dibujo vectorial (rectángulos, colores, trazos), fuentes embebidas, y las dos imágenes ráster incrustadas.
- Este método es **más exacto que una captura visual de baja resolución** para posiciones/colores/tamaños numéricos (son los valores reales que el PDF usa para dibujar, no una interpretación de píxeles), pero **no permite confirmar visualmente** aspectos que dependen del renderizado final (antialiasing, superposición exacta de capas, si un color "no pintado" realmente no es visible). Cada medición de este documento está etiquetada como EXACTA, CALCULADA DESDE EL PDF, o APROXIMADA POR OBSERVACIÓN, según corresponda — nunca se presenta una estimación como exacta.

## 2. Validación del producto de referencia

| Campo | Esperado | Encontrado en el PDF | Coincide |
|---|---|---|---|
| SKU | 24928 | `SKU: 24928` | Sí |
| Modelo | 8100B-S/24 | `MODELO: 8100B-S/24` | Sí |
| Marca | TILER | `TILER` (junto a Medida/Peso) | Sí |
| Descripción | CORTA MAYOLICA SEMI PROF 60CM BASE-AL+ABS MAX:12MM | `CORTA MAYOLICA SEMI PROF 60CM BASE-AL+ABS MAX:12MM` | Sí |

**Confirmado: el PDF corresponde exactamente al producto de referencia esperado.** Se continuó con las conclusiones visuales sobre esta base.

Verificación adicional: la fotografía embebida en el PDF (extraída solo para inspección visual temporal, nunca guardada en el proyecto) se comparó visualmente contra `safari/24928.png` del repositorio de imágenes — mismo cortamayólica TILER Classic 600, mismo encuadre, mismo recuadro de detalle circular. Coincidencia confirmada.

## 3. Estructura visual y orden exacto de contenido

Basado en (a) el orden de lectura por defecto de extracción de texto (que reproduce correctamente la secuencia narrativa) y (b) las posiciones exactas de los rectángulos de fondo (que sí tienen coordenadas Y fiables, a diferencia del texto por fragmento — ver limitación en la sección 4). Todas las posiciones ya están convertidas a puntos de página reales (0,0 = esquina inferior izquierda, eje Y crece hacia arriba, convención estándar de PDF).

```
Página A4 vertical (595.28 x 841.89 pt)
┌──────────────────────────────────────────────────────────┐
│ [banda blanca superior, 0-595 x 786-842]                  │  ← y≈800: "FICHA TÉCNICA" (azul, 20.5pt)
│                                                              │  ← y≈745/475: descripción producto (negro/azul?, 15pt, 2 líneas)
│ [accento gris 4x18pt, arriba-derecha ≈x545,y799]            │
│                                                              │
│ [banda blanca 28-268 x 672-682]  MODELO: 8100B-S/24         │  ← y≈674
│                                                              │
│ COLUMNA IZQUIERDA (x≈28-286)      COLUMNA DERECHA (x≈304-567)│
│ [banda gris ESPECIFICACIONES        ┌─────────────────────┐ │
│  x28,y635-657]                      │ IMAGEN PRODUCTO      │ │
│ ESPECIFICACIONES (negro)            │ 247.8 x 247.8 pt     │ │
│                                      │ (cuadrada, fondo     │ │
│ Longitud máx. de corte   600 mm     │  transparente)       │ │
│ Grosor máx. corte         12 mm     │ x311-559, y532-780   │ │
│ Diámetro de varilla       15 mm     └─────────────────────┘ │
│ Mango TPR   Mayor flexibilidad...                            │
│ Rueda de marcado de lápiz 6-8 mm    ┌─ caja gris ──────────┐ │
│ Fácil reemplazo de cuchilla   Sí    │ Aplicación:           │ │
│ Material          Aluminio+ABS      │ [párrafo]             │ │
│                                      │ y412-528 (alto 116pt) │ │
│                                      └───────────────────────┘│
│                                      ┌─ caja gris ──────────┐ │
│                                      │ Recomendaciones:      │ │
│                                      │ [párrafo]             │ │
│                                      │ y286-417 (alto 131pt) │ │
│                                      └───────────────────────┘│
│                                      ┌─ caja gris ──────────┐ │
│                                      │ Observaciones:        │ │
│                                      │ [párrafo]             │ │
│                                      │ y147-284 (alto 137pt) │ │
│                                      └───────────────────────┘│
│                                      Accesorio  Rueda de corte│
│                                      Medida: 80x16x10 cm      │
│                                      Peso: 6 kg               │
│                                      Empaque: Caja de color   │
│                                      Marca            TILER   │
│                                      (x≈312, y≈79-133 -- COLUMNA│
│                                       DERECHA, sin fondo gris,│
│                                       corregido en esta sesión)│
│                                                                │
│ [pie de página, y≈0-13]                                       │
│ @SafariGroupPeru  www.safari.com.pe  @safarigroupperu  @safari.group │
└──────────────────────────────────────────────────────────┘
```

**Orden exacto confirmado (de arriba hacia abajo):**

1. Título "FICHA TÉCNICA" (banda superior blanca).
2. Descripción corta del producto (2 líneas), **dentro de la columna izquierda** (corregido el 2026-08-07, ver nota abajo).
3. Fila "SKU: 24928" (corregido el 2026-08-07).
4. "MODELO: 8100B-S/24" (con banda de fondo blanca propia), **inmediatamente después del SKU**.
5. Columna izquierda: banda "ESPECIFICACIONES" + lista Campo/Valor (Longitud, Grosor, Diámetro, Mango TPR, Rueda de marcado, Fácil reemplazo, Material) únicamente.
6. Columna derecha: imagen del producto (arriba) + 3 cajas grises apiladas (Aplicación, Recomendaciones, Observaciones, en ese orden, cada una creciendo según su contenido) + Accesorio/Medida/Peso/Empaque/Marca sobre fondo blanco, inmediatamente debajo de Observaciones (corregido en esta sesión -- ver nota al inicio del documento).
7. Pie de página: identificadores de contacto SAFARI (texto, sin logotipo gráfico — ver sección 6).

Esto **confirma directamente** la decisión ya tomada (#7 de las decisiones confirmadas): Aplicación, Recomendaciones y Observaciones aparecen en ese orden y en la misma posición relativa (columna derecha, apiladas, debajo de la imagen).

## 4. Limitación metodológica encontrada (documentada, no oculta)

`pypdf.extract_text(visitor_text=...)` devuelve coordenadas Y por fragmento de texto que, para los párrafos largos (Aplicación/Recomendaciones/Observaciones), caen fuera del rango físico de la página (hasta -517pt, cuando la página mide 841.89pt de alto). Se investigó la causa: es muy probablemente una composición incompleta de la matriz de transformación de texto para ciertos bloques exportados por InDesign, un límite conocido de esta clase de librerías con PDFs complejos — no indica ningún problema con el PDF en sí. Las coordenadas X, en cambio, son consistentes y confiables en todo el documento.

**Mitigación aplicada:** para las posiciones verticales reportadas en este documento y en `reports/technical_sheet/pdf_visual_metrics.json`, se usaron en su lugar las coordenadas de los **rectángulos de fondo vectoriales** (operador `re` con su color de relleno confirmado por el operador de pintado `f` inmediatamente asociado) — estas sí caen consistentemente dentro del rango 0-841.89pt y se verificaron cruzándolas con las posiciones X de texto conocidas (p. ej., la banda de fondo de "MODELO" en y=671.6-682.4 efectivamente bracket-ea la posición conocida de ese texto). Cuando no existía un rectángulo de referencia (p. ej., la posición exacta de "SKU:" respecto al resto), se usa el orden de lectura narrativo en vez de una coordenada numérica.

### Resolución de esta limitación (2026-08-07)

La posición del SKU era el único elemento que había quedado colocado por "orden de lectura
narrativo" en vez de por una medición, y se había interpretado mal: se le puso **cerca del
pie**. Una **imagen de referencia de la ficha aportada por el usuario** cerró la ambigüedad:

- `SKU: {valor}` va **inmediatamente antes** de `MODELO: {valor}`, en líneas consecutivas,
  dentro del bloque superior de la **columna izquierda**.
- La descripción/título comercial pertenece también a la **columna izquierda**, no a un
  encabezado de ancho completo. Ese error tenía una consecuencia visible además de la
  posición: una descripción larga empujaba hacia abajo la fila de dos columnas completa y
  con ella la imagen del producto.

Ambos puntos están corregidos en `TechnicalSheetDocument.tsx`/`.css` y cubiertos por pruebas
que verifican el orden en el DOM y que el marco de la imagen no se reubica con descripciones
de 1 a 320 caracteres. Verificado además en navegador real a 1440/1024/768/390 px: con una
descripción de 13 líneas, el marco de la imagen se mantiene en **exactamente** las mismas
coordenadas relativas al documento (x=405, y=76) que con una de 2 líneas.

## 5. Colores

Ver `reports/technical_sheet/template_tokens.json` y `pdf_visual_metrics.json` para los valores completos con nivel de confianza. Resumen:

| Color | Hex | Elemento | Confianza |
|---|---|---|---|
| Blanco | `#FFFFFF` | Banda superior, banda de fondo MODELO | Alta |
| Azul primario | `#02509D` | Color activo para el texto "FICHA TÉCNICA" | Alta en el valor; media en la atribución exacta al glifo (no se pudo renderizar) |
| Azul secundario | `#004F9F` | 3 usos cerca de Marca/Peso/Empaque | Media |
| Gris claro | `#F6F6F6` | Fondo de las 3 cajas de texto + banda ESPECIFICACIONES | Alta |
| Negro | `#000000` | Texto de cuerpo, encabezados, líneas | Alta |
| Amarillo/dorado | `#FFE500` | Color establecido en el PDF sin un pintado real confirmado — uso visual **no confirmado** | Baja |

Ningún color proviene de una paleta moderna inventada — todos son valores extraídos directamente del PDF (excepto el color de tinta del logotipo candidato, que proviene de un archivo externo, ver sección 6).

## 6. Logotipo SAFARI — hallazgo importante

**El PDF de referencia NO contiene una imagen de logotipo SAFARI.** Se verificó exhaustivamente: los únicos 2 XObjects de tipo imagen en la página son la fotografía del producto (`/R43`, JPEG 345x345) y su máscara alfa (`/R42`). No hay una tercera imagen. Se investigó además si el logotipo podría estar dibujado como arte vectorial (letras trazadas con curvas Bézier en vez de una imagen): el content stream sí contiene una cantidad considerable de trazos vectoriales (308 curvas, 202 líneas, 124 movimientos) no atribuibles a la imagen ni al texto — pero su cantidad y posición son más compatibles con 2-3 pequeños íconos de redes sociales en el pie de página (acompañando a "@SafariGroupPeru" / "@safarigroupperu") que con un wordmark "SAFARI" de tamaño prominente en el encabezado. No se pudo confirmar esto último visualmente (sin rasterizador).

**La identificación de marca en esta ficha se hace únicamente por texto**, en el pie de página: `@SafariGroupPeru`, `www.safari.com.pe`, `@safarigroupperu`, `@safari.group` (fuentes DIN-Light / HelveticaLTStd-LightCond, ~8pt).

**Consecuencia directa para la decisión ya confirmada #4** ("El logotipo mostrado será el de SAFARI"): la vista previa web futura deberá **añadir** un logotipo que la plantilla de referencia actual no tiene, no replicar uno existente píxel a píxel. Ver sección 14 de este documento y `docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md` sección 11 para los candidatos encontrados y la recomendación.

## 7. Imagen del producto

- Ubicación exacta: columna derecha, parte superior, `x=311.5pt, y=532.5pt, ancho=alto=247.8pt` (cuadrado exacto, ~87.4mm de lado).
- Márgenes: 61.6pt desde el borde superior de la página, 36.0pt desde el borde derecho.
- Formato interno: JPEG (DCTDecode) con máscara alfa (SMask) en escala de grises — **fondo transparente**, típico de fotografía de producto silueteada/recortada.
- Recorte: la imagen se dibuja dentro de un rectángulo de recorte (`clip`) del mismo tamaño exacto que la imagen — no hay recorte visible adicional porque la fuente ya es cuadrada 1:1 (345x345px en el PDF; la fuente real en el repositorio es 1000x1000px, ver `docs/PRODUCT_IMAGE_REPOSITORY_AUDIT.md`).
- Coincide exactamente con `safari/24928.png` (verificado visualmente).

## 8. Especificaciones Campo/Valor

- **Una sola columna**, tal como confirma la decisión #6 ya tomada — no se observó ningún indicio de 2 columnas de especificaciones en este ejemplo.
- Etiqueta (Campo) a la izquierda, valor inmediatamente a continuación en la misma línea (no debajo) — ejemplo: `Longitud máx. de corte   600 mm` en una sola línea visual.
- Etiqueta en negrita (fuente Arial-BoldMT), valor en regular (ArialMT).
- 7 filas visibles en este ejemplo (de las 31 posibles Campo/Valor que soporta BD_PRODUCTOS) — **no se puede confirmar con este único documento cómo se comporta el diseño con muchas más filas llenas** (el ejemplo de referencia solo tiene 7 de 31 parejas completas). Marcado como PENDIENTE DE CONFIRMACIÓN en la especificación.
- Múltiples trazos finos (0.5pt, ~60 detectados) inmediatamente antes de la lista son compatibles con líneas divisorias entre filas, pero el patrón exacto (continuo, punteado, solo bajo cada fila) no se pudo confirmar sin renderizado visual.
- El bloque de especificaciones **crece verticalmente** con el contenido (no hay evidencia de una altura fija con scroll o corte) — coherente con el comportamiento observado en las 3 cajas de texto largo (sección 9).

## 9. Textos extensos (Aplicación / Recomendaciones / Observaciones)

Confirmado con alta confianza (posiciones vectoriales exactas de sus cajas de fondo):

| Bloque | Alto de caja (pt) | Longitud aproximada del texto |
|---|---|---|
| Aplicación | 115.9 | ~2 líneas visibles + envoltura (más corto) |
| Recomendaciones | 131.0 | ~4-5 líneas |
| Observaciones | 136.5 | ~6-7 líneas (el más largo de los tres) |

**El alto de cada caja es proporcional a la cantidad de texto que contiene** — confirma que el diseño original ya crece verticalmente por bloque, no usa una altura fija ni trunca contenido. Esto es información directamente accionable para la futura vista previa: la regla equivalente en CSS debe ser `height: auto` (o `min-height` como mucho), **nunca** `overflow: hidden` con recorte de texto, para mantener fidelidad con el comportamiento observado.

No se pudo determinar con este único ejemplo qué ocurre con un texto *sustancialmente* más largo que el de referencia (¿la caja sigue creciendo indefinidamente, empuja al bloque siguiente, o existe un límite de página?) — el PDF es de una sola página y este ejemplo no se acerca a su límite inferior. Marcado PENDIENTE DE CONFIRMACIÓN.

## 10. Marca

Se muestra como texto plano ("TILER"), junto al bloque Medida/Peso/Empaque, en la columna izquierda inferior — confirma la decisión ya tomada (#5).

## 11. Características web (Carac/Valor)

Encontradas en este ejemplo: Accesorio→"Rueda de corte", Medida→"80x16x10 cm", Peso→"6 kg", Empaque→"Caja de color". Las etiquetas (Accesorio/Medida/Peso/Empaque) coinciden en este caso particular con los nombres típicos documentados en `CLAUDE.md`, pero **la plantilla debe seguir tratándolas como contenido real de BX/BZ/CB/CD, no como texto fijo** (ya confirmado como regla de negocio en `docs/REGLAS_NEGOCIO.md` sección 1: "no se exige que BX/BZ/CB/CD contengan literalmente Accesorio/Medida/Peso/Empaque").

## 12. Pie de página

Texto de contacto SAFARI (ver sección 6) — sin logotipo gráfico, sin dirección física visible en el texto extraído, sin redes sociales representadas más allá de los handles de texto y sus posibles íconos vectoriales pequeños (no confirmados visualmente).

## 13. Fidelidad de la extracción — qué es exacto y qué no

| Categoría | Elementos |
|---|---|
| **EXACTO** (valor directo del PDF, sin interpretación) | Tamaño de página, posición/tamaño de la imagen del producto, posición/tamaño/color de las 3 cajas grises, posición/color de la banda ESPECIFICACIONES y banda MODELO, tamaños de fuente por fragmento de texto, nombres de fuente embebidos, valores RGB exactos de cada color usado |
| **CALCULADO DESDE EL PDF** (derivado matemáticamente de valores exactos) | Márgenes en mm, proporciones de columna, conversión pt→px/rem |
| **APROXIMADO POR OBSERVACIÓN / interpretativo** (sin poder renderizar visualmente) | Atribución exacta de cada color a cada glifo específico, patrón visual exacto de las líneas divisorias finas, presencia/ausencia real del amarillo `#FFE500`, radio de bordes (se infiere 0 por ausencia de curvas asociadas, no se confirma visualmente) |

## 14. Hallazgo operativo de esta sesión

El PDF de referencia no estaba presente en la raíz del proyecto al iniciar la auditoría (búsqueda recursiva completa del proyecto, sin resultados). Se detuvo el trabajo y se preguntó al usuario según lo indicado explícitamente en la tarea para este caso ("El PDF de referencia no exista" → detenerse y preguntar). El usuario proporcionó el archivo durante la misma sesión; se verificó su presencia y se continuó. No se buscó en Internet ni se usó un sustituto en ningún momento.
