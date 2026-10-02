// Tanda B (2026-09-24): la caja de búsqueda vive en CatalogoPackingGrid --
// así aparece igual en FotosFuentesPage (dentro de AppShell) y en la
// plantilla en ventana propia (FotosFuentesPlantillaPage), sin duplicar
// nada. Filtro en el cliente sobre el catálogo ya cargado, sin distinguir
// mayúsculas ni tildes.
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { CatalogoPackingGrid } from './CatalogoPackingGrid'
import * as api from '../../api/fotosFuentes'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes')

function tarjeta(overrides: Partial<TarjetaCatalogo>): TarjetaCatalogo {
  return {
    modelo: 'MOD-A', sku: 'SKU-A', descripcion: 'Descripción A', excel_row: 1,
    tiene_referencia: false, tiene_llegada: false, referencia_v: null, llegada_v: null, estado: 'rojo',
    observaciones: { chips: [], texto: '' }, es_new: true, man: 0, espec: 0, alli: 0, fotos_packing: 3,
    ...overrides,
  }
}

function renderGrid() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <CatalogoPackingGrid prefijo="P2026" numero="1" todos={false} onAbrir={vi.fn()} onVerTodos={vi.fn()} />
    </QueryClientProvider>,
  )
}

describe('CatalogoPackingGrid -- búsqueda por SKU, modelo o descripción (Tanda B)', () => {
  it('filtra por SKU, modelo y descripción, sin distinguir mayúsculas ni tildes', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({
      tarjetas: [
        tarjeta({ modelo: 'BOMBÍN-1', sku: '1000', descripcion: 'Repuesto azul' }),
        tarjeta({ modelo: 'FILTRO-2', sku: '2000', descripcion: 'Aceite motor' }),
      ],
    })
    const user = userEvent.setup()
    renderGrid()

    await screen.findByText('BOMBÍN-1')
    screen.getByText('FILTRO-2')

    const buscador = screen.getByLabelText('Buscar en el catálogo')

    // Sin tildes ni mayúsculas, coincide igual por MODELO.
    await user.type(buscador, 'bombin')
    expect(screen.getByText('BOMBÍN-1')).toBeInTheDocument()
    expect(screen.queryByText('FILTRO-2')).not.toBeInTheDocument()

    // Por SKU.
    await user.clear(buscador)
    await user.type(buscador, '2000')
    expect(screen.getByText('FILTRO-2')).toBeInTheDocument()
    expect(screen.queryByText('BOMBÍN-1')).not.toBeInTheDocument()

    // Por descripción.
    await user.clear(buscador)
    await user.type(buscador, 'ACEITE')
    expect(screen.getByText('FILTRO-2')).toBeInTheDocument()
    expect(screen.queryByText('BOMBÍN-1')).not.toBeInTheDocument()
  })

  it('sin coincidencias muestra un mensaje en vez de una grilla vacía silenciosa', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: [tarjeta({})] })
    const user = userEvent.setup()
    renderGrid()

    await screen.findByText('MOD-A')
    await user.type(screen.getByLabelText('Buscar en el catálogo'), 'NOEXISTE')

    expect(await screen.findByText('Sin resultados para "NOEXISTE".')).toBeInTheDocument()
    expect(screen.queryByText('MOD-A')).not.toBeInTheDocument()
  })

  it('con el catálogo vacío no muestra la caja de búsqueda', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: [] })
    renderGrid()

    await screen.findByText('Sin modelos NEW en este packing.')
    expect(screen.queryByLabelText('Buscar en el catálogo')).not.toBeInTheDocument()
  })
})
