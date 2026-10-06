import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ApiClientError } from '../../api/client'
import * as api from '../../api/casos'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { BotonCasoObservacion } from './BotonCasoObservacion'

vi.mock('../../api/casos', async (original) => ({
  ...(await original<typeof import('../../api/casos')>()),
  crearCaso: vi.fn(),
  abrirEnVentanaPropia: vi.fn(),
}))

const tarjeta = (extra: Partial<TarjetaCatalogo> = {}): TarjetaCatalogo => ({
  modelo: 'TWLC1256', sku: '6001', descripcion: null, excel_row: 1, tiene_referencia: false, tiene_llegada: false,
  referencia_v: null, llegada_v: null, estado: 'verde', es_new: true, man: 0, espec: 0, alli: 3, fotos_packing: 3,
  observaciones: { chips: ['Caja Rota (CCA)'], texto: '', veredicto: 'OBSERVACION' },
  ...extra,
})

function renderBoton(t: TarjetaCatalogo) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(['fotos-fuentes-catalogo-packing', 'P2026', 86], { tarjetas: [t] })
  render(<QueryClientProvider client={client}><BotonCasoObservacion t={t} prefijo="P2026" numero={86} /></QueryClientProvider>)
  return client
}

describe('BotonCasoObservacion', () => {
  beforeEach(() => vi.clearAllMocks())

  it('sin observación ni caso no muestra nada', () => {
    renderBoton(tarjeta({ observaciones: { chips: [], texto: '', veredicto: 'CONFORME' } }))
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('abre la ventana en el mismo toque, crea el caso y la dirige a él; el catálogo ya muestra el caso', async () => {
    const user = userEvent.setup()
    const ventana = { closed: false, location: { href: '' }, close: vi.fn() }
    vi.mocked(api.abrirEnVentanaPropia).mockReturnValue(ventana as unknown as Window)
    vi.mocked(api.crearCaso).mockResolvedValue({
      caso: { id: 9, estado: 'REPORTADO', estado_texto: 'Reportado' } as api.CasoResumen, creado: true,
    })
    const client = renderBoton(tarjeta())
    await user.click(screen.getByRole('button', { name: '📋 Abrir caso' }))
    expect(api.abrirEnVentanaPropia).toHaveBeenCalledWith() // vacía, dentro del gesto
    await waitFor(() => expect(ventana.location.href).toBe('/fotos-fuentes/casos/9/ventana'))
    expect(api.crearCaso).toHaveBeenCalledWith('P2026', 86, 'TWLC1256')
    const cache = client.getQueryData<{ tarjetas: TarjetaCatalogo[] }>(['fotos-fuentes-catalogo-packing', 'P2026', 86])
    expect(cache?.tarjetas[0].caso).toEqual({ id: 9, estado: 'REPORTADO', estado_texto: 'Reportado' })
  })

  it('si el servidor lo rechaza, cierra la ventana vacía y explica por qué', async () => {
    const user = userEvent.setup()
    const ventana = { closed: false, location: { href: '' }, close: vi.fn() }
    vi.mocked(api.abrirEnVentanaPropia).mockReturnValue(ventana as unknown as Window)
    vi.mocked(api.crearCaso).mockRejectedValue(new ApiClientError(400, 'CASO_INVALIDO', 'Solo se abre un caso desde una observación.'))
    renderBoton(tarjeta())
    await user.click(screen.getByRole('button', { name: '📋 Abrir caso' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Solo se abre un caso desde una observación.')
    expect(ventana.close).toHaveBeenCalled()
  })

  it('con un caso abierto muestra su número y estado y lo abre en ventana propia', async () => {
    const user = userEvent.setup()
    renderBoton(tarjeta({ caso: { id: 5, estado: 'EN_REVISION', estado_texto: 'En revisión' } }))
    await user.click(screen.getByRole('button', { name: '📋 Caso #5 · En revisión' }))
    expect(api.abrirEnVentanaPropia).toHaveBeenCalledWith('/fotos-fuentes/casos/5/ventana')
    expect(api.crearCaso).not.toHaveBeenCalled()
  })
})
