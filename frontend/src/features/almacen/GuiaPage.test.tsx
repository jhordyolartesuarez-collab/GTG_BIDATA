import { describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as api from '../../api/almacen'
import * as ot from '../../api/otPacking'
import { GuiaPage } from './GuiaPage'

vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  obtenerCatalogos: vi.fn(), listarGuia: vi.fn(), clientesGarantias: vi.fn(), descargarGuia: vi.fn(),
}))
vi.mock('../../api/otPacking', async (original) => ({ ...(await original<typeof import('../../api/otPacking')>()), miUsuario: vi.fn() }))

const fila = (id: number, referencia: string | null, extra: Partial<api.FilaGuia> = {}): api.FilaGuia => ({
  id, fecha: '2026-11-05', codigo: `2${id}`, sku: `2${id}`, descripcion: `REPUESTO ${id}`, cantidad: 1, referencia,
  motivo: 'Reparacion por Garantia', salida: 'Almacen Repuesto', solicitante: 'JSERNA', nota: null, ...extra,
})

describe('guía de repuestos', () => {
  it('llena el cliente desde Garantías y exporta solo las filas marcadas', async () => {
    localStorage.clear()
    vi.mocked(api.obtenerCatalogos).mockResolvedValue({
      motivos_salida: [], motivos_ingreso: [], unidades: [], estados: [], referencias_por_area: {},
      es_almacen: true, encargados: [], mencionables: [],
    })
    vi.mocked(ot.miUsuario).mockResolvedValue({ activo: true, configurado: true, usuario_garantias: 'jserna', estado: 'CONECTADO' })
    vi.mocked(api.listarGuia).mockResolvedValue({ filas: [fila(1, 'TK7653'), fila(2, 'PR317'), fila(3, null, { nota: 'observados' }), fila(4, 'TK7700', { codigo: '100396', sku: null })] })
    vi.mocked(api.clientesGarantias).mockResolvedValue({ datos: {
      PR317: { documento: '10987654321', razon_social: 'CLIENTE DE PRUEBA DOS', tecnico: '' },
      TK7653: { documento: '10123456781', razon_social: 'CLIENTE DE PRUEBA UNO', tecnico: 'Tecnico Uno' },
    } })
    vi.mocked(api.descargarGuia).mockResolvedValue()
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter><GuiaPage /></MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('CLIENTE DE PRUEBA UNO')).toBeInTheDocument()
    expect(api.clientesGarantias).toHaveBeenCalledWith(['PR317', 'TK7653']) // el sin SKU no se pide ni se ve
    expect(screen.queryByText('100396')).not.toBeInTheDocument()
    await userEvent.click(screen.getByLabelText(/Incluir repuestos sin SKU \(1\)/))
    expect(await screen.findByText('100396')).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText(/Incluir repuestos sin SKU/))
    expect(screen.getByText('7653')).toBeInTheDocument() // el TK va solo con su número, como la plantilla
    await userEvent.type(screen.getByLabelText(/Técnico si Garantías/), 'tecnico1')
    await userEvent.click(screen.getByLabelText('Incluir 23 del 2026-11-05'))
    await userEvent.click(screen.getByRole('button', { name: 'Descargar Excel (2)' }))
    await waitFor(() => expect(api.descargarGuia).toHaveBeenCalled())
    const enviadas = vi.mocked(api.descargarGuia).mock.calls[0][0]
    expect(enviadas.map((f) => [f.referencia, f.documento, f.tecnico])).toEqual([
      ['TK7653', '10123456781', 'Tecnico Uno'], ['PR317', '10987654321', 'TECNICO1'],
    ])
  })
})
