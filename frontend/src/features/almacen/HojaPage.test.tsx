import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as api from '../../api/almacen'
import type { Repuesto } from '../../api/almacen'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import { ToastProvider } from '../../components/feedback/ToastProvider'
import { HojaPage } from './HojaPage'

vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  listarRepuestos: vi.fn(),
  obtenerCatalogos: vi.fn(),
  editarRepuesto: vi.fn(),
  altaRepuesto: vi.fn(),
  registrarAjuste: vi.fn(),
  registrarIngreso: vi.fn(),
}))

const rep = (codigo: string, extra: Partial<Repuesto> = {}): Repuesto => ({
  codigo, sku: codigo, descripcion: `REPUESTO ${codigo}`, unidad: 'UND', estante: 'A3', fila: '2', activo: true, modelo: null,
  estado_zk: 'VIGENTE', familia: null, subfamilia: null, marca: null, foto_sku: null, foto_modelo: null, saldo: 12, reservado: 0,
  disponible: 12, ...extra,
})

function pintar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}><ToastProvider><ConfirmProvider><MemoryRouter>
      <HojaPage />
    </MemoryRouter></ConfirmProvider></ToastProvider></QueryClientProvider>,
  )
}

describe('hoja del almacén', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.mocked(api.listarRepuestos).mockResolvedValue({ repuestos: [rep('22749', { descripcion: 'CARBONES' })] })
    vi.mocked(api.obtenerCatalogos).mockResolvedValue({
      motivos_salida: [], motivos_ingreso: ['COMPRA'], unidades: ['UND'], estados: [], referencias_por_area: {},
      es_almacen: true, encargados: [], mencionables: [],
    })
    vi.mocked(api.editarRepuesto).mockResolvedValue({ cambios: {} })
    vi.mocked(api.altaRepuesto).mockResolvedValue({ codigo: '100678' })
    vi.mocked(api.registrarAjuste).mockResolvedValue({ id: 1 })
  })

  it('la ficha guarda la ubicación al salir del campo y la cantidad espera a confirmar', async () => {
    pintar()
    const estante = await screen.findByLabelText('Estante')
    await userEvent.clear(estante)
    await userEvent.type(estante, 'B1')
    expect(api.editarRepuesto).not.toHaveBeenCalled() // mientras se escribe, solo se ve
    await userEvent.tab()
    expect(api.editarRepuesto).toHaveBeenCalledWith('22749', { estante: 'B1' })

    const cantidad = screen.getByLabelText('Cantidad (lo contado)')
    await userEvent.clear(cantidad)
    await userEvent.type(cantidad, '15')
    expect(await screen.findByText(/1 cantidad\(es\) por confirmar/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeDisabled() // falta el motivo del ajuste
    await userEvent.type(screen.getByLabelText('Motivo del ajuste'), 'Reordenamiento')
    // Al confirmar, alguien ya había sacado 2: se registra la diferencia con el saldo de ESE momento.
    vi.mocked(api.listarRepuestos).mockResolvedValue({ repuestos: [rep('22749', { saldo: 10 })] })
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(api.registrarAjuste).toHaveBeenCalledWith({ codigo: '22749', cantidad: 5, nota: 'Reordenamiento' }))
  })

  it('un producto sin SKU se crea y entra con su cantidad', async () => {
    pintar()
    await userEvent.click(await screen.findByRole('button', { name: '+ Producto sin SKU' }))
    expect(screen.getByText('Código por asignar')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 150)) // la hoja abre la celda del nuevo; luego se escribe en la ficha
    await userEvent.type(screen.getByLabelText('Descripción'), 'SELLO MECANICO 16 MM')
    await userEvent.type(screen.getByLabelText('Cantidad (lo contado)'), '6')
    await userEvent.type(screen.getByLabelText('Motivo del ajuste'), 'Conteo')
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(api.registrarAjuste).toHaveBeenCalledWith({ codigo: '100678', cantidad: 6, nota: 'Conteo' }))
    expect(api.altaRepuesto).toHaveBeenCalledWith({ sku: undefined, descripcion: 'SELLO MECANICO 16 MM', estante: '', fila: '' })
  })
})
