import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MiCelularAvisos } from './MiCelular'
import * as api from '../../api/miCelular'
import { ApiClientError } from '../../api/client'

vi.mock('../../api/miCelular')

const nada: api.MiCelular = { es_celular: true, es_este: false, celular: null, pendientes: [] }
const mio: api.MiCelular = { es_celular: true, es_este: true, celular: { nombre: 'Celular Chrome', desde: '2026-12-12T10:00:00' }, pendientes: [] }
const pedido = { id: 7, tipo: 'Computadora', navegador: 'Chrome', sistema_operativo: 'Windows', ip: '1.2.3.4', creado_at: '2026-12-12T10:00:00' }

function montar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><MiCelularAvisos username="CALI" /></MemoryRouter></QueryClientProvider>)
  return userEvent.setup()
}

describe('«Es mi celular»', () => {
  beforeEach(() => { vi.resetAllMocks(); localStorage.clear() })

  it('en un celular sin marcar pregunta; «No es mío» no vuelve a preguntar', async () => {
    vi.mocked(api.verMiCelular).mockResolvedValue(nada)
    vi.mocked(api.marcarMiCelular).mockResolvedValue(mio)
    const user = montar()
    await user.click(await screen.findByRole('button', { name: 'No es mío' }))
    expect(screen.queryByText('📱 ¿Este es tu celular?')).not.toBeInTheDocument()
    expect(localStorage.getItem('mi-celular:no-es-mio:CALI')).toBe('1')
    expect(api.marcarMiCelular).not.toHaveBeenCalled()
  })

  it('en una computadora, o con el servidor sin reiniciar, no muestra nada', async () => {
    vi.mocked(api.verMiCelular).mockRejectedValue(new ApiClientError(404, 'X', 'no existe'))
    montar()
    await waitFor(() => expect(api.verMiCelular).toHaveBeenCalled())
    expect(screen.queryByText('📱 ¿Este es tu celular?')).not.toBeInTheDocument()
  })

  it('«Sí, soy yo» exige el número de la otra pantalla; «No fui yo» ofrece cambiar la contraseña', async () => {
    vi.mocked(api.verMiCelular).mockResolvedValue({ ...mio, pendientes: [pedido] })
    vi.mocked(api.responderIngreso).mockRejectedValueOnce(new ApiClientError(400, 'X', 'Ese número no coincide con el de la otra pantalla.'))
    const user = montar()
    await screen.findByText(/Computadora · Chrome · Windows/)
    const si = screen.getByRole('button', { name: 'Sí, soy yo' })
    expect(si).toBeDisabled()
    await user.type(screen.getByLabelText('Número que muestra la otra pantalla'), '47')
    await user.click(si)
    expect(api.responderIngreso).toHaveBeenCalledWith(7, true, '47')
    await screen.findByText('Ese número no coincide con el de la otra pantalla.')

    vi.mocked(api.verMiCelular).mockResolvedValue(mio)
    vi.mocked(api.responderIngreso).mockResolvedValue(mio)
    await user.click(screen.getByRole('button', { name: 'No fui yo' }))
    expect(await screen.findByRole('link', { name: 'Cambiar contraseña' })).toHaveAttribute('href', '/cuenta/contrasena')
    expect(api.responderIngreso).toHaveBeenLastCalledWith(7, false, undefined)
  })
})
