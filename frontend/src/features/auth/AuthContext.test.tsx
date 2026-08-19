import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AuthProvider, useAuth } from './AuthContext'
import { ApiClientError } from '../../api/client'
import * as authApi from '../../api/auth'

vi.mock('../../api/auth')

function Consumer() {
  const { user, loading } = useAuth()
  if (loading) return <div>cargando</div>
  return <div>usuario: {user ? user.username : 'ninguno'}</div>
}

describe('AuthProvider -- servidor no disponible', () => {
  beforeEach(() => {
    vi.mocked(authApi.status).mockReset()
    vi.mocked(authApi.me).mockReset()
  })

  it('muestra la pantalla de servidor no disponible cuando status() falla con status 0', async () => {
    vi.mocked(authApi.status).mockRejectedValue(new ApiClientError(0, 'SIN_CONEXION', 'no se pudo conectar'))
    render(
      <AuthProvider>
        <Consumer />
      </AuthProvider>,
    )
    expect(await screen.findByText('El servidor de GTG.BIDATA no está disponible')).toBeInTheDocument()
    expect(screen.queryByText(/usuario:/)).not.toBeInTheDocument()
  })

  it('un 401 normal (sin sesión) NO muestra la pantalla de servidor caído', async () => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: false })
    render(
      <AuthProvider>
        <Consumer />
      </AuthProvider>,
    )
    expect(await screen.findByText('usuario: ninguno')).toBeInTheDocument()
    expect(screen.queryByText('El servidor de GTG.BIDATA no está disponible')).not.toBeInTheDocument()
  })

  it('reintentar vuelve a consultar y sale de la pantalla de servidor no disponible si ya responde', async () => {
    vi.mocked(authApi.status)
      .mockRejectedValueOnce(new ApiClientError(0, 'SIN_CONEXION', 'no se pudo conectar'))
      .mockResolvedValueOnce({ auth_enabled: true, authenticated: false })
    render(
      <AuthProvider>
        <Consumer />
      </AuthProvider>,
    )
    await screen.findByText('El servidor de GTG.BIDATA no está disponible')
    await userEvent.click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(await screen.findByText('usuario: ninguno')).toBeInTheDocument()
  })
})
