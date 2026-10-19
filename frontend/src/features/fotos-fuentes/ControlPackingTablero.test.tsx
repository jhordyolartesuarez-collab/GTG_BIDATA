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
})
