import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { DryRunPanel } from './DryRunPanel'
import { AuthProvider } from '../../features/auth/AuthContext'
import * as saveApi from '../../api/save'
import * as authApi from '../../api/auth'

vi.mock('../../api/save')
vi.mock('../../api/auth')

function renderPanel(puedeGuardarse = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <DryRunPanel previewId="preview-1" puedeGuardarse={puedeGuardarse} />
      </AuthProvider>
    </QueryClientProvider>,
  )
}

function renderPanelConCommit() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <DryRunPanel previewId="preview-1" puedeGuardarse productos={3} celdas={8} />
      </AuthProvider>
    </QueryClientProvider>,
  )
}

describe('DryRunPanel', () => {
  beforeEach(() => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'admin', role: 'ADMINISTRADOR' })
  })

  it('el botón Ejecutar dry-run permanece deshabilitado hasta marcar la confirmación', async () => {
    renderPanel()
    const boton = await screen.findByRole('button', { name: 'Ejecutar dry-run' })
    expect(boton).toBeDisabled()
    await userEvent.setup().click(screen.getByRole('checkbox'))
    expect(boton).toBeEnabled()
  })

  it('si el preview no puede guardarse, la casilla y el botón quedan deshabilitados', async () => {
    renderPanel(false)
    expect(await screen.findByRole('checkbox')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Ejecutar dry-run' })).toBeDisabled()
  })

  it('ya no anuncia que el guardado real esté "próximamente" ni deshabilitado por etapa', async () => {
    // Regresión del 2026-08-07: este panel traía fijo un botón
    // "GUARDAR EN EXCEL — PRÓXIMAMENTE" con el texto "La escritura real
    // permanece deshabilitada durante esta etapa". Tras el despliegue
    // productivo eso es FALSO (WRITE_ENABLED/ALLOW_ORIGINAL_REPLACEMENT están
    // activos y la cabecera anuncia "ESCRITURA REAL HABILITADA"), y mantener
    // ambos mensajes a la vez era una contradicción visible para el usuario.
    renderPanel()
    await screen.findByRole('button', { name: 'Ejecutar dry-run' })
    expect(screen.queryByText(/PRÓXIMAMENTE/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/permanece deshabilitada durante esta etapa/i)).not.toBeInTheDocument()
  })

  it('sin productos/celdas no monta el panel de guardado real', async () => {
    renderPanel()
    await screen.findByRole('button', { name: 'Ejecutar dry-run' })
    expect(screen.queryByRole('heading', { name: 'Guardado real' })).not.toBeInTheDocument()
  })

  it('con productos/celdas monta el panel de guardado real debajo del dry-run', async () => {
    renderPanelConCommit()
    expect(await screen.findByRole('heading', { name: 'Guardado real' })).toBeInTheDocument()
  })

  it('tras ejecutar, muestra "Original modificado: NO" y no aparece ningún texto de guardado real', async () => {
    vi.mocked(saveApi.dryRun).mockResolvedValue({
      success: true, operation_id: 'op-1', preview_id: 'preview-1', status: 'REPLACE_DISABLED',
      dry_run: true, write_enabled: false, original_modified: false, backup_created: true,
      temporary_created: true, temporary_verified: true, replacement_performed: false, rollback_performed: false,
      data: {}, errors: [], warnings: [], transitions: [{ estado: 'PREVIEW_CREATED', timestamp: 't1', detalle: null }],
      started_at: 't0', finished_at: 't1',
    })
    renderPanel()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Ejecutar dry-run' }))
    await waitFor(() => expect(screen.getByText(/Original modificado:\s*NO/)).toBeInTheDocument())
    expect(screen.queryByText(/PRODUCTOS GUARDADOS/i)).not.toBeInTheDocument()
  })

  it('el dry-run se ejecuta asociado al usuario autenticado, no a un valor fijo', async () => {
    vi.mocked(authApi.me).mockResolvedValue({ username: 'qa_etapa7', role: 'ADMINISTRADOR' })
    vi.mocked(saveApi.dryRun).mockResolvedValue({
      success: true, operation_id: 'op-2', preview_id: 'preview-1', status: 'REPLACE_DISABLED',
      dry_run: true, write_enabled: false, original_modified: false, backup_created: true,
      temporary_created: true, temporary_verified: true, replacement_performed: false, rollback_performed: false,
      data: {}, errors: [], warnings: [], transitions: [], started_at: 't0', finished_at: 't1',
    })
    renderPanel()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Ejecutar dry-run' }))
    await waitFor(() => expect(saveApi.dryRun).toHaveBeenCalledWith('preview-1', 'qa_etapa7'))
  })
})
