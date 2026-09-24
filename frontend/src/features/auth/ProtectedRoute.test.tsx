import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ProtectedRoute } from './ProtectedRoute'
import { AuthProvider } from './AuthContext'
import * as authApi from '../../api/auth'
import * as statusApi from '../../api/status'
import type { TechnicalStatus } from '../../types/api'

vi.mock('../../api/auth')
vi.mock('../../api/status')

function renderProtected(roles?: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/']}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<div>Página de login</div>} />
            <Route path="/fotos-fuentes" element={<div>Fotos de fuentes</div>} />
            <Route
              path="/"
              element={
                <ProtectedRoute roles={roles}>
                  <div>Contenido protegido</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ProtectedRoute', () => {
  beforeEach(() => {
    vi.mocked(authApi.me).mockReset()
    vi.mocked(statusApi.technicalStatus).mockResolvedValue({
      commit_habilitado: false,
    } as TechnicalStatus)
  })

  it('redirige a /login cuando no hay sesión', async () => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: false })
    renderProtected()
    expect(await screen.findByText('Página de login')).toBeInTheDocument()
    expect(screen.queryByText('Contenido protegido')).not.toBeInTheDocument()
  })

  it('muestra el contenido protegido cuando hay sesión válida', async () => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'admin', role: 'ADMINISTRADOR' })
    renderProtected()
    expect(await screen.findByText('Contenido protegido')).toBeInTheDocument()
  })

  it('redirige a /fotos-fuentes a un CONTROL_CALIDAD fuera de su rol (nunca pantalla en blanco ni 403)', async () => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'calidad', role: 'CONTROL_CALIDAD' })
    renderProtected() // sin `roles` explícito = solo ADMINISTRADOR
    expect(await screen.findByText('Fotos de fuentes')).toBeInTheDocument()
    expect(screen.queryByText('Contenido protegido')).not.toBeInTheDocument()
  })

  it('deja pasar a CONTROL_CALIDAD cuando la ruta lo incluye explícitamente en `roles`', async () => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: true })
    vi.mocked(authApi.me).mockResolvedValue({ username: 'calidad', role: 'CONTROL_CALIDAD' })
    renderProtected(['ADMINISTRADOR', 'CONTROL_CALIDAD'])
    expect(await screen.findByText('Contenido protegido')).toBeInTheDocument()
  })
})
