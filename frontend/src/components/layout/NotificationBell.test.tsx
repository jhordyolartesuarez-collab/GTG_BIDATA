import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { NotificationBell } from './NotificationBell'
import * as notificationsApi from '../../api/notifications'
import type { NotificationList } from '../../api/notifications'

vi.mock('../../api/notifications')

function renderBell() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <NotificationBell />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const LISTA: NotificationList = {
  notificaciones: [
    { id: 'n1', tipo: 'RECONCILIACION_PENDIENTE', mensaje: 'Guardado incierto: operación op1', enlace: '/administracion/conciliacion', creado_at: '2026-09-04T10:00:00', leido_at: null },
    { id: 'n2', tipo: 'COPILOT_ESPERANDO_AUDITORIA', mensaje: 'Copilot necesita auditoría: TAC0501', enlace: '/togroup', creado_at: '2026-09-03T09:00:00', leido_at: '2026-09-03T09:05:00' },
  ],
  no_leidas: 1,
}

describe('NotificationBell', () => {
  beforeEach(() => {
    vi.mocked(notificationsApi.listarNotificaciones).mockResolvedValue(LISTA)
    vi.mocked(notificationsApi.marcarLeida).mockResolvedValue({ ok: true })
  })

  it('muestra el conteo de no leídas en la campana', async () => {
    renderBell()
    expect(await screen.findByText('1')).toBeInTheDocument()
  })

  it('no muestra el badge cuando no hay notificaciones sin leer', async () => {
    vi.mocked(notificationsApi.listarNotificaciones).mockResolvedValue({ ...LISTA, no_leidas: 0 })
    renderBell()
    await screen.findByRole('button', { name: 'Notificaciones' })
    expect(screen.queryByText('0')).not.toBeInTheDocument()
  })

  it('al hacer click abre el panel con la lista, y Escape lo cierra', async () => {
    renderBell()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Notificaciones' }))
    expect(screen.getByRole('dialog', { name: 'Notificaciones' })).toBeInTheDocument()
    expect(screen.getByText('Guardado incierto: operación op1')).toBeInTheDocument()
    expect(screen.getByText('Copilot necesita auditoría: TAC0501')).toBeInTheDocument()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Notificaciones' })).not.toBeInTheDocument()
  })

  it('clickear una notificación la marca leída y navega a su enlace', async () => {
    renderBell()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Notificaciones' }))
    await user.click(screen.getByText('Guardado incierto: operación op1'))

    expect(vi.mocked(notificationsApi.marcarLeida).mock.calls[0][0]).toBe('n1')
    expect(screen.queryByRole('dialog', { name: 'Notificaciones' })).not.toBeInTheDocument()
  })
})
