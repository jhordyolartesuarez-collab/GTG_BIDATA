# Capa de revisión de errores Campo/Valor en la ficha propuesta (fase UX 2026-08-06)

## Problema confirmado por el usuario

`PreviewReviewOverlay` mostraba "Especificaciones incompletas (N)" pero no señalaba, dentro del documento
reproducido, cuál de las 31 parejas Campo/Valor era la afectada.

## Diseño

Dos piezas separadas, como ya exigía la arquitectura previa (Etapa 9): el documento comercial
(`TechnicalSheetDocument`/`TechnicalSpecificationList`) y la capa de revisión (`PreviewReviewOverlay`).
Ninguna de las dos se fusiona.

### Dentro del documento (marcado, apagable, nunca permanente)

`TechnicalSpecificationList` (`frontend/src/components/technical-sheet/TechnicalSpecificationList.tsx`)
recibe ahora `issues`, `revisionActiva` y `highlightNumero`, todos opcionales y `false`/`undefined` por
defecto -- **con la capa apagada, el componente es exactamente el de antes**: solo parejas completas,
mismo HTML, mismas clases. Con `revisionActiva=true` (encendida por defecto al abrir la vista previa):

- Se muestran también las parejas incompletas, **en su posición original** (Campo1..Campo31, sin compactar).
- Cada fila con error recibe una clase (`ts-espec-row--issue-blocking` / `--issue-warning`) definida en un
  archivo **separado**, `ReviewLayer.css` -- `TechnicalSheetDocument.css` (el que reproduce el PDF comercial)
  no se tocó ni una línea.
- Un icono con `role="img"` y `aria-label` explícito (nunca solo color) indica el tipo de error:
  "Error de revisión: falta el Valor de esta pareja" / "...falta el Campo..." / advertencia de hueco
  intermedio.
- Si Campo tiene contenido y Valor no, se muestra la etiqueta real y el área de valor vacía marcada -- nunca
  se escribe `"[FALTA VALOR]"` ni ningún texto inventado.
- Si ninguna pareja está completa, se envuelve el bloque ESPECIFICACIONES completo en
  `.ts-espec-block--all-missing` (contorno de aviso), además de las filas individuales si hay alguna pareja
  parcial.
- Cada fila tiene `id="ts-espec-row-{numero}"` para poder desplazarse a ella y resaltarla temporalmente
  (`ts-espec-row--flash`, con fallback estático si `prefers-reduced-motion: reduce`).

Toggle "Mostrar revisión en la ficha" en `PreviewReviewOverlay` (checkbox, apagable en cualquier momento);
al apagarlo, `TechnicalSpecificationList` vuelve a su render de solo-completas, pixel-idéntico al original.

### Panel de errores (`PreviewReviewOverlay`)

Cada error bloqueante o advertencia ahora muestra: número de pareja, Campo{n}/Valor{n}, tipo de error en
texto, **etiqueta actual** y **valor actual** reales (nunca inventados -- vienen de
`CampoValorIssue.campoActual`/`.valorActual`, agregados en `evaluateEspecificacionesIssues`,
`frontend/src/utils/technicalSheetMapping.ts`), severidad (error/advertencia) y si es bloqueante. Botón
"Ir al campo" en cada fila.

### ACTUAL vs. PROPUESTA -- nunca mezclados

`especificacionesIssues` se recalcula en `TechnicalSheetPreview` a partir de `data`, que ya cambia según la
vista seleccionada (`vistaEfectiva === 'PROPUESTA' ? producto.propuesta : producto.actual`). No existe
ningún estado compartido entre vistas: cambiar de ACTUAL a PROPUESTA recalcula los issues desde cero sobre
los datos de esa vista. Verificado por
`'ACTUAL y PROPUESTA no mezclan errores: el error de una vista no aparece en la otra'` en
`TechnicalSheetPreview.test.tsx`.

### "Ir al campo"

`TechnicalSheetPreview` activa `revisionActiva` (si estaba apagada), guarda el número pendiente, y en un
`useEffect` posterior al commit del DOM hace `scrollIntoView({behavior:'smooth', block:'center'})` sobre
`#ts-espec-row-{numero}` y aplica el resaltado temporal (1.6s). El mismo callback sigue invocando
`onFocusField(productoId, numero)`, ya usado por los 4 llamadores existentes
(`ProductEditPage`, `ProductExcelGrid` vía `EditGridPage`, `AddProductsPage`, `HybridPage`) para enfocar el
campo real del formulario/celda de grilla -- ese contrato no cambió, solo se volvió el botón siempre visible
(antes solo aparecía si el llamador pasaba `onFocusField`).

## Qué NO se hizo (deliberado)

- No se tocó la plantilla comercial (`TechnicalSheetDocument.css`) -- confirmado por inspección (0 líneas
  modificadas en ese archivo).
- No se agregó "Cogito, ergo sum" ni ningún elemento de identidad de BD_MEJORADA dentro de `.ts-sheet`.
- No se implementó un ProductExcelGrid nuevo para "enfocar la celda exacta" -- ya existía desde Etapa 8/9 vía
  el mismo `onFocusField`, sin cambios necesarios.

## Pruebas

7 pruebas nuevas en `TechnicalSheetPreview.test.tsx` (Campo sin Valor, Valor sin Campo, ACTUAL/PROPUESTA no
mezclados, toggle, scroll+resaltado, detalle del panel, bloque completo sin especificaciones) + 3 pruebas
existentes actualizadas en `technicalSheetMapping.test.ts` (nuevos campos `campoActual`/`valorActual`). 33/33
en verde.
