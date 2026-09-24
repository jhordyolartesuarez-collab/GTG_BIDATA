// Fase 7 (2026-09-23): la plantilla en ventana propia reusa CatalogoPackingGrid
// y CapturaPanel -- esta prueba solo cubre lo que le agrega a esos dos: la
// barra pegajosa (packing/filtro/resumen/Cerrar) y que tocar una tarjeta abre
// la captura DENTRO de la misma vista (URL propia, sin navegar afuera).
import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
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

    // "Volver" (dentro de CapturaPanel) regresa a la grilla, misma ventana.
    await user.click(screen.getByRole('button', { name: 'Volver' }))
    await screen.findByText('MOD-A')
  })
})

// Tanda D (2026-09-24, pedido de Jhordy: "que se parezca bastante a los del
// PDF"): zoom sobre la grilla, indicador "N de M" + saltar a un modelo, y
// navegación por teclado (←/→/Esc) con un modelo abierto.
describe('FotosFuentesPlantillaPage -- mecánicas de visor (Tanda D)', () => {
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

  it('en la grilla muestra los controles de zoom ("Ajustar al ancho" incluido) y ningún control de navegación de modelo', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tresTarjetas() })
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')

    await screen.findByText('MOD-A')
    screen.getByRole('button', { name: 'Alejar' })
    screen.getByRole('button', { name: 'Acercar' })
    screen.getByRole('button', { name: 'Ajustar al ancho' })
    expect(screen.getByText('100%')).toBeInTheDocument()
    expect(screen.queryByLabelText('Saltar a un modelo')).not.toBeInTheDocument()
  })

  it('con un modelo abierto muestra "N de M", habilita/deshabilita las flechas en los extremos y ofrece saltar a otro modelo', async () => {
    const user = userEvent.setup()
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tresTarjetas() })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')

    await user.click(await screen.findByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Fotos de fuentes -- MOD-A')

    expect(screen.getByText('1 de 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Modelo anterior' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Modelo siguiente' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: 'Alejar' })).not.toBeInTheDocument()

    const salto = screen.getByLabelText('Saltar a un modelo')
    await user.selectOptions(salto, 'MOD-C')
    await screen.findByText('Fotos de fuentes -- MOD-C')
    expect(screen.getByText('3 de 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Modelo siguiente' })).toBeDisabled()
  })

  it('← / → navegan entre modelos y Escape vuelve a la grilla', async () => {
    const user = userEvent.setup()
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tresTarjetas() })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')

    await user.click(await screen.findByRole('button', { name: /MOD-A/ }))
    await screen.findByText('Fotos de fuentes -- MOD-A')

    await user.keyboard('{ArrowRight}')
    await screen.findByText('Fotos de fuentes -- MOD-B')

    await user.keyboard('{Escape}')
    await screen.findByText('MOD-A')
    expect(screen.queryByText(/Fotos de fuentes --/)).not.toBeInTheDocument()
  })

  it('con un modal abierto (p. ej. la cámara), ←/→ no cambian de modelo -- evita perder tomas en curso', async () => {
    const user = userEvent.setup()
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: tresTarjetas() })
    vi.mocked(api.verEstado).mockResolvedValue(estadoVacio())
    renderPlantilla('/fotos-fuentes/plantilla?prefijo=P2026&numero=1')

    await user.click(await screen.findByRole('button', { name: /MOD-A/ }))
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
})
