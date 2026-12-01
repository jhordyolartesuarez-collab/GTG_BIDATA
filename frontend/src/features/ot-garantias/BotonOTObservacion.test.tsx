import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import * as api from '../../api/otPacking'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import { BotonOTObservacion } from './BotonOTObservacion'

vi.mock('../../api/otPacking', async (original) => ({
  ...(await original<typeof import('../../api/otPacking')>()),
  preparar: vi.fn(),
  crearOT: vi.fn(),
  pedido: vi.fn(),
}))

const tarjeta = { modelo: 'TWLC1256', observaciones: { chips: [], texto: '', veredicto: 'OBSERVACION' } } as unknown as TarjetaCatalogo
const pedido = (estado: api.EstadoPedidoOT, extra: Partial<api.PedidoOT> = {}): api.PedidoOT => ({
  id: 5, estado, ot: null, codigo: '31876', cantidad: 2, problema: 'x', creado_por: 'MLUIS', usuario_garantias: 'mluis',
  creado_at: '', terminado_at: null, detalle: {}, ...extra,
})

it('crea la OT con lo que llena la persona, tras confirmar, y muestra su número', async () => {
  const user = userEvent.setup()
  vi.mocked(api.preparar).mockResolvedValue({
    packing: '2026-86', modelo: 'TWLC1256', empresa: 'SF', ruc: '20505172419', razon_social: 'SAFARI IMPORT S.A.C',
    codigo: '31876', descripcion: 'TALADRO', problema: 'Caja rota', fotos: 0, videos: 1, pedido: null,
    mi_usuario: { activo: true, configurado: true, usuario_garantias: 'mluis', estado: 'CONECTADO' },
  })
  vi.mocked(api.crearOT).mockResolvedValue({ pedido: pedido('ENVIANDO'), nuevo: true })
  vi.mocked(api.pedido).mockResolvedValue(pedido('CREADA', { ot: '0000003121', detalle: { videos_enviados: 1 } }))
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ConfirmProvider><BotonOTObservacion t={tarjeta} prefijo="P2026" numero={86} /></ConfirmProvider>
    </QueryClientProvider>,
  )
  await user.click(screen.getByRole('button', { name: '🧾 OT en Garantías' }))
  await user.type(await screen.findByLabelText('Cantidad'), '2')
  await user.click(screen.getByRole('button', { name: 'Crear OT en Garantías' }))
  expect(api.crearOT).not.toHaveBeenCalled()
  await user.click(await screen.findByRole('button', { name: 'Crear OT' }))
  expect(await screen.findByText('OT3121 creada en Garantías')).toBeInTheDocument()
  expect(api.crearOT).toHaveBeenCalledWith({
    prefijo: 'P2026', numero: 86, modelo: 'TWLC1256', codigo: '31876', cantidad: 2, problema: 'Caja rota',
  })
})

describe('sin observación', () => {
  it('no muestra el botón', () => {
    const t = { ...tarjeta, observaciones: { chips: [], texto: '', veredicto: 'CONFORME' } } as TarjetaCatalogo
    render(<BotonOTObservacion t={t} prefijo="P2026" numero={86} />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
