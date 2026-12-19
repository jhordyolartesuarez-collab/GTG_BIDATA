// Control Packing UL (2026-10-19): el dashboard que reemplaza al Excel de control.
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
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

const DOS = [
  fila({}),
  fila({ packing_id: 'P2025-94', prefijo: 'P2025', numero: 94, en_sistema: false, origen: 'Revisión importada', estado: 'No llega', emp: 'IE' }),
]

function renderTablero(packings = DOS) {
  vi.mocked(api.controlPackings).mockResolvedValue({ estados: ['Revisado CC', 'No llega'], packings })
  const onAbrir = vi.fn()
  return { onAbrir, ...render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ControlPackingTablero onAbrir={onAbrir} />
      </QueryClientProvider>
    </MemoryRouter>,
  ) }
}

describe('ControlPackingTablero', () => {
  it('cuenta por estado, filtra y abre solo los packings del sistema', async () => {
    const { onAbrir } = renderTablero()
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

  it('muestra las fechas en corto y qué cambió en la última importación del Excel', async () => {
    vi.mocked(api.ultimaImportacionExcel).mockResolvedValue({
      importado_por: 'JOLARTE', importado_at: '2026-11-03T12:00:00', filas: 10, packings: 2, contenedores: 1,
      cambios: { 'P2026-104': { entran: ['MOD-C'], salen: [], cantidad: [] } },
    })
    vi.mocked(api.textoCambios).mockImplementation((c) => `entran ${c.entran.join(', ')}`)
    const user = userEvent.setup()
    renderTablero([fila({ llegada_callao: '2026-10-26', fecha_descarga: null, descarga_prevista: '2026-11-06' })])

    expect(await screen.findByText('Callao: 26 oct')).toBeInTheDocument()
    expect(screen.getByText('Se espera el 06 nov')).toBeInTheDocument()
    expect(await screen.findByLabelText('Excel de importaciones')).toHaveTextContent('importado por JOLARTE')
    await user.click(screen.getByText('Cambios de la última importación en 1 packing(s)'))
    screen.getByText('P2026-104: entran MOD-C')
  })

  it('filtra los descargados por periodo: lo no confirmado se ve, pero no se cuenta', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 11, 19, 10) })
    try {
      const user = userEvent.setup()
      renderTablero([
        fila({ packing_id: 'P2026-125', fecha_descarga: '2026-12-16', inicio_revision: '2026-12-16', fin_revision: '2026-12-19' }),
        fila({ packing_id: 'P2026-129', fecha_descarga: '2026-12-17', descarga_confirmada: false }),
        fila({ packing_id: 'P2026-127', fecha_descarga: '2026-12-10' }),
      ])

      await user.click(await screen.findByRole('button', { name: 'Semana (1)' }))
      expect(screen.getByRole('button', { name: 'P2026-125' })).toBeInTheDocument()
      expect(screen.getByText('Terminó el 19 dic')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'P2026-129' })).toBeInTheDocument()
      expect(screen.getByText('1 descargados · 1 sin confirmar')).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'P2026-127' })).not.toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Periodo anterior' }))
      expect(screen.getByText('07 dic – 13 dic')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'P2026-127' })).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('el administrador ve qué productos no tienen ficha y dónde generarla; los demás roles, no', async () => {
    const ficha = { motivo: 'NO_ESTA', estado: 'FALTA', batch_id: null } as const
    const packing = fila({
      packing_id: 'P2026-128', fichas: { total: 86, faltan: [
        { ...ficha, modelo: 'ZAC-26', marca: 'ENZO', otra_marca: true },
        { ...ficha, modelo: 'TIDLI2013682', marca: 'TOTAL', otra_marca: false, estado: 'LISTO_PARA_ENVIAR', batch_id: 'b1' },
      ] },
    })
    rol = 'ADMINISTRADOR'
    const user = userEvent.setup()
    const { unmount } = renderTablero([packing, fila({ packing_id: 'P2026-127', fichas: { total: 58, faltan: [] } })])

    await user.click(await screen.findByRole('button', { name: 'Faltan fichas: 2 en 1 packing' }))
    expect(screen.queryByText('Completas')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Faltan 2 de 86' }))
    expect(screen.getByText('ZAC-26')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Falta enviarla a la IA' })).toHaveAttribute('href', '/administracion/fichas-togroup?batch=b1')
    expect(screen.getAllByRole('link', { name: 'Generar' }).map((a) => a.getAttribute('href'))).toEqual([
      '/administracion/fichas-togroup?packing=P2026-128', '/administracion/fichas-togroup?otras=P2026-128',
    ])
    unmount()
    rol = 'CONTROL_CALIDAD'
    renderTablero([packing])
    await screen.findByText('P2026-128')
    expect(screen.queryByText(/Faltan/)).not.toBeInTheDocument()
  })
})
