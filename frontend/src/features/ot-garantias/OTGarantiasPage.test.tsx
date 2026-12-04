import { beforeEach, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import * as api from '../../api/otPacking'
import { OTGarantiasPage } from './OTGarantiasPage'

vi.mock('../../api/otPacking', async (original) => ({
  ...(await original<typeof import('../../api/otPacking')>()),
  listarPedidos: vi.fn(),
}))
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'IMP1', role: 'IMPORTACIONES' } }) }))

const ot = (id: number, ot: string, estado_garantias: api.EstadoGarantias, extra: Partial<api.PedidoOT> = {}): api.PedidoOT => ({
  id, estado: estado_garantias === 'Anulado' ? 'ANULADA' : 'CREADA', ot, codigo: '31876', cantidad: 1, problema: 'Caja rota',
  creado_por: 'MLUIS', usuario_garantias: 'mluis', creado_at: '2026-12-04T10:00:00Z', terminado_at: null, detalle: {},
  packing: '2026-86', modelo: `M${id}`, estado_garantias,
  historial: [{ estado: 'Abierto', visto_at: '2026-12-04T10:00:00Z' }, { estado: estado_garantias, visto_at: '2026-12-07T10:00:00Z' }],
  ...extra,
})

beforeEach(() => {
  localStorage.clear()
  vi.mocked(api.listarPedidos).mockResolvedValue({
    pedidos: [ot(1, '0000003121', 'Terminado'), ot(2, '0000003124', 'Proceso'), ot(3, '0000003122', 'Anulado')],
    tope: 300, leido_at: new Date().toISOString(), error: null, leyendo: false,
  })
})

const pintar = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><OTGarantiasPage /></MemoryRouter>
  </QueryClientProvider>,
)

it('filtra por el estado en Garantías y cuenta cada uno', async () => {
  const user = userEvent.setup()
  pintar()
  expect(await screen.findByText('OT3121')).toBeInTheDocument()
  expect(screen.getByRole('tab', { name: 'Todas 3' })).toHaveAttribute('aria-selected', 'true')
  await user.click(screen.getByRole('tab', { name: 'Terminadas 1' }))
  expect(screen.getByText('OT3121')).toBeInTheDocument()
  expect(screen.queryByText('OT3124')).not.toBeInTheDocument()
  expect(screen.getByText(/Terminada el .* se avisó a Importaciones/)).toBeInTheDocument()
  await user.click(screen.getByRole('tab', { name: 'Anuladas 1' }))
  const tarjeta = screen.getByText('OT3122').closest('li')!
  expect(within(tarjeta).getByText(/Ya se puede crear otra OT para este modelo/)).toBeInTheDocument()
})

it('«Leer ahora» le pide al servidor que lea Garantías', async () => {
  const user = userEvent.setup()
  pintar()
  expect(await screen.findByText(/Estado leído de Garantías hace un momento/)).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Leer ahora' }))
  expect(api.listarPedidos).toHaveBeenCalledWith(true)
})

it('con Garantías caído dice que muestra lo último leído', async () => {
  vi.mocked(api.listarPedidos).mockResolvedValue({ pedidos: [ot(1, '0000003121', 'Proceso')], tope: 300,
    leido_at: null, error: 'El sistema de Garantías no responde ahora.', leyendo: false })
  pintar()
  expect(await screen.findByText(/no responde ahora\. Se muestra lo último leído/)).toBeInTheDocument()
})
