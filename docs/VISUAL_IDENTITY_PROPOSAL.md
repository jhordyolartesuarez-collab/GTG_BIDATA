# VISUAL_IDENTITY_PROPOSAL.md — Propuesta de identidad visual (Etapa 8, 2026-08-05)

**Documento de propuesta. No se rediseñó el frontend. No se aplicó ningún cambio visual.** Clasificación: **PROPUESTO** en su totalidad (nada de este documento está confirmado ni implementado).

## 1. Estado visual actual (CONFIRMADO, por inspección del código el 2026-08-05)

`docs/FRONTEND_ARCHITECTURE.md` confirma Tailwind CSS v4 con variables CSS (`--color-*`) para una paleta semántica de estado ya existente (`StatusBadge`), pero sin una identidad de marca definida más allá de "BD_MEJORADA" como título. No hay logo, no hay frase conceptual, no hay paleta documentada formalmente en un solo lugar. Este documento propone llenar ese vacío sin tocar el código todavía.

## 2. Interpretación del pedido

Un estilo técnico, analítico y sobrio, con la frase "Cogito, ergo sum" como acento conceptual (no como elemento dominante), ligada a la idea central del proyecto: **no se guarda nada sin auditar antes** — literalmente el pipeline de guardado seguro ya construido (`docs/SAFE_SAVE_PIPELINE.md`) es "pensar antes de actuar" convertido en código (preview inmutable → auditoría previa → confirmación → recién entonces cualquier escritura). La frase no es un adorno desconectado del producto; describe con precisión lo que la aplicación ya hace.

## 3. Paleta propuesta

| Token | Valor propuesto (hex aproximado) | Uso |
|---|---|---|
| `--color-bg` | `#F7F5F0` (marfil/gris muy claro) | Fondo principal de la aplicación |
| `--color-surface` | `#FFFFFF` con un dejo cálido (`#FEFDFB`) | Tarjetas, paneles, formularios |
| `--color-primary` | `#0F4C5C` (azul petróleo) | Acciones primarias, enlaces activos, encabezados de marca |
| `--color-success` | `#2A9D8F` (verde azulado) | Completo, VIGENTE, sin errores |
| `--color-warning` | `#E9A93B` (ámbar) | Pendiente, advertencia no bloqueante |
| `--color-danger` | `#C4483A` (rojo moderado, no saturado) | Error bloqueante, DESCONTINUADO |
| `--color-calculated` | `#6B5B95` (morado discreto) | Columnas calculadas automáticamente (CI/CJ/CK/CL) — ya existe el concepto ("CALCULADO AUTOMÁTICAMENTE"), falta el color dedicado |
| `--color-text` | `#2B2B2B` (gris carbón) | Texto principal |
| `--color-text-muted` | `#6B6B6B` | Texto secundario |
| `--color-border` | `#D8D4CC` (gris frío suave) | Bordes, separadores |

Esta paleta **reemplaza/formaliza** las variables `--color-*` ya usadas hoy en `StatusBadge` y el resto de componentes (`docs/FRONTEND_ARCHITECTURE.md` sección 2) — no introduce un sistema paralelo, solo le da valores concretos y consistentes a lo que ya existe como mecanismo.

### 3.1 Modo oscuro (recomendado evaluar, no confirmado)

Dado que el pedido es explícitamente "no agresivamente oscuro", se recomienda que, si se implementa un modo oscuro, sea un gris azulado profundo (`#151B1E`) y nunca negro puro — coherente con "no fondos negros agresivos" ya pedido para el tema claro, aplicado también al oscuro por consistencia.

## 4. Tipografía propuesta

Una familia sans-serif moderna con buena legibilidad en tablas densas y buen soporte de números tabulares (importante para 90 columnas de datos técnicos): candidatas razonables ya disponibles como fuentes de sistema/variables (**Inter** o **IBM Plex Sans**, ambas con licencia libre, ambas ya diseñadas para interfaces de datos densas — IBM Plex en particular fue diseñada para paneles técnicos/financieros). Tamaño base 16px (ya aplicado hoy en inputs por la razón documentada de evitar zoom automático de iOS, `docs/RESPONSIVE_DESIGN.md` sección 6) — se mantiene sin cambios. Para celdas de grilla/tabla densa, usar la variante tabular de números (`font-variant-numeric: tabular-nums`) para que las columnas numéricas alineen visualmente, un detalle pequeño pero relevante para "lectura tipo Excel".

## 5. Componentes: propuesta vs. estado actual

| Componente | Estado actual | Propuesta |
|---|---|---|
| Sidebar | Ya existe (`AppShell`, 256px fijo en escritorio, drawer en celular) | Aplicar la paleta nueva; agregar la frase "Cogito, ergo sum" en pie de sidebar, tamaño pequeño, color `--color-text-muted` — discreta, no dominante |
| Header | Ya existe, muestra usuario + aviso de modo de prueba | Sin cambios estructurales, solo paleta |
| Tarjetas (dashboard) | Ya existen (`Card`, con tono por estado) | Aplicar `--color-calculated` donde falte distinguir un valor calculado de uno editable |
| Grilla | No existe todavía (ver `docs/EXCEL_LIKE_EDITING_PLAN.md`) | Diseñar con la misma paleta desde el inicio, no como un añadido posterior |
| Formularios | Ya existen (login, editor de producto) | Aplicar paleta; sin cambios de estructura |
| Badges | Ya existen (`StatusBadge`) | Formalizar los 6 tokens de la sección 3 como su fuente única de valores |
| Tooltips | No confirmados como componente dedicado hoy | Proponer uno solo si se identifica una necesidad real (evitar el mismo patrón de "no construir algo sin necesidad confirmada") |
| Auditoría | Ya existe (`AuditPreviewPanel`) | Aplicar `--color-calculated` a los campos marcados "CALCULADO AUTOMÁTICAMENTE", hoy sin un color dedicado propio |
| Historial | Ya existe | Sin cambios estructurales, solo paleta |
| Estado técnico | Ya existe (`StatusPage`) | Podría incluir la frase completa en un "Acerca del sistema" (sección 6) |
| Login | Ya existe (`LoginPage`) | Ver mockup conceptual en la sección 6 |

## 6. Apariencia del login (sección 14 del encargo)

Propuesta conceptual (sin implementar), respetando lo ya construido en `frontend/src/features/auth/LoginPage.tsx` (formulario centrado, validación mínima de cliente, mensaje de error accesible con `role="alert"`, botón mostrar/ocultar contraseña):

```
┌──────────────────────────────────────────┐
│                                            │
│              BD_MEJORADA                  │
│              Cogito, ergo sum              │
│    Datos que se comprenden antes de        │
│              transformarse.                 │
│                                            │
│   ┌────────────────────────────────────┐  │
│   │  Usuario                            │  │
│   │  [_____________________________]    │  │
│   │                                      │  │
│   │  Contraseña                          │  │
│   │  [_____________________________] 👁 │  │
│   │                                      │  │
│   │  [        Ingresar        ]         │  │
│   └────────────────────────────────────┘  │
│                                            │
└──────────────────────────────────────────┘
```

- Fondo `--color-bg` (marfil), tarjeta central `--color-surface` (blanco cálido), con un borde sutil `--color-border` y sombra ligera — nada de fondos oscuros ni imágenes de tipo "hacker"/misterioso.
- La frase conceptual aparece **una sola vez**, con jerarquía tipográfica menor que "BD_MEJORADA" (nunca del mismo tamaño ni más grande) — cumple explícitamente "sin dominar toda la interfaz".
- Ningún dato sensible visible antes de autenticarse (ni número de productos, ni estado del Excel, ni nombre de usuarios existentes) — coherente con lo ya implementado (`GET /api/auth/status` nunca expone username).
- El "estado del sistema" (p. ej. "Backend no disponible") solo aparece **cuando corresponde** (si el login falla por `SIN_CONEXION`, mensaje ya existente hoy) — no se agrega un panel de estado permanente en la pantalla de login.
- Responsive: mismo formulario centrado, ancho máximo ya usado hoy (`max-w-sm`), sin cambios de estructura, solo de paleta/tipografía.
- **Ninguna contraseña real en este documento ni en ningún mockup futuro** — el campo se muestra vacío o con `••••••••` genérico únicamente.

## 7. Uso de "Cogito, ergo sum" — dónde sí y dónde no

| Ubicación | ¿Incluir la frase? | Formato propuesto |
|---|---|---|
| Login | Sí | Bajo el nombre "BD_MEJORADA", tamaño menor, con la línea de apoyo "Datos que se comprenden antes de transformarse." |
| Pie de sidebar (escritorio) | Sí | Solo la frase corta, sin la línea de apoyo (espacio limitado) |
| Pantalla de carga inicial | Opcional | Si existe una pantalla de carga dedicada (hoy es un `LoadingBlock` genérico) — mostrarla ahí sería redundante con el login si la carga es breve; solo agregarla si la carga inicial se vuelve perceptible |
| "Acerca del sistema" (dentro de Estado técnico o Ayuda) | Sí | Versión completa, con los conceptos asociados (auditar antes de cambiar, trazabilidad, control) como una breve explicación de la filosofía del proyecto |
| Ayuda | Opcional, coherente con "Acerca del sistema" | No repetir en cada sección de ayuda, solo en la introducción |
| Dashboard, listados, editor, grilla | **No** | Estas pantallas son de trabajo diario — la frase ahí sería ruido, no énfasis |

## 8. Qué evitar (confirmado del encargo, sin ambigüedad)

Calaveras, cerebros hiperrealistas, ojos, estética de terror, fondos negros agresivos, animaciones inquietantes, iconografía macabra — ninguno de estos elementos aparece en ningún componente actual del frontend (confirmado por inspección: no hay librería de íconos con ese estilo, `frontend/public/icons.svg` no se inspeccionó pixel a pixel pero el proyecto usa iconografía de interfaz estándar, no ilustrativa). Este documento no propone ninguno de estos elementos bajo ninguna interpretación.
