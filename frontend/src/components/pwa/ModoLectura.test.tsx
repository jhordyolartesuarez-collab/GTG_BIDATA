import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AuthProvider } from '../../features/auth/AuthContext'
import { ApiClientError } from '../../api/client'
import * as authApi from '../../api/auth'
import * as lectura from '../../api/supabaseLectura'

vi.mock('../../api/auth')
vi.mock('../../api/supabaseLectura', async (original) => ({
  ...(await original<typeof import('../../api/supabaseLectura')>()),
  lecturaDisponible: true,
  iniciarSesionLectura: vi.fn(),
  buscarProductos: vi.fn(),
  enviarVeredicto: vi.fn(),
  misEnvios: vi.fn(),
}))

describe('ModoLectura (PC apagada, build de Netlify)', () => {
  it('con el proxy en 502 entra, busca y muestra la ficha con los pares Campo/Valor', async () => {
    vi.mocked(authApi.status).mockRejectedValue(new ApiClientError(502, 'HTTP_502', 'Error 502'))
    vi.mocked(lectura.iniciarSesionLectura).mockResolvedValue('tok')
    vi.mocked(lectura.buscarProductos).mockResolvedValue([
      { modelo_norm: 'TW1', modelo: 'TW1', sku: '123', descripcion_corta: 'Taladro', campo1: 'Potencia', valor1: '800 W' },
    ])
    render(
      <AuthProvider>
        <div>app normal</div>
      </AuthProvider>,
    )
    expect(await screen.findByText(/Modo solo lectura/)).toBeInTheDocument()
    expect(screen.queryByText('app normal')).not.toBeInTheDocument()

    await userEvent.type(screen.getByLabelText('Usuario'), 'jolarte')
    await userEvent.type(screen.getByLabelText('Contraseña'), 'secreta123')
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    expect(lectura.iniciarSesionLectura).toHaveBeenCalledWith('jolarte', 'secreta123')

    await userEvent.type(await screen.findByLabelText(/Buscar por modelo/), 'tw')
    await userEvent.click(screen.getByRole('button', { name: 'Buscar' }))
    expect(lectura.buscarProductos).toHaveBeenCalledWith('tok', 'tw')
    await userEvent.click(await screen.findByRole('button', { name: /TW1/ }))
    expect(screen.getByText('Potencia')).toBeInTheDocument()
    expect(screen.getByText('800 W')).toBeInTheDocument()
  })

  it('deja una observación en el buzón y muestra su estado', async () => {
    vi.mocked(authApi.status).mockRejectedValue(new ApiClientError(0, 'NETWORK', 'sin red'))
    vi.mocked(lectura.iniciarSesionLectura).mockResolvedValue('tok')
    vi.mocked(lectura.enviarVeredicto).mockResolvedValue()
    vi.mocked(lectura.misEnvios)
      .mockResolvedValueOnce([])
      .mockResolvedValue([{
        id: 7, tipo: 'VEREDICTO', estado: 'RECHAZADO', motivo: 'Faltan fotos', creado_at: '2026-10-16T12:00:00Z',
        payload: { prefijo: '2026', numero: 93, modelo: 'AB-1', veredicto: 'OBSERVACION', chips: ['Caja Rota (CCA)'], texto: '' },
      }])
    render(<AuthProvider><div>app normal</div></AuthProvider>)
    await userEvent.type(await screen.findByLabelText('Usuario'), 'mluis')
    await userEvent.type(screen.getByLabelText('Contraseña'), 'secreta123')
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    await userEvent.click(await screen.findByRole('tab', { name: 'Revisión de calidad' }))

    await userEvent.type(screen.getByLabelText('N.º packing'), '93')
    await userEvent.type(screen.getByLabelText('Modelo'), 'ab-1')
    await userEvent.click(screen.getByRole('radio', { name: /Observación/ }))
    expect(screen.getByRole('button', { name: 'Enviar revisión' })).toBeDisabled() // sin motivo no sale
    await userEvent.click(screen.getByRole('button', { name: 'Caja Rota (CCA)' }))
    await userEvent.click(screen.getByRole('button', { name: 'Enviar revisión' }))

    expect(lectura.enviarVeredicto).toHaveBeenCalledWith('tok', expect.objectContaining({
      numero: 93, modelo: 'AB-1', veredicto: 'OBSERVACION', chips: ['Caja Rota (CCA)'],
    }), expect.any(String))
    expect(await screen.findByText(/Rechazado: Faltan fotos/)).toBeInTheDocument()
  })

  it('el correo espejo coincide con el del backend', () => {
    expect(lectura.correoLectura(' JOlarte ')).toBe('jolarte@gtg-bidata.invalid')
  })
})
