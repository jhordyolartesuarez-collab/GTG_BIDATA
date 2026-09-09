import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { PlanPanel } from './PlanPanel'
import * as api from '../../api/actualizarData'

vi.mock('../../api/actualizarData', async (importOriginal) => {
  const real = await importOriginal<typeof api>()
  return {
    ...real,
    obtenerModos: vi.fn(),
    obtenerCandidatas: vi.fn(),
    crearPlan: vi.fn(),
    revalidarPlan: vi.fn(),
  }
})

vi.mock('../../features/auth/AuthContext', () => ({
  useAuth: () => ({ user: { username: 'qa', role: 'ADMINISTRADOR' } }),
}))

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <PlanPanel analisisId="analisis-1" usuario="qa" />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const MODOS: api.ModoResumen[] = [
  { modo: 'SOLO_CAMBIOS_SUSTANTIVOS', productos: 1, celdas: 1, campos: ['descripcion'], advertencia: null },
  {
    modo: 'SOLO_NORMALIZACIONES', productos: 3, celdas: 5, campos: ['codigo_familia'],
    advertencia: 'Esta opción incluirá 5 cambios de solo normalizaciones según la auditoría actual.',
  },
  { modo: 'CAMBIOS_Y_NORMALIZACIONES', productos: 4, celdas: 6, campos: ['descripcion', 'codigo_familia'], advertencia: null },
]

const CANDIDATA: api.CeldaCandidata = {
  clave: 'CAMBIA', modelo: 'CAMBIA', sku: '2', excel_row: 3, campo: 'descripcion',
  valor_actual: 'VIEJA', valor_propuesto: 'NUEVA', clasificacion: 'ACTUALIZAR_DESDE_ZK',
  politica_vacio: 'EMPTY_DOES_NOT_OVERWRITE', incluida: true, motivo_exclusion: null,
}

const PLAN: api.PlanInmutable = {
  plan_id: 'plan-abc12345', analisis_id: 'analisis-1', usuario: 'qa', creado_at: '2026-08-27T10:00:00Z',
  modo: 'SOLO_CAMBIOS_SUSTANTIVOS', source_hash: 'D6ED5A48'.repeat(8).slice(0, 64),
  zk_hash: '3AECCC5C'.repeat(8).slice(0, 64), rules_version: 'ACTUALIZAR_DATA/1.0.0-textual-estricta',
  code_version: 'gtg-bidata/update-data-plan/1', productos: 1, celdas: 1, excluidas: 0,
  plan_fingerprint: 'a'.repeat(64),
}

describe('PlanPanel', () => {
  beforeEach(() => {
    vi.mocked(api.obtenerModos).mockResolvedValue(MODOS)
    vi.mocked(api.obtenerCandidatas).mockResolvedValue({
      analisis_id: 'analisis-1', modo: 'SOLO_CAMBIOS_SUSTANTIVOS', total: 1, offset: 0, limit: 100,
      items: [CANDIDATA],
    })
  })

  it('muestra el conteo real de cada modo, con el modo por defecto seleccionado', async () => {
    renderPanel()
    const radios = await screen.findAllByRole('radio')
    expect(radios).toHaveLength(3)
    expect(screen.getByText('1 productos · 1 celdas')).toBeInTheDocument()
  })

  it('muestra la advertencia de conteo solo en los modos con normalización', async () => {
    renderPanel()
    await screen.findAllByRole('radio')
    expect(screen.getByText(/Esta opción incluirá 5 cambios/)).toBeInTheDocument()
  })

  it('excluir un producto lo marca y lo envía en la creación del plan', async () => {
    const user = userEvent.setup()
    vi.mocked(api.crearPlan).mockResolvedValue(PLAN)
    renderPanel()

    await screen.findByText('CAMBIA · SKU 2')
    await user.click(screen.getByLabelText('CAMBIA · SKU 2'))
    expect(screen.getByText('Excluido')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Crear plan inmutable' }))
    await waitFor(() =>
      expect(api.crearPlan).toHaveBeenCalledWith('analisis-1', 'qa', 'SOLO_CAMBIOS_SUSTANTIVOS', ['CAMBIA']),
    )
  })

  it('tras crear el plan, revalidar muestra si puede continuar', async () => {
    const user = userEvent.setup()
    vi.mocked(api.crearPlan).mockResolvedValue(PLAN)
    vi.mocked(api.revalidarPlan).mockResolvedValue({
      plan_id: PLAN.plan_id, fuente_cambio: false, zk_cambio: false, procedencia: [],
      celdas: [], productos_desaparecidos: [], bloqueantes: 0, aplicables: 1, puede_continuar: true,
    })
    renderPanel()

    await user.click(await screen.findByRole('button', { name: 'Crear plan inmutable' }))
    await screen.findByRole('button', { name: 'Ejecutar auditoría final' })
    await user.click(screen.getByRole('button', { name: 'Ejecutar auditoría final' }))

    await screen.findByText('Puede continuar')
    expect(screen.getByText('1 aplicables · 0 bloqueantes')).toBeInTheDocument()
  })

  it('un tramo CAMBIO_EXTERNO_NO_REGISTRADO se muestra como advertencia, no como operación completada', async () => {
    const user = userEvent.setup()
    vi.mocked(api.crearPlan).mockResolvedValue(PLAN)
    vi.mocked(api.revalidarPlan).mockResolvedValue({
      plan_id: PLAN.plan_id, fuente_cambio: true, zk_cambio: false,
      procedencia: [{ tipo: 'CAMBIO_EXTERNO_NO_REGISTRADO' }],
      celdas: [], productos_desaparecidos: [], bloqueantes: 0, aplicables: 1, puede_continuar: true,
    })
    renderPanel()

    await user.click(await screen.findByRole('button', { name: 'Crear plan inmutable' }))
    await user.click(await screen.findByRole('button', { name: 'Ejecutar auditoría final' }))

    await screen.findByText(/CAMBIO_EXTERNO_NO_REGISTRADO/)
    expect(screen.getByText(/No equivale a una operación COMPLETED/)).toBeInTheDocument()
  })
})
