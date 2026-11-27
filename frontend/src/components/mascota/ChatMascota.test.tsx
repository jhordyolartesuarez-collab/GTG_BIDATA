import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { ApiClientError } from '../../api/client'
import { ChatMascota } from './ChatMascota'
import { pensarConIa } from './cerebro'
import { responder } from './comandos'

vi.mock('./cerebro', () => ({ pensarConIa: vi.fn() }))
vi.mock('./comandos', () => ({ responder: vi.fn() }))

function escribir(texto: string) {
  fireEvent.change(screen.getByLabelText('Mensaje para la mascota'), { target: { value: texto } })
  fireEvent.submit(screen.getByLabelText('Mensaje para la mascota').closest('form')!)
}

describe('Escríbeme: primero Gemini, las reglas de respaldo', () => {
  beforeEach(() => { vi.mocked(pensarConIa).mockReset(); vi.mocked(responder).mockReset(); sessionStorage.clear() })

  it('con Gemini encendido responde Gemini aunque las reglas «entenderían» la frase', async () => {
    vi.mocked(pensarConIa).mockResolvedValue({ respuesta: { texto: 'Son 37 sin empaque.' }, conversa: [] })
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={() => {}} />)
    escribir('muéstrame los productos sin empaque')
    expect(await screen.findByText('Son 37 sin empaque.')).toBeTruthy()
    expect(responder).not.toHaveBeenCalled()
  })

  it('con Gemini apagado responden las reglas y no se le vuelve a preguntar', async () => {
    vi.mocked(pensarConIa).mockRejectedValue(new ApiClientError(503, 'MASCOTA_IA_APAGADA', 'apagada'))
    vi.mocked(responder).mockResolvedValue({ texto: 'Vamos a Lista de productos.' })
    render(<ChatMascota rol="ADMINISTRADOR" onCerrar={() => {}} onAcciones={() => {}} />)
    escribir('lista de productos')
    expect(await screen.findByText('Vamos a Lista de productos.')).toBeTruthy()
    escribir('otra vez')
    await waitFor(() => expect(responder).toHaveBeenCalledTimes(2))
    expect(pensarConIa).toHaveBeenCalledTimes(1)
  })
})
