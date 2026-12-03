import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as almacen from '../../api/almacen'
import * as fotos from '../../api/fotosFuentes'
import * as misAvisos from '../../api/misAvisos'
import type { ChatDeLista } from '../../api/misAvisos'
import { ApiClientError } from '../../api/client'
import { ChatsPage } from './ChatsPage'

vi.mock('../../api/misAvisos')
vi.mock('../../api/fotosFuentes')
vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()), listarMensajes: vi.fn(), obtenerCatalogos: vi.fn(),
}))
let role = 'ADMINISTRADOR'
vi.mock('../auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'JOLARTE', role } }) }))

const sinCambios = { silenciado_hasta: null, leido_hasta: 0, nombre: null, color: null, fondo: null, letra: null, fijado: false }
const ahora = new Date().toISOString()
const packing: ChatDeLista = {
  ...sinCambios, chat: 'packing:P2026-88', tipo: 'packing', titulo: 'Packing P2026-88', detalle: null, sin_leer: 2, fijado: true,
  ultimo: { id: 5, tipo: 'MENSAJE', usuario: 'JSERNA', texto: 'Falta la etiqueta', modelo: null, creado_at: ahora },
}
const solicitud: ChatDeLista = {
  ...sinCambios, chat: 'solicitud:39', tipo: 'solicitud', titulo: 'Solicitud #39 · TARJETA', detalle: 'APROBADA', sin_leer: 0, nombre: 'Taladro eléctrico',
  ultimo: { id: 9, tipo: 'EVENTO', usuario: 'JOLARTE', texto: 'aprobó la solicitud', modelo: null, creado_at: ahora },
}

function pintar(ruta = '/chats') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[ruta]}><ChatsPage /></MemoryRouter></QueryClientProvider>)
}
const lista = () => screen.getByRole('region', { name: 'Lista de chats' })

describe('página de chats', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    role = 'ADMINISTRADOR'
    vi.mocked(misAvisos.listarChats).mockResolvedValue({ chats: [packing, solicitud] })
    vi.mocked(misAvisos.ajustesChat).mockResolvedValue(sinCambios)
    vi.mocked(misAvisos.marcarLeido).mockResolvedValue(sinCambios)
    vi.mocked(misAvisos.fotos).mockResolvedValue({ fotos: {} })
    vi.mocked(fotos.listarChat).mockResolvedValue({ mensajes: [packing.ultimo] })
    vi.mocked(almacen.listarMensajes).mockResolvedValue({ mensajes: [] })
  })

  it('lista, filtra y busca; un chat se abre y se vuelve a la lista', async () => {
    const user = userEvent.setup()
    pintar()
    expect(await within(lista()).findByText('JSERNA: Falta la etiqueta')).toBeInTheDocument()
    expect(within(lista()).getByText('Tú · aprobó la solicitud')).toBeInTheDocument()
    expect(within(lista()).getByLabelText('2 sin leer')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Sin leer 1' }))
    expect(within(lista()).queryByText('Taladro eléctrico')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Todos' }))
    await user.type(screen.getByLabelText('Buscar un chat'), 'electrico')
    expect(within(lista()).queryByText('Packing P2026-88')).not.toBeInTheDocument()
    await user.clear(screen.getByLabelText('Buscar un chat'))

    await user.click(await within(lista()).findByText('Packing P2026-88'))
    expect(await screen.findByRole('heading', { name: 'Packing P2026-88' })).toBeInTheDocument()
    expect(fotos.listarChat).toHaveBeenCalledWith('P2026', 88)
    expect(screen.getByRole('link', { name: 'Abrir packing' })).toHaveAttribute('href', '/fotos-fuentes?modo=packing&prefijo=P2026&numero=88')
    await user.click(screen.getByRole('button', { name: 'Volver a los chats' }))
    expect(screen.getByText('Elige un chat de la lista')).toBeInTheDocument()
  })

  it('abre una solicitud por su dirección, con su estado', async () => {
    pintar('/chats?chat=solicitud:39')
    expect(await screen.findByText(/Aprobada, por entregar/)).toBeInTheDocument()
    expect(almacen.listarMensajes).toHaveBeenCalledWith(39, 0, expect.anything())
  })

  it('quien no conversa en packings no ve sus filtros', async () => {
    role = 'SOLICITANTE'
    vi.mocked(misAvisos.listarChats).mockResolvedValue({ chats: [solicitud] })
    pintar()
    expect(await within(lista()).findByText('Taladro eléctrico')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Packings' })).not.toBeInTheDocument()
    expect(screen.queryByText('📦 Elegir un packing')).not.toBeInTheDocument()
  })

  it('con el servidor sin actualizar lo explica', async () => {
    vi.mocked(misAvisos.listarChats).mockRejectedValue(new ApiClientError(404, 'NO_ENCONTRADO', 'Not Found'))
    pintar()
    expect(await screen.findByText(/estará lista cuando se actualice el servidor/)).toBeInTheDocument()
  })

  it('los destacados se listan, se buscan y llevan a su mensaje', async () => {
    const user = userEvent.setup()
    const ir = vi.fn()
    Element.prototype.scrollIntoView = ir
    vi.mocked(misAvisos.listarDestacados).mockResolvedValue({
      destacados: [{ chat: 'packing:P2026-88', titulo: 'Packing P2026-88', id: 5, usuario: 'JSERNA', texto: 'Falta la etiqueta', creado_at: ahora }],
    })
    pintar()
    await user.click(await screen.findByRole('button', { name: '⭐ Destacados' }))
    expect(within(lista()).queryByText('Taladro eléctrico')).not.toBeInTheDocument()
    await user.type(screen.getByLabelText('Buscar un chat'), 'no existe')
    expect(await within(lista()).findByText('Ningún mensaje coincide.')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Buscar un chat'))
    await user.click(await within(lista()).findByRole('button', { name: /Falta la etiqueta/ }))
    expect(await screen.findByRole('log')).toBeInTheDocument()
    await vi.waitFor(() => expect(ir.mock.contexts.at(-1)).toBe(document.querySelector('[data-id="5"]')))
  })

  it('con el servidor sin actualizar, los destacados lo dicen', async () => {
    vi.mocked(misAvisos.listarDestacados).mockRejectedValue(new ApiClientError(404, 'NO_EXISTE', 'Not Found'))
    pintar()
    await userEvent.click(await screen.findByRole('button', { name: '⭐ Destacados' }))
    expect(await screen.findByText(/cuando se actualice el servidor/)).toBeInTheDocument()
  })
})
