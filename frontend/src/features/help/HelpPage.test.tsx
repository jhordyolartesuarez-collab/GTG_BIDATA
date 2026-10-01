import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HelpPage } from './HelpPage'
import { useAuth } from '../auth/AuthContext'

vi.mock('../auth/AuthContext', () => ({ useAuth: vi.fn() }))

function comoRol(role: string) {
  vi.mocked(useAuth).mockReturnValue({ user: { username: 'prueba', role }, loading: false, login: vi.fn(), logout: vi.fn() })
}

describe('HelpPage', () => {
  beforeEach(() => comoRol('CONTROL_CALIDAD'))

  it('el equipo de calidad ve su guía en 6 pasos y solo sus preguntas', () => {
    render(<HelpPage />)
    screen.getByRole('heading', { name: 'Tu trabajo en 6 pasos' })
    expect(screen.getAllByRole('heading', { level: 3 })).toHaveLength(6)
    screen.getByText('¿Qué significan los colores de la tarjeta?')
    // Lo de edición/administración no es de su rol.
    expect(screen.queryByText('¿Qué es el modo híbrido?')).not.toBeInTheDocument()
  })

  it('el administrador ve además las preguntas de edición y administración', () => {
    comoRol('ADMINISTRADOR')
    render(<HelpPage />)
    screen.getByText('¿Qué es el modo híbrido?')
    screen.getByText('¿Qué significan los colores de la tarjeta?')
  })

  it('buscar filtra las preguntas y avisa cuando no hay resultados', async () => {
    const user = userEvent.setup()
    render(<HelpPage />)

    await user.type(screen.getByLabelText('Buscar en la ayuda'), 'contraseña')
    expect(screen.queryByRole('heading', { name: 'Tu trabajo en 6 pasos' })).not.toBeInTheDocument()

    await user.clear(screen.getByLabelText('Buscar en la ayuda'))
    await user.type(screen.getByLabelText('Buscar en la ayuda'), 'zzzzzz')
    screen.getByText(/No hay resultados para "zzzzzz"/)
  })
})
