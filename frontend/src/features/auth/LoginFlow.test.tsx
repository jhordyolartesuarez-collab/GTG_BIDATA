import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { LoginPage } from './LoginPage'
import { ProtectedRoute } from './ProtectedRoute'
import { AuthProvider } from './AuthContext'
import * as authApi from '../../api/auth'
import * as dashboardApi from '../../api/dashboard'

// Regresión del defecto reportado 2026-08-05: login exitoso -> el dashboard
// se queda visible, no rebota a /login. Ese rebote ocurría en el navegador
// real por un desajuste de host (SameSite dropeaba la cookie en las
// llamadas de dashboard), algo que este entorno jsdom no puede reproducir
// (no aplica la política SameSite del navegador) -- lo que SÍ cubre esta
// prueba es que, dada una sesión que el backend reconoce como válida en
// TODAS las llamadas, el frontend no se desloguea solo ni entra en carrera
// contra sí mismo. La cobertura del caso de host real está en
// backend/tests/test_authorization.py (login real + /me + dashboard) y en
// la verificación manual con navegador real (ver docs/ESTADO_PROYECTO.md).
vi.mock('../../api/auth')
vi.mock('../../api/dashboard')

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/login']}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <div>Contenido del dashboard</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('flujo login -> dashboard', () => {
  beforeEach(() => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: false })
    vi.mocked(authApi.me).mockReset()
    vi.mocked(authApi.login).mockResolvedValue({
      user: { username: 'admin', role: 'ADMINISTRADOR' },
      expires_minutes: 480,
    })
    vi.mocked(dashboardApi.resumen).mockResolvedValue({} as never)
    vi.mocked(dashboardApi.porMarca).mockResolvedValue([])
    vi.mocked(dashboardApi.porFamilia).mockResolvedValue([])
    vi.mocked(dashboardApi.porSubfamilia).mockResolvedValue([])
    vi.mocked(dashboardApi.porLineaNegocio).mockResolvedValue([])
  })

  it('tras un login exitoso el dashboard se muestra y permanece visible (no vuelve a /login)', async () => {
    renderApp()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Usuario'), 'admin')
    await user.type(screen.getByLabelText('Contraseña'), 'ClaveSegura123')
    await user.click(screen.getByRole('button', { name: 'Ingresar' }))

    expect(await screen.findByText('Contenido del dashboard')).toBeInTheDocument()

    // Si hubiera una carrera que deslogueara al usuario tras la navegación
    // (p. ej. una verificación de sesión inicial resolviendo tarde), el
    // dashboard desaparecería y volveríamos a ver el formulario de login.
    await waitFor(() => expect(screen.queryByLabelText('Usuario')).not.toBeInTheDocument())
    expect(screen.getByText('Contenido del dashboard')).toBeInTheDocument()
  })
})
