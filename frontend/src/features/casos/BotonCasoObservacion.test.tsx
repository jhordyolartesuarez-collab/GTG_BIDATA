import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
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
vi.mock('./CasoDetallePage', () => ({
  CasoEnPantalla: ({ id, onCerrar }: { id: number; onCerrar: () => void }) => (
    <div role="dialog" aria-label={`Caso #${id}`}><button type="button" onClick={onCerrar}>← Volver a la hoja</button></div>
  ),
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

  it('crea el caso y lo abre encima de la hoja, en la misma ventana; el catálogo ya muestra el caso (2026-12-01)', async () => {
    const user = userEvent.setup()
    vi.mocked(api.crearCaso).mockResolvedValue({
      caso: { id: 9, estado: 'REPORTADO', estado_texto: 'Reportado' } as api.CasoResumen, creado: true,
    })
    const client = renderBoton(tarjeta())
    await user.click(screen.getByRole('button', { name: '📋 Abrir caso' }))
    expect(await screen.findByRole('dialog', { name: 'Caso #9' })).toBeInTheDocument()
    expect(api.abrirEnVentanaPropia).not.toHaveBeenCalled()
    expect(api.crearCaso).toHaveBeenCalledWith('P2026', 86, 'TWLC1256')
    const cache = client.getQueryData<{ tarjetas: TarjetaCatalogo[] }>(['fotos-fuentes-catalogo-packing', 'P2026', 86])
    expect(cache?.tarjetas[0].caso).toEqual({ id: 9, estado: 'REPORTADO', estado_texto: 'Reportado' })
  })

  it('si el servidor lo rechaza, no abre nada y explica por qué', async () => {
    const user = userEvent.setup()
    vi.mocked(api.crearCaso).mockRejectedValue(new ApiClientError(400, 'CASO_INVALIDO', 'Solo se abre un caso desde una observación.'))
    renderBoton(tarjeta())
    await user.click(screen.getByRole('button', { name: '📋 Abrir caso' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Solo se abre un caso desde una observación.')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('con un caso abierto muestra su número y estado, lo abre encima y "Volver a la hoja" lo cierra', async () => {
    const user = userEvent.setup()
    renderBoton(tarjeta({ caso: { id: 5, estado: 'EN_REVISION', estado_texto: 'En revisión' } }))
    await user.click(screen.getByRole('button', { name: '📋 Caso #5 · En revisión' }))
    expect(await screen.findByRole('dialog', { name: 'Caso #5' })).toBeInTheDocument()
    expect(api.abrirEnVentanaPropia).not.toHaveBeenCalled()
    expect(api.crearCaso).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: '← Volver a la hoja' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
