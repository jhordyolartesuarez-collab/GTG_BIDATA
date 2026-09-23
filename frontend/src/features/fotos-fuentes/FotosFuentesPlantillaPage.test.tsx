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
