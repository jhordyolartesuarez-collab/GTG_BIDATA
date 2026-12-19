# Workspace de búsqueda masiva + edición (fase UX 2026-08-06)

## Problema confirmado por el usuario

1. Pegar Modelos/SKU en Buscar → resultados.
2. Abrir un producto encontrado, editarlo.
3. Volver (botón o gesto Atrás del navegador).
4. La búsqueda, la lista, la selección y el contexto desaparecían -- pantalla vacía.

## Diseño

`frontend/src/features/search/searchWorkspace.ts` -- módulo **fuera de React**, mismo patrón pub/sub que ya
usa el proyecto en `app/unsavedChanges.ts` y `api/authEvents.ts`, consumido con `useSyncExternalStore` (API
estándar de React para estado externo -- no hizo falta un Context/Provider nuevo en el árbol). Una única
fuente de verdad, compartida entre `SearchPage` y `ProductEditPage` sin duplicar estado.

### Qué conserva

`textoOriginal`, `tipo` de búsqueda, `resultados` (orden original, encontrados/no encontrados/duplicados/
ambiguos tal como los devuelve `POST /api/products/search-bulk`), `indiceSeleccionado`, `scrollY`,
`cambiosLocales` (Modelo → snapshot completo del formulario editado, sin auditar todavía) y `revisados`
(Modelos marcados manualmente).

### Dónde vive

En memoria del módulo (sobrevive a navegar entre rutas, porque no depende de qué componente esté montado) y
espejado en `sessionStorage` bajo la clave `bd_mejorada_search_workspace`, con `version: 1` -- si el esquema
no coincide al leer (versión distinta o JSON corrupto), se descarta sin intentar migrarlo a mano. Nunca usa
`localStorage`. Nunca guarda contraseñas, cookies ni `preview_id` de auditoría.

### Limpieza

- Al cerrar sesión (`AuthContext.logout`) y ante cualquier 401 inesperado (`onUnauthenticated`) -- nunca
  queda el workspace de un usuario a la vista del siguiente que inicie sesión en la misma pestaña.
- Al iniciar una búsqueda nueva con cambios locales pendientes: `clearForNewSearch()` pide confirmación
  (`window.confirm` nativo -- no se construyó un modal propio para esto) antes de descartarlos.

## Búsqueda masiva persistente

`SearchPage.tsx` (`BulkSearch`) ya no guarda los resultados en `useState` local de la mutación -- al tener
éxito, escribe en el workspace (`setSearchResults`) y **renderiza siempre desde el workspace**
(`workspace.resultados`), no desde `mutation.data`. Al salir de `/buscar` y volver (por Atrás del navegador o
por el botón "Volver a resultados" del editor), `SearchPage` se vuelve a montar pero el workspace no se
reinicia -- los resultados siguen ahí. La posición de scroll se guarda en cada evento `scroll` (passive) y se
restaura una sola vez al volver a haber resultados.

## Editor individual: navegación de contexto

`ProductEditPage.tsx` se dividió en un wrapper que resuelve `modelo` desde la URL y un componente interno
`ProductEditPageInner` **remontado por `key={modelo}`** -- Anterior/Siguiente navegan dentro de la misma ruta
(`/productos/editar?modelo=...`), y React Router no remonta la página solo porque cambia el query param; el
`key` fuerza ese remontaje para que el formulario de un producto nunca herede estado del anterior, sin
necesitar un `useEffect` que lo reinicie a mano (evita el error de lint `react-hooks/set-state-in-effect`).

- Si el Modelo abierto pertenece a los resultados de una búsqueda vigente en el workspace: barra "Producto N
  de M", Anterior/Siguiente (con Modelo/SKU del vecino en el `title`, deshabilitados en los extremos),
  "Volver a resultados", "Marcar como revisado".
- Si no (recarga directa, enlace externo, o el Modelo no viene de una búsqueda): la barra no aparece: solo
  "Volver a búsqueda general" (`/buscar`). El editor sigue funcionando igual en ambos casos.
- Al navegar a Anterior/Siguiente/Volver, los cambios sin auditar del producto actual se guardan en
  `cambiosLocales` (o se descartan si no hay ninguno) **antes** de navegar -- nunca se pierden en silencio.
  También se guardan al desmontar la página por completo (p. ej. un enlace del sidebar), vía una `ref`
  actualizada en un efecto sin dependencias (patrón "ref con el valor más reciente", ya que el cleanup de un
  efecto montado una sola vez ve variables congeladas del primer render).
- Al reabrir un producto ya editado antes en la misma búsqueda, el formulario recupera el snapshot guardado
  (`useState` con inicializador perezoso a partir de `workspace.cambiosLocales[modelo]`).

### Gesto Atrás del navegador

No requirió ninguna lógica adicional: como los resultados viven en el módulo `searchWorkspace` (no en el
estado local de `SearchPage`), simplemente volver a `/buscar` -- por cualquier vía, incluido el botón Atrás
del navegador -- vuelve a renderizar desde el mismo estado. No hay bucle de historial nuevo porque no se
agregó ninguna navegación programática extra al entrar a `/buscar`.

### Cambios acumulados de varios productos

`AccumulatedChangesPanel` en `SearchPage.tsx`: muestra encontrados/modificados/revisados/sin cambios, y un
botón "Auditar los N cambio(s) acumulados" que llama a `POST /api/audit/preview-edit` con
`filas: Object.values(cambiosLocales)` -- reutiliza `AuditPreviewPanel`, el mismo componente que ya usa el
editor individual. No hay guardado real: es la misma auditoría previa de siempre, en memoria, sin escribir el
Excel.

### Elegir qué se guarda al auditar (2026-12-19)

Decisión de Jhordy: la auditoría previa tiene una casilla por producto (`AuditSelectionPanel`), en Agregar productos,
Modo híbrido, Editar en grilla y los pendientes de Buscar. Antes un producto bloqueado impedía guardar a todo el lote.

- **Por producto, no por celda:** guardar un Campo sin su Valor dejaría fichas a medias.
- **Marcado de entrada:** lo que puede guardarse. Los bloqueados no se pueden marcar. Los bloqueados solo por Campo/Valor
  vienen sin marcar, se pueden marcar y siguen exigiendo REVISADO (`CommitPanel`).
- **El preview sigue siendo inmutable:** un subconjunto no se filtra al guardar. Se vuelve a auditar solo lo marcado y se
  guarda ese preview. Con todo marcado se usa la auditoría original, sin paso extra. El backend no cambió.
- **Lo no elegido no se pierde:** en Editar en grilla pasa a «Pendientes de auditar» (`saveLocalChanges`). En Buscar solo se
  descartan los borradores que entraron en el guardado.
- **El filtro de Modo híbrido** solo cambia lo que se ve, no lo que se guarda; la pantalla lo dice.
- **Pendiente:** `CreateFromZkPage` también admite varios modelos y sigue siendo todo o nada: tras un guardado parcial, su
  revalidación rechazaría los ya creados.

## Origen de navegación seguro

No se implementó un parámetro `returnTo` de URL arbitraria: el retorno a resultados navega siempre a la ruta
interna fija `/buscar` (`navigate('/buscar')`), nunca a una URL leída de query string. Esto cumple
"no aceptar una URL de retorno arbitraria externa" por construcción, sin necesitar una lista de rutas
permitidas ni validación adicional -- no hay superficie de open-redirect que cerrar porque nunca se acepta
una URL externa como destino.

## Qué NO se hizo (deliberado)

- No se creó una ruta `/buscar/resultados` separada -- `/buscar` ya es el workspace (los resultados se
  renderizan ahí mismo); duplicar la tabla en una ruta nueva habría sido una segunda fuente de verdad sin
  necesidad real.
- No se implementaron filtros/ordenamiento/columnas visibles sobre la tabla de resultados de búsqueda masiva
  -- esa tabla nunca tuvo esa funcionalidad y el problema reportado por el usuario era de **persistencia**,
  no de filtrado. Se puede agregar como mejora futura si se pide explícitamente.
- No se validó "con errores" por producto en el panel de cambios acumulados (requeriría llamar a auditoría
  previa por producto solo para listarlo) -- se cuenta "modificado" (hay snapshot en `cambiosLocales`) y
  "revisado" (marcado a mano), que es lo que se puede saber sin una llamada adicional al servidor.

## Pruebas

12 pruebas unitarias nuevas en `searchWorkspace.test.ts` (persistencia en `sessionStorage`, versión de
esquema, confirmación al iniciar búsqueda nueva, limpieza). Verificación manual en navegador real **no
ejecutada en esta sesión** (ver limitación en el reporte final) -- se recomienda una pasada de Playwright
(flujo 1 de la sección 20 del encargo) antes de dar la fase por cerrada del todo.
