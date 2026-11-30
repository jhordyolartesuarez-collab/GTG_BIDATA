import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as api from '../../api/almacen'
import type { Repuesto } from '../../api/almacen'
import { ToastProvider } from '../../components/feedback/ToastProvider'
import { ConsultaPage } from './ConsultaPage'
import { IOPage } from './IOPage'
import { NuevaSolicitudPage } from './NuevaSolicitudPage'
import { CLAVE_CARRITO } from './comun'

vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  listarRepuestos: vi.fn(),
  obtenerCatalogos: vi.fn(),
  crearSolicitud: vi.fn(),
  registrarIngreso: vi.fn(),
  listarMovimientos: vi.fn(),
}))

const rep = (codigo: string, extra: Partial<Repuesto> = {}): Repuesto => ({
  codigo, sku: codigo, descripcion: `REPUESTO ${codigo}`, unidad: 'UND', estante: '2', fila: '3', activo: true,
  modelo: `MD-${codigo}`, estado_zk: 'VIGENTE', familia: null, subfamilia: null, marca: null, foto_sku: null, foto_modelo: null, saldo: 5, reservado: 0, disponible: 5, ...extra,
})

function pintar(pagina: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter>{pagina}</MemoryRouter></ToastProvider></QueryClientProvider>)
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
      referencias_por_area: { 'SERVICIO TECNICO': ['OT', 'NOTA'] }, es_almacen: false, encargados: ['JSERNA'], mencionables: [],
    })
  })

  it('consulta busca por modelo, oculta lo sin disponible y arma el pedido', async () => {
    pintar(<ConsultaPage />)
    await screen.findByText('MUELA P/ESMERIL')
    expect(screen.queryByText('POLEA')).not.toBeInTheDocument() // sin disponible, oculto por defecto
    await userEvent.type(screen.getByRole('searchbox'), 'md-227')
    await userEvent.click(screen.getByRole('button', { name: '+ Pedir' }))
    // como un carrito: la cantidad se ajusta en la misma tarjeta, sin pasar de lo disponible (5)
    for (let i = 0; i < 6; i++) await userEvent.click(screen.getByRole('button', { name: 'Uno más' }))
    expect(screen.getByRole('link', { name: /Revisar y enviar/ })).toHaveAttribute('href', '/almacen/solicitudes/nueva')
    expect(JSON.parse(localStorage.getItem(CLAVE_CARRITO)!)).toEqual([{ codigo: '22749', descripcion: 'MUELA P/ESMERIL', cantidad: 5 }])
    await userEvent.click(screen.getByRole('button', { name: 'Uno menos' }))
    expect(screen.getByText(/4 unidades/)).toBeInTheDocument()
  })

  it('sin foto propia muestra la del producto del modelo, marcada como referencia', async () => {
    vi.mocked(api.listarRepuestos).mockResolvedValue({
      repuestos: [rep('100095', { sku: null, descripcion: '2 SP 7 P/ TH308268', foto_sku: '6900001', foto_modelo: 'TH308268' })],
    })
    pintar(<ConsultaPage />)
    expect(await screen.findByRole('img', { name: 'Foto del producto TH308268, no del repuesto' })).toHaveAttribute(
      'src', expect.stringContaining('/api/products/6900001/image'))
    expect(screen.getByText('ref. TH308268')).toBeInTheDocument()
  })

  it('I/O: pega filas del Excel, registra cada una y deja a la vista solo la que falló', async () => {
    vi.mocked(api.obtenerCatalogos).mockResolvedValue({
      motivos_salida: ['GARANTIA'], motivos_ingreso: ['COMPRA'], unidades: ['UND'], estados: [],
      referencias_por_area: {}, es_almacen: true, encargados: ['JSERNA'], mencionables: [],
    })
    vi.mocked(api.listarMovimientos).mockResolvedValue({ movimientos: [] })
    vi.mocked(api.registrarIngreso).mockImplementation(async (d) => {
      if (d.codigo === '999') throw new Error('No existe el repuesto 999.')
      return { id: 1 }
    })
    pintar(<IOPage />)
    const primera = await screen.findByLabelText('Repuesto, fila 1')
    fireEvent.paste(primera, { clipboardData: { getData: () => '22749\t3\n999\t2\n' } })
    expect(screen.getByLabelText('Cantidad, fila 2')).toHaveValue(2)
    expect(screen.getAllByTitle('Saldo ahora → saldo después')[0]).toHaveTextContent('5 → 8')
    await userEvent.selectOptions(screen.getByLabelText('Procedencia'), 'COMPRA')
    await userEvent.click(screen.getByRole('button', { name: 'Registrar 2 ingresos' }))
    expect(api.registrarIngreso).toHaveBeenCalledTimes(2)
    expect(api.registrarIngreso).toHaveBeenCalledWith(expect.objectContaining({ codigo: '22749', cantidad: 3, motivo: 'COMPRA' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('999')
    expect(screen.getByLabelText('Repuesto, fila 1')).toHaveValue('999')
    expect(screen.queryByLabelText('Repuesto, fila 2')).not.toBeInTheDocument()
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
