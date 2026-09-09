# Interacciones avanzadas de la grilla (fase 2026-08-25)

Complementa [EXCEL_GRID_USER_GUIDE.md](EXCEL_GRID_USER_GUIDE.md), que sigue
describiendo la grilla del día a día. Aquí solo lo que esta fase añadió y —
más importante— **lo que no hizo falta escribir porque AG Grid Community ya lo
trae**.

Todo esto sigue siendo **AG Grid Community**. No se instaló Enterprise, no se
activó ningún trial y no se usa ninguna función de pago, ni directa ni
indirectamente.

---

## 1. Lo que ya existía y no se tocó

La auditoría previa a esta fase encontró que la mayor parte del «Nivel 2» ya
estaba construida desde 2026-08-05: selección rectangular con Shift+flechas y
arrastre, `Ctrl+C`/`Ctrl+V` de rangos en TSV, borrado con `Supr`/`Retroceso`
marcando **BORRADO**, `Ctrl+Z`/`Ctrl+Y`, columnas fijables/ocultables/
redimensionables con preferencias en `localStorage`, y columnas calculadas no
editables.

Reconstruir cualquiera de esas piezas habría sido trabajo sin cambio para el
usuario. No se hizo.

## 2. Teclas que NO se implementaron, a propósito

`F2`, `Home`, `End`, `Ctrl+Home`, `Ctrl+End`, `Re Pág`, `Av Pág`, `Tab`,
`Mayús+Tab`, `Enter` y las flechas son **navegación nativa de AG Grid
Community**. Escribir manejadores propios para ellas habría añadido código
para sustituir código que ya funciona, con el riesgo extra de pelearse con el
manejador nativo.

Se verifican en Playwright (navegador real) y no en Vitest: la propia suite de
la grilla ya documenta que AG Grid necesita el ciclo completo de eventos de
teclado reales, y en jsdom esas comprobaciones son inestables. Una prueba
inestable sobre una función nativa no demuestra nada útil.

## 3. `Ctrl+A` — alcance explícito

| Pulsación | Qué hace |
|---|---|
| 1ª | Selecciona **todas las filas mostradas × todas las columnas visibles** |
| 2ª | **No amplía la selección.** Muestra un aviso con cuántas filas oculta el filtro y cuántas columnas están ocultas |

La segunda pulsación no extiende el alcance a lo oculto **por diseño**:
seleccionar filas que un filtro esconde permitiría borrarlas sin verlas. Para
incluirlas hay que quitar el filtro, y el aviso lo dice con el número exacto.

Cuando no hay nada oculto, el aviso lo confirma («No hay nada oculto»), para
que el usuario no se quede con la duda de si le falta algo.

> **Defecto encontrado al probarlo.** La primera versión reseteaba el contador
> de pulsaciones en cualquier `keydown` distinto, y `Ctrl` emite el suyo
> **antes** que el de la letra: la segunda pulsación nunca se detectaba. Los
> modificadores (`Control`, `Shift`, `Alt`, `Meta`) ya no cuentan como «otra
> tecla». Es un fallo que solo aparece en un navegador o en una prueba de
> integración, nunca leyendo el código.

## 4. `Escape`

Cancela la **selección** y cierra el aviso de alcance.

Si hay una celda en edición, `Escape` **no se intercepta**: AG Grid ya lo usa
para cancelar la edición, y robárselo dejaría al editor sin salida.

## 5. Indicador de rango

Debajo de la barra: `Selección: 12 fila(s) × 3 columna(s) (36 celda(s)) ·
Escape para cancelar`. Con `aria-live="polite"`, así que un lector de pantalla
anuncia el tamaño al cambiar — la selección no depende solo del resaltado azul.

## 6. Clic en el encabezado = seleccionar la columna

`columnHeaderClicked` es un **evento público de AG Grid Community**: no hizo
falta un `headerComponent` propio ni nada de Enterprise.

Selecciona la columna entera dentro de las filas mostradas. Las columnas
calculadas también pueden seleccionarse —para copiarlas— pero la edición y el
borrado las siguen ignorando, igual que siempre.

## 7. «Aplicar valor a selección»

Copia el valor de la celda **superior izquierda** del rango al resto de la
selección, en **una sola operación de deshacer**.

No es una fórmula, ni un relleno de series, ni el controlador de relleno de
Excel: es literalmente «pon este valor en estas celdas». La grilla sigue sin
tener motor de cálculo, por diseño (Nivel 2, no Nivel 3).

Respeta las mismas reglas que el borrado:

- las columnas **calculadas** (`Nº ORDEN`, `AVANCE`, `VIGENTE`, `FT. WEB`) se
  saltan siempre;
- **Modelo** y **SKU** se saltan si el valor a aplicar está vacío, y se avisa
  cuáles quedaron fuera.

## 8. Restaurar celda y restaurar fila

`restoreCell` y `restoreRow` **ya existían** en `useGridEditState` desde la
fase de la grilla; lo único que faltaba era la interfaz. Dos botones:

- **Restaurar celda** — devuelve la celda **enfocada** a su valor original.
- **Restaurar fila** — devuelve todas las celdas modificadas de esa fila.

Ambos se habilitan solo cuando hay algo que restaurar de verdad, y ambos son
deshacibles como cualquier otro cambio.

Detalle de comportamiento: `Enter` confirma la edición y baja a la fila
siguiente, así que «Restaurar celda» actúa sobre donde esté el cursor **en ese
momento**, no sobre lo último editado. Es lo correcto (restaurar lo que estás
mirando), pero conviene saberlo.

## 9. Lo que sigue sin existir

- **Relleno de series / controlador de arrastre** (el cuadradito de Excel que
  continúa 1, 2, 3…). Requiere inferir intención; no se pidió.
- **Selección múltiple no contigua** (`Ctrl+clic` sobre rangos sueltos). El
  modelo de rango es un único rectángulo; varios rangos son un cambio de
  estructura, no un añadido.
- **Fórmulas**, hojas múltiples y gráficos. Por diseño.
- **Ordenar por columna desde el encabezado.** El clic en el encabezado se usa
  ahora para seleccionar la columna; si más adelante se quiere ordenar, habrá
  que decidir el gesto (p. ej. un control aparte) en vez de repartir el mismo
  clic entre dos acciones.

## 10. Pruebas

**`useRangeSelection.test.ts` (12, nuevas):** seleccionar todo respetando las
filas mostradas y no el total cargado, seleccionar columna y fila, cancelar,
extender con teclado sin salirse de los límites, `isInRange`.

**`ProductExcelGrid.test.tsx` (6 nuevas, 16 en total):** `Ctrl+A` y su
indicador, la segunda pulsación explicando el alcance, `Escape`, clic en
encabezado, habilitación de «Aplicar valor a selección», y restaurar celda
devolviendo el valor original.

Suite de la grilla: **48 aprobadas**. Suite Vitest completa: **349 aprobadas**.
`tsc --noEmit` limpio; `lint` 0 errores.
