import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type React from 'react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import * as api from '../../api/otPacking'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import { BotonOTObservacion } from './BotonOTObservacion'

vi.mock('../../api/otPacking', async (original) => ({
  ...(await original<typeof import('../../api/otPacking')>()),
  miUsuario: vi.fn(),
  preparar: vi.fn(),
  crearOT: vi.fn(),
  pedido: vi.fn(),
  listarPedidos: vi.fn(),
}))

beforeEach(() => { vi.mocked(api.listarPedidos).mockResolvedValue({ pedidos: [], tope: 300 }) })

const conClientes = (hijo: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ConfirmProvider>{hijo}</ConfirmProvider></MemoryRouter>
  </QueryClientProvider>
)

const tarjeta = { modelo: 'TWLC1256', observaciones: { chips: [], texto: '', veredicto: 'OBSERVACION' } } as unknown as TarjetaCatalogo
const pedido = (estado: api.EstadoPedidoOT, extra: Partial<api.PedidoOT> = {}): api.PedidoOT => ({
  id: 5, estado, ot: null, codigo: '31876', cantidad: 2, problema: 'x', creado_por: 'MLUIS', usuario_garantias: 'mluis',
  creado_at: '', terminado_at: null, detalle: {}, ...extra,
})

it('crea la OT con lo que llena la persona, tras confirmar, y muestra su número', async () => {
  const user = userEvent.setup()
  vi.mocked(api.miUsuario).mockResolvedValue({ activo: true, configurado: true })
  vi.mocked(api.preparar).mockResolvedValue({
    packing: '2026-86', modelo: 'TWLC1256', empresa: 'SF', ruc: '20505172419', razon_social: 'SAFARI IMPORT S.A.C',
    codigo: '31876', descripcion: 'TALADRO', problema: 'Caja rota', fotos: 0, videos: 1, pedido: null,
    mi_usuario: { activo: true, configurado: true, usuario_garantias: 'mluis', estado: 'CONECTADO' },
    mencionables: ['GARANT1', 'JSERNA'],
  })
  vi.mocked(api.crearOT).mockResolvedValue({ pedido: pedido('ENVIANDO'), nuevo: true })
  vi.mocked(api.pedido).mockResolvedValue(pedido('CREADA', { ot: '0000003121', detalle: { videos_enviados: 1 }, mencionados: ['JSERNA'] }))
  render(conClientes(<BotonOTObservacion t={tarjeta} prefijo="P2026" numero={86} />))
  await user.click(await screen.findByRole('button', { name: 'Crear OT en Garantías' }))
  await user.type(await screen.findByLabelText('Cantidad'), '2')
  await user.click(screen.getByRole('button', { name: '@JSERNA' }))
  await user.click(screen.getByRole('button', { name: 'Crear OT' }))
  expect(api.crearOT).not.toHaveBeenCalled()
  expect(await screen.findByText(/Les llegará un aviso a JSERNA/)).toBeInTheDocument()
  await user.click(await screen.findByRole('button', { name: 'Sí, crear OT' }))
  expect(await screen.findByText('OT3121')).toBeInTheDocument()
  expect(screen.getByText(/Creada en Garantías a nombre de/)).toBeInTheDocument()
  expect(api.crearOT).toHaveBeenCalledWith({
    prefijo: 'P2026', numero: 86, modelo: 'TWLC1256', codigo: '31876', cantidad: 2, problema: 'Caja rota', mencionados: ['JSERNA'],
  })
  expect(screen.getByText('Avisamos a @JSERNA.')).toBeInTheDocument()
})

it('si importaciones no dice SF o IE, se elige en el formulario y va con la OT', async () => {
  const user = userEvent.setup()
  vi.mocked(api.miUsuario).mockResolvedValue({ activo: true, configurado: true })
  vi.mocked(api.preparar).mockResolvedValue({
    packing: '2026-115', modelo: 'TWLC1256', empresa: null, ruc: null, razon_social: null,
    codigo: '31876', descripcion: 'TALADRO', problema: 'Caja rota', fotos: 0, videos: 0, pedido: null,
    mi_usuario: { activo: true, configurado: true, usuario_garantias: 'mluis', estado: 'CONECTADO' },
    empresas: { SF: { ruc: '20505172419', razon_social: 'SAFARI IMPORT S.A.C' }, IE: { ruc: '20509622451', razon_social: 'IMPORT EXPORT SAFARI S.A.C.' } },
  })
  vi.mocked(api.crearOT).mockResolvedValue({ pedido: pedido('ENVIANDO'), nuevo: true })
  render(conClientes(<BotonOTObservacion t={tarjeta} prefijo="P2026" numero={115} />))
  await user.click(await screen.findByRole('button', { name: 'Crear OT en Garantías' }))
  await user.type(await screen.findByLabelText('Cantidad'), '1')
  expect(screen.getByRole('button', { name: 'Crear OT' })).toBeDisabled()
  await user.click(screen.getByRole('button', { name: 'IE · IMPORT EXPORT SAFARI S.A.C.' }))
  expect(screen.getByText('20509622451')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Crear OT' }))
  await user.click(await screen.findByRole('button', { name: 'Sí, crear OT' }))
  await vi.waitFor(() => expect(api.crearOT).toHaveBeenCalledWith(expect.objectContaining({ empresa: 'IE', cantidad: 1 })))
})

describe('no muestra el botón', () => {
  it('sin observación', () => {
    vi.mocked(api.miUsuario).mockResolvedValue({ activo: true, configurado: true })
    const t = { ...tarjeta, observaciones: { chips: [], texto: '', veredicto: 'CONFORME' } } as TarjetaCatalogo
    render(conClientes(<BotonOTObservacion t={t} prefijo="P2026" numero={86} />))
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('si el servidor todavía no tiene la función (backend sin reiniciar o sin clave)', async () => {
    vi.mocked(api.miUsuario).mockRejectedValue(new Error('404'))
    render(conClientes(<BotonOTObservacion t={tarjeta} prefijo="P2026" numero={86} />))
    await waitFor(() => expect(api.miUsuario).toHaveBeenCalled())
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('en la hoja se ve la OT del modelo con su estado en Garantías', () => {
  const lista = (extra: Partial<api.PedidoOT>) => ({
    pedidos: [pedido('CREADA', { ot: '0000003124', packing: '2026-86', modelo: 'TWLC1256', estado_garantias: 'Proceso',
      historial: [{ estado: 'Abierto', visto_at: '2026-12-04T10:00:00Z' }, { estado: 'Proceso', visto_at: '2026-12-05T10:00:00Z' }], ...extra })],
    tope: 300, leido_at: '2026-12-05T10:00:00Z',
  })

  it('vigente: su número, el estado y sin «Crear OT»', async () => {
    vi.mocked(api.miUsuario).mockResolvedValue({ activo: true, configurado: true })
    vi.mocked(api.listarPedidos).mockResolvedValue(lista({}))
    render(conClientes(<BotonOTObservacion t={tarjeta} prefijo="P2026" numero={86} />))
    expect(await screen.findByText('OT3124')).toBeInTheDocument()
    expect(screen.getAllByText('En proceso').length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Ver OT' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Crear OT en Garantías' })).not.toBeInTheDocument()
  })

  it('anulada en Garantías: se puede crear otra', async () => {
    vi.mocked(api.miUsuario).mockResolvedValue({ activo: true, configurado: true })
    vi.mocked(api.listarPedidos).mockResolvedValue(lista({ estado: 'ANULADA', estado_garantias: 'Anulado' }))
    render(conClientes(<BotonOTObservacion t={tarjeta} prefijo="P2026" numero={86} />))
    expect(await screen.findByRole('button', { name: 'Crear otra OT en Garantías' })).toBeInTheDocument()
    expect(screen.getByText(/Anulada en Garantías: se puede pedir otra/)).toBeInTheDocument()
  })

  it('otra OT de otro modelo no cuenta', async () => {
    vi.mocked(api.miUsuario).mockResolvedValue({ activo: true, configurado: true })
    vi.mocked(api.listarPedidos).mockResolvedValue(lista({ modelo: 'OTRO' }))
    render(conClientes(<BotonOTObservacion t={tarjeta} prefijo="P2026" numero={86} />))
    expect(await screen.findByRole('button', { name: 'Crear OT en Garantías' })).toBeInTheDocument()
  })
})
