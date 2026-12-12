import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { LoginPage } from './LoginPage'
import { AuthProvider } from './AuthContext'
import * as authApi from '../../api/auth'
import { estadoConfirmacion } from '../../api/miCelular'
import { ApiClientError } from '../../api/client'

vi.mock('../../api/auth')
vi.mock('../../api/miCelular')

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

  it('con celular marcado muestra el número y entra solo apenas se confirma allá', async () => {
    vi.mocked(authApi.login)
      .mockRejectedValueOnce(new ApiClientError(403, 'CONFIRMA_EN_TU_CELULAR', 'Abre GTG.BIDATA ahí, escribe el número 47 y vuelve a presionar Ingresar.'))
      .mockResolvedValueOnce({ user: { username: 'CALI', role: 'CONTROL_CALIDAD' }, expires_minutes: 60 })
    vi.mocked(estadoConfirmacion).mockResolvedValueOnce({ estado: 'PENDIENTE' }).mockResolvedValue({ estado: 'ACEPTADA' })
    renderLogin()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Usuario'), 'CALI')
    await user.type(screen.getByLabelText('Contraseña'), 'clave')
    await user.click(screen.getByRole('button', { name: 'Ingresar' }))
    expect(await screen.findByText('47')).toBeInTheDocument()
    await waitFor(() => expect(authApi.login).toHaveBeenCalledTimes(2), { timeout: 8000 })
    expect(authApi.login).toHaveBeenLastCalledWith('CALI', 'clave')
  }, 12_000)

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

  it('mientras envía: botón deshabilitado con spinner, y un segundo click no dispara un segundo login (sistema de movimiento: button-loading)', async () => {
    let resolveLogin!: (v: { user: { username: string; role: 'ADMINISTRADOR' }; expires_minutes: number }) => void
    vi.mocked(authApi.login).mockReturnValue(
      new Promise((resolve) => {
        resolveLogin = resolve
      }),
    )
    renderLogin()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Usuario'), 'admin')
    await user.type(screen.getByLabelText('Contraseña'), 'ClaveSegura123')
    const boton = screen.getByRole('button', { name: 'Ingresar' })
    await user.click(boton)

    const botonEnviando = screen.getByRole('button', { name: 'Ingresando…' })
    expect(botonEnviando).toBeDisabled()
    expect(botonEnviando).toHaveAttribute('aria-busy', 'true')

    // Un segundo click sobre el botón deshabilitado no dispara otra llamada
    // (el mock de authApi.login es compartido por todo el archivo, así que
    // se compara el conteo ANTES/DESPUÉS del segundo click, no un total
    // absoluto -- pruebas previas en este archivo ya lo invocaron antes).
    const llamadasTrasElPrimerClick = vi.mocked(authApi.login).mock.calls.length
    await user.click(botonEnviando)
    expect(authApi.login).toHaveBeenCalledTimes(llamadasTrasElPrimerClick)

    resolveLogin({ user: { username: 'admin', role: 'ADMINISTRADOR' }, expires_minutes: 480 })
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Ingresando…' })).not.toBeInTheDocument())
  })
})
