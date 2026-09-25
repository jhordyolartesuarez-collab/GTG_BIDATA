// Fase 7 (2026-09-23): la plantilla en ventana propia reusa la tarjeta del
// catálogo y CapturaPanel -- esta prueba solo cubre lo que le agrega a esos
// dos: la barra (packing/resumen/Cerrar) y que tocar una tarjeta abre la
// captura DENTRO de la misma vista (URL propia, sin navegar afuera).
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { FotosFuentesPlantillaPage } from './FotosFuentesPlantillaPage'
import * as api from '../../api/fotosFuentes'
import type { EstadoCaptura } from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes')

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
        <FotosFuentesPlantillaPage />
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

describe('FotosFuentesPlantillaPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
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
        observaciones: { chips: [], texto: '' }, es_new: true, man: 1, espec: 1, alli: 1,
      }],
    })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())

    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')

    screen.getByText('Packing P2026-1')
    await screen.findByText('MOD-A')
    screen.getByText('1 listos · 0 parciales · 0 sin fuentes')

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))

    await screen.findByText('Fotos de fuentes -- MOD-A')
    expect(api.catalogoPacking).toHaveBeenCalledWith('P2026', 1, false)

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
  })

  function tresTarjetas(estado: 'rojo' | 'ambar' | 'verde' = 'rojo') {
    return ['MOD-A', 'MOD-B', 'MOD-C'].map((modelo, i) => ({
      modelo, sku: i === 1 ? 'X-77' : null, descripcion: i === 1 ? 'Bomba de agüita' : null, excel_row: 1,
      tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado,
      observaciones: { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0,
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
    await screen.findByText('Fotos de fuentes -- MOD-B')
  })

  it('Escape desde un modelo vuelve a las hojas en la MISMA posición de scroll', async () => {
    const user = await abrirVisor()
    const area = screen.getByLabelText('Página 1 de 3').closest('.overflow-auto') as HTMLElement
    area.scrollTop = 340

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Fotos de fuentes -- MOD-A')
    area.scrollTop = 0 // el contenido corto de un modelo no tiene scroll propio

    await user.keyboard('{Escape}')
    await screen.findByLabelText('Página 1 de 3')
    expect((screen.getByLabelText('Página 1 de 3').closest('.overflow-auto') as HTMLElement).scrollTop).toBe(340)
  })

  it('con un modelo abierto muestra "N de M", habilita/deshabilita las flechas en los extremos y ofrece saltar a otro modelo', async () => {
    const user = await abrirVisor()

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Fotos de fuentes -- MOD-A')

    expect(screen.getByText('1 de 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Modelo anterior' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Modelo siguiente' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: 'Alejar' })).not.toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Saltar a un modelo'), 'MOD-C')
    await screen.findByText('Fotos de fuentes -- MOD-C')
    expect(screen.getByText('3 de 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Modelo siguiente' })).toBeDisabled()
  })

  it('con un modelo abierto, ← / → cambian de modelo y Escape vuelve a las hojas', async () => {
    const user = await abrirVisor()
    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Fotos de fuentes -- MOD-A')

    await user.keyboard('{ArrowRight}')
    await screen.findByText('Fotos de fuentes -- MOD-B')

    await user.keyboard('{Escape}')
    await screen.findByLabelText('Página 1 de 3')
    expect(screen.queryByText(/Fotos de fuentes --/)).not.toBeInTheDocument()
  })

  it('con un modal abierto (p. ej. la cámara), ←/→ no cambian de modelo -- evita perder tomas en curso', async () => {
    const user = await abrirVisor()
    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Fotos de fuentes -- MOD-A')

    // Simula un modal abierto ENCIMA (la cámara real es `aria-modal="true"`;
    // no hace falta montarla de verdad para probar la guardia del listener).
    const modal = document.createElement('div')
    modal.setAttribute('aria-modal', 'true')
    document.body.appendChild(modal)
    try {
      await user.keyboard('{ArrowRight}')
      expect(screen.queryByText('Fotos de fuentes -- MOD-B')).not.toBeInTheDocument()
      screen.getByText('Fotos de fuentes -- MOD-A')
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
    expect(screen.getByRole('menuitemradio', { name: /Solo nuevos/ })).toHaveAttribute('aria-checked', 'true')
    await user.click(screen.getByRole('menuitemradio', { name: /Todos/ }))
    expect(api.catalogoPacking).toHaveBeenLastCalledWith('P2026', 1, true)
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
    await screen.findByText('Fotos de fuentes -- MOD-A')

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    screen.getByText('Fotos de fuentes -- MOD-A')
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
    await screen.findByText('Fotos de fuentes -- MOD-A')
    expect(screen.queryByRole('button', { name: 'Imprimir' })).not.toBeInTheDocument()
  })

  it('Descargar ofrece los tres PDF del modelo de la página actual y muestra el error si el servidor no los tiene', async () => {
    const user = await abrirVisor('ambar')
    await user.keyboard('{ArrowRight}') // página 2 = MOD-B

    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    screen.getByText('PDF de MOD-B')
    await user.click(screen.getByRole('menuitem', { name: 'Especificaciones (ESPEC)' }))
    expect(api.descargarPdfFuente).toHaveBeenCalledWith('P2026', 1, 'MOD-B', 'ESPEC')

    vi.mocked(api.descargarPdfFuente).mockRejectedValueOnce(new Error('Este modelo no tiene fotos de ALLI para armar el PDF.'))
    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    await user.click(screen.getByRole('menuitem', { name: 'Producto (ALLI)' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Este modelo no tiene fotos de ALLI para armar el PDF.')
    await user.click(screen.getByRole('button', { name: 'Cerrar aviso' }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('con un modelo abierto, Descargar apunta a ese modelo; sin nada capturado en este packing queda deshabilitado', async () => {
    const user = await abrirVisor() // estado rojo = nada capturado
    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    screen.getByText('Este modelo aún no tiene fotos en este packing.')
    expect(screen.getByRole('menuitem', { name: 'Manual (MAN)' })).toBeDisabled()
    await user.keyboard('{Escape}')

    await user.click(screen.getByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Fotos de fuentes -- MOD-A')
    await user.click(screen.getByRole('button', { name: 'Descargar PDF' }))
    expect(screen.getByRole('menuitem', { name: 'Producto (ALLI)' })).toBeDisabled()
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
