import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as api from '../../api/casos'
import type { CasoResumen } from '../../api/casos'
import { CasosListaPage, CasosListaVentanaPage } from './CasosListaPage'
import { EventSourceFalso } from './eventSourceFalso'

vi.mock('../../api/casos', async (original) => ({
  ...(await original<typeof import('../../api/casos')>()),
  listarCasos: vi.fn(),
  abrirEnVentanaPropia: vi.fn(),
}))

function resumen(id: number, extra: Partial<CasoResumen> = {}): CasoResumen {
  return {
    id, packing_id: 'P2026-86', prefijo: 'P2026', numero: 86, modelo: `MOD${id}`, sku: null, codigo: null,
    descripcion: null, cantidad: null, sede_actual: null, sede_destino: null, motivo: null, observacion: null,
    solucion_propuesta: null, solucion_aplicada: null, ot_numero: null, sin_ot: null, responsable: 'EVENTURA',
    prioridad: 'NORMAL', estado: 'REPORTADO', estado_texto: 'Reportado', creado_por: 'MLUIS',
    creado_at: '2026-10-06T10:00:00+00:00', actualizado_at: `2026-10-06T1${id}:00:00+00:00`,
    visto_bueno_por: null, visto_bueno_at: null, cerrado_por: null, cerrado_at: null, version: 1, te_toca: false,
    ...extra,
  }
}

function renderLista(ventana = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{ventana ? <CasosListaVentanaPage /> : <CasosListaPage />}</MemoryRouter>
    </QueryClientProvider>,
  )
}

const modelos = () => screen.getAllByRole('link').map((a) => a.textContent)

describe('CasosListaPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    EventSourceFalso.instalar()
    vi.mocked(api.listarCasos).mockResolvedValue({
      casos: [
        resumen(1),
        resumen(2, { te_toca: true }),
        resumen(3, { prioridad: 'URGENTE', sede_actual: 'ATE CENTRAL', sede_destino: 'CANGALLO', cantidad: 4 }),
      ],
      estados: {},
    })
  })

  it('arranca en "Me toca", ordena lo mío y lo urgente primero, y enlaza a cada caso', async () => {
    renderLista()
    await screen.findByText('#2 · MOD2')
    expect(api.listarCasos).toHaveBeenCalledWith({ mios: true, cerrados: false }, expect.anything())
    expect(modelos()).toEqual(['#2 · MOD2', '#3 · MOD3', '#1 · MOD1'])
    expect(screen.getByRole('link', { name: '#3 · MOD3' })).toHaveAttribute('href', '/fotos-fuentes/casos/3')
    expect(screen.getByText(/ATE CENTRAL → CANGALLO · 4 u\./)).toBeInTheDocument()
  })

  it('cambia de vista y filtra por texto sin pedir de nuevo', async () => {
    const user = userEvent.setup()
    renderLista()
    await screen.findByText('#2 · MOD2')
    await user.click(screen.getByRole('tab', { name: 'Todos (con cerrados)' }))
    await waitFor(() => expect(api.listarCasos).toHaveBeenLastCalledWith({ mios: false, cerrados: true }, expect.anything()))
    await user.type(screen.getByRole('searchbox'), 'mod1')
    expect(modelos()).toEqual(['#1 · MOD1'])
  })

  it('se actualiza sola con el stream general de casos', async () => {
    renderLista()
    await screen.findByText('#2 · MOD2')
    expect(EventSourceFalso.ultima().url).toMatch(/\/api\/casos\/stream$/)
    vi.mocked(api.listarCasos).mockResolvedValue({ casos: [resumen(4, { te_toca: true })], estados: {} })
    act(() => EventSourceFalso.ultima().emitir('caso', { id: 50, caso_id: 4, tipo: 'CREADO' }))
    expect(await screen.findByText('#4 · MOD4')).toBeInTheDocument()
  })

  it('al reconectar recarga la lista (cubre lo que pasó en el corte)', async () => {
    renderLista()
    await screen.findByText('#2 · MOD2')
    const llamadas = vi.mocked(api.listarCasos).mock.calls.length
    act(() => EventSourceFalso.ultima().abrir())
    act(() => EventSourceFalso.ultima().fallar(false))
    act(() => EventSourceFalso.ultima().abrir())
    await waitFor(() => expect(vi.mocked(api.listarCasos).mock.calls.length).toBe(llamadas + 1))
  })

  it('en ventana propia los enlaces siguen en ventana propia', async () => {
    renderLista(true)
    expect(await screen.findByRole('link', { name: '#2 · MOD2' })).toHaveAttribute('href', '/fotos-fuentes/casos/2/ventana')
    expect(screen.queryByRole('button', { name: '↗ Abrir en ventana propia' })).not.toBeInTheDocument()
  })
})
