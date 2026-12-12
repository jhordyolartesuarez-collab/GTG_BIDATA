// Fase 3 (2026-10-06): contraseña TEMPORAL (usuario EVENTURA). Con
// `debe_cambiar_password` la única pantalla alcanzable es /cuenta/contrasena,
// sin menú; al cambiarla entra a su pantalla de trabajo. El backend aplica la
// misma barrera (test_usuario_eventura.py).
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ProtectedRoute, ProtectedRouteSinShell } from './ProtectedRoute'
import { AuthProvider } from './AuthContext'
import { ChangePasswordPage } from './ChangePasswordPage'
import * as authApi from '../../api/auth'
import * as statusApi from '../../api/status'
import type { TechnicalStatus } from '../../types/api'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import { ThemeProvider } from '../../hooks/useThemePreference'

vi.mock('../../api/auth')
vi.mock('../../api/status')

const EVENTURA = { username: 'EVENTURA', role: 'CONTROL_CALIDAD', permisos: ['AUTORIDAD_CASOS'] }

function abrir(ruta: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
      <ConfirmProvider>
      <MemoryRouter initialEntries={[ruta]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<div>Página de login</div>} />
            <Route path="/fotos-fuentes" element={
              <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}><div>Pantalla de trabajo</div></ProtectedRoute>
            } />
            <Route path="/fotos-fuentes/plantilla" element={
              <ProtectedRouteSinShell><div>Ventana propia</div></ProtectedRouteSinShell>
            } />
            <Route path="/cuenta/contrasena" element={
              <ProtectedRoute roles={['ADMINISTRADOR', 'CONTROL_CALIDAD']}><ChangePasswordPage /></ProtectedRoute>
            } />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
      </ConfirmProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

describe('contraseña temporal', () => {
  beforeEach(() => {
    vi.mocked(authApi.me).mockReset()
    vi.mocked(authApi.changePassword).mockReset()
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(statusApi.technicalStatus).mockResolvedValue({ commit_habilitado: false } as TechnicalStatus)
  })

  it.each(['/fotos-fuentes', '/fotos-fuentes/plantilla'])('desde %s lleva a cambiar la contraseña, sin menú', async (ruta) => {
    vi.mocked(authApi.me).mockResolvedValue({ ...EVENTURA, debe_cambiar_password: true })
    abrir(ruta)
    expect(await screen.findByRole('heading', { name: 'Cambiar contraseña' })).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('contraseña temporal')
    expect(screen.queryByText('Pantalla de trabajo')).not.toBeInTheDocument()
    expect(screen.queryByText('Ventana propia')).not.toBeInTheDocument()
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
  })

  it('al cambiarla refresca la sesión y entra a Fotos de fuentes', async () => {
    vi.mocked(authApi.me)
      .mockResolvedValueOnce({ ...EVENTURA, debe_cambiar_password: true })
      .mockResolvedValueOnce({ ...EVENTURA, debe_cambiar_password: false })
    vi.mocked(authApi.changePassword).mockResolvedValue({ cambiada: true })
    const user = userEvent.setup()
    abrir('/cuenta/contrasena')

    await user.type(await screen.findByLabelText('Contraseña actual'), 'Kq7m-Tz4p-Wx9a')
    await user.type(screen.getByLabelText(/Contraseña nueva \(mínimo/), 'Eventura-Propia-2026')
    await user.type(screen.getByLabelText('Repite la contraseña nueva'), 'Eventura-Propia-2026')
    await user.click(screen.getByRole('button', { name: 'Cambiar contraseña' }))

    expect(authApi.changePassword).toHaveBeenCalledWith('Kq7m-Tz4p-Wx9a', 'Eventura-Propia-2026')
    expect(await screen.findByText('Pantalla de trabajo')).toBeInTheDocument()
  })

  it('no acepta 123456 (menos de 8 caracteres) y puede cerrar sesión', async () => {
    vi.mocked(authApi.me).mockResolvedValue({ ...EVENTURA, debe_cambiar_password: true })
    vi.mocked(authApi.logout).mockResolvedValue({ cerrado: true })
    const user = userEvent.setup()
    abrir('/cuenta/contrasena')

    await user.type(await screen.findByLabelText('Contraseña actual'), 'Kq7m-Tz4p-Wx9a')
    await user.type(screen.getByLabelText(/Contraseña nueva \(mínimo/), '123456')
    await user.type(screen.getByLabelText('Repite la contraseña nueva'), '123456')
    await user.click(screen.getByRole('button', { name: 'Cambiar contraseña' }))
    expect(screen.getByRole('alert')).toHaveTextContent('al menos 8 caracteres')
    expect(authApi.changePassword).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: 'Cerrar sesión' }))
    expect(await screen.findByText('Página de login')).toBeInTheDocument()
  })

  it('sin contraseña temporal, la pantalla es la de siempre (con menú y sin aviso)', async () => {
    vi.mocked(authApi.me).mockResolvedValue({ ...EVENTURA, debe_cambiar_password: false })
    abrir('/cuenta/contrasena')
    expect(await screen.findByRole('heading', { name: 'Cambiar contraseña' })).toBeInTheDocument()
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
    // El formulario no ofrece su propio "Cerrar sesión" (el del menú general sigue ahí, como siempre).
    const formulario = screen.getByRole('button', { name: 'Cambiar contraseña' }).closest('form') as HTMLElement
    expect(within(formulario).queryByRole('button', { name: 'Cerrar sesión' })).not.toBeInTheDocument()
  })
})
