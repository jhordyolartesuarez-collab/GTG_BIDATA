// Fase 7 (2026-09-23): la plantilla en ventana propia reusa la tarjeta del
// catálogo y CapturaPanel -- esta prueba solo cubre lo que le agrega a esos
// dos: la barra (packing/resumen/Cerrar) y que tocar una tarjeta abre la
// captura DENTRO de la misma vista (URL propia, sin navegar afuera).
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { FotosFuentesPlantillaPage } from './FotosFuentesPlantillaPage'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import * as api from '../../api/fotosFuentes'
import type { EstadoCaptura } from '../../api/fotosFuentes'
import { vistaFalsa } from './vistaPreviaFalsa'

// Igual que un automock (las funciones pasan a vi.fn()), pero conserva las
// constantes: OBSERVACIONES_CHIPS es un array y el automock lo vaciaría.
vi.mock('../../api/fotosFuentes', async (importOriginal) => {
  const real = await importOriginal<typeof import('../../api/fotosFuentes')>()
  return Object.fromEntries(Object.entries(real).map(([k, v]) => [k, typeof v === 'function' ? vi.fn() : v]))
})
// El chat del packing (en la barra) muestra quién escribe: necesita la sesión.
// `sesion.role` cambia en la prueba del rol MARKETING (solo lectura).
const sesion = vi.hoisted(() => ({ role: 'CONTROL_CALIDAD' }))
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'MLUIS', role: sesion.role } }) }))

function estadoVacio(): EstadoCaptura {
  return {
    MAN: { fotos: 0, importado: false, versiones: [] },
    ESPEC: {
      fotos: 0, importado: false, versiones: [],
      clasificacion: { sin_placa: false, nota: '', fotos: {} }, categorias: [],
    },
    ALLI: { fotos: 0, importado: false, versiones: [] },
    observaciones: { chips: [], texto: '' },
    existe_en_bd: false,
  }
}

function renderPlantilla(ruta: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <MemoryRouter initialEntries={[ruta]}>
      <QueryClientProvider client={client}>
        <ConfirmProvider>
          <FotosFuentesPlantillaPage />
        </ConfirmProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

describe('FotosFuentesPlantillaPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.opcionesPesoInforme).mockReset()
    localStorage.removeItem('fotos-fuentes:informe-textos:P2026-1:completo')
  })

  it('sin prefijo/número en la URL, avisa en vez de romper', () => {
    renderPlantilla('/fotos-fuentes/plantilla')
    screen.getByText('Falta el packing (prefijo/número) en la URL.')
  })

  it('muestra la barra con el packing/resumen y tocar una tarjeta abre la captura dentro de la misma vista', async () => {
    const user = userEvent.setup()
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [{
        modelo: 'MOD-A', sku: 'SKU-A', descripcion: 'Descripción A', excel_row: 1,
        tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado: 'verde',
        observaciones: { chips: [], texto: '' }, es_new: true, man: 1, espec: 1, alli: 1, fotos_packing: 3,
      }],
    })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())

    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')

    screen.getByText('Packing P2026-1')
    await screen.findByText('MOD-A')
    screen.getByText(/1 listos · 0 parciales · 0 sin fuentes/)

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))

    await screen.findByText('Control Packing UL -- MOD-A')
    expect(api.catalogoPacking).toHaveBeenCalledWith('P2026', 1, true)

    // "Volver" (dentro de CapturaPanel) regresa a las hojas, misma ventana.
    await user.click(screen.getByRole('button', { name: 'Volver' }))
    await screen.findByText('MOD-A')
  })
})

// Visor tipo PDF de Drive (2026-09-25): cada modelo es una hoja apilada en
// scroll continuo, píldora flotante de página/zoom, miniaturas, menú ⋮ y
// navegación por teclado. Lo que depende de layout real (scroll, zoom
// visual, miniaturas de verdad, móvil) se prueba en el navegador, no acá.
describe('FotosFuentesPlantillaPage -- visor tipo PDF', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.opcionesPesoInforme).mockReset()
  })

  function tresTarjetas(estado: 'rojo' | 'ambar' | 'verde' = 'rojo') {
    return ['MOD-A', 'MOD-B', 'MOD-C'].map((modelo, i) => ({
      modelo, sku: i === 1 ? 'X-77' : null, descripcion: i === 1 ? 'Bomba de agüita' : null, excel_row: 1,
      tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado,
      observaciones: { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0, fotos_packing: 3,
    }))
  }

  async function abrirVisor(estado: 'rojo' | 'ambar' | 'verde' = 'rojo') {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tresTarjetas(estado) })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    const user = userEvent.setup()
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')
    await screen.findByLabelText('Página 1 de 3')
    return user
  }
  const campoPagina = () => screen.getByLabelText('Ir a la página', { selector: 'input' }) as HTMLInputElement
  const paginaEscrita = () => campoPagina().value

  it('apila una hoja por modelo y la píldora muestra "Página 1 / 3" con los controles de zoom ("Ajustar al ancho" incluido)', async () => {
    await abrirVisor()

    screen.getByLabelText('Página 2 de 3')
    screen.getByLabelText('Página 3 de 3')
    expect(paginaEscrita()).toBe('1')
    screen.getByText('/ 3')
    screen.getByRole('button', { name: 'Alejar' })
    screen.getByRole('button', { name: 'Acercar' })
    screen.getByRole('button', { name: 'Ajustar al ancho' })
    expect(screen.getByText('100%')).toBeInTheDocument()
    expect(screen.queryByLabelText('Saltar a un modelo')).not.toBeInTheDocument()
  })

  it('escribir un número en la píldora salta a esa página (y se recorta al rango)', async () => {
    const user = await abrirVisor()

    await user.clear(campoPagina())
    await user.type(campoPagina(), '3{Enter}')
    expect(paginaEscrita()).toBe('3')

    await user.clear(campoPagina())
    await user.type(campoPagina(), '99{Enter}')
    expect(paginaEscrita()).toBe('3')
  })

  it('el contador sigue al scroll (IntersectionObserver): la hoja que cruza la franja pasa a ser la actual', async () => {
    const observadores: Array<{ cb: IntersectionObserverCallback }> = []
    class ObservadorFalso {
      constructor(cb: IntersectionObserverCallback) { observadores.push({ cb }) }
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    vi.stubGlobal('IntersectionObserver', ObservadorFalso)
    try {
      await abrirVisor()
      const hoja2 = screen.getByLabelText('Página 2 de 3')
      act(() => {
        observadores.at(-1)!.cb([{ isIntersecting: true, target: hoja2 } as unknown as IntersectionObserverEntry], {} as IntersectionObserver)
      })
      expect(paginaEscrita()).toBe('2')
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('zoom con botones y con Ctrl + / Ctrl − / Ctrl 0; "Ajustar" alterna ancho y página', async () => {
    const user = await abrirVisor()

    await user.click(screen.getByRole('button', { name: 'Acercar' }))
    expect(screen.getByText('110%')).toBeInTheDocument()
    await user.keyboard('{Control>}-{/Control}')
    expect(screen.getByText('100%')).toBeInTheDocument()
    await user.keyboard('{Control>}{+}{/Control}')
    await user.keyboard('{Control>}{+}{/Control}')
    expect(screen.getByText('120%')).toBeInTheDocument()
    await user.keyboard('{Control>}0{/Control}')
    expect(screen.getByText('100%')).toBeInTheDocument()

    // jsdom mide 2000 de ancho: "ancho" topa en el máximo (200%) y el botón
    // pasa a ofrecer "página".
    await user.click(screen.getByRole('button', { name: 'Ajustar al ancho' }))
    expect(screen.getByText('200%')).toBeInTheDocument()
    screen.getByRole('button', { name: 'Ajustar a la página' })
  })

  it('←/→/PgUp/PgDn/Inicio/Fin navegan las páginas y Enter abre el modelo de la página actual', async () => {
    const user = await abrirVisor()

    await user.keyboard('{ArrowRight}')
    expect(paginaEscrita()).toBe('2')
    await user.keyboard('{End}')
    expect(paginaEscrita()).toBe('3')
    await user.keyboard('{PageUp}')
    expect(paginaEscrita()).toBe('2')
    await user.keyboard('{Home}')
    expect(paginaEscrita()).toBe('1')
    await user.keyboard('{PageDown}{ArrowLeft}{ArrowLeft}')
    expect(paginaEscrita()).toBe('1')

    await user.keyboard('{ArrowRight}{Enter}')
    await screen.findByText('Control Packing UL -- MOD-B')
  })

  it('Escape desde un modelo vuelve a las hojas en la MISMA posición de scroll', async () => {
    const user = await abrirVisor()
    const area = screen.getByLabelText('Página 1 de 3').closest('.overflow-auto') as HTMLElement
    area.scrollTop = 340

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Control Packing UL -- MOD-A')
    area.scrollTop = 0 // el contenido corto de un modelo no tiene scroll propio

    await user.keyboard('{Escape}')
    await screen.findByLabelText('Página 1 de 3')
    expect((screen.getByLabelText('Página 1 de 3').closest('.overflow-auto') as HTMLElement).scrollTop).toBe(340)
  })

  it('con un modelo abierto muestra "N de M", habilita/deshabilita las flechas en los extremos y ofrece saltar a otro modelo', async () => {
    const user = await abrirVisor()

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Control Packing UL -- MOD-A')

    expect(screen.getByText('1 de 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Modelo anterior' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Modelo siguiente' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: 'Alejar' })).not.toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Saltar a un modelo'), 'MOD-C')
    await screen.findByText('Control Packing UL -- MOD-C')
    expect(screen.getByText('3 de 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Modelo siguiente' })).toBeDisabled()
  })

  it('con un modelo abierto, ← / → cambian de modelo y Escape vuelve a las hojas', async () => {
    const user = await abrirVisor()
    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Control Packing UL -- MOD-A')

    await user.keyboard('{ArrowRight}')
    await screen.findByText('Control Packing UL -- MOD-B')

    await user.keyboard('{Escape}')
    await screen.findByLabelText('Página 1 de 3')
    expect(screen.queryByText(/Control Packing UL --/)).not.toBeInTheDocument()
  })

  it('con un modal abierto (p. ej. la cámara), ←/→ no cambian de modelo -- evita perder tomas en curso', async () => {
    const user = await abrirVisor()
    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Control Packing UL -- MOD-A')

    // Simula un modal abierto ENCIMA (la cámara real es `aria-modal="true"`;
    // no hace falta montarla de verdad para probar la guardia del listener).
    const modal = document.createElement('div')
    modal.setAttribute('aria-modal', 'true')
    document.body.appendChild(modal)
    try {
      await user.keyboard('{ArrowRight}')
      expect(screen.queryByText('Control Packing UL -- MOD-B')).not.toBeInTheDocument()
      screen.getByText('Control Packing UL -- MOD-A')
    } finally {
      modal.remove()
    }
  })

  it('las miniaturas resaltan la página actual, un clic salta y el botón de la barra las oculta', async () => {
    const user = await abrirVisor()

    const miniaturas = screen.getByRole('navigation', { name: 'Miniaturas de las páginas' })
    expect(screen.getByRole('button', { name: 'Ir a la página 1' })).toHaveAttribute('aria-current', 'page')

    await user.click(screen.getByRole('button', { name: 'Ir a la página 3' }))
    expect(paginaEscrita()).toBe('3')
    expect(screen.getByRole('button', { name: 'Ir a la página 3' })).toHaveAttribute('aria-current', 'page')

    await user.click(screen.getByRole('button', { name: 'Ocultar miniaturas' }))
    expect(miniaturas).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Mostrar miniaturas' }))
    screen.getByRole('navigation', { name: 'Miniaturas de las páginas' })
  })

  it('el menú ⋮ cambia entre "Solo nuevos" y "Todos" y abre los atajos de teclado', async () => {
    const user = await abrirVisor()

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    // "Todos" es el valor de siempre; "Solo nuevos" es la opción que hay que elegir.
    expect(screen.getByRole('menuitemradio', { name: /Todos/ })).toHaveAttribute('aria-checked', 'true')
    await user.click(screen.getByRole('menuitemradio', { name: /Solo nuevos/ }))
    expect(api.catalogoPacking).toHaveBeenLastCalledWith('P2026', 1, false)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    await user.click(screen.getByRole('menuitem', { name: /Atajos de teclado/ }))
    screen.getByRole('dialog', { name: 'Atajos de teclado' })
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Atajos de teclado' })).not.toBeInTheDocument()
  })

  it('Escape cierra el menú ⋮ sin tocar el modelo abierto', async () => {
    const user = await abrirVisor()
    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Control Packing UL -- MOD-A')

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    screen.getByText('Control Packing UL -- MOD-A')
  })

  it('Ctrl+F abre el buscador, resalta las hojas que coinciden y salta entre ellas (Enter, Shift+Enter, ↑, Escape)', async () => {
    const user = await abrirVisor()
    await user.keyboard('{Control>}f{/Control}')
    const campo = screen.getByLabelText('Buscar en el packing')
    expect(campo).toHaveFocus()

    await user.type(campo, 'mod-')
    screen.getByText('1 de 3')
    expect(paginaEscrita()).toBe('1')
    expect(screen.getByLabelText('Página 1 de 3')).toHaveAttribute('data-coincidencia', 'actual')
    expect(screen.getByLabelText('Página 2 de 3')).toHaveAttribute('data-coincidencia', 'si')

    await user.keyboard('{Enter}')
    screen.getByText('2 de 3')
    expect(paginaEscrita()).toBe('2')
    await user.keyboard('{Shift>}{Enter}{/Shift}')
    screen.getByText('1 de 3')
    await user.keyboard('{ArrowUp}') // da la vuelta al principio
    screen.getByText('3 de 3')
    expect(paginaEscrita()).toBe('3')

    await user.keyboard('{Escape}')
    expect(screen.queryByLabelText('Buscar en el packing')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Página 3 de 3')).not.toHaveAttribute('data-coincidencia')
  })

  it('la búsqueda ignora mayúsculas y tildes, mira SKU y descripción, y avisa cuando no hay resultados', async () => {
    const user = await abrirVisor()
    await user.click(screen.getByRole('button', { name: 'Buscar' }))
    const campo = screen.getByLabelText('Buscar en el packing')

    await user.type(campo, 'AGUITA')
    screen.getByText('1 de 1')
    expect(paginaEscrita()).toBe('2') // MOD-B es el de la descripción

    await user.clear(campo)
    await user.type(campo, 'x-77') // por SKU
    screen.getByText('1 de 1')

    await user.clear(campo)
    await user.type(campo, 'zzz')
    screen.getByText('Sin resultados')
    expect(screen.getByRole('button', { name: 'Coincidencia siguiente' })).toBeDisabled()
    expect(paginaEscrita()).toBe('2') // sin coincidencias no se mueve
  })

  it('Imprimir llama a window.print y solo existe en la vista de hojas', async () => {
    const imprimir = vi.fn()
    window.print = imprimir
    const user = await abrirVisor()

    await user.click(screen.getByRole('button', { name: 'Imprimir' }))
    expect(imprimir).toHaveBeenCalledTimes(1)

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Control Packing UL -- MOD-A')
    expect(screen.queryByRole('button', { name: 'Imprimir' })).not.toBeInTheDocument()
  })

  it('el informe ofrece original / medio / bajo con su peso y baja el elegido (2026-10-09)', async () => {
    const user = await abrirVisor()
    vi.mocked(api.vistaPreviaInforme).mockImplementation(async (_p, _n, areas) => vistaFalsa(areas))
    vi.mocked(api.descargarInformeMarketing).mockResolvedValue(undefined)
    vi.mocked(api.opcionesPesoInforme).mockResolvedValue([
      { calidad: 'original', etiqueta: 'Original', bytes: 150 * 1024 * 1024, exacto: false },
      { calidad: 'medio', etiqueta: 'Medio', bytes: 80 * 1024 * 1024, exacto: false },
      { calidad: 'bajo', etiqueta: 'Bajo', bytes: 30 * 1024 * 1024, exacto: false },
    ])

    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    await user.click(screen.getByRole('menuitem', { name: 'Informe completo' }))
    const dialogo = await screen.findByRole('dialog', { name: 'Vista previa: Informe completo' })
    const original = await within(dialogo).findByRole('radio', { name: /Original · ≈ 150 MB/ })
    expect(original).toBeChecked()
    expect(within(dialogo).getByText(/no cabe en Thunderbird/)).toBeInTheDocument() // 150 MB > 121 MB
    await user.click(within(dialogo).getByRole('radio', { name: /Bajo · ≈ 30,0 MB/ }))
    await user.click(within(dialogo).getByRole('button', { name: '⬇ Descargar este PDF' }))

    await waitFor(() => expect(api.descargarInformeMarketing).toHaveBeenCalledWith('P2026', 1, [], undefined, 'bajo', false))
  })

  it('Descargar ofrece los tres informes: cada uno abre primero la vista previa y se baja desde ahí', async () => {
    const user = await abrirVisor()
    vi.mocked(api.vistaPreviaInforme).mockImplementation(async (_p, _n, areas) => vistaFalsa(areas))
    vi.mocked(api.descargarInformeMarketing).mockResolvedValue(undefined)

    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    expect(screen.getAllByRole('menuitem').map((b) => b.textContent)).toEqual(
      ['Informe completo', 'Informe ID (marketing)', 'Informe CCA y BIDATA'])
    await user.click(screen.getByRole('menuitem', { name: 'Informe CCA y BIDATA' }))
    const dialogo = await screen.findByRole('dialog', { name: 'Vista previa: Informe CCA y BIDATA' })
    await within(dialogo).findByRole('img', { name: 'Hoja 1 de 2: MOD-A' })
    expect(api.vistaPreviaInforme).toHaveBeenCalledWith('P2026', 1, ['CCA', 'BIDATA'], {}, expect.anything(), false)
    expect(api.descargarInformeMarketing).not.toHaveBeenCalled() // nada se baja sin ver la vista previa
    await user.click(within(dialogo).getByRole('button', { name: '⬇ Descargar este PDF' }))
    await waitFor(() => expect(api.descargarInformeMarketing).toHaveBeenCalledWith('P2026', 1, ['CCA', 'BIDATA'], undefined, 'original', false))
    await user.click(within(dialogo).getByRole('button', { name: 'Cerrar' }))
    expect(screen.queryByRole('dialog', { name: /Vista previa/ })).not.toBeInTheDocument()

    vi.mocked(api.vistaPreviaInforme).mockRejectedValueOnce(new Error('Ningún modelo de este packing tiene observaciones de ID.'))
    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    await user.click(screen.getByRole('menuitem', { name: 'Informe ID (marketing)' }))
    const otro = await screen.findByRole('dialog', { name: 'Vista previa: Informe ID (marketing)' })
    expect(await within(otro).findByRole('alert')).toHaveTextContent('Ningún modelo de este packing tiene observaciones de ID.')
    expect(api.vistaPreviaInforme).toHaveBeenLastCalledWith('P2026', 1, ['ID'], {}, expect.anything(), false)
  })

  it('Pantalla completa solo aparece si el navegador la soporta y pide pantalla completa del marco', async () => {
    const user = await abrirVisor()
    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    expect(screen.queryByRole('menuitem', { name: /Pantalla completa/ })).not.toBeInTheDocument() // jsdom: sin soporte
    await user.keyboard('{Escape}')

    const pedir = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(document, 'fullscreenEnabled', { configurable: true, value: true })
    HTMLElement.prototype.requestFullscreen = pedir
    try {
      await user.click(screen.getByRole('button', { name: 'Ajustar al ancho' })) // fuerza un render con el soporte ya declarado
      await user.click(screen.getByRole('button', { name: 'Más opciones' }))
      await user.click(screen.getByRole('menuitem', { name: 'Pantalla completa' }))
      expect(pedir).toHaveBeenCalledTimes(1)
    } finally {
      Reflect.deleteProperty(document, 'fullscreenEnabled')
      Reflect.deleteProperty(HTMLElement.prototype, 'requestFullscreen')
    }
  })

  it('al imprimir (botón o Ctrl+P) fuerza el tema claro y lo restaura al terminar', async () => {
    document.documentElement.setAttribute('data-theme', 'luna')
    try {
      await abrirVisor()
      act(() => { window.dispatchEvent(new Event('beforeprint')) })
      expect(document.documentElement.getAttribute('data-theme')).toBe('sol')
      act(() => { window.dispatchEvent(new Event('afterprint')) })
      expect(document.documentElement.getAttribute('data-theme')).toBe('luna')
    } finally {
      document.documentElement.removeAttribute('data-theme')
    }
  })
})

// QC-A (2026-09-25, plan de control de calidad sin WhatsApp/Word): el veredicto
// de un toque vive en la propia hoja. Cuenta de toques que se prueba acá:
// conforme = 1 (✓ Conforme); con observación = 4 (⚠ Observación, chip,
// 📷 evidencia, Guardar observación).
describe('FotosFuentesPlantillaPage -- veredicto de calidad en la hoja (QC-A)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.opcionesPesoInforme).mockReset()
  })

  type Obs = import('../../api/fotosFuentes').Observaciones
  function tarjetas(observaciones: Record<string, Obs> = {}) {
    return ['MOD-A', 'MOD-B', 'MOD-C'].map((modelo) => ({
      modelo, sku: null, descripcion: null, excel_row: 1,
      tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado: 'rojo' as const,
      observaciones: observaciones[modelo] ?? { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0, fotos_packing: 3,
    }))
  }
  async function abrir(observaciones: Record<string, Obs> = {}) {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tarjetas(observaciones) })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    const user = userEvent.setup()
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')
    await screen.findByLabelText('Página 1 de 3')
    return user
  }
  const hoja = (n: number) => screen.getByLabelText(`Página ${n} de 3`)
  const sello = (n: number) => within(hoja(n)).getByRole('status', { name: 'Veredicto de calidad' })
  const paginaEscrita = () => (screen.getByLabelText('Ir a la página', { selector: 'input' }) as HTMLInputElement).value
  function respuesta(obs: Obs): EstadoCaptura {
    return { ...estadoVacio(), observaciones: obs }
  }

  it('las hojas arrancan pendientes y la barra cuenta "N de M revisados"', async () => {
    await abrir({ 'MOD-B': { chips: [], texto: '', veredicto: 'CONFORME', revisado_por: 'MLUIS' } })
    expect(sello(1)).toHaveAttribute('data-veredicto', 'PENDIENTE')
    expect(sello(2)).toHaveAttribute('data-veredicto', 'CONFORME')
    expect(sello(2)).toHaveTextContent('Revisó MLUIS')
    screen.getByText('1 de 3 revisados')
  })

  it('MARKETING mira las hojas con su veredicto, sin botones de revisión ni chat del equipo', async () => {
    sesion.role = 'MARKETING'
    try {
      await abrir({ 'MOD-B': { chips: [], texto: '', veredicto: 'CONFORME', revisado_por: 'MLUIS' } })
      expect(within(hoja(2)).getByText(/MLUIS/)).toBeInTheDocument()
      expect(screen.queryByRole('status', { name: 'Veredicto de calidad' })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Conforme/ })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Chat del packing/ })).not.toBeInTheDocument()
      expect(within(hoja(1)).queryByRole('button', { name: /MOD-A/ })).not.toBeInTheDocument()
    } finally {
      sesion.role = 'CONTROL_CALIDAD'
    }
  })

  it('IMPORTACIONES mira las hojas sin botones de revisión, pero sí conversa en el chat', async () => {
    sesion.role = 'IMPORTACIONES'
    try {
      await abrir({})
      expect(screen.queryByRole('button', { name: /Conforme/ })).not.toBeInTheDocument()
      expect(screen.getByRole('button', { name: /Chat del packing/ })).toBeInTheDocument()
    } finally {
      sesion.role = 'CONTROL_CALIDAD'
    }
  })

  it('muestra lo que dice importaciones y propone la medida tomada en otro packing', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tarjetas().map((t, i) => (i ? t : {
      ...t, medidas: {},
      importacion: { descripcion: 'X', unidad: 'PCS', cantidad: 100, cajas: 10, por_caja: 10, largo: 50, ancho: 40, alto: 30,
        peso_caja: 20, peso_unidad: 2, nota: null, filas: 2 },
      medidas_previas: { peso_kg: 1.25, medidas: '12 x 8 x 6.5', origen: 'P2026-90', registrado_por: 'MLUIS' },
    })) })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')
    await screen.findByLabelText('Página 1 de 3')

    within(hoja(1)).getByText('100 PCS · 10 cajas de 10 · 50 × 40 × 30 cm · 2 kg/und · 20 kg/caja')
    within(hoja(1)).getByText(/^Ya medido en P2026-90 \(MLUIS\)\. Confírmalo o corrígelo\./)
    expect(within(hoja(1)).getByLabelText('Peso (kg)')).toHaveValue('1.25')
    expect(within(hoja(1)).getByLabelText('Medidas (cm): largo x ancho x alto')).toHaveValue('12 x 8 x 6.5')
    expect(within(hoja(2)).queryByText(/Importaciones:/)).not.toBeInTheDocument()

    // Lo propuesto no se guarda solo: hace falta confirmarlo.
    await userEvent.setup().click(within(hoja(1)).getByRole('button', { name: '✓ Confirmar' }))
    expect(api.guardarMedidas).toHaveBeenCalledWith(
      { modo: 'packing', prefijo: 'P2026', numero: 1 }, 'MOD-A', { peso_kg: '1.25', medidas: '12 x 8 x 6.5' },
    )
  })

  it('medidas y peso se guardan solos, primero las medidas, y nunca a medio escribir', async () => {
    const user = await abrir()
    vi.mocked(api.guardarMedidas).mockResolvedValue({
      ...estadoVacio(), medidas: { peso_kg: null, medidas: '40 x 30 x 20', registrado_por: 'MLUIS' },
    })
    await user.click(within(hoja(1)).getByText('Medidas y peso'))
    const medidas = within(hoja(1)).getByLabelText('Medidas (cm): largo x ancho x alto')
    const peso = within(hoja(1)).getByLabelText('Peso (kg)')
    expect(medidas.compareDocumentPosition(peso) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(hoja(1)).queryByRole('button', { name: /Guardar medidas/ })).not.toBeInTheDocument()

    await user.type(medidas, '40x30')
    await user.tab() // salir del campo incompleto no manda nada
    expect(api.guardarMedidas).not.toHaveBeenCalled()
    within(hoja(1)).getByText('Se guarda solo al completar largo x ancho x alto.')

    await user.type(medidas, 'x20')
    await user.tab()
    await waitFor(() => expect(medidas).toHaveValue('40 x 30 x 20')) // como lo dejó el servidor
    expect(api.guardarMedidas).toHaveBeenCalledTimes(1)
    expect(api.guardarMedidas).toHaveBeenCalledWith(
      { modo: 'packing', prefijo: 'P2026', numero: 1 }, 'MOD-A', { peso_kg: '', medidas: '40x30x20' },
    )
  })

  it('varias cajas: cada una con sus medidas, su peso y sus fotos; la primera hereda lo ya medido', async () => {
    vi.mocked(api.fotoLlegadaUrl).mockImplementation((_p, _n, _m, _g, v, _o, i) => `/llego/${i}/${v}`)
    const [a, ...resto] = tarjetas()
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [{ ...a, llegada_vs: ['v9', 'v7'], tiene_llegada: true, medidas: { peso_kg: 30, medidas: '40 x 30 x 20', registrado_por: 'MLUIS' } }, ...resto],
    })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    // El servidor devuelve lo mismo que recibió, con la foto de la primera caja (la versión 'v7').
    vi.mocked(api.guardarMedidas).mockImplementation(async (_p, _m, x) => ({
      ...estadoVacio(),
      medidas: {
        peso_kg: null, medidas: null, registrado_por: 'MLUIS',
        cajas: x.cajas?.map((c, i) => ({ id: c.id, nombre: c.nombre, peso_kg: Number(c.peso_kg.replace(',', '.')) || null, medidas: c.medidas || null, fotos: i === 0 ? ['v7'] : [] })),
      },
    }))
    const user = userEvent.setup()
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')
    await user.click(await within(await screen.findByLabelText('Página 1 de 3')).findByRole('button', { name: '📦 Viene en varias cajas' }))

    const caja2 = await within(hoja(1)).findByRole('listitem', { name: 'Caja 2' })
    await waitFor(() => expect(within(hoja(1)).getByAltText('Foto de la caja 1')).toHaveAttribute('src', '/llego/1/v7'))
    await user.type(within(caja2).getByLabelText('Peso (kg)'), '12,5')
    await user.tab()
    await waitFor(() => expect(api.guardarMedidas).toHaveBeenCalledTimes(2))
    expect(vi.mocked(api.guardarMedidas).mock.calls[1][2].cajas).toMatchObject([
      { peso_kg: '30', medidas: '40 x 30 x 20' }, { peso_kg: '12,5', medidas: '' },
    ])
    expect(await within(hoja(1)).findByText('Peso total: 42,5 kg')).toBeInTheDocument()
    expect(within(hoja(1)).getByText('📦 2 cajas')).toBeInTheDocument()

    // La foto de una caja sube a Producto, con su caja.
    vi.mocked(api.agregarFoto).mockResolvedValue({ ...estadoVacio(), indice_agregado: 2 })
    await user.click(within(hoja(1)).getByRole('button', { name: 'Foto de la caja 2' }))
    const foto = new File(['x'], 'caja.jpg', { type: 'image/jpeg' })
    await user.upload(hoja(1).querySelector<HTMLInputElement>('input[type="file"]')!, foto)
    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalled())
    const enviada = vi.mocked(api.agregarFoto).mock.calls[0]
    expect([enviada[2], enviada[7]]).toEqual(['ALLI', vi.mocked(api.guardarMedidas).mock.calls[1][2].cajas![1].id])
  })

  it('historial: dice quién puso y quién quitó la observación, recién al abrirlo', async () => {
    vi.mocked(api.historialObservaciones).mockResolvedValue([
      { usuario: 'ANA', fecha: '2026-12-12T15:00:00+00:00', accion: 'QUITO', datos: { veredicto: 'OBSERVACION', chips: ['Caja Rota (CCA)'], texto: '' } },
      { usuario: 'MLUIS', fecha: '2026-12-12T14:00:00+00:00', accion: 'PUSO', datos: { veredicto: 'OBSERVACION', chips: ['Caja Rota (CCA)'], texto: '', detalles: { 'Caja Rota (CCA)': 'esquina' } } },
    ])
    const user = await abrir()
    expect(api.historialObservaciones).not.toHaveBeenCalled()
    await user.click(within(hoja(1)).getByText('🕘 Historial de observaciones'))
    const filas = await within(hoja(1)).findAllByRole('listitem')
    expect(filas.map((f) => f.textContent)).toEqual([
      expect.stringContaining('ANA quitó: Caja Rota (CCA)'), expect.stringContaining('MLUIS puso: Caja Rota (CCA): esquina'),
    ])
  })

  it('si las medidas no se guardan, lo escrito se queda y se puede reintentar', async () => {
    const user = await abrir()
    vi.mocked(api.guardarMedidas).mockRejectedValueOnce(new Error('sin conexión'))
    await user.click(within(hoja(1)).getByText('Medidas y peso'))
    await user.type(within(hoja(1)).getByLabelText('Peso (kg)'), '2,5')
    await user.tab()
    const reintentar = await within(hoja(1)).findByRole('button', { name: 'Reintentar' })
    screen.getByText('No se pudo guardar las medidas de MOD-A: sin conexión')
    expect(within(hoja(1)).getByLabelText('Peso (kg)')).toHaveValue('2,5')
    vi.mocked(api.guardarMedidas).mockResolvedValue({ ...estadoVacio(), medidas: { peso_kg: 2.5, medidas: null, registrado_por: 'MLUIS' } })
    await user.click(reintentar)
    await waitFor(() => expect(within(hoja(1)).getByLabelText('Peso (kg)')).toHaveValue('2.5'))
  })

  it('✓ Conforme: UN toque guarda el veredicto (sin chips ni nota), pinta el sello y pasa a la siguiente pendiente', async () => {
    const user = await abrir({ 'MOD-B': { chips: [], texto: '', veredicto: 'CONFORME' } }) // la 2 ya está revisada
    vi.mocked(api.guardarVeredicto).mockResolvedValue(respuesta({ chips: [], texto: '', veredicto: 'CONFORME', revisado_por: 'MLUIS', revisado_at: '2026-09-25T18:00:00+00:00' }))

    await user.click(within(hoja(1)).getByRole('button', { name: '✓ Sin observaciones' })) // el único toque

    expect(api.guardarVeredicto).toHaveBeenCalledWith(
      { modo: 'packing', prefijo: 'P2026', numero: 1 }, 'MOD-A', 'CONFORME', [], '', undefined,
    )
    expect(sello(1)).toHaveAttribute('data-veredicto', 'CONFORME')
    screen.getByText('2 de 3 revisados')
    // De la 1 salta a la 3: la 2 ya estaba revisada.
    await waitFor(() => expect(paginaEscrita()).toBe('3'))
    await waitFor(() => expect(sello(1)).toHaveTextContent('Revisó MLUIS')) // dato del servidor
  })

  it('⚠ Observación: chips + nota + Guardar (4 toques con la foto) -- Guardar exige al menos un motivo', async () => {
    const user = await abrir()
    vi.mocked(api.guardarVeredicto).mockResolvedValue(respuesta({ chips: ['Accesorio faltante (CCA)'], texto: 'Falta el cable', veredicto: 'OBSERVACION' }))

    await user.click(within(hoja(1)).getByRole('button', { name: '⚠ Observación' })) // toque 1
    const guardar = within(hoja(1)).getByRole('button', { name: 'Guardar observación' })
    expect(guardar).toBeDisabled()
    within(hoja(1)).getByText('Elegí al menos un motivo.')

    await user.click(within(hoja(1)).getByRole('button', { name: 'Accesorio faltante (CCA)' })) // toque 2
    expect(guardar).toBeEnabled()
    await user.type(within(hoja(1)).getByLabelText('Detalle de Accesorio faltante (CCA)'), 'Falta el cable')
    // Opcional: se revisaron 3 cajas y el problema estaba en 1.
    await user.type(within(hoja(1)).getByLabelText('Cajas revisadas'), '3')
    await user.type(within(hoja(1)).getByLabelText('Con observación'), '1')
    await user.click(guardar) // toque 4 (el 3 es la foto de evidencia)

    expect(api.guardarVeredicto).toHaveBeenCalledWith(
      { modo: 'packing', prefijo: 'P2026', numero: 1 }, 'MOD-A', 'OBSERVACION', ['Accesorio faltante (CCA)'], '',
      { cajas_revisadas: '3', cajas_con_observacion: '1', detalles: { 'Accesorio faltante (CCA)': 'Falta el cable' } },
    )
    expect(sello(1)).toHaveAttribute('data-veredicto', 'OBSERVACION')
    expect(sello(1)).toHaveTextContent('Falta el cable')
    expect(within(hoja(1)).queryByRole('group', { name: 'Observación' })).not.toBeInTheDocument() // se plegó
  })

  it('pasar de OBSERVACIÓN a conforme pide confirmar (borra motivos y nota); cancelar no guarda nada', async () => {
    const user = await abrir({ 'MOD-A': { chips: ['Caja Rota (CCA)'], texto: 'x', veredicto: 'OBSERVACION' } })
    vi.mocked(api.guardarVeredicto).mockResolvedValue(respuesta({ chips: [], texto: '', veredicto: 'CONFORME' }))

    await user.click(within(hoja(1)).getByRole('button', { name: '✓ Sin observaciones' }))
    await user.click(await screen.findByRole('button', { name: 'Cancelar' }))
    expect(api.guardarVeredicto).not.toHaveBeenCalled()
    expect(sello(1)).toHaveAttribute('data-veredicto', 'OBSERVACION')

    await user.click(within(hoja(1)).getByRole('button', { name: '✓ Sin observaciones' }))
    await user.click(await screen.findByRole('button', { name: 'Sin observaciones' }))
    expect(api.guardarVeredicto).toHaveBeenCalledWith(expect.anything(), 'MOD-A', 'CONFORME', [], '', undefined)
  })

  it('"Quitar observación" (hecha por error) confirma y deja el modelo pendiente', async () => {
    const user = await abrir({ 'MOD-A': { chips: ['Caja Rota (CCA)'], texto: 'x', veredicto: 'OBSERVACION' } })
    vi.mocked(api.guardarVeredicto).mockResolvedValue(respuesta({ chips: [], texto: '' }))

    await user.click(within(hoja(1)).getByRole('button', { name: 'Quitar observación' }))
    await user.click(await screen.findByRole('button', { name: 'Quitar revisión' }))
    expect(api.guardarVeredicto).toHaveBeenCalledWith(expect.anything(), 'MOD-A', 'PENDIENTE', [], '', undefined)
    await waitFor(() => expect(sello(1)).toHaveAttribute('data-veredicto', 'PENDIENTE'))
  })

  it('si el servidor rechaza el veredicto, se restaura la hoja y se avisa arriba con el nombre del modelo', async () => {
    const user = await abrir()
    vi.mocked(api.guardarVeredicto).mockRejectedValue(new Error('Una observación necesita al menos un motivo.'))

    await user.click(within(hoja(1)).getByRole('button', { name: '✓ Sin observaciones' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo guardar el veredicto de MOD-A: Una observación necesita al menos un motivo.')
    await waitFor(() => expect(sello(1)).toHaveAttribute('data-veredicto', 'PENDIENTE'))
    screen.getByText('0 de 3 revisados')
  })

  it('"Solo pendientes" oculta las hojas revisadas (y la píldora/miniaturas cuentan solo las visibles)', async () => {
    const user = await abrir({ 'MOD-A': { chips: [], texto: '', veredicto: 'CONFORME' } })
    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    await user.click(screen.getByRole('menuitemradio', { name: /Solo pendientes/ }))

    expect(screen.queryByLabelText('Página 3 de 3')).not.toBeInTheDocument()
    screen.getByLabelText('Página 2 de 2')
    screen.getByText('/ 2')
    expect(screen.getAllByRole('button', { name: /^Ir a la página \d+$/ })).toHaveLength(2)
    screen.getByText('1 de 3 revisados') // el conteo sigue siendo del packing completo

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    await user.click(screen.getByRole('menuitemradio', { name: /Todas las hojas/ }))
    screen.getByLabelText('Página 3 de 3')
  })

  it('las miniaturas se marcan ✓ (conforme) y ⚠ (observación); el estado rojo/ámbar/verde no cambia', async () => {
    await abrir({
      'MOD-A': { chips: [], texto: '', veredicto: 'CONFORME' },
      'MOD-C': { chips: ['Caja Rota (CCA)'], texto: '', veredicto: 'OBSERVACION' },
    })
    const miniaturas = screen.getByRole('navigation', { name: 'Miniaturas de las páginas' })
    expect(within(within(miniaturas).getByRole('button', { name: 'Ir a la página 1' })).getByLabelText('conforme')).toBeInTheDocument()
    expect(within(within(miniaturas).getByRole('button', { name: 'Ir a la página 3' })).getByLabelText('con observación')).toBeInTheDocument()
    expect(within(within(miniaturas).getByRole('button', { name: 'Ir a la página 2' })).queryByLabelText('conforme')).not.toBeInTheDocument()
    // Sigue mostrando el estado de fotos ("SIN FUENTES") aparte del veredicto.
    expect(within(hoja(1)).getByText('SIN FUENTES')).toBeInTheDocument()
  })

  it('📷 de la hoja sube al grupo de llegada (ALLI) del modelo, sin entrar a CapturaPanel, y refresca el catálogo al terminar', async () => {
    const user = await abrir()
    vi.mocked(api.agregarFoto).mockResolvedValue({ ...estadoVacio(), indice_agregado: 0 })
    const llamadasCatalogo = vi.mocked(api.catalogoPacking).mock.calls.length

    // jsdom no tiene getUserMedia: cae a la cámara del sistema (input de archivo), mismo camino que CapturaPanel.
    await user.click(within(hoja(2)).getByRole('button', { name: 'Tomar foto del producto' }))
    const foto = new File(['x'], 'foto.jpg', { type: 'image/jpeg' })
    await user.upload(hoja(2).querySelector('input[type="file"]') as HTMLInputElement, foto)

    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledWith(
      { modo: 'packing', prefijo: 'P2026', numero: 1 }, 'MOD-B', 'ALLI', foto, undefined, undefined, expect.any(String), undefined,
    ))
    await waitFor(() => expect(vi.mocked(api.catalogoPacking).mock.calls.length).toBeGreaterThan(llamadasCatalogo))
    expect(screen.queryByText(/Control Packing UL --/)).not.toBeInTheDocument() // nunca se abrió el modelo
  })

  it('la foto de evidencia de la observación sube a su propia carpeta (OBS), no a Producto', async () => {
    const user = await abrir()
    vi.mocked(api.agregarFoto).mockResolvedValue({ ...estadoVacio(), indice_agregado: 0 })

    await user.click(within(hoja(2)).getByRole('button', { name: '⚠ Observación' }))
    await user.click(within(hoja(2)).getByRole('button', { name: '📷 Foto de evidencia' }))
    const foto = new File(['x'], 'evidencia.jpg', { type: 'image/jpeg' })
    await user.upload(hoja(2).querySelector('input[type="file"]') as HTMLInputElement, foto)

    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledWith(
      { modo: 'packing', prefijo: 'P2026', numero: 1 }, 'MOD-B', 'OBS', foto, undefined, undefined, expect.any(String), undefined,
    ))
  })

  it('cada motivo tiene su 📷: la foto queda como evidencia de ESE motivo, y su detalle se sugiere en el siguiente modelo', async () => {
    localStorage.clear()
    const user = await abrir()
    vi.mocked(api.agregarFoto).mockResolvedValue({ ...estadoVacio(), indice_agregado: 0 })
    vi.mocked(api.guardarVeredicto).mockResolvedValue(respuesta({ chips: ['Observación de caja (CCA)'], texto: '', veredicto: 'OBSERVACION' }))

    await user.click(within(hoja(1)).getByRole('button', { name: '⚠ Observación' }))
    await user.click(within(hoja(1)).getByRole('button', { name: 'Observación de caja (CCA)' }))
    await user.click(within(hoja(1)).getByRole('button', { name: 'Foto de evidencia de Observación de caja (CCA)' }))
    const foto = new File(['x'], 'maletin.jpg', { type: 'image/jpeg' })
    await user.upload(hoja(1).querySelector('input[type="file"]') as HTMLInputElement, foto)
    await waitFor(() => expect(api.agregarFoto).toHaveBeenCalledWith(
      { modo: 'packing', prefijo: 'P2026', numero: 1 }, 'MOD-A', 'OBS', foto, undefined, 'Observación de caja (CCA)', expect.any(String), undefined,
    ))

    await user.type(within(hoja(1)).getByLabelText('Detalle de Observación de caja (CCA)'), 'Maletín abierto')
    await user.click(within(hoja(1)).getByRole('button', { name: 'Guardar observación' }))

    await user.click(within(hoja(2)).getByRole('button', { name: '⚠ Observación' }))
    await user.click(within(hoja(2)).getByRole('button', { name: 'Observación de caja (CCA)' }))
    await user.click(within(hoja(2)).getByRole('button', { name: '↺ Maletín abierto' }))
    expect(within(hoja(2)).getByLabelText('Detalle de Observación de caja (CCA)')).toHaveValue('Maletín abierto')
  })

  it('la cámara de la hoja: desplegable Producto (alimenta "Llegó") / Manual / Especificaciones y Evidencia aparte, sin abrir la captura completa', async () => {
    const user = await abrir()
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true, value: { getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [] }) },
    })
    HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
    try {
      await user.click(within(hoja(1)).getByRole('button', { name: 'Tomar foto del producto' }))
      const camara = await screen.findByRole('dialog', { name: 'Cámara' })
      within(camara).getByRole('button', { name: 'Evidencia' })
      expect(within(camara).queryByRole('button', { name: 'Manual' })).not.toBeInTheDocument() // plegado

      await user.click(within(camara).getByRole('button', { name: 'Producto' }))
      const menu = within(camara).getByRole('menu', { name: 'Tipo de foto' })
      // Cada opción trae su regla debajo del nombre (qué se espera de ese tipo de foto).
      expect(within(menu).getByRole('menuitemradio', { name: /^Producto/ })).toBeChecked()
      within(menu).getByText('1 Modelo en la caja · 2 Caja como llegó · 3 Producto como viene · 4 Modelo, accesorios y etiquetas')
      within(menu).getByRole('menuitemradio', { name: /^Especificaciones/ })
      await user.click(within(menu).getByRole('menuitemradio', { name: /^Manual/ }))
      // El botón pasa a mostrar el elegido y el desplegable se cierra.
      within(camara).getByRole('button', { name: 'Manual' })
      expect(within(camara).queryByRole('menu')).not.toBeInTheDocument()
      expect(within(camara).queryByRole('button', { name: /Escáner/ })).not.toBeInTheDocument()
    } finally {
      Reflect.deleteProperty(navigator, 'mediaDevices')
    }
  })

  // Los informes van en Descargar; el resumen de calidad (QC-B) queda aparte, en "Más".
  it('"Informe completo": la vista previa avisa mientras se arma el PDF y no se pide dos veces', async () => {
    const user = await abrir()
    let terminar: () => void = () => {}
    vi.mocked(api.vistaPreviaInforme).mockImplementation(async (_p, _n, areas) => vistaFalsa(areas))
    vi.mocked(api.descargarInformeMarketing).mockReturnValue(new Promise<void>((resolve) => { terminar = resolve }))

    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    await user.click(screen.getByRole('menuitem', { name: 'Informe completo' }))
    const dialogo = await screen.findByRole('dialog', { name: 'Vista previa: Informe completo' })
    await user.click(await within(dialogo).findByRole('button', { name: '⬇ Descargar este PDF' }))

    expect(api.descargarInformeMarketing).toHaveBeenCalledWith('P2026', 1, [], undefined, 'original', false)
    expect(api.descargarInformePacking).not.toHaveBeenCalled()
    expect(within(dialogo).getByRole('button', { name: 'Armando el PDF…' })).toBeDisabled() // sin doble clic
    await act(async () => { terminar() })
    expect(await within(dialogo).findByRole('button', { name: 'Descargado ✓ · Descargar otra vez' })).toBeInTheDocument()
    expect(api.descargarInformeMarketing).toHaveBeenCalledTimes(1)
  })

  it('el resumen de calidad sigue en "Más", respeta "Todos" y los informes ya no están ahí', async () => {
    const user = await abrir()
    vi.mocked(api.descargarInformePacking).mockResolvedValue(undefined)

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    expect(screen.queryByRole('menuitem', { name: /^Informe/ })).not.toBeInTheDocument()
    await user.click(screen.getByRole('menuitem', { name: /Resumen de calidad/ }))

    await waitFor(() => expect(api.descargarInformePacking).toHaveBeenCalledWith('P2026', 1, true, 'original', false))
    expect(api.descargarInformeMarketing).not.toHaveBeenCalled()
  })

  it('el resumen de calidad deja elegir el peso cuando hay versiones más livianas', async () => {
    const user = await abrir()
    vi.mocked(api.descargarInformePacking).mockResolvedValue(undefined)
    vi.mocked(api.opcionesPesoInforme).mockResolvedValue([
      { calidad: 'original', etiqueta: 'Original', bytes: 40 * 1024 * 1024, exacto: true },
      { calidad: 'medio', etiqueta: 'Medio', bytes: 10 * 1024 * 1024, exacto: true },
    ])

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    await user.click(screen.getByRole('menuitem', { name: /Resumen de calidad/ }))
    const dialogo = await screen.findByRole('dialog', { name: 'Peso de Resumen de calidad' })
    expect(api.descargarInformePacking).not.toHaveBeenCalled()
    await user.click(within(dialogo).getByRole('radio', { name: /Medio/ }))
    await user.click(within(dialogo).getByRole('button', { name: '⬇ Descargar' }))

    await waitFor(() => expect(api.descargarInformePacking).toHaveBeenCalledWith('P2026', 1, true, 'medio', false))
  })

  it('al revisar la última hoja pendiente avisa que terminó y ofrece sacar el informe', async () => {
    const user = await abrir({
      'MOD-A': { chips: [], texto: '', veredicto: 'CONFORME' },
      'MOD-B': { chips: [], texto: '', veredicto: 'CONFORME' },
    })
    vi.mocked(api.guardarVeredicto).mockResolvedValue(respuesta({ chips: [], texto: '', veredicto: 'CONFORME' }))
    vi.mocked(api.descargarInformeMarketing).mockResolvedValue(undefined)

    await user.click(within(hoja(3)).getByRole('button', { name: '✓ Sin observaciones' }))

    screen.getByText('3 de 3 revisados')
    screen.getByText(/No quedan hojas pendientes/)
    vi.mocked(api.vistaPreviaInforme).mockImplementation(async (_p, _n, areas) => vistaFalsa(areas))
    await user.click(screen.getByRole('button', { name: 'Sacar informe' }))
    expect(await screen.findByRole('dialog', { name: 'Vista previa: Informe completo' })).toBeInTheDocument()
    expect(api.descargarInformeMarketing).not.toHaveBeenCalled()
  })

  it('sin más de dos fotos de fuentes no deja revisar y dice cuántas faltan', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: tarjetas().map((t) => (t.modelo === 'MOD-A' ? { ...t, fotos_packing: 2 } : t)),
    })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')
    await screen.findByLabelText('Página 1 de 3')

    expect(within(hoja(1)).getByRole('button', { name: '✓ Sin observaciones' })).toBeDisabled()
    within(hoja(1)).getByText(/Faltan 1 foto de Producto, Manual o Especificaciones/)
    expect(within(hoja(2)).getByRole('button', { name: '✓ Sin observaciones' })).toBeEnabled()
  })
})
