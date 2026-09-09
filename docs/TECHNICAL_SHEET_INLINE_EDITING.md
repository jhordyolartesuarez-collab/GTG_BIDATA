# Edición directa desde la ficha técnica (fase 2026-08-29)

"Editar en ficha": un modo explícito, apagado por defecto, que permite
modificar la **PROPUESTA** directamente sobre la representación visual de la
ficha, en vez de solo mirarla. **ACTUAL sigue siendo estrictamente de solo
lectura** en todo momento.

Nada de esto crea un estado nuevo: la ficha escribe en la MISMA fuente que ya
usan el editor, la grilla y la auditoría.

---

## 1. Fuente única de verdad -- sin store nuevo

`TechnicalSheetDocument`/`TechnicalSheetPreview` son componentes de
presentación puros: nunca deciden qué es editable ni dónde vive el estado.
Reciben `editable`, `original` (siempre ACTUAL, nunca se edita) y tres
callbacks -- `onEditField`, `onRestoreField`, `onRestoreFields` -- que el
LLAMADOR conecta a su propio estado:

| Página | Estado real | `edicion` de la ficha se conecta a |
|---|---|---|
| `EditGridPage` / `HybridPage` | `useGridEditState` dentro de `ProductExcelGrid` | `gridRef.current.setCell/restoreCell/restoreCells/undo/redo` (expuestos en `ProductExcelGridHandle`) |
| `ProductEditPage` | `form`/`setForm` (igual que el formulario lateral) | `setFieldFromFicha`/`resetField`/`resetFields` (mismo `setField` que ya usa el formulario) |

Como la ficha escribe en el mismo overlay/`form` que el editor y la grilla,
una edición hecha desde la ficha se refleja de inmediato en editor, grilla,
PROPUESTA, errores y auditoría **por construcción** -- no hay un paso de
sincronización que pueda desalinearse.

En `EditGridPage`/`HybridPage`, `previewProductos` NO es un snapshot: se
reconstruye en cada `onChangeSummary` (que ya dispara la grilla en cada
edición, venga de la grilla o de la ficha) y al abrir la ficha. Se hace en
manejadores de evento, nunca en un efecto ni durante el render, porque
`gridRef.current` es un handle imperativo (reglas `react-hooks/refs` /
`react-hooks/set-state-in-effect` del linter de este repo).

## 2. Reglas de edición

1. Solo PROPUESTA es editable. Activar el modo estando en ACTUAL fuerza la
   vista a PROPUESTA (`TechnicalSheetPreview::handleToggleModoEdicion`).
2. Apagado por defecto (`modoEdicion` arranca en `false`).
3. Cada campo editable es un `InlineEditableField`: input/textarea con borde
   discontinuo sutil (`EditLayer.css`, archivo SEPARADO de
   `TechnicalSheetDocument.css` -- el documento reproducido nunca cambia de
   aspecto por esto, igual que `ReviewLayer.css`). Comete el valor en
   blur/Enter, no por cada tecla -- la misma granularidad que una celda de
   AG Grid (que tampoco comete por tecla), así cada edición es UNA entrada de
   deshacer.
4. Campo modificado: borde sólido + botón "↺" para restaurar ESE campo a su
   valor ACTUAL. Sección modificada (Especificaciones/Características):
   botón "Restaurar sección" que llama `onRestoreFields` con todos los
   nombres lógicos de esa sección.
5. Deshacer/rehacer: botones en `PreviewToolbar`, solo visibles con el modo
   activo. En páginas con grilla son GLOBALES (misma pila que los botones
   Deshacer/Rehacer de la propia grilla); en `ProductEditPage` son propios de
   la ficha, con la misma granularidad (una entrada por campo comprometido).
6. Cerrar con un campo enfocado sin comprometer (p. ej. Escape a mitad de
   escribir) fuerza el `blur()` antes de cerrar -- nunca se pierde en
   silencio.

## 3. Campos editables

Aplicación, Recomendaciones, Observaciones, las 31 parejas Campo/Valor,
Características (Carac1-6/Valor1-5), Marca, Modelo, SKU y Descripción --
exactamente lo que `backend/app/utils/editable_columns.py` ya permite en el
editor normal, ni un campo más. **Nunca editables desde la ficha**: CI
(Nº ORDEN), CJ (AVANCE), CK (VIGENTE), CL (FT. WEB) -- no se les añade
ningún control.

En modo edición, `TechnicalSpecificationList` muestra las 31 parejas SIEMPRE
(incluidas las vacías, para poder rellenarlas) en vez del filtrado normal de
solo-completas -- se revierte al documento pixel-idéntico de siempre en
cuanto el modo se apaga.

## 4. Errores en tiempo real

`especificacionesIssues` ya se recalcula vía `useMemo` sobre `data`
(`evaluateEspecificacionesIssues`). Como un campo comprometido cambia
`producto.propuesta` (objeto nuevo), el memo se recalcula automáticamente en
cuanto el usuario sale del campo -- sin código nuevo para esto. La capa de
revisión (`revisionActiva`, iconos, "Ir al campo") sigue siendo la misma de
la fase 2026-08-06, ahora conviviendo con los controles editables.

## 5. Qué NO cambia

- El documento reproducido (`TechnicalSheetDocument.css`) es
  pixel-idéntico cuando `editable` es `false` -- ningún test de fidelidad
  visual existente se ve afectado.
- El pipeline de guardado (`preview-edit/add/hybrid` → `/api/save/...`) no se
  toca: la ficha nunca guarda nada por sí sola, solo alimenta el mismo
  estado que ya alimentaba "Generar auditoría previa".
- "Advertir antes de abandonar con cambios locales" ya existía
  (`reportUnsavedChanges`, conectado en `ProductEditPage`/`ProductExcelGrid`)
  y sigue cubriendo los cambios hechos desde la ficha porque son el MISMO
  estado.

## 6. Pruebas

`TechnicalSheetPreview.test.tsx` (`describe('TechnicalSheetPreview — Editar
en ficha')`): botón ausente sin `edicion`, apagado por defecto, forzar
PROPUESTA al activar, commit en blur (nunca por tecla), deshacer/rehacer,
restaurar campo, cambios pendientes, ACTUAL nunca editable con el modo
activo. `useGridEditState.test.ts` cubre `restoreCells`.
