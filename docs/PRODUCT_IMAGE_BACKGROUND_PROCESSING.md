# Procesamiento de fondo de imágenes de producto (fase 2026-08-29)

Clasifica el fondo de la fotografía de cada SKU y, cuando hay un método local
suficientemente confiable, genera una variante con fondo transparente para
usar en la ficha. **Nunca toca el archivo original.** Nunca finge una
eliminación de fondo que no puede hacer con confianza.

---

## 1. Las 6 clasificaciones

`app/services/image_background_service.py::classify()` -- función PURA, sin
E/S, sobre bytes en memoria:

| Clasificación | Cuándo | ¿Genera derivado? |
|---|---|---|
| `ALPHA_TRANSPARENCY_OK` | Canal alfa real: borde mayormente transparente, centro opaco | No -- se usa el original tal cual |
| `CHECKERBOARD_EMBEDDED` | Patrón de 2 colores alternados detectado y CONFIRMADO contra todo el anillo de borde (≥85% de aciertos) | Sí -- `CHECKERBOARD_TILE` |
| `UNIFORM_BACKGROUND` | Desviación estándar del color de borde ≤ umbral | Sí -- `FLOOD_FILL_UNIFORME` |
| `COMPLEX_BACKGROUND` | Borde con alta variación de color, sin patrón de cuadrícula | No -- pide revisión manual |
| `ALREADY_PROCESSED` | Solo la determina el REGISTRO (hash idéntico al último análisis), nunca los píxeles | No aplica (reutiliza el registro existente) |
| `INDETERMINATE` | Bytes no decodificables, alfa parcial ambiguo, o imagen demasiado pequeña | No -- pide revisión manual |

Verificado con la imagen de referencia del DOCX `26183.docx` (`image5.png`,
345×345): corners con alfa 0, centro con alfa 255, degradado de
antialiasing en el borde -- exactamente el patrón que `classify()` reconoce
como `ALPHA_TRANSPARENCY_OK`.

Umbrales (`_ALPHA_*`, `_UNIFORME_*`, `_CHECKER_*` en el módulo) se fijaron por
inspección manual de casos reales; si un lote real produce muchos falsos
`COMPLEX_BACKGROUND`/`INDETERMINATE`, se ajustan ahí antes de tocar el
algoritmo.

## 2. Procesamiento (`process()`)

- `UNIFORM_BACKGROUND`: *flood fill* (BFS puro en Python, `PIL.Image.load()`)
  desde los 4 bordes hacia adentro; cada píxel conectado al borde y dentro de
  la tolerancia de color pasa a alfa 0. Un color de fondo que quede rodeado
  por el producto (no alcanzable desde el borde) se conserva -- mejor un halo
  residual visible que recortar parte del producto.
- `CHECKERBOARD_EMBEDDED`: mismo *flood fill*, aceptando cualquiera de los
  DOS colores del mosaico detectado.
- `COMPLEX_BACKGROUND` / `INDETERMINATE` / `ALREADY_PROCESSED`: `process()`
  devuelve `(None, "NINGUNO")` -- **nunca** se inventa una eliminación de
  fondo sin un algoritmo confiable. No hay dependencia pesada ni servicio
  externo integrado en esta fase; si algún día hiciera falta uno para fondos
  complejos, se pediría aprobación explícita antes de añadirlo (fuera del
  alcance de esta fase).

> ponytail: BFS en Python puro sobre `PIL.Image.load()`, O(ancho×alto), sin
> vectorizar. Sub-segundo para las fotos de producto reales (cientos de px
> por lado). Si el repositorio empieza a tener imágenes de miles de px de
> lado, vectorizar con numpy (máscara + `scipy.ndimage.label`) es el camino
> obvio.

## 3. Originales intactos, derivados en su propia carpeta

`PRODUCT_IMAGE_DERIVED_DIR` (nueva variable de configuración, por defecto
`data/image_derivatives/`) es una carpeta PROPIA de la aplicación --
**nunca** dentro de `PRODUCT_IMAGES_SAFARI_DIR`/`PRODUCT_IMAGES_AUTOPARTES_DIR`.
`image_background_service` solo LEE el original (vía
`image_service.resolve_image`, sin cambios); jamás lo abre para escritura.

Caché por contenido: `derivative_path()` nombra el archivo por el hash SHA-256
de los bytes derivados (`{sku}/{hash}.png`) -- dos análisis que producen el
mismo resultado comparten archivo, y no se reescribe si ya existe.

## 4. Registro (SQLite auxiliar, nunca en el Excel)

Tabla `image_background_derivatives` (`history_db.py`): una fila por
análisis. **Nunca se actualiza `hash_original` de una fila existente** -- si
el original cambió, se inserta una fila NUEVA (el historial de revisión de un
SKU nunca se pierde); "la vigente" es siempre la de `id` más alto
(`get_latest_image_background_derivative`). Si el hash del original coincide
con el del último registro, no se reprocesa (salvo `force=true`, para
"Regenerar" explícito).

Campos: `sku`, `carpeta`, `hash_original`, `hash_derivado`, `clasificacion`,
`metodo`, `derivado_rel_path` (relativa a `PRODUCT_IMAGE_DERIVED_DIR`, nunca
absoluta), `creado_at`, `usuario`, `estado_revision`
(`PENDIENTE_REVISION`/`APROBADA`/`RECHAZADA`/`USAR_ORIGINAL`), `revisado_por`,
`revisado_at`.

## 5. Endpoint (extiende el existente, sección 8 del encargo)

```
GET  /api/products/{sku}/image?variant=original          (por defecto, sin cambios)
GET  /api/products/{sku}/image?variant=derived            → 404 si no hay derivado APROBADO
GET  /api/products/{sku}/image?variant=derived_preview    → último derivado, exista o no aprobación (solo comparador)
GET  /api/products/{sku}/image/background                 → estado actual, sin procesar nada
POST /api/products/{sku}/image/background/analyze         → clasifica + procesa (?force=true para regenerar)
POST /api/products/{sku}/image/background/decision        → {"decision": "APROBADA"|"RECHAZADA"|"USAR_ORIGINAL"}
```

Todos bajo `require_admin` (heredado del router `products`, igual que el
resto de `/api/products`). Los dos POST están en la lista blanca de
`test_api.py::test_solo_los_post_no_destructivos_conocidos_existen`.

**`variant=derived` es la única vía que la ficha real usa** para mostrar un
derivado -- `ProductImage.tsx` consulta `GET .../image/background` y solo
pide `variant=derived` si `estado_revision === 'APROBADA'`; si no, sirve
`original`. Nunca se convierte automáticamente un candidato en la imagen
oficial (sección 7 del encargo).

Ningún endpoint acepta una ruta de archivo del frontend; el SKU pasa por la
misma validación (`image_service.validar_sku`, solo dígitos) que ya protegía
el endpoint original contra path traversal. Ninguna respuesta incluye la ruta
física ni el hash completo (huella corta de 12 caracteres, mismo criterio que
el resto de la interfaz).

## 6. Comparador de imagen (frontend)

`ImageBackgroundComparator.tsx`, integrado en `ProductEditPage` (sección
"Imagen del producto"). Original y Procesada lado a lado, con un toggle
"Fondo claro" / "Cuadriculado" detrás de cada una (CSS puro,
`ImageBackgroundComparator.css`) para comprobar visualmente si la
transparencia es real. Acciones: **Analizar fondo** (o **Regenerar** una vez
analizado, con `force=true`), **Aprobar**, **Rechazar**, **Usar original**.
Sin variante candidata (`COMPLEX_BACKGROUND`/`INDETERMINATE`), el comparador
lo explica y solo ofrece "Usar original"/"Regenerar" -- nunca inventa una
comparación con una imagen que no existe.

## 7. Pruebas

`backend/tests/test_image_background.py`: `classify()`/`process()` contra
imágenes sintéticas generadas con Pillow (alfa real, fondo uniforme,
cuadrícula, complejo, bytes no decodificables), más 18 pruebas de API
(original intacto, derivado fuera de las carpetas de origen, reutilización
sin reprocesar, invalidación al cambiar el original, 404 hasta aprobar,
rechazo de `decision` desconocida, sin exposición de ruta, exige sesión de
administrador). `frontend/.../ImageBackgroundComparator.test.tsx`: 9 pruebas
de UI (estados, las 4 acciones, toggle de fondo).
