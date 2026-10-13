// Vista de comparación: modelo/descripción/SKU, todas las fotos de referencia y de lo que llegó, y ←/→.
import { describe, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { ComparacionModeloVentanaPage } from './ComparacionModeloPage'
import * as api from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes', async (importOriginal) => {
  const real = await importOriginal<typeof import('../../api/fotosFuentes')>()
  return Object.fromEntries(Object.entries(real).map(([k, v]) => [k, typeof v === 'function' ? vi.fn() : v]))
})

const tarjeta = (modelo: string, extra = {}) => ({
  modelo, sku: `SKU-${modelo}`, descripcion: `Desc ${modelo}`, excel_row: 1, tiene_referencia: true, tiene_llegada: true,
  referencia_v: '1', llegada_v: '1', referencia_vs: ['1', '2'], estado: 'verde', observaciones: { chips: [], texto: '' },
  es_new: true, man: 1, espec: 0, alli: 2, fotos_packing: 3, ...extra,
})

describe('ComparacionModeloPage', () => {
  it('muestra modelo, descripción, SKU y TODAS las fotos; la flecha pasa al siguiente modelo', async () => {
    vi.mocked(api.catalogoPacking).mockResolvedValue({ tarjetas: [tarjeta('MOD-A'), tarjeta('MOD-B')] } as never)
    vi.mocked(api.verEstado).mockResolvedValue({
      MAN: { fotos: 1, importado: false, versiones: ['1'] }, ESPEC: { fotos: 0, importado: false, versiones: [], clasificacion: { sin_placa: false, nota: '', fotos: {} }, categorias: [] },
      ALLI: { fotos: 2, importado: false, versiones: ['1', '2'] }, observaciones: { chips: [], texto: '' },
    })
    vi.mocked(api.fotoReferenciaUrl).mockReturnValue('/r.jpg')
    vi.mocked(api.miniaturaUrl).mockReturnValue('/m.jpg')
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/fotos-fuentes/comparacion/ventana?prefijo=P2026&numero=1']}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <ComparacionModeloVentanaPage />
        </QueryClientProvider>
      </MemoryRouter>,
    )
    await screen.findByText('Desc MOD-A')
    screen.getByText('SKU SKU-MOD-A')
    await screen.findByAltText('Producto 2')
    screen.getByAltText('Referencia 2')
    screen.getByAltText('Manual 1')
    await user.click(screen.getByRole('button', { name: 'Modelo siguiente' }))
    await screen.findByText('Desc MOD-B')
  })
})
