// Control Packing UL (2026-10-19): el dashboard que reemplaza al Excel de control.
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ControlPackingTablero } from './ControlPackingTablero'
import * as api from '../../api/fotosFuentes'
import type { PackingControl } from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes')
let rol = 'CONTROL_CALIDAD'
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'u', role: rol } }) }))

const fila = (o: Partial<PackingControl>): PackingControl => ({
  packing_id: 'P2026-90', prefijo: 'P2026', numero: 90, emp: 'SF', proveedor: 'TOTAL', en_sistema: true,
  origen: 'GTG BIDATA', estado: 'Revisado CC', estado_manual: null, revisados: 12, total: 12,
  fecha_descarga: '2026-10-16', supervisor: 'JOLARTE', ...o,
})

function renderTablero(onAbrir = vi.fn()) {
  vi.mocked(api.controlPackings).mockResolvedValue({
    estados: ['Revisado CC', 'No llega'],
    packings: [
      fila({}),
      fila({ packing_id: 'P2025-94', prefijo: 'P2025', numero: 94, en_sistema: false, origen: 'Revisión importada', estado: 'No llega', emp: 'IE' }),
    ],
  })
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ControlPackingTablero onAbrir={onAbrir} />
    </QueryClientProvider>,
  )
  return onAbrir
}

describe('ControlPackingTablero', () => {
  it('cuenta por estado, filtra y abre solo los packings del sistema', async () => {
    const onAbrir = renderTablero()
    const user = userEvent.setup()

    await screen.findByText('Revisión importada')
    expect(screen.getByText('SF: 1 · IE: 1')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'No llega (1)' }))
    expect(screen.queryByRole('button', { name: 'P2026-90' })).not.toBeInTheDocument()
    expect(screen.getByText('P2025-94')).toBeInTheDocument() // importado: sin enlace
    await user.click(screen.getByRole('button', { name: 'Todos (2)' }))
    await user.click(screen.getByRole('button', { name: 'P2026-90' }))
    expect(onAbrir).toHaveBeenCalledWith('P2026', '90')
  })

  it('el administrador elige el estado a mano; vacío vuelve al automático', async () => {
    rol = 'ADMINISTRADOR'
    renderTablero()
    vi.mocked(api.elegirEstadoPacking).mockResolvedValue({ ok: true })
    const user = userEvent.setup()

    await user.selectOptions(await screen.findByLabelText('Estado de P2025-94'), 'No llega')
    expect(api.elegirEstadoPacking).toHaveBeenCalledWith('P2025-94', 'No llega')
    rol = 'CONTROL_CALIDAD'
  })

  it('muestra las fechas de importaciones; el administrador importa el Excel y ve qué cambió', async () => {
    rol = 'ADMINISTRADOR'
    vi.mocked(api.ultimaImportacionExcel).mockResolvedValue(null)
    vi.mocked(api.textoCambios).mockImplementation((c) => `entran ${c.entran.join(', ')}`)
    vi.mocked(api.importarExcelImportaciones).mockResolvedValue({
      importado_por: 'JOLARTE', importado_at: '2026-11-03T12:00:00', filas: 10, packings: 2, contenedores: 1,
      cambios: { 'P2026-104': { entran: ['MOD-C'], salen: [], cantidad: [] } },
    })
    vi.mocked(api.controlPackings).mockResolvedValue({
      estados: [], packings: [fila({ llegada_callao: '2026-10-26', descarga_importaciones: '2026-11-06' })],
    })
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ControlPackingTablero onAbrir={vi.fn()} />
      </QueryClientProvider>,
    )
    const user = userEvent.setup()

    expect(await screen.findByText('2026-10-26')).toBeInTheDocument()
    expect(screen.getByText('2026-11-06')).toBeInTheDocument()
    expect(await screen.findByLabelText('Excel de importaciones')).toHaveTextContent('todavía no se importó')
    const archivo = new File(['x'], 'DESCARGA CONTENEDORES.xlsx')
    await user.upload(screen.getByLabelText('Importar Excel'), archivo)
    expect(api.importarExcelImportaciones).toHaveBeenCalledWith(archivo)
    expect(await screen.findByLabelText('Excel de importaciones')).toHaveTextContent('importado por JOLARTE')
    await user.click(screen.getByText('Cambios de la última importación en 1 packing(s)'))
    screen.getByText('P2026-104: entran MOD-C')
    rol = 'CONTROL_CALIDAD'
  })
})
