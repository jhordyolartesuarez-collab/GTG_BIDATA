import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import * as api from '../../api/almacen'
import { SolicitudPage } from './SolicitudPage'

vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'JOLARTE' } }) }))
vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  obtenerSolicitud: vi.fn(),
  listarMensajes: vi.fn(),
  obtenerCatalogos: vi.fn(),
  consultarGarantias: vi.fn(),
}))

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  vi.mocked(api.obtenerSolicitud).mockResolvedValue({
    solicitud: {
      id: 39, solicitante: 'RDIAZ', area: 'POST VENTA', motivo: 'GARANTIA', ref_tipo: 'NOTA', ref_numero: null, nota: null,
      estado: 'ENVIADA', atendido_por: null, creado_at: '2026-11-30T10:53:00', actualizado_at: '2026-11-30T10:53:00', acciones: [],
      lineas: [{ codigo: '26647', descripcion: 'TARJETA P TALADRO', unidad: 'UND', estante: '5', fila: '5', cantidad_pedida: 1,
        cantidad_aprobada: null, entregada_neta: 0, saldo: 19, disponible: 19, foto_sku: '26647', foto_modelo: null }],
    },
  })
  vi.mocked(api.listarMensajes).mockResolvedValue({ mensajes: [] } as never)
  vi.mocked(api.obtenerCatalogos).mockResolvedValue({
    motivos_salida: [], motivos_ingreso: [], unidades: [], estados: [], referencias_por_area: {}, es_almacen: true,
    encargados: ['JOLARTE'], mencionables: ['JOLARTE', 'JSERNA', 'RDIAZ'],
  })
})

function pintar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/almacen/solicitudes/39']}>
        <Routes><Route path="/almacen/solicitudes/:id" element={<SolicitudPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('solicitud del almacén', () => {
  it('al escribir @ lista a quién mencionar (sin uno mismo) y completa el nombre', async () => {
    pintar()
    const caja = await screen.findByRole('textbox', { name: 'Mensaje' })
    await userEvent.type(caja, 'entregado a @')
    const lista = await screen.findByRole('listbox', { name: 'Mencionar a' })
    expect(lista).toHaveTextContent('@JSERNA@RDIAZ')
    await userEvent.type(caja, 'rd')
    await userEvent.click(screen.getByRole('option', { name: '@RDIAZ' }))
    expect(caja).toHaveValue('entregado a @RDIAZ ')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('muestra la foto del repuesto y la abre en grande', async () => {
    pintar()
    const ver = await screen.findByRole('button', { name: 'Ver en grande: Repuesto 26647' })
    HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) { this.setAttribute('open', '') })
    await userEvent.click(ver)
    expect(screen.getByRole('dialog', { name: 'Repuesto 26647' })).toBeVisible()
  })
})
