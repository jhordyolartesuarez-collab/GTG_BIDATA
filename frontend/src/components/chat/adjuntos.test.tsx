// Fotos y archivos de los chats, y la foto y el fondo de un chat (docs/CHATS.md, parte 2).
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as fotos from '../../api/fotosFuentes'
import * as api from '../../api/misAvisos'
import type { Adjunto, AjustesChat } from '../../api/misAvisos'
import { ApiClientError } from '../../api/client'
import { ConversacionPacking } from '../../features/fotos-fuentes/ConversacionPacking'

vi.mock('../../api/misAvisos')
vi.mock('../../api/fotosFuentes')
vi.mock('../../features/auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'JOLARTE', role: 'ADMINISTRADOR' } }) }))

const CHAT = 'packing:P2026-88'
const ajustes: AjustesChat = {
  silenciado_hasta: null, leido_hasta: 0, nombre: null, color: null, fondo: null, letra: null, fijado: false, foto: null, foto_fondo: null,
}
const adjunto = (id: string, nombre: string, foto = true): Adjunto => ({ id, nombre, foto, bytes: 2048, ancho: foto ? 800 : null, alto: foto ? 600 : null })
const foto = (nombre = 'caja.jpg') => new File(['x'], nombre, { type: 'image/jpeg' })
const pdf = new File(['x'], 'guía.pdf', { type: 'application/pdf' })

function pintar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}><MemoryRouter>
      <ConversacionPacking prefijo="P2026" numero={88} modeloActual={null} onIrAModelo={vi.fn()} />
    </MemoryRouter></QueryClientProvider>,
  )
}
const bandeja = () => screen.getByRole('list', { name: 'Para enviar' })
const enviar = () => screen.getByRole('button', { name: 'Enviar' })

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => undefined }))
  vi.mocked(api.ajustesChat).mockResolvedValue(ajustes)
  vi.mocked(api.marcarLeido).mockResolvedValue(ajustes)
  vi.mocked(api.fotos).mockResolvedValue({ fotos: {} })
  vi.mocked(api.urlFoto).mockImplementation((r) => r)
  vi.mocked(api.urlAdjunto).mockImplementation((id, mini) => `/adjunto/${id}${mini ? '?mini' : ''}`)
  vi.mocked(api.subirAdjunto).mockImplementation(async (_, archivo, esFoto) => adjunto(`id-${archivo.name}`, archivo.name, esFoto))
  vi.mocked(fotos.listarChat).mockResolvedValue({ mensajes: [] })
  vi.mocked(fotos.enviarChat).mockResolvedValue({} as fotos.MensajeChat)
})

describe('adjuntar', () => {
  it('elige fotos y documentos, quita uno y los manda sin texto', async () => {
    const user = userEvent.setup()
    pintar()
    await user.upload(await screen.findByLabelText('Elegir fotos'), [foto(), foto('otra.jpg')])
    await user.upload(screen.getByLabelText('Elegir documentos'), pdf)
    expect(within(await screen.findByRole('list', { name: 'Para enviar' })).getAllByRole('listitem')).toHaveLength(3)
    await user.click(screen.getByRole('button', { name: 'Quitar foto 2' }))
    await user.click(enviar())
    await waitFor(() => expect(fotos.enviarChat).toHaveBeenCalledWith('P2026', 88, '', undefined, expect.any(String), { adjuntos: ['id-caja.jpg', 'id-guía.pdf'] }))
    expect(vi.mocked(api.subirAdjunto).mock.calls.map(([chat, archivo, esFoto]) => [chat, archivo.name, esFoto]))
      .toEqual([[CHAT, 'caja.jpg', true], [CHAT, 'guía.pdf', false]])
    await waitFor(() => expect(screen.queryByRole('list', { name: 'Para enviar' })).not.toBeInTheDocument())
  })

  it('si falla, no se pierde nada: reintentar no vuelve a subir ni duplica el mensaje', async () => {
    const user = userEvent.setup()
    vi.mocked(fotos.enviarChat).mockRejectedValueOnce(new ApiClientError(503, 'OCUPADO', 'Vuelve a intentar'))
    pintar()
    await user.upload(await screen.findByLabelText('Elegir fotos'), foto())
    await user.type(screen.getByLabelText('Mensaje'), 'mira')
    await user.click(enviar())
    expect(await screen.findByText(/Vuelve a intentar/)).toBeInTheDocument()
    expect(bandeja()).toBeInTheDocument()
    expect(screen.getByLabelText('Mensaje')).toHaveValue('mira')
    await user.click(enviar())
    await waitFor(() => expect(fotos.enviarChat).toHaveBeenCalledTimes(2))
    const [uno, dos] = vi.mocked(fotos.enviarChat).mock.calls
    expect(uno).toEqual(dos) // el mismo cliente_id
    expect(api.subirAdjunto).toHaveBeenCalledTimes(1)
  })

  it('si el servidor ya no tiene lo subido, se sube otra vez', async () => {
    const user = userEvent.setup()
    vi.mocked(fotos.enviarChat).mockRejectedValueOnce(new ApiClientError(400, 'ADJUNTO_INVALIDO', 'Un adjunto ya no está.'))
    pintar()
    await user.upload(await screen.findByLabelText('Elegir fotos'), foto())
    await user.click(enviar())
    await screen.findByText(/ya no está/)
    await user.click(enviar())
    await waitFor(() => expect(api.subirAdjunto).toHaveBeenCalledTimes(2))
  })

  it('avisa de lo que no se puede mandar y del máximo', async () => {
    pintar()
    const campo = await screen.findByLabelText('Elegir documentos')
    const grande = new File(['x'], 'grande.pdf')
    Object.defineProperty(grande, 'size', { value: 11 * 1024 * 1024 })
    fireEvent.change(campo, { target: { files: [new File(['x'], 'virus.exe'), grande] } })
    expect(await screen.findByRole('alert')).toHaveTextContent('virus.exe: ese tipo de archivo no se puede mandar. grande.pdf: pesa más de 10 MB.')
    expect(screen.queryByRole('list', { name: 'Para enviar' })).not.toBeInTheDocument()
    fireEvent.change(campo, { target: { files: Array.from({ length: 11 }, (_, i) => new File(['x'], `${i}.pdf`)) } })
    expect(await screen.findByText(/lleva 10 como máximo/)).toBeInTheDocument()
    expect(within(bandeja()).getAllByRole('listitem')).toHaveLength(10)
  })

  it('una captura se pega; las celdas de Excel (que traen también una imagen) se pegan como texto', async () => {
    pintar()
    await screen.findByLabelText('Elegir fotos')
    const campo = screen.getByLabelText('Mensaje')
    fireEvent.paste(campo, { clipboardData: { files: [foto()], types: ['text/plain', 'Files'] } })
    fireEvent.paste(campo, { clipboardData: { files: [foto('captura.png')], types: ['Files'] } })
    expect(within(await screen.findByRole('list', { name: 'Para enviar' })).getAllByRole('listitem')).toHaveLength(1)
  })

  it('con un servidor sin actualizar no se ofrece', async () => {
    vi.mocked(api.ajustesChat).mockResolvedValue({ ...ajustes, foto: undefined, foto_fondo: undefined })
    pintar()
    await screen.findByRole('button', { name: 'Personalizar chat' })
    expect(screen.queryByLabelText('Elegir fotos')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Personalizar chat' }))
    expect(screen.queryByText('Foto del chat')).not.toBeInTheDocument()
  })
})

describe('ver', () => {
  it('muestra el mosaico, abre el visor en la foto tocada y enlaza los archivos', async () => {
    const user = userEvent.setup()
    vi.mocked(fotos.listarChat).mockResolvedValue({ mensajes: [{
      id: 1, modelo: null, usuario: 'JSERNA', texto: '', creado_at: '2026-12-02T15:00:00+00:00',
      adjuntos: [...['a', 'b', 'c', 'd', 'e', 'f'].map((i) => adjunto(i, `${i}.jpg`)), adjunto('z', 'lista.xlsx', false)],
    }] })
    pintar()
    expect(await screen.findByRole('link', { name: /lista\.xlsx/ })).toHaveAttribute('href', '/adjunto/z')
    expect(screen.getByText('+2')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Ver foto 2 de 6' }))
    const visor = screen.getByRole('dialog', { name: 'Vista previa de la foto' })
    expect(within(visor).getByRole('link', { name: 'Descargar foto' })).toHaveAttribute('href', '/adjunto/b')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Vista previa de la foto' })).not.toBeInTheDocument()
  })

  it('la foto del chat y la de fondo se eligen, se ven y se quitan', async () => {
    const user = userEvent.setup()
    vi.mocked(api.subirImagen).mockResolvedValue({ ...ajustes, fondo: 'foto', foto: '/foto', foto_fondo: '/fondo' })
    vi.mocked(api.quitarImagen).mockResolvedValue({ ...ajustes, foto: '/foto' })
    pintar()
    await user.click(await screen.findByRole('button', { name: 'Personalizar chat' }))
    await user.click(screen.getByRole('button', { name: /Mi foto/ }))
    await user.upload(screen.getByLabelText('Elegir la foto'), foto())
    await waitFor(() => expect(api.subirImagen).toHaveBeenCalledWith(CHAT, 'FONDO', expect.any(File)))
    expect(await screen.findByRole('button', { name: 'Mi foto' })).toHaveAttribute('aria-pressed', 'true')
    expect(document.querySelector('.chat-marco > .chat-pared')).toHaveAttribute('data-fondo', 'foto')
    expect(document.querySelector('.chat-marco > .chat-cab img')).toHaveAttribute('src', '/foto')
    await user.click(screen.getAllByRole('button', { name: 'Quitar' }).at(-1)!)
    await waitFor(() => expect(api.quitarImagen).toHaveBeenCalledWith(CHAT, 'FONDO'))
    await waitFor(() => expect(document.querySelector('.chat-marco > .chat-pared')).toHaveAttribute('data-fondo', 'dibujos'))
  })
})
