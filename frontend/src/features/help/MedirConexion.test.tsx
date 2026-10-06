import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MedirConexion } from './MedirConexion'
import { useAuth } from '../auth/AuthContext'
import * as medicion from '../../api/medicionConexion'

vi.mock('../auth/AuthContext', () => ({ useAuth: vi.fn() }))

const RESULTADO: medicion.ResultadoMedicion = {
  muestras: 10, esperaMediana: 250, esperaP95: 600, servidorMediana: 10, redMediana: 240,
  conexionNueva: { dnsMs: 20, tcpMs: 80, tlsMs: 90 }, descarga: { kb: 500, ms: 1000, kbPorSegundo: 500 },
  fecha: '2026-10-06T12:00:00Z',
}

describe('MedirConexion', () => {
  beforeEach(() => {
    vi.mocked(useAuth).mockReturnValue({ user: { username: 'QJOSEPH', role: 'CONTROL_CALIDAD' }, loading: false, login: vi.fn(), logout: vi.fn() })
  })
  afterEach(() => vi.restoreAllMocks())

  it('mide, explica el reparto servidor/red y copia el resumen', async () => {
    vi.spyOn(medicion, 'medirConexion').mockResolvedValue(RESULTADO)
    const user = userEvent.setup() // instala su propio portapapeles: se espía después
    const writeText = vi.spyOn(navigator.clipboard, 'writeText')
    render(<MedirConexion />)

    await user.click(screen.getByRole('button', { name: 'Medir mi conexión' }))
    const resultado = await screen.findByTestId('resultado-medicion')
    expect(resultado).toHaveTextContent('Cada clic espera 250 ms')
    expect(resultado).toHaveTextContent('servidor 10 ms + red 240 ms')
    expect(resultado).toHaveTextContent('La mayor parte de la espera es la red')
    expect(resultado).toHaveTextContent('DNS 20 ms · TCP 80 ms · TLS 90 ms')

    await user.click(screen.getByRole('button', { name: 'Copiar resultado' }))
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining('QJOSEPH'))
    screen.getByRole('button', { name: 'Copiado ✓' })
  })

  it('si la medición falla lo dice y deja volver a intentar', async () => {
    vi.spyOn(medicion, 'medirConexion').mockRejectedValue(new Error('El servidor respondió 401 al medir.'))
    const user = userEvent.setup()
    render(<MedirConexion />)
    await user.click(screen.getByRole('button', { name: 'Medir mi conexión' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('401')
    expect(screen.getByRole('button', { name: 'Medir mi conexión' })).toBeEnabled()
  })
})
