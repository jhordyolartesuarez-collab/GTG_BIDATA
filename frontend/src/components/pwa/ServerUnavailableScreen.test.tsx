import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ServerUnavailableScreen } from './ServerUnavailableScreen'

function stubOnLine(value: boolean) {
  return vi.spyOn(window.navigator, 'onLine', 'get').mockReturnValue(value)
}

describe('ServerUnavailableScreen', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('muestra mensaje de servidor no disponible cuando hay internet', () => {
    stubOnLine(true)
    render(<ServerUnavailableScreen lastAttemptAt={null} retrying={false} onRetry={() => {}} />)
    expect(screen.getByText('El servidor de GTG.BIDATA no está disponible')).toBeInTheDocument()
    expect(screen.getByText(/sin respuesta del servidor/)).toBeInTheDocument()
  })

  it('distingue sin conexion a internet', () => {
    stubOnLine(false)
    render(<ServerUnavailableScreen lastAttemptAt={null} retrying={false} onRetry={() => {}} />)
    expect(screen.getByText('Este dispositivo no tiene conexión a Internet.')).toBeInTheDocument()
    expect(screen.getByText(/sin conexión a Internet/)).toBeInTheDocument()
  })

  it('el boton Reintentar dispara onRetry', async () => {
    const onRetry = vi.fn()
    render(<ServerUnavailableScreen lastAttemptAt={null} retrying={false} onRetry={onRetry} />)
    await userEvent.click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })

  it('deshabilita el boton mientras reintenta', () => {
    render(<ServerUnavailableScreen lastAttemptAt={null} retrying={true} onRetry={() => {}} />)
    expect(screen.getByRole('button', { name: 'Reintentando…' })).toBeDisabled()
  })

  it('muestra la hora del ultimo intento cuando existe', () => {
    render(<ServerUnavailableScreen lastAttemptAt={new Date('2026-08-05T10:00:00')} retrying={false} onRetry={() => {}} />)
    expect(screen.getByText(/Último intento:/)).toBeInTheDocument()
  })
})
