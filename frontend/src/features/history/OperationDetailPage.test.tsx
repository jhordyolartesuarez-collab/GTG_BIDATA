import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { OperationDetailPage } from './OperationDetailPage'
import * as historyApi from '../../api/history'
import * as actualizarDataApi from '../../api/actualizarData'
import type { PlanInmutable } from '../../api/actualizarData'
import { ApiClientError } from '../../api/client'
import type { OperationDetail, OperationSummary } from '../../types/api'

vi.mock('../../api/history')
vi.mock('../../api/actualizarData', async (importOriginal) => {
  const real = await importOriginal<typeof actualizarDataApi>()
  return { ...real, obtenerPlan: vi.fn() }
})

const OP = '650a52b352cf4d0f8bae1665b237ca25'

function operacion(overrides: Partial<OperationSummary> = {}): OperationSummary {
  return {
    operation_id: OP,
    batch_id: OP,
    preview_id: 'preview-1',
    usuario: 'JOLARTE',
    modo: 'EDIT',
    inicio: '2026-09-16T10:00:00',
    fin: '2026-09-16T10:00:05',
    estado: 'COMPLETED',
    altas: 0,
    actualizaciones: 1,
    sin_cambios: 0,
    bloqueados: 0,
    celdas_modificadas: 1,
    celdas_borradas: 0,
    dry_run: false,
    write_enabled: true,
    replacement_performed: true,
    rollback_performed: false,
    error: null,
    ...overrides,
  }
}

function detalle(overrides: Partial<OperationDetail> = {}): OperationDetail {
  return {
    operacion: operacion(),
    eventos: [],
    cambios: [],
    errores: [],
    advertencias: [],
    diagnostico: null,
    ...overrides,
  }
}

function plan(overrides: Partial<PlanInmutable> = {}): PlanInmutable {
  return {
    plan_id: 'preview-1',
    analisis_id: 'analisis-1',
    usuario: 'JOLARTE',
    creado_at: '2026-09-16T09:50:00',
    modo: 'SOLO_CAMBIOS_SUSTANTIVOS',
    source_hash: 'a'.repeat(64),
    zk_hash: 'b'.repeat(64),
    rules_version: '1',
    code_version: '1',
    productos: 12,
    celdas: 20,
    excluidas: 0,
    plan_fingerprint: 'c'.repeat(64),
    ...overrides,
  }
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/historial/${OP}`]}>
        <Routes>
          <Route path="/historial/:operationId" element={<OperationDetailPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('OperationDetailPage - enlace a ACTUALIZAR DATA', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('muestra el enlace al plan cuando preview_id corresponde a un plan de ACTUALIZAR DATA', async () => {
    vi.mocked(historyApi.detalleOperacion).mockResolvedValue(detalle())
    vi.mocked(actualizarDataApi.obtenerPlan).mockResolvedValue(plan())

    renderPage()

    expect(await screen.findByText(/viene de un plan de ACTUALIZAR DATA/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir a ACTUALIZAR DATA' })).toHaveAttribute(
      'href',
      '/administracion/actualizar-data',
    )
    expect(actualizarDataApi.obtenerPlan).toHaveBeenCalledWith('preview-1')
  })

  it('no muestra nada cuando el preview_id no corresponde a ningún plan', async () => {
    vi.mocked(historyApi.detalleOperacion).mockResolvedValue(detalle())
    vi.mocked(actualizarDataApi.obtenerPlan).mockRejectedValue(
      new ApiClientError(400, 'ACTUALIZAR_DATA_INVALIDO', "No existe el plan 'preview-1'."),
    )

    renderPage()

    await waitFor(() => expect(actualizarDataApi.obtenerPlan).toHaveBeenCalled())
    expect(screen.queryByText(/viene de un plan de ACTUALIZAR DATA/)).not.toBeInTheDocument()
  })

  it('no consulta el plan cuando la operación no tiene preview_id', async () => {
    vi.mocked(historyApi.detalleOperacion).mockResolvedValue(
      detalle({ operacion: operacion({ preview_id: null }) }),
    )

    renderPage()

    await screen.findByText('Detalle de la operación')
    expect(actualizarDataApi.obtenerPlan).not.toHaveBeenCalled()
  })
})
