import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as api from '../../api/almacen'
import type { Repuesto } from '../../api/almacen'
import { ConsultaPage } from './ConsultaPage'
import { NuevaSolicitudPage } from './NuevaSolicitudPage'
import { CLAVE_CARRITO } from './comun'

vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  listarRepuestos: vi.fn(),
  obtenerCatalogos: vi.fn(),
  crearSolicitud: vi.fn(),
}))

const rep = (codigo: string, extra: Partial<Repuesto> = {}): Repuesto => ({
  codigo, sku: codigo, descripcion: `REPUESTO ${codigo}`, unidad: 'UND', estante: '2', fila: '3', activo: true,
  modelo: `MD-${codigo}`, estado_zk: 'VIGENTE', familia: null, subfamilia: null, marca: null, saldo: 5, reservado: 0, disponible: 5, ...extra,
})

function pintar(pagina: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter>{pagina}</MemoryRouter></QueryClientProvider>)
}

describe('almacén de repuestos', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.mocked(api.listarRepuestos).mockResolvedValue({
      repuestos: [rep('22749', { descripcion: 'MUELA P/ESMERIL' }), rep('100001', { sku: null, modelo: null, descripcion: 'POLEA', disponible: 0 })],
    })
    vi.mocked(api.obtenerCatalogos).mockResolvedValue({
      motivos_salida: ['GARANTIA'], motivos_ingreso: ['COMPRA'], unidades: ['UND'], estados: [],
      referencias_por_area: { 'SERVICIO TECNICO': ['OT', 'NOTA'] }, es_almacen: false, encargados: ['JSERNA'],
    })
  })

  it('consulta busca por modelo, oculta lo sin disponible y arma el pedido', async () => {
    pintar(<ConsultaPage />)
    await screen.findByText('MUELA P/ESMERIL')
    expect(screen.queryByText('POLEA')).not.toBeInTheDocument() // sin disponible, oculto por defecto
    await userEvent.type(screen.getByRole('searchbox'), 'md-227')
    await userEvent.click(screen.getByRole('button', { name: '+ Pedir' }))
    expect(screen.getByRole('link', { name: /Pedir 1 repuesto/ })).toHaveAttribute('href', '/almacen/solicitudes/nueva')
    expect(JSON.parse(localStorage.getItem(CLAVE_CARRITO)!)).toEqual([{ codigo: '22749', descripcion: 'MUELA P/ESMERIL', cantidad: 1 }])
  })

  it('busca por familia sin tildes y por modelo sin guiones', async () => {
    vi.mocked(api.listarRepuestos).mockResolvedValue({
      repuestos: [rep('100001', { sku: null, modelo: null, descripcion: 'PIÑON P/ ZJ5132-S', subfamilia: 'Taladros de Banco', marca: 'SAFARI' }),
        rep('22749', { descripcion: 'MUELA P/ESMERIL' })],
    })
    pintar(<ConsultaPage />)
    await screen.findByText('Taladros de Banco · SAFARI')
    await userEvent.type(screen.getByRole('searchbox'), 'pinon taladro zj5132s')
    expect(screen.getByText('PIÑON P/ ZJ5132-S')).toBeInTheDocument()
    expect(screen.queryByText('MUELA P/ESMERIL')).not.toBeInTheDocument()
  })

  it('no deja enviar sin referencia y manda la OT del área', async () => {
    localStorage.setItem(CLAVE_CARRITO, JSON.stringify([{ codigo: '22749', descripcion: 'MUELA', cantidad: 2 }]))
    vi.mocked(api.crearSolicitud).mockResolvedValue({ solicitud: { id: 7 } as never })
    pintar(<NuevaSolicitudPage />)
    const enviar = await screen.findByRole('button', { name: 'Enviar al almacén' })
    await userEvent.selectOptions(screen.getByLabelText('Tu área'), 'SERVICIO TECNICO')
    await userEvent.selectOptions(screen.getByLabelText('Para qué (motivo)'), 'GARANTIA')
    await userEvent.selectOptions(screen.getByLabelText('Referencia'), 'OT')
    expect(enviar).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Número de OT'), '2045')
    await userEvent.click(enviar)
    expect(api.crearSolicitud).toHaveBeenCalledWith(expect.objectContaining({
      area: 'SERVICIO TECNICO', ref_tipo: 'OT', ref_numero: '2045', lineas: [{ codigo: '22749', cantidad: 2 }],
    }))
  })
})
