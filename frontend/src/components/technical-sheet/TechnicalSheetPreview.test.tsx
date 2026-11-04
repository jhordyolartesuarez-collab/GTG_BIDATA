import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  TechnicalSheetPreview,
  type TechnicalSheetFieldEditHandlers,
  type TechnicalSheetPreviewProduct,
} from './TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import * as imagesApi from '../../api/images'

vi.mock('../../api/images')

// Default global: ver el comentario equivalente en TechnicalSheetDocument.test.tsx.
beforeEach(() => {
  vi.mocked(imagesApi.obtenerEstadoFondo).mockResolvedValue({
    sku: '', carpeta: null, clasificacion: 'INDETERMINATE', metodo: 'NINGUNO',
    tiene_derivado: false, hash_original_corto: null, hash_derivado_corto: null,
    estado_revision: null, creado_at: null, usuario: null, revisado_por: null, revisado_at: null,
  })
})

function renderPreview(productos: TechnicalSheetPreviewProduct[], props: Partial<Parameters<typeof TechnicalSheetPreview>[0]> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const onClose = vi.fn()
  const utils = render(
    <QueryClientProvider client={client}>
      <TechnicalSheetPreview productos={productos} onClose={onClose} {...props} />
    </QueryClientProvider>,
  )
  return { ...utils, onClose }
}

function makeProduct(
  id: string,
  sku: string,
  overrides: {
    actual?: Record<string, string>
    propuesta?: Record<string, string>
    edicion?: TechnicalSheetFieldEditHandlers
  } = {},
): TechnicalSheetPreviewProduct {
  const actualRecord: Record<string, string> = { modelo: `MODELO-${id}`, sku, marca: 'TILER', ...overrides.actual }
  return {
    id,
    etiqueta: `${actualRecord.modelo} / ${sku}`,
    actual: buildTechnicalSheetData((l) => actualRecord[l]),
    propuesta: overrides.propuesta
      ? buildTechnicalSheetData((l) => ({ ...actualRecord, ...overrides.propuesta })[l])
      : undefined,
    edicion: overrides.edicion,
  }
}

function makeEdicion(overrides: Partial<TechnicalSheetFieldEditHandlers> = {}): TechnicalSheetFieldEditHandlers {
  return {
    onEditField: vi.fn(),
    onRestoreField: vi.fn(),
    onRestoreFields: vi.fn(),
    onUndo: vi.fn(),
    onRedo: vi.fn(),
    canUndo: false,
    canRedo: false,
    cambiosPendientes: 0,
    ...overrides,
  }
}

/** Parejas 1..n-1 COMPLETAS, para que el único defecto del producto sea el que
 * la prueba quiere aislar. Necesario desde la regla de continuidad de la fase
 * 2026-08-13: dejar huecos delante genera incidencias adicionales legítimas
 * (INTERMEDIATE_PAIR_GAP) que enturbiarían lo que cada prueba mide. */
function completasHasta(n: number, extra: Record<string, string> = {}): Record<string, string> {
  const record: Record<string, string> = {}
  for (let i = 1; i < n; i++) {
    record[`campo${i}`] = `Campo real ${i}`
    record[`valor${i}`] = `Valor real ${i}`
  }
  return { ...record, ...extra }
}

describe('TechnicalSheetPreview', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/24928/image')
    Element.prototype.scrollIntoView = vi.fn()
  })

  it('vista ACTUAL muestra los valores originales; PROPUESTA muestra los editados', async () => {
    const producto = makeProduct('1', '24928', {
      actual: { descripcion: 'DESCRIPCION ORIGINAL' },
      propuesta: { descripcion: 'DESCRIPCION NUEVA' },
    })
    renderPreview([producto], { vistaInicial: 'ACTUAL' })
    expect(screen.getByText('DESCRIPCION ORIGINAL')).toBeInTheDocument()
    expect(screen.queryByText('DESCRIPCION NUEVA')).not.toBeInTheDocument()

    await userEvent.setup().click(screen.getByRole('radio', { name: 'Propuesta' }))
    expect(screen.getByText('DESCRIPCION NUEVA')).toBeInTheDocument()
    expect(screen.queryByText('DESCRIPCION ORIGINAL')).not.toBeInTheDocument()
  })

  it('sin cambios propuestos, el botón Propuesta permanece deshabilitado', () => {
    const producto = makeProduct('1', '24928')
    renderPreview([producto])
    expect(screen.getByRole('radio', { name: 'Propuesta' })).toBeDisabled()
  })

  it('cuando actual y propuesta son idénticos, muestra el aviso de "sin diferencias"', async () => {
    const producto = makeProduct('1', '24928', {
      actual: { descripcion: 'MISMO TEXTO' },
      propuesta: { descripcion: 'MISMO TEXTO' },
    })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    expect(
      await screen.findByText('La ficha propuesta no tiene diferencias respecto a la actual.'),
    ).toBeInTheDocument()
  })

  it('selector de producto: Siguiente avanza al segundo producto', async () => {
    const productos = [makeProduct('1', '24928'), makeProduct('2', '10006')]
    renderPreview(productos)
    expect(screen.getByText('24928')).toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Producto siguiente' }))
    expect(screen.getByText('10006')).toBeInTheDocument()
    expect(screen.queryByText('24928')).not.toBeInTheDocument()
  })

  it('el selector de producto no aparece con un solo producto', () => {
    renderPreview([makeProduct('1', '24928')])
    expect(screen.queryByRole('button', { name: 'Producto siguiente' })).not.toBeInTheDocument()
  })

  it('Escape cierra la vista previa', async () => {
    const { onClose } = renderPreview([makeProduct('1', '24928')])
    await userEvent.setup().keyboard('{Escape}')
    expect(onClose).toHaveBeenCalled()
  })

  it('el botón Cerrar invoca onClose', async () => {
    const { onClose } = renderPreview([makeProduct('1', '24928')])
    await userEvent.setup().click(screen.getByRole('button', { name: 'Cerrar vista previa' }))
    expect(onClose).toHaveBeenCalled()
  })

  it('muestra el aviso "VISTA PREVIA — DATOS AÚN NO GUARDADOS"', () => {
    renderPreview([makeProduct('1', '24928')])
    expect(screen.getByText('VISTA PREVIA — DATOS AÚN NO GUARDADOS')).toBeInTheDocument()
  })

  it('la capa de revisión muestra especificaciones incompletas como error, fuera del documento', async () => {
    const producto = makeProduct('1', '24928', { actual: { campo5: 'Material' } }) // Valor5 vacío -- error bloqueante
    renderPreview([producto])
    expect(await screen.findByText(/Especificaciones incompletas/)).toBeInTheDocument()
    expect(screen.getByText(/Campo5\/Valor5 tiene Campo sin su Valor pareja/)).toBeInTheDocument()
  })

  it('"Ir al campo" invoca onFocusField con el producto y número correctos', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(5, { campo5: 'Material' }) })
    const onFocusField = vi.fn()
    renderPreview([producto], { onFocusField })
    const boton = await screen.findByText('Ir al campo')
    await userEvent.setup().click(boton)
    expect(onFocusField).toHaveBeenCalledWith('1', 5)
  })

  it('imagen no encontrada: la capa de revisión muestra la advertencia de imagen', async () => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '999999', status: 'NO_ENCONTRADA', content_type: null, size_bytes: null, advertencia: null,
    })
    renderPreview([makeProduct('1', '999999')])
    expect(await screen.findByText('Sin imagen para este SKU')).toBeInTheDocument()
  })

  it('nunca renderiza "Cogito, ergo sum" ni AVANCE/VIGENTE/FT.WEB dentro de la vista previa completa', async () => {
    const producto = makeProduct('1', '24928', { actual: { campo5: 'Material' } })
    renderPreview([producto])
    await waitFor(() => expect(screen.queryByText(/Especificaciones incompletas/)).toBeInTheDocument())
    expect(screen.queryByText(/Cogito, ergo sum/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/^AVANCE$/)).not.toBeInTheDocument()
    expect(screen.queryByText(/^VIGENTE$/)).not.toBeInTheDocument()
    expect(screen.queryByText(/^FT\.\s*WEB$/)).not.toBeInTheDocument()
  })

  it('Campo sin Valor: la fila exacta aparece marcada dentro del documento (capa de revisión activa por defecto)', async () => {
    const producto = makeProduct('1', '24928', { actual: { campo4: 'Potencia' } }) // Valor4 vacío
    renderPreview([producto])
    const fila = await screen.findByRole('img', { name: /falta el Valor de esta pareja/i })
    expect(fila.closest('.ts-espec-row')).toHaveClass('ts-espec-row--issue-blocking')
    expect(fila.closest('#ts-espec-row-4')).not.toBeNull()
  })

  it('Valor sin Campo: la fila exacta aparece marcada, y el panel muestra el Valor actual', async () => {
    const producto = makeProduct('1', '24928', { actual: { valor3: '220 V' } }) // Campo3 vacío
    renderPreview([producto])
    expect(await screen.findByRole('img', { name: /falta el Campo de esta pareja/i })).toBeInTheDocument()
    expect(screen.getByText(/Valor actual: 220 V/)).toBeInTheDocument()
    expect(document.getElementById('ts-espec-row-3')).not.toBeNull()
  })

  it('ACTUAL y PROPUESTA no mezclan errores: el error de una vista no aparece en la otra', async () => {
    const producto = makeProduct('1', '24928', {
      actual: completasHasta(4, { campo4: 'Potencia' }), // Valor4 vacío en ACTUAL
      propuesta: completasHasta(4, { campo4: 'Potencia', valor4: '500W' }), // corregido en PROPUESTA
    })
    renderPreview([producto], { vistaInicial: 'ACTUAL' })
    expect(await screen.findByText(/Especificaciones incompletas/)).toBeInTheDocument()

    await userEvent.setup().click(screen.getByRole('radio', { name: 'Propuesta' }))
    await waitFor(() => expect(screen.queryByText(/Especificaciones incompletas/)).not.toBeInTheDocument())
  })

  it('el toggle "Mostrar revisión" oculta el marcado sin alterar el resto del documento', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(4, { campo4: 'Potencia' }) })
    renderPreview([producto])
    await screen.findByRole('img', { name: /falta el Valor de esta pareja/i })

    await userEvent.setup().click(screen.getByRole('checkbox', { name: /Mostrar revisión en la ficha/i }))
    expect(screen.queryByRole('img', { name: /falta el Valor de esta pareja/i })).not.toBeInTheDocument()
    expect(screen.queryByText('Potencia')).not.toBeInTheDocument() // pareja incompleta, se omite del documento
  })

  it('"Ir al campo" hace scroll a la fila y la resalta temporalmente', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(5, { campo5: 'Material' }) })
    renderPreview([producto])
    const boton = await screen.findByText('Ir al campo')
    await userEvent.setup().click(boton)

    const fila = document.getElementById('ts-espec-row-5')
    expect(fila).toHaveClass('ts-espec-row--flash')
    await waitFor(() => expect(Element.prototype.scrollIntoView).toHaveBeenCalled())
  })

  it('el panel de errores muestra número de pareja, etiqueta/valor actuales y severidad', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(4, { campo4: 'Potencia' }) })
    renderPreview([producto])
    expect(await screen.findByText('Pareja 4:')).toBeInTheDocument()
    expect(screen.getByText(/Etiqueta actual: Potencia/)).toBeInTheDocument()
    expect(screen.getByText(/Valor actual: \(vacío\)/)).toBeInTheDocument()
    expect(screen.getByText(/Severidad: error/)).toBeInTheDocument()
    expect(screen.getByText(/Bloqueante: sí/)).toBeInTheDocument()
  })

  it('sin ninguna especificación completa, se resalta el bloque completo de ESPECIFICACIONES', async () => {
    const producto = makeProduct('1', '24928', { actual: { campo1: 'Solo campo, sin valor' } })
    renderPreview([producto])
    await screen.findByText(/Especificaciones incompletas/)
    expect(document.querySelector('.ts-espec-block--all-missing')).not.toBeNull()
  })
})

// Fase de cierre y verificación (2026-08-06) -- Objetivo 4: matriz explícita
// de los 10 puntos exigidos, cada uno con su propia prueba nombrada para que
// el resultado sea auditable punto por punto (no inferido de otras pruebas).
describe('Objetivo 4 -- validación explícita ACTUAL/PROPUESTA', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/24928/image')
    Element.prototype.scrollIntoView = vi.fn()
  })

  it('1. Error Campo sin Valor en ACTUAL: fila #7 marcada, sin propuesta (vista forzada a ACTUAL)', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(7, { campo7: 'Voltaje' }) }) // Valor7 vacío, sin propuesta
    renderPreview([producto])
    await screen.findByText(/Especificaciones incompletas/)
    const fila = document.getElementById('ts-espec-row-7')
    expect(fila).not.toBeNull()
    expect(fila).toHaveClass('ts-espec-row--issue-blocking')
    expect(within(fila!).getByRole('img', { name: /falta el Valor de esta pareja/i })).toBeInTheDocument()
  })

  it('2. Error Valor sin Campo en ACTUAL: fila #9 marcada, sin propuesta (vista forzada a ACTUAL)', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(9, { valor9: '110V' }) }) // Campo9 vacío, sin propuesta
    renderPreview([producto])
    await screen.findByText(/Especificaciones incompletas/)
    const fila = document.getElementById('ts-espec-row-9')
    expect(fila).not.toBeNull()
    expect(fila).toHaveClass('ts-espec-row--issue-blocking')
    expect(within(fila!).getByRole('img', { name: /falta el Campo de esta pareja/i })).toBeInTheDocument()
  })

  it('3. Error Campo sin Valor en PROPUESTA: ACTUAL sin error, PROPUESTA introduce el error en la fila #12', async () => {
    const producto = makeProduct('1', '24928', {
      actual: completasHasta(12, { campo12: 'Potencia', valor12: '500W' }), // completa en ACTUAL
      propuesta: completasHasta(12, { campo12: 'Potencia', valor12: '' }), // el usuario borró el Valor en PROPUESTA
    })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    await screen.findByText(/Especificaciones incompletas/)
    const fila = document.getElementById('ts-espec-row-12')
    expect(fila).toHaveClass('ts-espec-row--issue-blocking')
    expect(within(fila!).getByRole('img', { name: /falta el Valor de esta pareja/i })).toBeInTheDocument()
  })

  it('4. Error Valor sin Campo en PROPUESTA: ACTUAL sin error, PROPUESTA introduce el error en la fila #15', async () => {
    const producto = makeProduct('1', '24928', {
      actual: completasHasta(15, { campo15: 'Material', valor15: 'Acero' }), // completa en ACTUAL
      propuesta: completasHasta(15, { campo15: '', valor15: 'Acero' }), // el usuario borró el Campo en PROPUESTA
    })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    await screen.findByText(/Especificaciones incompletas/)
    const fila = document.getElementById('ts-espec-row-15')
    expect(fila).toHaveClass('ts-espec-row--issue-blocking')
    expect(within(fila!).getByRole('img', { name: /falta el Campo de esta pareja/i })).toBeInTheDocument()
  })

  it('5. Número de pareja correcto: el error en Campo17/Valor17 se reporta como "Pareja 17", nunca desplazado', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(17, { campo17: 'Capacidad' }) }) // Valor17 vacío
    renderPreview([producto])
    expect(await screen.findByText('Pareja 17:')).toBeInTheDocument()
    expect(document.getElementById('ts-espec-row-17')).not.toBeNull()
    // Ninguna otra fila cercana debe quedar MARCADA por error (no hay
    // desplazamiento de índice). Las vecinas existen porque ahora son parejas
    // completas: lo que se comprueba es que no llevan la marca de error.
    expect(document.getElementById('ts-espec-row-16')).not.toHaveClass('ts-espec-row--issue-blocking')
    expect(document.getElementById('ts-espec-row-18')).toBeNull()
    expect(screen.queryByText('Pareja 16:')).not.toBeInTheDocument()
  })

  it('6. Separación completa ACTUAL/PROPUESTA: cada vista muestra únicamente su propio error, en su propia fila', async () => {
    const producto = makeProduct('1', '24928', {
      actual: completasHasta(3, { campo3: 'Diámetro' }), // error en ACTUAL: fila 3 (Valor3 vacío)
      propuesta: completasHasta(20, { campo3: 'Diámetro', valor3: '20mm', campo20: 'Ruido' }), // ACTUAL corregido, nuevo error en PROPUESTA: fila 20 (Valor20 vacío)
    })
    renderPreview([producto], { vistaInicial: 'ACTUAL' })
    await screen.findByText(/Especificaciones incompletas/)
    expect(document.getElementById('ts-espec-row-3')).not.toBeNull()
    expect(document.getElementById('ts-espec-row-20')).toBeNull()  // no existe en ACTUAL
    expect(screen.getByText('Pareja 3:')).toBeInTheDocument()
    expect(screen.queryByText('Pareja 20:')).not.toBeInTheDocument()

    await userEvent.setup().click(screen.getByRole('radio', { name: 'Propuesta' }))
    // La pareja 3 sigue mostrándose en PROPUESTA (ya está completa: "Diámetro"/"20mm"),
    // pero SIN la clase de error -- el error de ACTUAL no se arrastra a PROPUESTA.
    await waitFor(() => expect(document.getElementById('ts-espec-row-20')).not.toBeNull())
    expect(document.getElementById('ts-espec-row-3')).not.toHaveClass('ts-espec-row--issue-blocking')
    expect(screen.queryByText('Pareja 3:')).not.toBeInTheDocument()
    expect(screen.getByText('Pareja 20:')).toBeInTheDocument()
  })

  it('7. "Ir al campo" enfoca el control correcto (onFocusField recibe el producto y número exactos, y la fila se resalta)', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(6, { campo6: 'Peso máx.' }) }) // Valor6 vacío
    const onFocusField = vi.fn()
    renderPreview([producto], { onFocusField })
    const boton = await screen.findByText('Ir al campo')
    await userEvent.setup().click(boton)
    expect(onFocusField).toHaveBeenCalledExactlyOnceWith('1', 6)
    expect(document.getElementById('ts-espec-row-6')).toHaveClass('ts-espec-row--flash')
  })

  it('8. Desactivar "Mostrar revisión" elimina únicamente la capa visual -- el resto del documento (Modelo/SKU/marca/footer) no cambia', async () => {
    const producto = makeProduct('1', '24928', { actual: completasHasta(8, { campo8: 'Capacidad tanque' }) })
    renderPreview([producto])
    await screen.findByRole('img', { name: /falta el Valor de esta pareja/i })

    const modeloAntes = screen.getByText('MODELO-1', { exact: false })?.textContent
    const skuAntes = screen.getByText('24928', { exact: false }).textContent

    await userEvent.setup().click(screen.getByRole('checkbox', { name: /Mostrar revisión en la ficha/i }))

    expect(document.querySelector('.ts-espec-row--issue-blocking')).toBeNull()
    expect(document.querySelector('.ts-review-icon')).toBeNull()
    // El resto del documento -- Modelo, SKU, footer -- no se alteró.
    expect(screen.getByText('MODELO-1', { exact: false }).textContent).toBe(modeloAntes)
    expect(screen.getByText('24928', { exact: false }).textContent).toBe(skuAntes)
    expect(screen.getByText('@SafariGroupPeru', { exact: true })).toBeInTheDocument()
  })

  it('9. Los errores no se incorporan al contenido comercial permanente: nunca se escribe "[FALTA VALOR]" ni un texto inventado', async () => {
    const producto = makeProduct('1', '24928', { actual: { campo4: 'Mango' } }) // Valor4 vacío
    const { container } = renderPreview([producto])
    await screen.findByText(/Especificaciones incompletas/)
    expect(container.innerHTML).not.toMatch(/\[FALTA VALOR\]/i)
    expect(container.innerHTML).not.toMatch(/\[FALTA CAMPO\]/i)
    // La fila marcada muestra la etiqueta real ("Mango"), nunca un valor de relleno.
    const fila = document.getElementById('ts-espec-row-4')
    expect(fila!.textContent).toContain('Mango')
  })

  // Punto 10 (TechnicalSheetDocument.css sin cambios) se verifica con
  // `certutil -hashfile ... SHA256` fuera de Vitest, no como prueba unitaria
  // -- usar Node `fs`/`crypto` aquí requeriría @types/node en el proyecto de
  // TypeScript de la app (tsconfig.app.json no los incluye), y agregar esa
  // dependencia solo para esta comprobación no se justificaba. Huella
  // registrada y verificada en el reporte de cierre de esta fase.
})

// ---------------------------------------------------------------------------
// Modo revisión vs. ficha limpia (fase 2026-08-13). El modo limpio oculta las
// TARJETAS EXTERNAS que restan área al documento, nunca las marcas de error
// que forman parte del propio HTML de la ficha.
// ---------------------------------------------------------------------------
describe('TechnicalSheetPreview — modo revisión / ficha limpia', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '10006', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/10006/image')
    Element.prototype.scrollIntoView = vi.fn()
  })

  it('arranca en modo revisión y muestra las tarjetas externas', () => {
    renderPreview([makeProduct('a', '10006')])
    expect(screen.getByText(/DATOS AÚN NO GUARDADOS/i)).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Revisión' })).toHaveAttribute('aria-checked', 'true')
  })

  it('en ficha limpia oculta el encabezado externo y el panel de avisos', async () => {
    const user = userEvent.setup()
    renderPreview([makeProduct('a', '10006')])

    await user.click(screen.getByRole('radio', { name: 'Ficha limpia' }))

    expect(screen.queryByText(/DATOS AÚN NO GUARDADOS/i)).not.toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Ficha limpia' })).toHaveAttribute('aria-checked', 'true')
  })

  it('vuelve a modo revisión y recupera las tarjetas externas', async () => {
    const user = userEvent.setup()
    renderPreview([makeProduct('a', '10006')])

    await user.click(screen.getByRole('radio', { name: 'Ficha limpia' }))
    expect(screen.queryByText(/DATOS AÚN NO GUARDADOS/i)).not.toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: 'Revisión' }))
    expect(screen.getByText(/DATOS AÚN NO GUARDADOS/i)).toBeInTheDocument()
  })

  it('en ficha limpia las marcas de error DENTRO del documento siguen visibles', async () => {
    const user = userEvent.setup()
    // Campo1 con contenido y Valor1 vacío -> incidencia real de Campo/Valor.
    renderPreview([makeProduct('a', '10006', { actual: { campo1: 'Potencia', valor1: '' } })])

    await user.click(screen.getByRole('radio', { name: 'Ficha limpia' }))

    // La fila de la especificación afectada sigue en el documento reproducido.
    expect(document.getElementById('ts-espec-row-1')).toBeTruthy()
    // Y el aviso de que hay incidencias ocultas sigue disponible, nunca en silencio.
    expect(screen.getByText(/incidencia\(s\) de Campo\/Valor/i)).toBeInTheDocument()
  })

  it('modoInicial permite abrir directamente en ficha limpia', () => {
    renderPreview([makeProduct('a', '10006')], { modoInicial: 'FICHA_LIMPIA' })
    expect(screen.getByRole('radio', { name: 'Ficha limpia' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.queryByText(/DATOS AÚN NO GUARDADOS/i)).not.toBeInTheDocument()
  })

  it('ofrece "Ajustar a página" además de "Ajustar al ancho"', () => {
    renderPreview([makeProduct('a', '10006')])
    expect(screen.getByRole('button', { name: 'Ajustar al ancho' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ajustar a página' })).toBeInTheDocument()
  })

  it('nueva pestaña abre la ruta protegida de la ficha, sin datos en la URL y con noopener', async () => {
    const user = userEvent.setup()
    const open = vi.fn()
    vi.stubGlobal('open', open)
    renderPreview([makeProduct('a', '10006')])

    await user.click(screen.getByRole('button', { name: /pestaña nueva/i }))

    expect(open).toHaveBeenCalledTimes(1)
    const [url, target, features] = open.mock.calls[0]
    expect(url).toBe('/ficha?modelo=MODELO-a')
    expect(target).toBe('_blank')
    expect(features).toContain('noopener')
    // Nada del contenido del producto viaja en la URL: solo el Modelo.
    expect(url).not.toContain('TILER')
    vi.unstubAllGlobals()
  })

  it('nueva pestaña se deshabilita —con explicación— si se está viendo la propuesta sin guardar', async () => {
    const user = userEvent.setup()
    renderPreview([makeProduct('a', '10006', { propuesta: { marca: 'OTRA' } })])

    await user.click(screen.getByRole('radio', { name: 'Propuesta' }))

    const boton = screen.getByRole('button', { name: /pestaña nueva/i })
    expect(boton).toBeDisabled()
    expect(boton).toHaveAttribute('title', expect.stringContaining('sin guardar'))
  })
})

// ---------------------------------------------------------------------------
// Barra móvil compacta (<640px, PreviewToolbar.tsx): jsdom no implementa
// `matchMedia`, así que `usePantallaAngosta` lo asume ausente y por defecto
// se comporta como escritorio (ver ese hook) -- todo lo de arriba prueba
// exactamente ese camino, sin tocarlo. Acá se mockea `matchMedia` para
// probar el otro: que `esMobil` realmente llega hasta PreviewToolbar y
// cambia qué se monta.
// ---------------------------------------------------------------------------
describe('TechnicalSheetPreview — barra móvil (<640px)', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.stubGlobal(
      'matchMedia',
      vi.fn().mockImplementation((query: string) => ({
        matches: false, // "(min-width: 640px)" no matches -- pantalla angosta
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    )
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('monta la barra compacta (con "Más opciones") en vez de la de escritorio', () => {
    renderPreview([makeProduct('a', '10006')])
    expect(screen.getByRole('button', { name: 'Más opciones' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Ajustar al ancho' })).not.toBeInTheDocument()
  })

  it('el menú "⋯" sigue dando acceso a Ajustar al ancho/página', async () => {
    const user = userEvent.setup()
    renderPreview([makeProduct('a', '10006')])
    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    expect(screen.getByRole('menuitem', { name: 'Ajustar al ancho' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Ajustar a página' })).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Layout de dos columnas (ventana ancha y baja -- celular en landscape real
// o una ventana de escritorio poco alta, sin importar el ancho): reportado
// por Jhordy sobre e7ff935, donde un celular en landscape (650-900px de
// ancho lógico) no disparaba ningún tratamiento móvil porque el corte era
// solo de ANCHO (<640px). Acá se mockea `matchMedia` para que la query de
// `useVentanaApaisadaBaja` (altura + orientación) SÍ coincida.
// ---------------------------------------------------------------------------
describe('TechnicalSheetPreview — layout partido (ventana apaisada baja)', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.stubGlobal(
      'matchMedia',
      vi.fn().mockImplementation((query: string) => ({
        // Ancho de escritorio (>=640px) PERO bajo: exactamente el caso real
        // de un celular en landscape que el corte de ancho solo no detecta.
        matches: query.includes('orientation: landscape'),
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    )
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('agrupa toolbar y avisos en una columna angosta, separada del documento', () => {
    renderPreview([makeProduct('a', '10006', { propuesta: {} })])

    // La barra de escritorio (no la compacta con "⋯"): envolver es barato
    // en la columna angosta, que scrollea sola.
    expect(screen.getByRole('button', { name: 'Ajustar al ancho' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Más opciones' })).not.toBeInTheDocument()

    const toolbarColumn = screen.getByRole('button', { name: 'Ajustar al ancho' }).closest('div.w-64')
    expect(toolbarColumn).not.toBeNull()
    // El documento (su Modelo, p. ej.) vive fuera de la columna angosta.
    expect(within(toolbarColumn as HTMLElement).queryByText('MODELO-a')).not.toBeInTheDocument()
    expect(screen.getByText('MODELO-a')).toBeInTheDocument()
  })

  it('sigue mostrando el panel de avisos dentro de la misma columna', () => {
    renderPreview([makeProduct('a', '10006')])
    const toolbarColumn = screen.getByRole('button', { name: 'Ajustar al ancho' }).closest('div.w-64')
    expect(toolbarColumn).not.toBeNull()
    expect(within(toolbarColumn as HTMLElement).getByText(/DATOS AÚN NO GUARDADOS/i)).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// "Editar en ficha" (sección 3 del encargo): apagado por defecto, solo edita
// PROPUESTA, escribe en el estado del LLAMADOR (aquí simulado con mocks) --
// nunca un estado propio del componente.
// ---------------------------------------------------------------------------
describe('TechnicalSheetPreview — Editar en ficha', () => {
  beforeEach(() => {
    vi.mocked(imagesApi.obtenerEstadoImagen).mockResolvedValue({
      sku: '24928', status: 'ENCONTRADA', content_type: 'image/png', size_bytes: 1000, advertencia: null,
    })
    vi.mocked(imagesApi.urlImagenProducto).mockReturnValue('http://127.0.0.1:8000/api/products/24928/image')
  })

  it('sin `edicion`, el botón "Editar en ficha" no se muestra (auditoría, historial, ficha pública)', () => {
    renderPreview([makeProduct('1', '24928', { propuesta: { marca: 'OTRA' } })])
    expect(screen.queryByRole('button', { name: /Editar en ficha/i })).not.toBeInTheDocument()
  })

  it('con `edicion`, el modo arranca apagado por defecto', () => {
    const producto = makeProduct('1', '24928', { propuesta: {}, edicion: makeEdicion() })
    renderPreview([producto])
    expect(screen.getByRole('button', { name: 'Editar en ficha' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.queryByLabelText('Marca')).not.toBeInTheDocument()
  })

  it('activarlo desde ACTUAL fuerza la vista a PROPUESTA (solo PROPUESTA es editable) y revela los campos', async () => {
    const producto = makeProduct('1', '24928', { propuesta: {}, edicion: makeEdicion() })
    renderPreview([producto], { vistaInicial: 'ACTUAL' })

    await userEvent.setup().click(screen.getByRole('button', { name: 'Editar en ficha' }))

    expect(screen.getByRole('radio', { name: 'Propuesta' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByLabelText('Marca')).toBeInTheDocument()
  })

  it('editar un campo y salir de él (blur) llama a onEditField con el valor nuevo -- nunca por cada tecla', async () => {
    const edicion = makeEdicion()
    const producto = makeProduct('1', '24928', { propuesta: {}, edicion })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    const user = userEvent.setup()

    await user.click(screen.getByRole('button', { name: 'Editar en ficha' }))
    const campoMarca = screen.getByLabelText('Marca')
    await user.clear(campoMarca)
    await user.type(campoMarca, 'NUEVA MARCA')
    expect(edicion.onEditField).not.toHaveBeenCalled() // todavía no comete: sigue enfocado
    await user.tab()
    expect(edicion.onEditField).toHaveBeenCalledWith('marca', 'NUEVA MARCA')
  })

  it('deshacer/rehacer del modo edición llaman a onUndo/onRedo del llamador', async () => {
    const edicion = makeEdicion({ canUndo: true, canRedo: true })
    const producto = makeProduct('1', '24928', { propuesta: { marca: 'X' }, edicion })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    const user = userEvent.setup()

    await user.click(screen.getByRole('button', { name: 'Editar en ficha' }))
    await user.click(screen.getByRole('button', { name: 'Deshacer' }))
    await user.click(screen.getByRole('button', { name: 'Rehacer' }))

    expect(edicion.onUndo).toHaveBeenCalledTimes(1)
    expect(edicion.onRedo).toHaveBeenCalledTimes(1)
  })

  it('restaurar un campo modificado llama a onRestoreField con el nombre lógico correcto', async () => {
    const edicion = makeEdicion()
    const producto = makeProduct('1', '24928', {
      actual: { marca: 'ORIGINAL' },
      propuesta: { marca: 'MODIFICADA' },
      edicion,
    })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    const user = userEvent.setup()

    await user.click(screen.getByRole('button', { name: 'Editar en ficha' }))
    await user.click(screen.getByRole('button', { name: /Restaurar "Marca" a su valor actual/i }))

    expect(edicion.onRestoreField).toHaveBeenCalledWith('marca')
  })

  it('muestra los cambios pendientes reportados por el llamador', async () => {
    const producto = makeProduct('1', '24928', { propuesta: { marca: 'X' }, edicion: makeEdicion({ cambiosPendientes: 3 }) })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    await userEvent.setup().click(screen.getByRole('button', { name: 'Editar en ficha' }))
    expect(screen.getByText('3 cambio(s) pendiente(s)')).toBeInTheDocument()
  })

  it('el campo seleccionado se edita completo en la barra lateral y Enter pasa al siguiente campo', async () => {
    const edicion = makeEdicion()
    const producto = makeProduct('1', '24928', { propuesta: {}, edicion })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    const user = userEvent.setup()

    await user.click(screen.getByRole('button', { name: 'Editar en ficha' }))
    await user.click(screen.getByLabelText('SKU'))
    const barra = screen.getByLabelText('Barra de edición')
    expect(barra).toHaveValue(screen.getByLabelText<HTMLTextAreaElement>('SKU').value)

    await user.clear(barra)
    await user.type(barra, '99999')
    expect(screen.getByLabelText('SKU')).toHaveValue('99999') // mismo borrador, en vivo
    await user.click(screen.getByLabelText('SKU'))
    await user.keyboard('{Enter}')
    expect(edicion.onEditField).toHaveBeenCalledWith('sku', '99999')
    expect(screen.getByLabelText('Modelo')).toHaveFocus()
  })

  it('ACTUAL nunca es editable, incluso con el modo edición activo (regla 1: solo PROPUESTA se edita)', async () => {
    const producto = makeProduct('1', '24928', { propuesta: { marca: 'X' }, edicion: makeEdicion() })
    renderPreview([producto], { vistaInicial: 'PROPUESTA' })
    const user = userEvent.setup()

    await user.click(screen.getByRole('button', { name: 'Editar en ficha' }))
    expect(screen.getByLabelText('Marca')).toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: 'Actual' }))
    expect(screen.queryByLabelText('Marca')).not.toBeInTheDocument()
    expect(screen.getByText('TILER')).toBeInTheDocument() // ACTUAL de solo lectura, texto plano
  })
})
