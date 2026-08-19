import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { LoginPage } from './LoginPage'
import { AuthProvider } from './AuthContext'
import * as authApi from '../../api/auth'
import { ApiClientError } from '../../api/client'

vi.mock('../../api/auth')

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('LoginPage', () => {
  beforeEach(() => {
    vi.mocked(authApi.status).mockResolvedValue({ auth_enabled: true, authenticated: false })
    vi.mocked(authApi.me).mockReset()
  })

  it('exige usuario y contraseña antes de enviar', async () => {
    renderLogin()
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Ingresar' }))
    expect(await screen.findByText('Ingresa tu usuario.')).toBeInTheDocument()
    expect(screen.getByText('Ingresa tu contraseña.')).toBeInTheDocument()
    expect(authApi.login).not.toHaveBeenCalled()
  })

  it('el botón Mostrar alterna el tipo del campo contraseña', async () => {
    renderLogin()
    const user = userEvent.setup()
    const passwordInput = await screen.findByLabelText('Contraseña')
    expect(passwordInput).toHaveAttribute('type', 'password')
    await user.click(screen.getByRole('button', { name: 'Mostrar' }))
    expect(passwordInput).toHaveAttribute('type', 'text')
  })

  it('muestra "Usuario o contraseña incorrectos." ante CREDENCIALES_INVALIDAS', async () => {
    vi.mocked(authApi.login).mockRejectedValue(new ApiClientError(401, 'CREDENCIALES_INVALIDAS', 'nunca se muestra este texto crudo'))
    renderLogin()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Usuario'), 'admin')
    await user.type(screen.getByLabelText('Contraseña'), 'mala-clave')
    await user.click(screen.getByRole('button', { name: 'Ingresar' }))
    expect(await screen.findByText('Usuario o contraseña incorrectos.')).toBeInTheDocument()
  })

  it('muestra el mensaje de bloqueo temporal ante CUENTA_BLOQUEADA', async () => {
    vi.mocked(authApi.login).mockRejectedValue(
      new ApiClientError(401, 'CUENTA_BLOQUEADA', 'Cuenta bloqueada temporalmente tras 5 intentos fallidos. Vuelve a intentarlo en 900 segundos.'),
    )
    renderLogin()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Usuario'), 'admin')
    await user.type(screen.getByLabelText('Contraseña'), 'clave')
    await user.click(screen.getByRole('button', { name: 'Ingresar' }))
    expect(await screen.findByText(/bloqueada temporalmente/)).toBeInTheDocument()
  })

  it('login exitoso llama a authApi.login con las credenciales ingresadas', async () => {
    vi.mocked(authApi.login).mockResolvedValue({ user: { username: 'admin', role: 'ADMINISTRADOR' }, expires_minutes: 480 })
    renderLogin()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Usuario'), 'admin')
    await user.type(screen.getByLabelText('Contraseña'), 'ClaveSegura123')
    await user.click(screen.getByRole('button', { name: 'Ingresar' }))
    await waitFor(() => expect(authApi.login).toHaveBeenCalledWith('admin', 'ClaveSegura123'))
  })

  it('muestra un mensaje de conexión si el backend no responde', async () => {
    vi.mocked(authApi.login).mockRejectedValue(new TypeError('Failed to fetch'))
    renderLogin()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Usuario'), 'admin')
    await user.type(screen.getByLabelText('Contraseña'), 'clave')
    await user.click(screen.getByRole('button', { name: 'Ingresar' }))
    expect(await screen.findByText(/no se pudo conectar con el backend/i)).toBeInTheDocument()
  })
})
