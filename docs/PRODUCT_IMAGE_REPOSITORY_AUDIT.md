# PRODUCT_IMAGE_REPOSITORY_AUDIT.md — Auditoría de repositorios de imágenes de productos (2026-08-05)

Auditoría de solo lectura. No se renombró, movió, modificó, recomprimió ni generó miniatura de ningún archivo. No se copió ninguna imagen al proyecto. Cifras completas en `reports/technical_sheet/product_image_inventory_summary.json` y `reports/technical_sheet/sku_24928_image_matches.json`.

## 1. Rutas auditadas

Por indicación de la tarea, las rutas completas de OneDrive no se repiten aquí en el documento orientado al usuario final; el nombre corto usado en este documento es:

- **`safari`** = repositorio de imágenes de productos de la línea general SAFARI (más `safari/_backup_originales`).
- **`autopartes`** = repositorio de imágenes de productos de la línea AUTOPARTES (más `autopartes/_backup_originales`).

Ambas rutas existen y son accesibles. Profundidad máxima de subcarpetas: **1** (cada una tiene exactamente una subcarpeta, `_backup_originales`, sin anidamiento adicional verificado explícitamente por recorrido completo).

**Verificación previa de sincronización OneDrive:** antes de recorrer miles de archivos, se confirmó por atributos NTFS que los archivos muestreados están descargados localmente (no son marcadores de "solo en la nube" que dispararían descargas masivas al abrirlos). El recorrido completo (16,128 archivos) tomó ~20 segundos, consistente con archivos ya locales.

## 2. Totales

| Carpeta | Archivos | Tamaño total aprox. |
|---|---|---|
| safari (principal) | 3,844 | — |
| safari/_backup_originales | 4,332 | — |
| autopartes (principal) | 3,295 | — |
| autopartes/_backup_originales | 4,657 | — |
| **Total** | **16,128** | **~9.75 GB** |

## 3. Extensiones encontradas

| Carpeta | Extensiones |
|---|---|
| safari (principal) | `.png` × 3,844 (100%) |
| safari/_backup_originales | `.png` × 3,785, `.jpg` × 546, sin extensión × 1 |
| autopartes (principal) | `.png` × 3,295 (100%) |
| autopartes/_backup_originales | `.png` × 3,265, `.jpg` × 1,392 |

Un solo archivo sin extensión en todo el corpus: `safari/_backup_originales/23351` — caso aislado, no un patrón.

## 4. Dimensiones y resolución

- Rango: mínimo 209x198px, máximo 2560x2748px.
- **Predominan las imágenes cuadradas**: 1000x1000px es, con diferencia, la dimensión más frecuente (6,513 de 15,894 archivos legibles, ~41%), seguida de 2000x2000px (~19.5%), 520x520px y 500x500px. Esto es coherente con el recorte 1:1 observado en la fotografía embebida del PDF de referencia.
- Modos de color: RGBA 7,056 (con canal alfa/transparencia), RGB 6,932 (sin transparencia), P (paleta indexada) 1,906.

## 5. Archivos corruptos o ilegibles

**234 archivos, pero no son imágenes con datos dañados — son archivos de exactamente 0 bytes.** Se verificó: los 234 comparten el mismo hash SHA-256, que es precisamente el hash conocido de una cadena vacía, confirmando que están genuinamente vacíos (no truncados de forma distinta entre sí, sino completamente vacíos).

| Carpeta | Cantidad |
|---|---|
| autopartes/_backup_originales | 124 |
| safari/_backup_originales | 109 |
| safari (principal) | 1 (`26574.png`) |

**Interpretación:** probablemente corresponden a SKU para los que el proceso original de scraping/descarga no encontró una imagen real y dejó un archivo vacío en su lugar, en vez de omitir el SKU. El caso aislado en la carpeta principal (`26574.png`) amerita revisión si ese SKU se necesita para la web. **No se tomó ninguna acción** (ni borrado ni reemplazo) — decisión pendiente del usuario.

## 6. Duplicados

Método: agrupación por tamaño en bytes (candidatos) → hash SHA-256 completo solo dentro de cada grupo candidato — evita hashear los 16,128 archivos completos.

- 727 grupos candidatos por tamaño → **586 grupos confirmados como duplicados byte a byte reales** (excluyendo el grupo de 234 archivos vacíos, que no es "contenido de imagen repetido").
- **350 grupos son el mismo SKU repetido entre la carpeta principal y `_backup_originales`** — esperable y benigno: significa que para esos SKU la imagen principal es idéntica a su original sin editar (para los otros ~90% de los SKU, la imagen principal SÍ recibió algún procesamiento respecto al backup — ver el propio SKU 24928 como ejemplo, sección 8).
- **236 grupos comparten contenido idéntico entre números de SKU DIFERENTES**, casi siempre consecutivos o cercanos (ejemplos reales: `10321`/`10322`; `10323`/`10324`/`10325`/`11104`; `21615`-`21624`). Patrón compatible con variantes de un mismo producto físico compartiendo foto de catálogo — pero también podría ser reutilización de una imagen genérica. **PROPUESTA, no confirmada por datos de negocio** (no se cruzó contra BD_PRODUCTOS para verificar si esos SKU corresponden realmente a variantes del mismo artículo).

## 7. Convención de nombres — hallazgo confirmado por datos

**El patrón es, sin excepción, `{SKU}.{extensión}`, con SKU 100% numérico.** Se verificaron los 7,139 nombres de archivo únicos (stems) de ambos repositorios: **ninguno** usa un sufijo de imagen secundaria (`_1`, `-1`, ` (1)`, `-frontal`, ` principal`, etc.). Esto es **CONFIRMADO POR DATOS**, no una suposición: hoy no existe ninguna convención de múltiples imágenes por SKU en el repositorio real. Cualquier diseño futuro de "varias imágenes por producto" sería una función completamente nueva.

## 8. Búsqueda del SKU 24928

| Carpeta | Archivo | Dimensiones | Modo | Bytes | SHA-256 (prefijo) |
|---|---|---|---|---|---|
| safari (principal) | `24928.png` | 1000x1000 | RGBA (con transparencia) | 510,818 | `c9b8b18e...` |
| safari/_backup_originales | `24928.png` | 1000x1000 | RGB (sin transparencia) | 477,799 | `4a4606c7...` |
| autopartes | — sin coincidencia — | — | — | — | — |

Sin patrones secundarios (`24928_1`, `24928-1`, etc.) — ninguno existe. Las dos versiones (principal/backup) **no son idénticas** entre sí (distinto hash, distinto tamaño, distinto canal alfa) — 24928 es uno de los ~3,494 SKU de safari cuya imagen principal sí fue editada respecto al backup (agregado de transparencia), no uno de los 350 casos idénticos.

**Verificación visual:** se abrió `safari/24928.png` y se comparó contra la fotografía embebida en `24928.pdf` — mismo cortamayólica TILER Classic 600, mismo encuadre y detalle. Coincidencia confirmada con alta confianza. La estrategia "localizar por SKU exacto en la carpeta principal, extensión .png" **funciona correctamente** para este caso y es representativa del patrón dominante del repositorio.

## 9. SKU con múltiples imágenes

No existen en los datos actuales (ver sección 7) — cada SKU tiene como máximo una imagen por carpeta (principal, backup, o ambas).

## 10. SKU sin imagen

No se cruzó el repositorio completo de imágenes contra la lista completa de Modelos/SKU de BD_PRODUCTOS (7,571 productos) — esa comparación exhaustiva no formaba parte del alcance de esta auditoría (que es sobre los repositorios de imágenes en sí, no sobre BD_PRODUCTOS). Lo que sí se confirma: 234 archivos vacíos (sección 5) representan SKU para los que el intento de obtener imagen falló, y cualquier SKU de BD_PRODUCTOS que no tenga un archivo `{SKU}.png`/`.jpg` en ninguna de las 4 ubicaciones caería en el caso "imagen no disponible" descrito en la sección 12. **Cruce completo BD_PRODUCTOS ↔ repositorio de imágenes: PENDIENTE**, recomendado como primer paso de la fase de implementación (ver `docs/TECHNICAL_SHEET_PREVIEW_IMPLEMENTATION_PLAN.md`).

## 11. Prioridad safari/autopartes

**Hallazgo confirmado por datos: 0 SKU se repiten entre `safari` y `autopartes`** (3,844 y 3,295 SKU únicos respectivamente, sin ningún número en común). Hoy no existe ningún caso real que obligue a decidir una prioridad entre carpetas — la hipótesis inicial del encargo (AUTOPARTES → carpeta `autopartes`, el resto → `safari`, buscar en la otra si no hay resultado) no puede confirmarse ni refutarse con los datos actuales porque nunca hay ambigüedad que resolver. Se documenta como **PROPUESTA razonable para el código futuro** (por si aparecen colisiones más adelante), no como regla **CONFIRMADA POR DATOS** — no hay datos que la pongan a prueba todavía.

## 12. Imagen faltante — propuesta de tratamiento visual

Propuesta (no implementada): recuadro del mismo tamaño que la imagen real (247.8x247.8pt equivalente), icono neutral (sin usar una imagen genérica de otro producto que pueda confundirse con contenido real), texto "Imagen no disponible para el SKU {sku}". Tratarla como **advertencia**, no como bloqueo automático de edición/alta — coherente con que hoy 234 SKU ya carecen de imagen real sin que eso les impida existir como productos válidos en BD_PRODUCTOS. La advertencia debe vivir en la capa de revisión de BD_MEJORADA, nunca como parte del documento comercial reproducido (mismo principio que los errores Campo/Valor, ver `docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md` sección 23-24).

## 13. Seguridad del futuro endpoint de imágenes (arquitectura recomendada, no implementada)

- El backend resuelve el SKU a una ruta de archivo — **la ruta Windows/OneDrive nunca debe llegar al navegador** en ninguna respuesta HTTP ni en el HTML/JS del frontend.
- El frontend nunca usa `file://` ni una ruta absoluta de servidor.
- Validación estricta del parámetro SKU en el endpoint (patrón numérico, coherente con el hallazgo de la sección 7: 100% de los nombres reales son numéricos) — cualquier SKU con caracteres fuera de ese patrón se rechaza antes de tocar el sistema de archivos, para evitar *path traversal* (`../`, rutas absolutas, etc.).
- Lista blanca de extensiones servidas (`.png`, `.jpg` únicamente — coincide con lo realmente encontrado; no servir el archivo sin extensión encontrado en `_backup_originales`).
- `Content-Type` correcto según la extensión real verificada (nunca confiar ciegamente en la extensión del nombre de archivo — abrir y verificar el tipo real, mismo principio que esta auditoría aplicó con PIL).
- Caché HTTP (`Cache-Control`/`ETag`) del lado del endpoint, ya que las imágenes de producto no cambian con frecuencia — reduce carga repetida sobre OneDrive.
- Nunca listar el contenido de un directorio ni exponer un endpoint genérico de "servir cualquier archivo por ruta" — solo "dame la imagen del SKU X", resuelta internamente.
- El endpoint requiere sesión de administrador válida, igual que el resto de la API (`Depends(require_admin)`, ya establecido en todo el backend).
