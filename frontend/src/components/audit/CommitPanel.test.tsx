import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { CommitPanel } from './CommitPanel'
import * as saveApi from '../../api/save'

vi.mock('../../api/save', async (importOriginal) => {
  const real = await importOriginal<typeof saveApi>()
  return { ...real, commit: vi.fn(), REAL_SAVE_ENABLED: true }
})

// Desde la fase de conciliación el panel enlaza al Centro y ofrece "Comprobar
// nuevamente", así que necesita router y este cliente de API.
vi.mock('../../api/reconciliation', () => ({ comprobarDisponibilidad: vi.fn() }))

vi.mock('../../features/auth/AuthContext', () => ({
  useAuth: () => ({ user: { username: 'qa', role: 'ADMINISTRADOR' } }),
}))

function renderPanel(props: Partial<Parameters<typeof CommitPanel>[0]> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <CommitPanel
          previewId="prev-abc123456789"
          puedeGuardarse
          productos={3}
          celdas={8}
          {...props}
        />
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

const RESULTADO_OK = {
  success: true,
  operation_id: 'op-1',
  preview_id: 'prev-abc123456789',
  status: 'COMPLETED',
  dry_run: false,
  write_enabled: true,
  original_modified: true,
  backup_created: true,
  temporary_created: true,
  temporary_verified: true,
  replacement_performed: true,
  rollback_performed: false,
  data: {},
  errors: [],
  warnings: [],
  transitions: [{ estado: 'COMPLETED', timestamp: '2026-08-07T08:02:25', detalle: null }],
  started_at: '2026-08-07T08:01:23',
  finished_at: '2026-08-07T08:02:25',
} as never

describe('CommitPanel', () => {
  beforeEach(() => {
    vi.mocked(saveApi.commit).mockReset()
  })

  it('avisa de que modifica el archivo real', () => {
    renderPanel()
    expect(screen.getByText(/modifica el archivo Excel real/)).toBeInTheDocument()
  })

  it('el botón está deshabilitado hasta completar las DOS confirmaciones', async () => {
    renderPanel()
    const user = userEvent.setup()
    const boton = screen.getByRole('button', { name: 'Guardar de verdad' })
    expect(boton).toBeDisabled()

    await user.click(screen.getByRole('checkbox'))
    expect(boton).toBeDisabled() // falta escribir GUARDAR

    await user.type(screen.getByLabelText(/Escribe/), 'GUARDAR')
    expect(boton).toBeEnabled()
  })

  it('escribir GUARDAR sin marcar la casilla no basta', async () => {
    renderPanel()
    await userEvent.setup().type(screen.getByLabelText(/Escribe/), 'GUARDAR')
    expect(screen.getByRole('button', { name: 'Guardar de verdad' })).toBeDisabled()
  })

  it('no acepta un texto de confirmación distinto', async () => {
    renderPanel()
    const user = userEvent.setup()
    await user.click(screen.getByRole('checkbox'))
    await user.type(screen.getByLabelText(/Escribe/), 'guardar ya')
    expect(screen.getByRole('button', { name: 'Guardar de verdad' })).toBeDisabled()
  })

  it('con bloqueantes no ofrece confirmación alguna', () => {
    renderPanel({ puedeGuardarse: false })
    expect(screen.getByText(/tiene bloqueantes/)).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Guardar de verdad' })).toBeDisabled()
  })

  it('bloqueantes solo de Campo/Valor: escribir REVISADO habilita las confirmaciones y guarda con REVISADO', async () => {
    vi.mocked(saveApi.commit).mockResolvedValue(RESULTADO_OK)
    renderPanel({ puedeGuardarse: false, requiereRevision: true })
    const user = userEvent.setup()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()

    await user.type(screen.getByLabelText(/REVISADO/), 'revisad')
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    await user.type(screen.getByLabelText(/REVISADO/), 'o')

    await user.click(screen.getByRole('checkbox'))
    await user.type(screen.getByLabelText(/Escribe GUARDAR/), 'GUARDAR')
    await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))
    expect(saveApi.commit).toHaveBeenCalledWith('prev-abc123456789', 'qa', 'REVISADO')
  })

  it('bloqueantes que no son Campo/Valor no ofrecen REVISADO', () => {
    renderPanel({ puedeGuardarse: false, requiereRevision: false })
    expect(screen.queryByLabelText(/REVISADO/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Guardar de verdad' })).toBeDisabled()
  })

  it('muestra el detalle de lo que se va a escribir', () => {
    renderPanel({ productos: 3, celdas: 8 })
    expect(screen.getByText('3')).toBeInTheDocument()
    expect(screen.getByText('8')).toBeInTheDocument()
    expect(screen.getByText('qa')).toBeInTheDocument()
  })

  it('llama a commit con el preview y el usuario, y muestra el resultado', async () => {
    vi.mocked(saveApi.commit).mockResolvedValue(RESULTADO_OK)
    const onCommitted = vi.fn()
    renderPanel({ onCommitted })
    const user = userEvent.setup()
    await user.click(screen.getByRole('checkbox'))
    await user.type(screen.getByLabelText(/Escribe/), 'GUARDAR')
    await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))

    expect(saveApi.commit).toHaveBeenCalledWith('prev-abc123456789', 'qa')
    expect(await screen.findByText('COMPLETED')).toBeInTheDocument()
    expect(onCommitted).toHaveBeenCalled()
    // tras guardar ya no se puede volver a pulsar
    expect(screen.queryByRole('button', { name: 'Guardar de verdad' })).not.toBeInTheDocument()
  })

  it('con FILE_IN_USE no llama a onCommitted', async () => {
    vi.mocked(saveApi.commit).mockResolvedValue({ ...(RESULTADO_OK as object), status: 'FILE_IN_USE' } as never)
    const onCommitted = vi.fn()
    renderPanel({ onCommitted })
    const user = userEvent.setup()
    await user.click(screen.getByRole('checkbox'))
    await user.type(screen.getByLabelText(/Escribe/), 'GUARDAR')
    await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))

    expect(await screen.findByText('FILE_IN_USE')).toBeInTheDocument()
    expect(onCommitted).not.toHaveBeenCalled()
  })

  it('con ROLLED_BACK no llama a onCommitted', async () => {
    vi.mocked(saveApi.commit).mockResolvedValue({ ...(RESULTADO_OK as object), status: 'ROLLED_BACK' } as never)
    const onCommitted = vi.fn()
    renderPanel({ onCommitted })
    const user = userEvent.setup()
    await user.click(screen.getByRole('checkbox'))
    await user.type(screen.getByLabelText(/Escribe/), 'GUARDAR')
    await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))

    expect(await screen.findByText('ROLLED_BACK')).toBeInTheDocument()
    expect(onCommitted).not.toHaveBeenCalled()
  })

  it('muestra el error si el backend rechaza', async () => {
    vi.mocked(saveApi.commit).mockRejectedValue(new Error('WRITE_DISABLED'))
    renderPanel()
    const user = userEvent.setup()
    await user.click(screen.getByRole('checkbox'))
    await user.type(screen.getByLabelText(/Escribe/), 'GUARDAR')
    await user.click(screen.getByRole('button', { name: 'Guardar de verdad' }))
    expect(await screen.findByRole('alert')).toBeInTheDocument()
  })
})

describe('CommitPanel con el guardado real deshabilitado en el build', () => {
  it('no ofrece ningún botón de guardado', async () => {
    vi.resetModules()
    vi.doMock('../../api/save', async (importOriginal) => {
      const real = await importOriginal<typeof saveApi>()
      return { ...real, commit: vi.fn(), REAL_SAVE_ENABLED: false }
    })
    const { CommitPanel: Panel } = await import('./CommitPanel')
    const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <Panel previewId="p" puedeGuardarse productos={1} celdas={1} />
      </QueryClientProvider>,
    )
    expect(screen.getByText(/guardado real deshabilitado/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Guardar de verdad' })).not.toBeInTheDocument()
    vi.doUnmock('../../api/save')
  })
})
