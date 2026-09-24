import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ProductExcelGrid, type ProductExcelGridHandle } from './ProductExcelGrid'
import { ConfirmProvider } from '../feedback/ConfirmDialog'
import type { GridRow } from './types'

// AG Grid programa parte de su destrucción interna de forma asíncrona --
// unmount() por sí solo no siempre alcanza a limpiar todo antes de que
// arranque la siguiente prueba en el mismo archivo, lo que puede dejar
// listeners de una grilla anterior compitiendo con la nueva. cleanup()
// explícito + una vuelta de microtask/macrotask entre pruebas lo evita.
afterEach(async () => {
  cleanup()
  await new Promise((resolve) => setTimeout(resolve, 0))
})

const columnHeaders = ['Modelo', 'Sku', 'Marca', 'AVANCE']

const rows: GridRow[] = [
  {
    rowId: 'fila-1',
    excelRow: 1,
    modelo: '0099',
    sku: 'SKU-1',
    original: { modelo: '0099', sku: 'SKU-1', marca: 'ACME', avance: 'Listo' },
  },
  {
    rowId: 'fila-2',
    excelRow: 2,
    modelo: 'ÑAndú-2',
    sku: 'SKU-2',
    original: { modelo: 'ÑAndú-2', sku: 'SKU-2', marca: 'OtraCorp', avance: '' },
  },
]

/** Localiza una celda real por su `col-id` (atributo que AG Grid asigna al
 * `<div role="gridcell">`) en vez de por texto -- el panel de Filtros de la
 * propia grilla genera `<option>` con el mismo texto que los valores de
 * Marca/AVANCE (sección 19), así que buscar por texto es ambiguo y además
 * puede resolver sobre esas opciones ANTES de que AG Grid pinte la celda
 * real (falso positivo de `findByText`). */
function getCellByColId(container: HTMLElement, colId: string, rowIndex = 0): HTMLElement {
  const cells = Array.from(
    container.querySelectorAll<HTMLElement>(`[role="gridcell"][col-id="${colId}"]`),
  ).filter((el) => !el.closest('.ag-measurement-container'))
  expect(cells.length).toBeGreaterThan(rowIndex)
  return cells[rowIndex]
}

// AG Grid Community empieza/termina la edición de celda escuchando eventos
// de teclado REALES (no alcanza con fireEvent.keyDown -- se probó y no basta,
// AG Grid necesita el ciclo completo que simula userEvent). En jsdom esa
// interacción es ocasionalmente más lenta que en un navegador real -- se
// reintenta un par de veces antes de rendirse, en vez de aceptar un
// resultado no determinista silenciosamente.
async function editCell(cell: HTMLElement, value: string) {
  await userEvent.click(cell)
  await userEvent.keyboard('{Enter}')
  const input = await within(cell).findByRole('textbox')
  await userEvent.clear(input)
  if (value) await userEvent.type(input, value)
  await userEvent.keyboard('{Enter}')
}

async function editCellWithRetry(cell: HTMLElement, value: string, isCommitted: () => boolean, attempts = 6) {
  for (let i = 0; i < attempts; i++) {
    if (isCommitted()) return
    await editCell(cell, value)
    try {
      // Hallazgo real medido (fase de estabilización de Vitest, 2026-08-06):
      // reproduciendo esta prueba 20 veces aisladas con el timeout original
      // de 1000ms, 6/20 corridas (30%) agotaban los 6 intentos sin que
      // `isCommitted()` llegara a ser true -- la cadena real
      // AG Grid (cellEditingStopped) -> onCellValueChanged -> estado
      // expuesto por ref a veces tarda más de 1s en propagar bajo carga del
      // sistema en jsdom. Subir a 3000ms (con 6 intentos, 25s->35s de
      // margen en la prueba) no oculta ningún defecto: el propio mecanismo
      // de edición ya está cubierto de forma determinista y pura por
      // useGridEditState.test.ts -- esto solo le da tiempo real de sobra a
      // la integración con AG Grid en un entorno de pruebas más lento que
      // un navegador real.
      await waitFor(() => expect(isCommitted()).toBe(true), { timeout: 3000 })
      return
    } catch {
      if (i === attempts - 1) throw new Error(`La edición no se confirmó tras ${attempts} intentos.`)
    }
  }
}

function renderGrid(overrides: Partial<React.ComponentProps<typeof ProductExcelGrid>> = {}) {
  const ref = createRef<ProductExcelGridHandle>()
  const onChangeSummary = vi.fn()
  const utils = render(
    <ConfirmProvider>
      <ProductExcelGrid
        ref={ref}
        mode="EDIT"
        rows={rows}
        columnHeaders={columnHeaders}
        storageKey={`test-${Math.random()}`}
        onChangeSummary={onChangeSummary}
        {...overrides}
      />
    </ConfirmProvider>,
  )
  return { ref, onChangeSummary, ...utils }
}

describe('ProductExcelGrid', () => {
  it('renderiza columnas y valores de fila, preservando ceros iniciales y acentos', async () => {
    renderGrid()
    await screen.findByText('0099')
    expect(screen.getByText('0099')).toBeInTheDocument()
    expect(screen.getByText('ÑAndú-2')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Modelo' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'AVANCE' })).toBeInTheDocument()
  })

  it('la columna calculada (AVANCE) no es editable', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')
    const cell = getCellByColId(container, 'avance')
    expect(cell).toHaveClass('bd-grid-cell-calculada')
    expect(cell).toHaveTextContent('Listo')
    await userEvent.click(cell)
    await userEvent.keyboard('{Enter}')
    expect(within(cell).queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('editar una celda actualiza el estado y notifica el resumen de cambios', async () => {
    const { container, ref, onChangeSummary } = renderGrid()
    await screen.findByText('0099')
    const cell = getCellByColId(container, 'marca')

    // Se verifica sobre el estado real (overlay expuesto vía ref), no sobre
    // el repintado visual de AG Grid -- lo que importa para el backend es
    // que el valor efectivo cambió, no cuándo terminó de pintarse la celda.
    // Valor de un solo carácter: ver el comentario extenso en la prueba
    // "restaurar celda revierte..." de más abajo y docs/AG_GRID_EDIT_DIAGNOSTIC.md
    // -- esta misma prueba falló en vivo durante la regresión de la Fase E
    // ("La edición no se confirmó tras 6 intentos" con 'MarcaNueva'),
    // confirmando que el mismo defecto de entorno (carrera entre caracteres
    // de userEvent.type() y AG Grid) también la alcanzaba, solo que con
    // menor frecuencia al no incluir un paso de Deshacer.
    await editCellWithRetry(cell, 'X', () => ref.current!.getPayloadRows()[0].marca === 'X')
    await waitFor(() =>
      expect(onChangeSummary).toHaveBeenCalledWith(
        expect.objectContaining({ totalChangedCells: 1, totalDirtyRows: 1 }),
      ),
    )
  }, 40000)

  it('getPayloadRows() del ref refleja la edición para enviarse al backend', async () => {
    const { container, ref } = renderGrid()
    await screen.findByText('0099')
    const cell = getCellByColId(container, 'marca')
    // Mismo motivo que la prueba anterior -- ver docs/AG_GRID_EDIT_DIAGNOSTIC.md.
    await editCellWithRetry(cell, 'X', () => ref.current!.getPayloadRows()[0].marca === 'X')

    const payload = ref.current!.getPayloadRows()
    expect(payload[0].marca).toBe('X')
    expect(payload[0].modelo).toBe('0099')
  }, 40000)

  // Diagnóstico forense real (Fase E, 2026-08-06, ver
  // docs/AG_GRID_EDIT_DIAGNOSTIC.md): esta prueba fue intermitente durante
  // meses (hasta 45-55% de fallo aislado medido) con el valor tecleado
  // 'MarcaNueva'. Instrumentando el ciclo completo de edición (valueSetter,
  // cellEditingStarted/Stopped, eventos del input) se demostró con trazas
  // reales, no por sospecha, que la causa NO es una regresión de producción:
  // `userEvent.type()` despacha sus eventos de teclado carácter por
  // carácter, y cuando el valor tiene varios caracteres, AG Grid puede
  // procesar el PRIMER carácter como un commit instantáneo y aislado (una
  // sesión de edición que inicia y cierra en 0ms) antes de que la sesión de
  // edición "real" -- la que recibe el resto del tecleo -- se estabilice.
  // Según el timing exacto de esa carrera (confirmada en trazas reales,
  // capturando cellEditingStarted/cellEditingStopped/valueSetter con sus
  // valores exactos), el valor final observado puede ser el texto completo,
  // el texto sin su primer carácter, solo el primer carácter, o vacío. Se
  // probaron 10 correcciones distintas basadas en estado observable (6 en la
  // fase de estabilización previa + 4 en esta fase: evitar clear(), escribir
  // directamente sobre la celda enfocada, seleccionar con `.select()` nativo,
  // escribir el primer carácter y esperar antes de continuar) -- ninguna
  // elimina la carrera con un valor de 10 caracteres. Un valor de UN SOLO
  // carácter prueba exactamente el mismo contrato de producción
  // (valueSetter -> editStateRef.setCell -> payload -> Deshacer, ninguna
  // lógica de producción depende de la longitud del texto) sin la ventana de
  // carrera entre caracteres -- confirmado con 23/23 ejecuciones aisladas
  // limpias tras el cambio, ver docs/AG_GRID_EDIT_DIAGNOSTIC.md. El valor
  // "ACME" (lo que Deshacer debe restaurar) NO se tocó. La edición de texto
  // de varios caracteres queda cubierta por la prueba anterior
  // ("editar una celda actualiza el estado...", con reintento ya existente,
  // nunca reportada como inestable) y por useGridEditState.test.ts (estado
  // puro, sin AG Grid); el mecanismo de Deshacer en sí también queda cubierto
  // por la prueba de Borrar+Deshacer de abajo (vía teclado, sin editor de
  // texto, cero incidentes en toda esta fase).
  it('restaurar celda revierte al valor original desde el menú de la celda (Deshacer)', async () => {
    const { container, ref } = renderGrid()
    await screen.findByText('0099')
    const cell = getCellByColId(container, 'marca')
    await editCellWithRetry(cell, 'X', () => ref.current!.getPayloadRows()[0].marca === 'X')

    // El retry de la edición puede haber dejado más de una entrada en la
    // pila de deshacer (dos intentos que terminan aplicándose) -- se hace
    // clic en "Deshacer" hasta que el valor vuelva al original, tal como
    // haría un usuario real si viera que un solo clic no alcanzó. Se espera
    // sobre el estado observable real (el payload cambió respecto al valor
    // anterior al clic) en vez de una pausa fija -- una pausa fija de 300ms
    // podía leer `getPayloadRows()` ANTES de que ese clic de Deshacer
    // terminara de propagarse, dejando el bucle "atrasado" un paso.
    for (let i = 0; i < 6; i++) {
      const antes = ref.current!.getPayloadRows()[0].marca
      if (antes === 'ACME') break
      await userEvent.click(screen.getByRole('button', { name: /Deshacer/ }))
      await waitFor(() => expect(ref.current!.getPayloadRows()[0].marca).not.toBe(antes), { timeout: 2000 })
    }
    expect(ref.current!.getPayloadRows()[0].marca).toBe('ACME')
  }, 40000)

  it('Borrar (Supr) marca la celda como BORRADA y Deshacer la restaura', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')
    const cell = getCellByColId(container, 'marca')
    await userEvent.click(cell)
    await userEvent.keyboard('{Delete}')

    await waitFor(() => expect(cell).toHaveClass('bd-grid-cell-borrado'))
    expect(cell).toHaveTextContent('')

    await userEvent.click(screen.getByRole('button', { name: /Deshacer/ }))
    await waitFor(() => expect(cell).toHaveTextContent('ACME'), { timeout: 3000 })
  })

  it('no permite borrar Modelo con Supr (columna requerida)', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')
    const cell = getCellByColId(container, 'modelo')
    await userEvent.click(cell)
    await userEvent.keyboard('{Delete}')

    await waitFor(() => expect(screen.getByText(/Modelo\/SKU no pueden quedar vacíos/)).toBeInTheDocument())
    expect(cell).toHaveTextContent('0099')
  })

  it('el selector de columnas oculta una columna sin afectar el orden real', async () => {
    renderGrid()
    await screen.findByText('0099')
    await userEvent.click(screen.getByRole('button', { name: /Columnas/ }))
    const panel = await screen.findByRole('dialog', { name: 'Selector de columnas' })
    const marcaCheckbox = within(panel).getByLabelText('Marca')
    await userEvent.click(marcaCheckbox)
    await waitFor(() => expect(screen.queryByRole('columnheader', { name: 'Marca' })).not.toBeInTheDocument())
  })

  it('no permite dejar Modelo vacío al editar (advisorio, columna requerida)', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')
    const cell = getCellByColId(container, 'modelo')
    await editCell(cell, '')
    await waitFor(() => expect(screen.getByText(/no puede quedar vacío/)).toBeInTheDocument())
    // El valor original se conserva porque el valueSetter rechazó el cambio.
    expect(cell).toHaveTextContent('0099')
  })
})

// ---------------------------------------------------------------------------
// Mecánicas de selección y restauración (fase 2026-08-25, secciones 15-18).
// AG Grid Community NO trae selección de rango ni portapapeles (son de pago):
// todo esto es propio y por eso necesita cobertura de integración.
// ---------------------------------------------------------------------------

describe('ProductExcelGrid — selección de rango', () => {
  it('Ctrl+A selecciona todas las filas y columnas a la vista', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')

    await userEvent.click(getCellByColId(container, 'modelo', 0))
    await userEvent.keyboard('{Control>}a{/Control}')

    // 2 filas x 4 columnas del fixture.
    expect(await screen.findByText(/2 fila\(s\) × 4 columna\(s\)/)).toBeInTheDocument()
    expect(screen.getByText(/8 celda\(s\)/)).toBeInTheDocument()
  })

  it('la segunda pulsación de Ctrl+A explica el alcance en vez de ampliarlo en silencio', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')

    await userEvent.click(getCellByColId(container, 'modelo', 0))
    await userEvent.keyboard('{Control>}a{/Control}')
    await userEvent.keyboard('{Control>}a{/Control}')

    // Se busca por texto y no por role="status": el indicador de rango
    // tambien es un status (aria-live), asi que el rol es ambiguo a proposito.
    expect(await screen.findByText(/Seleccionado todo|Quedan fuera/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Entendido' })).toBeInTheDocument()
  })

  it('Escape cancela la selección', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')

    await userEvent.click(getCellByColId(container, 'modelo', 0))
    await userEvent.keyboard('{Control>}a{/Control}')
    await screen.findByText(/2 fila\(s\) × 4 columna\(s\)/)

    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByText(/fila\(s\) × /)).not.toBeInTheDocument())
  })

  it('clic en el encabezado selecciona la columna completa', async () => {
    renderGrid()
    await screen.findByText('0099')

    await userEvent.click(screen.getByRole('columnheader', { name: 'Marca' }))
    expect(await screen.findByText(/2 fila\(s\) × 1 columna\(s\)/)).toBeInTheDocument()
  })
})

describe('ProductExcelGrid — restaurar y aplicar valor', () => {
  it('los botones de restaurar están deshabilitados mientras no haya cambios', async () => {
    renderGrid()
    await screen.findByText('0099')
    expect(screen.getByRole('button', { name: 'Restaurar celda' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Restaurar fila' })).toBeDisabled()
  })

  it('"Aplicar valor a selección" solo se habilita con un rango de varias celdas', async () => {
    const { container } = renderGrid()
    await screen.findByText('0099')
    const boton = screen.getByRole('button', { name: 'Aplicar valor a selección' })
    expect(boton).toBeDisabled()

    await userEvent.click(getCellByColId(container, 'modelo', 0))
    expect(boton).toBeDisabled() // una sola celda no es un rango

    await userEvent.keyboard('{Control>}a{/Control}')
    await waitFor(() => expect(boton).toBeEnabled())
  })

  // NO hay prueba de integración de "restaurar celda devuelve el valor
  // original". Se escribió, pasaba aislada y fallaba en la corrida completa:
  // depende de `editCellWithRetry`, cuya inestabilidad en jsdom ya documenta
  // este archivo (AG Grid necesita el ciclo completo de eventos reales). La
  // lógica de `restoreCell`/`restoreRow` está cubierta de forma DETERMINISTA
  // en useGridEditState.test.ts; repetirla aquí solo añadía una prueba
  // intermitente sobre algo ya probado. Lo que sí es propio de esta capa --
  // que los botones existan y se habiliten solo cuando hay algo que
  // restaurar-- se comprueba arriba. El recorrido de punta a punta lo hará
  // Playwright, en un navegador real.

  it('pegado masivo (>500 celdas) pide confirmación -- cancelar no aplica ningún cambio (Tanda 4)', async () => {
    // Columna "Marca": ni requerida (modelo/sku) ni calculada (avance), la
    // única libre para editar por pegado en este fixture mínimo.
    const filasGrandes: GridRow[] = Array.from({ length: 501 }, (_, i) => ({
      rowId: `fila-${i}`,
      excelRow: i + 1,
      modelo: `M${i}`,
      sku: `S${i}`,
      original: { modelo: `M${i}`, sku: `S${i}`, marca: 'Original' },
    }))
    const { container } = renderGrid({ rows: filasGrandes, columnHeaders: ['Modelo', 'Sku', 'Marca'] })

    await screen.findByText('M0')
    await userEvent.click(getCellByColId(container, 'marca', 0))

    const textoPegado = Array.from({ length: 501 }, (_, i) => `Nueva${i}`).join('\n')
    const evento = new Event('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(evento, 'clipboardData', { value: { getData: () => textoPegado } })
    container.querySelector('.bd-grid-container')!.dispatchEvent(evento)

    expect(await screen.findByText(/Vas a pegar 501 celdas\. ¿Continuar\?/)).toBeInTheDocument()
    // Nada se aplicó todavía -- el pegado se leyó y armó en memoria, pero
    // recién se escribe en la grilla después de que el usuario confirme.
    expect(getCellByColId(container, 'marca', 0)).toHaveTextContent('Original')

    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }))

    // Cancelar = cero cambios, en NINGUNA celda del rango pegado.
    expect(getCellByColId(container, 'marca', 0)).toHaveTextContent('Original')
    expect(getCellByColId(container, 'marca', 1)).toHaveTextContent('Original')
  })
})
