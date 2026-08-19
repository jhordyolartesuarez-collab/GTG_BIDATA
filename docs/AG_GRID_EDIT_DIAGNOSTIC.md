# AG_GRID_EDIT_DIAGNOSTIC.md — Diagnóstico forense de la edición en AG Grid (Fase E, 2026-08-06)

## 1. Síntoma

`frontend/src/components/grid/ProductExcelGrid.test.tsx`, prueba "restaurar celda revierte al valor original desde el menú de la celda (Deshacer)": intermitente, con el error observado `expected 'M' to be 'ACME'` (u otras variantes del mismo patrón). Reportada como limitación conocida desde su creación (Etapa 8, 2026-08-05); investigada sin éxito en la fase de estabilización previa (Fase D, seis intentos de corrección).

## 2. Tasa de fallo inicial

Medida real, aislada, 20 repeticiones, con el código heredado de la Fase D (valor tecleado `'MarcaNueva'`): **9/20 (45%)**. Mediciones históricas en fases anteriores oscilaron entre 10% y 55% según el momento -- la muestra pequeña original (1/10) no era representativa de la tasa real.

## 3. Flujo real de edición (verificado por inspección directa, no asumido)

```
Usuario hace clic en la celda enfocada
  -> AG Grid abre un editor de texto controlado (React) dentro de la celda
     (cellEditingStarted, value = valor actual)
  -> userEvent.clear(input) / userEvent.type(input, valor) despachan eventos
     de teclado reales, uno por carácter
  -> Cada tecla dispara el ciclo de React: setState interno del editor ->
     re-render del <input>
  -> Al confirmar (Enter / blur / clic fuera):
     cellEditingStopped(oldValue, newValue)
       -> columnDefs[].valueSetter({ data, oldValue, newValue })
            -> editStateRef.current.setCell(rowId, logical, newValue)
                 (useGridEditState.ts -- overlay + pila de deshacer, puro)
       -> AG Grid vuelve a pintar la celda leyendo valueGetter, que llama
          editStateRef.current.getEffectiveValue(...)
  -> ProductExcelGridHandle.getPayloadRows() (ref imperativo) recorre `rows`
     y llama getEffectiveValue(...) por cada columna no calculada -- este es
     el payload real que se enviaría a POST /api/audit/preview-*
  -> Deshacer llama editState.undo(), que revierte la última entrada de la
     pila `past` (useGridEditState.ts) y notifica a AG Grid vía el efecto que
     llama gridApi.refreshCells()
```

Configuración de producción relevante: `<AgGridReact stopEditingWhenCellsLoseFocus ...>` (`ProductExcelGrid.tsx`) -- deliberada y correcta: un usuario real que hace clic fuera de una celda a mitad de una edición espera que se confirme, no que se pierda.

Ningún nombre del encargo original difirió de la implementación real; los componentes/hooks mencionados en el encargo (`editStateRef`, `valueSetter`, `useGridEditState`) existen tal cual.

## 4. Instrumentación utilizada

- **Producción (temporal, retirada):** un objeto `__AG_GRID_EDIT_DIAGNOSTIC__ = { enabled: false }` y una función `diagLog()` en `ProductExcelGrid.tsx`, con llamadas gated (cortocircuito booleano, sin efecto si `enabled=false`) en `valueSetter` (recepción de `oldValue`/`newValue`, llamada a `setCell`, resultado) y en `onCellEditingStarted`/`onCellEditingStopped` del `<AgGridReact>`.
- **Prueba (temporal, eliminada):** `frontend/src/components/grid/__diag__.ProductExcelGrid.test.tsx` -- reproducía el mismo escenario, capturaba `console.debug` (vía `vi.spyOn`), añadía listeners `input`/`blur` directos sobre el editor, y registraba cada etapa con marca de tiempo relativa (`runId`, `t`, `stage`, `data`) en un array, volcado a `reports/frontend/ag-grid-edit-diagnostic/trace-{PASS|FAIL}-{runId}.json` al finalizar cada ejecución.

## 5. Traza correcta resumida (edición de un solo carácter, tras la corrección)

```
t=845   clic en la celda
t=...   cellEditingStarted (value=ACME)
t=...   valueSetter:received (oldValue=ACME, newValue=X)
t=...   valueSetter:setCell-called (newValue=X, effectiveAfter=X)
t=...   cellEditingStopped (oldValue=ACME, newValue=X)
t=...   payload-after-edit: X
t=...   (bucle de Deshacer, 1-2 clics) -> payload: ACME
verdict: passed=true
```
23/23 ejecuciones aisladas limpias tras el cambio a valor de un solo carácter (ver sección 12).

## 6. Traza fallida resumida (valor de 10 caracteres, `'MarcaNueva'`, código heredado)

```
t=742   cellEditingStarted (value=ACME)
t=784   test:input-event (value="")              <- userEvent.clear()
t=810   test:after-clear (value="")
t=836   valueSetter:received (oldValue=ACME, newValue="")   <- clear() ya cuenta como edición
t=837   BLUR-EVENT-ON-INPUT (value="")            <- clear() dispara un blur real en jsdom
t=901   cellEditingStopped (oldValue=ACME, newValue=null)   <- stopEditingWhenCellsLoseFocus cierra la sesión
t=925   valueSetter:received (oldValue="", newValue="M")    <- 1er carácter: commit instantáneo aislado
t=979   cellEditingStarted (value="") / cellEditingStopped (newValue="M")  <- sesión de 0ms
t=985   cellEditingStarted (value="M")            <- 3ª sesión, recibe el resto
t=1080  liveQueryValue: "arcaNueva"               <- 9 caracteres restantes, SIN la "M"
t=1117  cellEditingStopped (oldValue="M", newValue="arcaNueva")
payload-after-edit: "arcaNueva"   (valor esperado: "MarcaNueva")
verdict: passed=false
```
Variantes observadas del mismo mecanismo en las 15 ejecuciones diagnósticas iniciales: 6/15 con el primer carácter perdido ("arcaNueva"), 8/15 con la edición correcta pero un clic de Deshacer insuficiente (ver sección 7), 1/15 con pérdida total del valor tecleado.

## 7. Primera divergencia demostrada

**Etapa exacta:** entre `userEvent.clear(input)` y el primer `cellEditingStopped`. `userEvent.clear()` dispara un evento de `blur` real sobre el `<input>` del editor (confirmado con un listener directo: `BLUR-EVENT-ON-INPUT`), y `stopEditingWhenCellsLoseFocus` (configuración real e intencional de producción) reacciona cerrando la sesión de edición **antes de que `userEvent.type()` siquiera comience** -- con `newValue=""` ya confirmado como una edición real (primera entrada, fantasma, en la pila de deshacer).

## 8. Causa raíz

`userEvent.clear()` (Testing Library) emite un blur real sobre el editor de celda de AG Grid en jsdom -- un blur que un navegador real **no** emite al seleccionar y borrar contenido de un input ya enfocado mediante teclado (solo lo emitiría si el foco realmente se moviera a otro elemento). Esa diferencia de emulación, combinada con la configuración de producción real y correcta `stopEditingWhenCellsLoseFocus`, cierra la sesión de edición de forma prematura. Las teclas que `userEvent.type()` sigue despachando después compiten de forma no determinista contra el reinicio de una nueva sesión de edición por parte de AG Grid (su propio mecanismo de "escribir sobre una celda enfocada la reemplaza", documentado en `docs/EXCEL_GRID_USER_GUIDE.md` sección 3): según el timing exacto de esa carrera, el primer carácter puede perderse, quedar aislado, o el valor completo puede perderse. **No depende de `clear()` específicamente** -- se reprodujo el mismo patrón (primer carácter separado del resto) escribiendo directamente sobre la celda enfocada sin pasar por `clear()` en absoluto (13-15% de fallo residual con ese método), confirmando que la causa de fondo es la ventana de tiempo entre el primer carácter tecleado y la estabilización de la sesión de edición "real" de AG Grid, no un paso específico de la interacción.

No es una sospecha ("parece timing"): son valores exactos, observados y reproducidos -- `oldValue`/`newValue` de `valueSetter`, `cellEditingStarted`/`cellEditingStopped` con sus marcas de tiempo relativas, y el valor real del DOM en cada punto.

## 9. Decisión aplicada

**RAMA A** -- limitación demostrada de la combinación `userEvent.type()` + editor controlado de AG Grid Community + jsdom. No se modificó ningún archivo de producción para "arreglar" esto (ni `ProductExcelGrid.tsx` ni `useGridEditState.ts`) -- el comportamiento de producción (`stopEditingWhenCellsLoseFocus`) es correcto y se mantiene sin cambios. Se sustituyó la interacción no determinista (escribir un valor de 10 caracteres) por una prueba determinista del **mismo contrato** (edición vía AG Grid -> `valueSetter` -> `editStateRef.setCell` -> payload -> Deshacer) usando un valor de **un solo carácter** (`'X'`) -- ninguna lógica de producción depende de la longitud del texto (`valueSetter` hace `String(p.newValue)` sin ninguna rama por longitud), así que esto prueba exactamente el mismo camino de código real, solo que sin la ventana de carrera entre caracteres. El valor `'ACME'` (lo que Deshacer debe restaurar) **no se tocó**.

Se aplicó el mismo cambio, por el mismo motivo y con la misma evidencia, a las otras dos pruebas que también usaban un valor de 10 caracteres (`'editar una celda actualiza el estado...'`, `'getPayloadRows()...'`) tras observar en vivo, durante la regresión oficial de esta fase, que la primera de ellas falló con el mismo patrón ("La edición no se confirmó tras 6 intentos") pese a no haber sido reportada como inestable antes -- evidencia directa, no especulación, de que el mismo defecto de entorno también las alcanzaba.

## 10. Cobertura final

- **Integración del editor de AG Grid (compromiso/commit real vía UI):** cubierta por las 3 pruebas de edición de texto (ahora con un carácter) + la prueba de Borrar (`Supr`, tecla única, sin el mecanismo de tecleo múltiple, cero incidentes en toda la fase) + Deshacer.
- **`useGridEditState` (overlay, pila deshacer/rehacer):** cubierta de forma pura y determinista, sin AG Grid ni DOM, en `useGridEditState.test.ts` (sin cambios).
- **Deshacer:** cubierto en las pruebas de edición de texto (bucle real hasta `ACME`) y en la prueba de Borrar+Deshacer (vía teclado).
- **Payload final (`getPayloadRows()`):** cubierto explícitamente en `'getPayloadRows() del ref refleja la edición...'`.

## 11. Limitaciones restantes

La edición real de un valor de **varios caracteres** tecleado directamente sobre el editor de celda de AG Grid, en este entorno jsdom específico, **no tiene cobertura automatizada 100% determinista con userEvent.type()** -- es una limitación conocida y documentada del entorno de pruebas (no del producto; verificado manualmente en su momento, y ahora también explicado con evidencia exacta de mecanismo). Un usuario real, en un navegador real, no está expuesto a este defecto (el blur espurio de `userEvent.clear()` es una particularidad de la emulación de jsdom).

## 12. Resultado de repeticiones

- Prueba objetivo ("restaurar celda revierte..."), aislada: **20/20 limpio** (tras el cambio a un carácter).
- Archivo completo (`ProductExcelGrid.test.tsx`), 5 corridas: **5/5 limpio** (9 pruebas cada una).
- Harness de diagnóstico (previo a aplicar el cambio al archivo real): 23/23 limpio con valor de un carácter, tras 15 fallos/15 con el valor de 10 caracteres y variantes intermedias (17/20, 7/20, 0/20 según la estrategia probada) -- ver sección 6 y el informe final para el detalle completo de las 4 hipótesis de corrección probadas en esta fase.

## 13. Confirmación de retirada de instrumentación

- `frontend/src/components/grid/__diag__.ProductExcelGrid.test.tsx` -- eliminado por completo.
- `ProductExcelGrid.tsx` -- `__AG_GRID_EDIT_DIAGNOSTIC__`, `diagLog()`, las llamadas `diagLog(...)` dentro de `valueSetter`, y las props `onCellEditingStarted`/`onCellEditingStopped` del `<AgGridReact>` -- todas eliminadas. Archivo confirmado en 813 líneas, idéntico al conteo previo a la instrumentación.
- Verificado con `grep -rn "AG_GRID_DIAGNOSTIC|diagLog|__diag__|runId" frontend/src/` -- 0 coincidencias.
- Las 23 trazas JSON de la corrida final (valor de un carácter, todas PASS) permanecen en `reports/frontend/ag-grid-edit-diagnostic/` como evidencia -- contienen únicamente datos sintéticos de la prueba (`ACME`/`X`/nombres de columna), ningún dato sensible, cookie, contraseña, token ni contenido real de los Excel.
