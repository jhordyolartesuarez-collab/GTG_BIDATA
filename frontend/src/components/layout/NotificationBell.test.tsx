import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { NotificationBell } from './NotificationBell'
import * as notificationsApi from '../../api/notifications'
import type { NotificationList } from '../../api/notifications'
import * as fotosFuentesApi from '../../api/fotosFuentes'
import * as push from '../../utils/pushSuscripcion'

vi.mock('../../api/notifications')
vi.mock('../../api/fotosFuentes', async (original) => ({
  ...(await original<typeof import('../../api/fotosFuentes')>()),
  obtenerClavePush: vi.fn(),
  registrarPushChat: vi.fn(),
}))
vi.mock('../../utils/pushSuscripcion', async (original) => ({
  ...(await original<typeof import('../../utils/pushSuscripcion')>()),
  suscribirPush: vi.fn(),
}))

function renderBell(esAdministrador = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <NotificationBell esAdministrador={esAdministrador} />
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
    vi.mocked(notificationsApi.descartarNotificacion).mockResolvedValue({ ok: true })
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

  it('descartar una notificación la borra sin marcarla leída ni navegar', async () => {
    renderBell()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Notificaciones' }))
    await user.click(screen.getByRole('button', { name: /Descartar notificación: Guardado incierto/ }))

    expect(vi.mocked(notificationsApi.descartarNotificacion).mock.calls[0][0]).toBe('n1')
    expect(screen.getByRole('dialog', { name: 'Notificaciones' })).toBeInTheDocument()
  })

  // Regresión real (2026-09-15): `button-loading` estaba puesto SIEMPRE en
  // este botón en vez de solo mientras `activarPush.isPending` -- esa clase
  // fija `color: transparent !important; pointer-events: none` de forma
  // permanente (ver .button-loading en index.css), así que el botón nunca
  // fue visible ni clickeable para nadie desde que se implementó push. Mismo
  // patrón de guardia que ya existe en TogroupPipelinePage.test.tsx. El stub
  // de navigator.serviceWorker/PushManager vive en src/tests/setup.ts (tiene
  // que existir ANTES del import estático de arriba, ya que `PUSH_SOPORTADO`
  // se calcula una sola vez al cargar el módulo).
  it('el botón "Activar notificaciones" es visible y clickeable (sin button-loading) antes de activar', async () => {
    renderBell()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Notificaciones' }))

    const boton = await screen.findByRole('button', { name: 'Activar notificaciones en este dispositivo' })
    expect(boton).not.toHaveClass('button-loading')
    expect(boton).not.toBeDisabled()
  })

  it('calidad (Fase 4) activa los avisos por la suscripción de Fotos de fuentes, no por la de administración', async () => {
    vi.mocked(fotosFuentesApi.obtenerClavePush).mockResolvedValue({ public_key: 'clave' })
    vi.mocked(fotosFuentesApi.registrarPushChat).mockResolvedValue({ ok: true })
    vi.mocked(push.suscribirPush).mockResolvedValue({ endpoint: 'https://push.example/x' })
    renderBell(false)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Notificaciones' }))
    await user.click(await screen.findByRole('button', { name: 'Activar notificaciones en este dispositivo' }))
    await waitFor(() => expect(fotosFuentesApi.registrarPushChat).toHaveBeenCalledWith({ endpoint: 'https://push.example/x' }))
    expect(push.suscribirPush).toHaveBeenCalledWith('clave')
    expect(notificationsApi.obtenerClavePublicaVapid).not.toHaveBeenCalled()
    expect(notificationsApi.guardarSuscripcionPush).not.toHaveBeenCalled()
  })

  it('si el navegador no deja activar los avisos, lo dice en palabras simples', async () => {
    vi.mocked(fotosFuentesApi.obtenerClavePush).mockResolvedValue({ public_key: 'clave' })
    vi.mocked(push.suscribirPush).mockRejectedValue(new DOMException('Registration failed - push service error', 'AbortError'))
    renderBell(false)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Notificaciones' }))
    await user.click(await screen.findByRole('button', { name: 'Activar notificaciones en este dispositivo' }))
    expect(await screen.findByText(/No se pudieron activar los avisos en este dispositivo/)).toBeInTheDocument()
    expect(screen.queryByText(/push service error/)).not.toBeInTheDocument()
  })
})
