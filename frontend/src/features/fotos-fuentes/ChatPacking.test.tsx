import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ChatPacking } from './ChatPacking'
import * as api from '../../api/fotosFuentes'

vi.mock('../../api/fotosFuentes')
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'JOLARTE', role: 'ADMINISTRADOR' } }) }))

const mensaje = (id: number, usuario: string, texto: string, modelo: string | null = null) =>
  ({ id, usuario, texto, modelo, creado_at: '2026-10-02T15:00:00+00:00' })

function renderChat(onIrAModelo = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <ChatPacking prefijo="P2026" numero={88} modeloActual="TIDLI16665" onIrAModelo={onIrAModelo} />
    </QueryClientProvider>,
  )
  return onIrAModelo
}

describe('ChatPacking', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it('cuenta lo que escribieron otros, envía sobre el modelo actual y su etiqueta lleva a la hoja', async () => {
    const user = userEvent.setup()
    vi.mocked(api.listarChat).mockResolvedValue({
      mensajes: [mensaje(1, 'JSERNA', 'El maletín viene abierto', 'TIDLI16665'), mensaje(2, 'JOLARTE', 'Ok, lo anoto')],
    })
    vi.mocked(api.enviarChat).mockResolvedValue(mensaje(3, 'JOLARTE', 'Foto subida', 'TIDLI16665'))
    const onIrAModelo = renderChat()

    // Solo el mensaje de otro cuenta como sin leer.
    await user.click(await screen.findByRole('button', { name: 'Chat del packing, 1 sin leer' }))
    await user.type(screen.getByLabelText('Mensaje'), 'Foto subida{Enter}')
    await waitFor(() => expect(api.enviarChat).toHaveBeenCalledWith('P2026', 88, 'Foto subida', 'TIDLI16665'))
    await waitFor(() => expect(screen.getByLabelText('Mensaje')).toHaveValue(''))

    await user.click(screen.getByRole('button', { name: 'TIDLI16665' }))
    expect(onIrAModelo).toHaveBeenCalledWith('TIDLI16665')

    await user.click(screen.getByRole('button', { name: 'Cerrar chat' }))
    expect(screen.getByRole('button', { name: 'Chat del packing' })).toBeInTheDocument() // ya leído
  })
})
