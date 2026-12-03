import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ChatPacking } from './ChatPacking'
import * as api from '../../api/fotosFuentes'
import * as misAvisos from '../../api/misAvisos'
import { guardarLeido, guardarRespuesta } from '../../utils/avisos'

vi.mock('../../api/fotosFuentes')
vi.mock('../../api/misAvisos')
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
    await waitFor(() => expect(api.enviarChat).toHaveBeenCalledWith('P2026', 88, 'Foto subida', 'TIDLI16665', expect.any(String), { adjuntos: [] }))
    await waitFor(() => expect(screen.getByLabelText('Mensaje')).toHaveValue(''))

    await user.click(screen.getByRole('button', { name: 'TIDLI16665' }))
    expect(onIrAModelo).toHaveBeenCalledWith('TIDLI16665')

    await user.click(screen.getByRole('button', { name: 'Cerrar chat' }))
    expect(screen.getByRole('button', { name: 'Chat del packing' })).toBeInTheDocument() // ya leído
  })

  it('lo leído en otro dispositivo cuenta, y al abrirlo aquí se avisa al servidor', async () => {
    const user = userEvent.setup()
    vi.mocked(misAvisos.ajustesChat).mockResolvedValue({ silenciado_hasta: null, leido_hasta: 1 })
    vi.mocked(misAvisos.marcarLeido).mockResolvedValue({ silenciado_hasta: null, leido_hasta: 3 })
    vi.mocked(misAvisos.fotos).mockResolvedValue({ fotos: { JSERNA: '/api/mis-avisos/foto/JSERNA?v=1' } })
    vi.mocked(misAvisos.urlFoto).mockImplementation((r) => r)
    vi.mocked(api.listarChat).mockResolvedValue({ mensajes: [mensaje(1, 'JSERNA', 'visto en la PC'), mensaje(2, 'JSERNA', 'nuevo'), mensaje(3, 'JSERNA', 'otro')] })
    renderChat()

    await user.click(await screen.findByRole('button', { name: 'Chat del packing, 2 sin leer' }))
    await waitFor(() => expect(misAvisos.marcarLeido).toHaveBeenCalledWith('packing:P2026-88', 3))
    expect(misAvisos.marcarLeido).toHaveBeenCalledTimes(1)
    // La raya de lo que falta leer, y una sola foto por grupo de mensajes seguidos: uno antes de la raya y uno después.
    expect(document.querySelectorAll('img[src="/api/mis-avisos/foto/JSERNA?v=1"]')).toHaveLength(2)
    expect(screen.getByText('2 mensajes sin leer')).toBeInTheDocument()
  })

  it('silencia el chat desde «Personalizar chat» y deja ver hasta cuándo', async () => {
    const user = userEvent.setup()
    vi.mocked(misAvisos.ajustesChat).mockResolvedValue({ silenciado_hasta: null, leido_hasta: 0 })
    vi.mocked(misAvisos.silenciar).mockResolvedValue({ silenciado_hasta: 'SIEMPRE', leido_hasta: 0 })
    vi.mocked(api.listarChat).mockResolvedValue({ mensajes: [] })
    renderChat()

    await user.click(await screen.findByRole('button', { name: 'Chat del packing' }))
    await user.click(await screen.findByRole('button', { name: 'Personalizar chat' }))
    const lista = await screen.findByLabelText('Avisos de este chat')
    await user.selectOptions(lista, 'SIEMPRE')
    expect(misAvisos.silenciar).toHaveBeenCalledWith('packing:P2026-88', 'SIEMPRE')
    await waitFor(() => expect(lista).toHaveDisplayValue('🔕 Siempre'))
    await user.selectOptions(lista, '')
    expect(misAvisos.silenciar).toHaveBeenLastCalledWith('packing:P2026-88', null)
  })

  it('cambia el color al tocarlo, y si el servidor lo rechaza vuelve a como estaba', async () => {
    const user = userEvent.setup()
    const ajustes = { silenciado_hasta: null, leido_hasta: 0, nombre: null, color: null, fondo: null, letra: null, fijado: false }
    vi.mocked(misAvisos.ajustesChat).mockResolvedValue(ajustes)
    vi.mocked(misAvisos.personalizar).mockResolvedValueOnce({ ...ajustes, color: 'rosa' }).mockRejectedValueOnce(new Error('no'))
    vi.mocked(api.listarChat).mockResolvedValue({ mensajes: [] })
    renderChat()

    await user.click(await screen.findByRole('button', { name: 'Chat del packing' }))
    await user.click(await screen.findByRole('button', { name: 'Personalizar chat' }))
    vi.mocked(misAvisos.ajustesChat).mockResolvedValue({ ...ajustes, color: 'rosa' })
    await user.click(screen.getByRole('button', { name: 'Rosa' }))
    expect(misAvisos.personalizar).toHaveBeenCalledWith('packing:P2026-88', { color: 'rosa' })
    expect(screen.getByRole('button', { name: 'Rosa' })).toHaveAttribute('aria-pressed', 'true')

    await user.click(screen.getByRole('button', { name: 'Verde' }))
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Rosa' })).toHaveAttribute('aria-pressed', 'true'))
  })

  it('con el servidor viejo (sin «Mis avisos») el chat sigue igual', async () => {
    const user = userEvent.setup()
    vi.mocked(misAvisos.ajustesChat).mockRejectedValue(new Error('404'))
    vi.mocked(misAvisos.fotos).mockRejectedValue(new Error('404'))
    vi.mocked(api.listarChat).mockResolvedValue({ mensajes: [mensaje(1, 'JSERNA', 'hola')] })
    renderChat()
    await user.click(await screen.findByRole('button', { name: 'Chat del packing, 1 sin leer' }))
    expect(screen.getByText('hola')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Personalizar chat' })).not.toBeInTheDocument()
    expect(misAvisos.marcarLeido).not.toHaveBeenCalled()
  })

  it('recupera la respuesta del aviso que no salió, la envía con su número y toma lo marcado como leído', async () => {
    const datos = new Map<string, Response>()
    vi.stubGlobal('caches', {
      open: async () => ({
        put: async (k: string, v: Response) => void datos.set(k, v),
        match: async (k: string) => datos.get(k)?.clone(),
        delete: async (k: string) => datos.delete(k),
      }),
    })
    await guardarRespuesta('packing:P2026-88', { texto: 'Ya voy', clienteId: 'num-1' })
    await guardarLeido('packing:P2026-88', 9)
    vi.mocked(api.listarChat).mockResolvedValue({ mensajes: [mensaje(8, 'JSERNA', 'uno'), mensaje(9, 'JSERNA', 'dos')] })
    vi.mocked(api.enviarChat).mockResolvedValue(mensaje(10, 'JOLARTE', 'Ya voy'))
    localStorage.clear()
    renderChat()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Chat del packing' })) // nada sin leer
    await waitFor(() => expect(screen.getByLabelText('Mensaje')).toHaveValue('Ya voy'))
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    await waitFor(() => expect(api.enviarChat).toHaveBeenLastCalledWith('P2026', 88, 'Ya voy', 'TIDLI16665', 'num-1', { adjuntos: [] }))
    await waitFor(() => expect([...datos.keys()].some((k) => k.includes('respuesta'))).toBe(false))
    vi.unstubAllGlobals()
  })
})
