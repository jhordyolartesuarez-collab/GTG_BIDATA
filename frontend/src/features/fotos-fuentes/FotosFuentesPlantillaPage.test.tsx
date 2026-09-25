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

  function tresTarjetas() {
    return ['MOD-A', 'MOD-B', 'MOD-C'].map((modelo) => ({
      modelo, sku: null, descripcion: null, excel_row: 1,
      tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado: 'rojo' as const,
      observaciones: { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0,
    }))
  }

  async function abrirVisor() {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tresTarjetas() })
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
})
