# Acciones comunes de exportación/grilla en cada listado (fase 2026-08-29)

Exportar seleccionados, exportar todos los encontrados y "Editar resultados
en grilla" reutilizables desde cualquier listado de productos -- un solo
componente (`ProductResultActions`), no una copia por pantalla.

El backend de exportación (`POST /api/exports/products/xlsx`, límite 500, 3
hojas, HMAC, CI:CL protegidas) **ya existía** (fase 2026-08-25) y no se tocó:
esta fase es, sobre todo, de cableado del frontend a más listados.

---

## 1. `ProductResultActions`

`frontend/src/components/export/ProductResultActions.tsx`: envuelve
`ExportPanel` (sin cambios) y añade "Editar resultados en grilla ({N})".
Recibe `totalParaGrilla` (el conjunto completo, nunca una página parcial) y
`onEditarEnGrilla` (el llamador decide cómo construirlo). Por encima de 500
el botón se deshabilita con el motivo explícito -- nunca abre un recorte
silencioso, mismo criterio que el límite de exportación.

## 2. Dónde vive hoy

| Listado | Origen del conjunto | Cómo llega a la grilla |
|---|---|---|
| `ProductsListPage` (`/productos`, incluye pendientes/marca/familia/subfamilia/línea vía `?filtro=`/query params) | `listQuery` server-paginado (25/página) por `ProductFilters` | Se piden TODAS las filas que matchean el filtro (`page_size = total_items`, acotado a 500 por `ProductResultActions`), se convierten en Modelos, y se pasan por `productsApi.busquedaMasiva` -- el MISMO camino que un pegado manual, para no tener una segunda forma de poblar el workspace |
| `SearchPage` (`/buscar`, búsqueda masiva pegada) | `workspace.resultados`, ya completo (búsqueda masiva no pagina) | Directo: `workspace.resultados` ya tiene todo lo encontrado |

`SearchPage` no ofrece "Exportar todos los encontrados" (queda en `(0)`,
deshabilitado): una lista pegada no es un `ProductFilters` real, y
reconstruirla como tal exportaría potencialmente TODO el catálogo en vez de
solo lo pegado -- exactamente el defecto que el límite de 500 existe para
evitar. La vía real ahí es "Marcar los N encontrados" + "Exportar
seleccionados".

## 3. `EditGridPage` con `?origen=workspace`

`EditGridPage` (`/productos-grilla`) seguía teniendo su propio formulario de
pegado manual, desconectado del workspace de `/buscar`. Con
`?origen=workspace`, usa DIRECTAMENTE `workspace.resultados` (se oculta el
formulario de pegado, aparece "Editando N resultado(s) de tu búsqueda" +
"← Volver a resultados"). Sin el parámetro, se comporta exactamente igual que
antes -- ninguna grilla nueva, la misma `ProductExcelGrid` de siempre.

## 4. Selección en `SearchPage`

La tabla de búsqueda masiva no tenía casillas. Ahora cada fila encontrada
tiene una, conectada al MISMO `workspace.seleccion` que ya usaba
`ProductsListPage` (`alternarSeleccion`/`agregarASeleccion`/`limpiarSeleccion`)
-- sobrevive a abrir un producto y volver, sin estado nuevo.

## 5. Qué NO cambió

- El exportador XLSX, su firma HMAC, sus 3 hojas y el límite de 500 --
  intactos.
- `ProductExcelGrid` sigue siendo la única grilla; no se creó una segunda.
- Los filtros/orden de `ProductsListPage` siguen en la URL (nunca en el
  workspace) -- ver la nota de `searchWorkspace.ts` sobre por qué eso es a
  propósito.

## 6. Pruebas

`ProductResultActions.test.tsx` (4): botón ausente sin callback, conteo y
click, límite de 500, sin productos. `SearchPage.test.tsx` (+4): marcar
todos, marcar/desmarcar individual, navegación a la grilla, "todos los
encontrados" deshabilitado en búsqueda masiva.
