// Responder, reaccionar, reenviar, destacar, «leído por» y tarjetas (docs/CHATS.md, parte 3).
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import * as fotos from '../../api/fotosFuentes'
import * as api from '../../api/misAvisos'
import type { AjustesChat, ChatDeLista, Tarjeta } from '../../api/misAvisos'
import { ApiClientError } from '../../api/client'
import { ConversacionPacking } from '../../features/fotos-fuentes/ConversacionPacking'

vi.mock('../../api/misAvisos')
vi.mock('../../api/fotosFuentes')
let role = 'ADMINISTRADOR'
vi.mock('../../features/auth/AuthContext', () => ({ useAuth: () => ({ user: { username: 'JOLARTE', role } }) }))

const ajustes: AjustesChat = {
  silenciado_hasta: null, leido_hasta: 0, nombre: null, color: null, fondo: null, letra: null, fijado: false, foto: null, foto_fondo: null,
}
const nada = { modelo: null, adjuntos: [], reacciones: [], destacado: false, cita: null, tarjeta: null, reenviado: false, creado_at: '2026-12-03T15:00:00+00:00' }
const suyo: fotos.MensajeChat = { ...nada, id: 1, usuario: 'ANA', texto: 'Llegó la caja abierta' }
const mio: fotos.MensajeChat = { ...nada, id: 2, usuario: 'JOLARTE', texto: 'Ya la reviso' }
const LEIDOS = { ANA: 2, LUIS: 0, JOLARTE: 2 }
const repuesto: Tarjeta = { tipo: 'repuesto', clave: '22749', titulo: 'MUELA P/ESMERIL', detalle: 'Código 22749', foto_sku: null, foto_modelo: null }

function poner(mensajes: fotos.MensajeChat[], leidos: api.Leidos | undefined = LEIDOS) {
  vi.mocked(fotos.listarChat).mockResolvedValue({ mensajes, leidos })
}
function pintar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}><MemoryRouter>
      <ConversacionPacking prefijo="P2026" numero={88} modeloActual={null} onIrAModelo={vi.fn()} />
    </MemoryRouter></QueryClientProvider>,
  )
}
// Como en WhatsApp: el mensaje queda marcado, la cabecera es la barra de opciones y las reacciones flotan encima.
const abrirMenu = async (texto = 'Llegó la caja abierta') => {
  await userEvent.click(await screen.findByRole('button', { name: `Opciones del mensaje: ${texto}` }))
  expect(screen.getByRole('toolbar', { name: 'Opciones del mensaje' })).toBeInTheDocument()
  return screen
}
const burbuja = (texto: string) => screen.getByText(texto).closest<HTMLElement>('.chat-burbuja')!

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  role = 'ADMINISTRADOR'
  vi.mocked(api.ajustesChat).mockResolvedValue(ajustes)
  vi.mocked(api.marcarLeido).mockResolvedValue(ajustes)
  vi.mocked(api.fotos).mockResolvedValue({ fotos: {} })
  vi.mocked(api.urlFoto).mockImplementation((r) => r)
  vi.mocked(api.reaccionar).mockResolvedValue({ reacciones: [] })
  vi.mocked(api.destacar).mockResolvedValue({ ok: true })
  vi.mocked(api.reenviar).mockResolvedValue({ ok: true })
  vi.mocked(fotos.enviarChat).mockResolvedValue(mio)
  poner([suyo, mio])
})

describe('opciones de un mensaje', () => {
  it('responder cita el mensaje, se puede quitar y sobrevive a recargar', async () => {
    const { unmount } = pintar()
    await userEvent.click((await abrirMenu()).getByRole('button', { name: 'Responder' }))
    expect(screen.getByText('Respondes a ANA')).toBeInTheDocument()
    expect(screen.getByLabelText('Mensaje')).toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: 'No responder a ese mensaje' }))
    expect(screen.queryByText('Respondes a ANA')).not.toBeInTheDocument()

    await userEvent.click((await abrirMenu()).getByRole('button', { name: 'Responder' }))
    unmount()
    pintar()
    expect(await screen.findByText('Respondes a ANA')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Mensaje'), 'voy')
    vi.mocked(fotos.enviarChat).mockRejectedValueOnce(new ApiClientError(503, 'OCUPADO', 'Vuelve a intentar'))
    await userEvent.click(screen.getByRole('button', { name: 'Enviar' }))
    expect(await screen.findByText(/Vuelve a intentar/)).toBeInTheDocument()
    expect(screen.getByText('Respondes a ANA')).toBeInTheDocument() // si falla, no se pierde
    await userEvent.click(screen.getByRole('button', { name: 'Enviar' }))
    await waitFor(() => expect(fotos.enviarChat).toHaveBeenCalledTimes(2))
    const [uno, dos] = vi.mocked(fotos.enviarChat).mock.calls
    expect(uno).toEqual(dos) // con el mismo número: no se duplica
    expect(dos).toEqual(['P2026', 88, 'voy', undefined, expect.any(String), { adjuntos: [], responde_a: 1, tarjeta: undefined }])
    await waitFor(() => expect(screen.queryByText('Respondes a ANA')).not.toBeInTheDocument())
  })

  it('reacciona desde el menú y la quita al tocarla', async () => {
    poner([{ ...suyo, reacciones: [{ emoji: '👍', usuarios: ['LUIS', 'JOLARTE'] }] }, mio])
    pintar()
    await userEvent.click((await abrirMenu()).getByRole('button', { name: '🙏' }))
    expect(api.reaccionar).toHaveBeenLastCalledWith('packing:P2026-88', 1, '🙏')
    const puesta = screen.getByRole('button', { name: '👍 LUIS, JOLARTE' })
    expect(puesta).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(puesta)
    expect(api.reaccionar).toHaveBeenLastCalledWith('packing:P2026-88', 1, null)
  })

  it('destaca, y un mensaje destacado se puede quitar', async () => {
    poner([suyo, { ...mio, destacado: true }])
    pintar()
    await userEvent.click((await abrirMenu()).getByRole('button', { name: 'Destacar' }))
    expect(api.destacar).toHaveBeenLastCalledWith('packing:P2026-88', 1, true)
    expect(screen.getByLabelText('destacado')).toBeInTheDocument()
    await userEvent.click((await abrirMenu('Ya la reviso')).getByRole('button', { name: 'Quitar de destacados' }))
    expect(api.destacar).toHaveBeenLastCalledWith('packing:P2026-88', 2, false)
  })

  it('si una reacción no sale, se avisa', async () => {
    vi.mocked(api.reaccionar).mockRejectedValueOnce(new ApiClientError(503, 'OCUPADO', 'Vuelve a intentar'))
    pintar()
    await userEvent.click((await abrirMenu()).getByRole('button', { name: '👍' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Vuelve a intentar')
  })

  it('reenvía a varios chats; reintentar uno usa el mismo número', async () => {
    const destino = (chat: string, titulo: string) => ({
      ...ajustes, chat, tipo: 'packing', titulo, detalle: null, sin_leer: 0, ultimo: { ...mio, tipo: 'MENSAJE' },
    }) as ChatDeLista
    vi.mocked(api.listarChats).mockResolvedValue({ chats: [destino('packing:P2026-88', 'Packing P2026-88'), destino('packing:P2026-90', 'Packing P2026-90')] })
    vi.mocked(api.reenviar).mockRejectedValueOnce(new ApiClientError(503, 'OCUPADO', 'Vuelve a intentar'))
    pintar()
    await userEvent.click((await abrirMenu()).getByRole('button', { name: 'Reenviar' }))
    const boton = await screen.findByRole('button', { name: 'Reenviar a Packing P2026-90' })
    await userEvent.click(boton)
    expect(await screen.findByText(/Vuelve a intentar/)).toBeInTheDocument()
    await userEvent.click(boton)
    await waitFor(() => expect(boton).toHaveTextContent('Enviado ✓'))
    const [uno, dos] = vi.mocked(api.reenviar).mock.calls
    expect(dos).toEqual(['packing:P2026-88', 1, 'packing:P2026-90', uno[3]])
  })
})

describe('editar y eliminar, como en WhatsApp', () => {
  const nuevo = { editado: false, eliminado: false }

  it('lo mío y reciente se edita; lo de otro, no', async () => {
    const ahora = new Date().toISOString()
    vi.mocked(api.editarMensaje).mockResolvedValue({ ok: true })
    poner([{ ...suyo, ...nuevo, creado_at: ahora }, { ...mio, ...nuevo, creado_at: ahora }])
    pintar()
    await abrirMenu()
    await userEvent.click(screen.getByRole('button', { name: 'Más opciones' }))
    expect(screen.queryByRole('menuitem', { name: 'Editar' })).not.toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('toolbar')).not.toBeInTheDocument()
    await abrirMenu('Ya la reviso')
    await userEvent.click(screen.getByRole('button', { name: 'Más opciones' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Editar' }))
    const caja = within(screen.getByRole('dialog', { name: 'Editar mensaje' })).getByRole('textbox', { name: 'Mensaje editado' })
    await userEvent.clear(caja)
    await userEvent.type(caja, 'Ya la revisé')
    await userEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    expect(api.editarMensaje).toHaveBeenCalledWith('packing:P2026-88', 2, 'Ya la revisé')
  })

  it('eliminar para todos solo lo mío; para mí, cualquiera', async () => {
    vi.mocked(api.eliminarMensaje).mockResolvedValue({ ok: true })
    poner([{ ...suyo, ...nuevo }, { ...mio, ...nuevo, creado_at: new Date().toISOString() }])
    pintar()
    await userEvent.click((await abrirMenu()).getByRole('button', { name: 'Eliminar' }))
    let hoja = within(screen.getByRole('dialog', { name: '¿Eliminar mensaje?' }))
    expect(hoja.queryByRole('button', { name: 'Eliminar para todos' })).not.toBeInTheDocument()
    await userEvent.click(hoja.getByRole('button', { name: 'Eliminar para mí' }))
    expect(api.eliminarMensaje).toHaveBeenLastCalledWith('packing:P2026-88', 1, false)
    await userEvent.click((await abrirMenu('Ya la reviso')).getByRole('button', { name: 'Eliminar' }))
    hoja = within(await screen.findByRole('dialog', { name: '¿Eliminar mensaje?' }))
    await userEvent.click(hoja.getByRole('button', { name: 'Eliminar para todos' }))
    expect(api.eliminarMensaje).toHaveBeenLastCalledWith('packing:P2026-88', 2, true)
  })

  it('un mensaje eliminado lo dice y solo se puede quitar para mí; uno editado lo dice', async () => {
    poner([{ ...suyo, ...nuevo, texto: '', eliminado: true }, { ...mio, ...nuevo, editado: true }])
    pintar()
    expect(await screen.findByText('🚫 Se eliminó este mensaje')).toBeInTheDocument()
    expect(within(burbuja('Ya la reviso')).getByText(/Editado/)).toBeInTheDocument()
    await abrirMenu('ANA')
    expect(screen.queryByRole('button', { name: 'Responder' })).not.toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Reaccionar' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Eliminar' })).toBeInTheDocument()
  })

  it('con un servidor sin actualizar no se ofrece editar ni eliminar', async () => {
    poner([suyo, { ...mio, creado_at: new Date().toISOString() }])
    pintar()
    await abrirMenu('Ya la reviso')
    expect(screen.queryByRole('button', { name: 'Eliminar' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Más opciones' }))
    expect(screen.queryByRole('menuitem', { name: 'Editar' })).not.toBeInTheDocument()
  })
})

describe('con el dedo', () => {
  const dedo = { pointerType: 'touch', isPrimary: true }

  it('dejarlo apretado abre el menú; moverse o soltar antes, no', async () => {
    pintar()
    const b = (await screen.findByText('Llegó la caja abierta')).closest<HTMLElement>('.chat-burbuja')!
    vi.useFakeTimers()
    try {
      fireEvent.pointerDown(b, { ...dedo, clientX: 50, clientY: 50 })
      fireEvent.pointerMove(b, { ...dedo, clientX: 50, clientY: 90 })
      vi.advanceTimersByTime(600)
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
      fireEvent.pointerUp(b, dedo)
      fireEvent.pointerDown(b, { ...dedo, clientX: 50, clientY: 50 })
      vi.advanceTimersByTime(600)
    } finally {
      vi.useRealTimers()
    }
    expect(await screen.findByRole('toolbar', { name: 'Opciones del mensaje' })).toBeInTheDocument()
    expect(b).toHaveClass('seleccionada')
    // Tocar fuera de los mensajes quita la marca.
    await userEvent.click(screen.getByRole('log', { name: 'Mensajes' }))
    expect(screen.queryByRole('toolbar')).not.toBeInTheDocument()
  })

  it('arrastrarlo a la derecha lo responde', async () => {
    pintar()
    const b = (await screen.findByText('Llegó la caja abierta')).closest<HTMLElement>('.chat-burbuja')!
    fireEvent.pointerDown(b, { ...dedo, clientX: 50, clientY: 50 })
    fireEvent.pointerMove(b, { ...dedo, clientX: 130, clientY: 55 })
    fireEvent.pointerUp(b, dedo)
    expect(screen.getByText('Respondes a ANA')).toBeInTheDocument()
    expect(b.style.transform).toBe('')
  })
})

describe('leído por', () => {
  it('marca ✓ enviado, ✓✓ leído por alguien y por todos, y dice quiénes', async () => {
    const uno = { ...mio, id: 3, texto: 'otro' }
    poner([suyo, mio, uno])
    pintar()
    await screen.findByText('otro')
    expect(within(burbuja('Ya la reviso')).getByLabelText('leído por 1 de 2')).toHaveTextContent('✓✓')
    expect(within(burbuja('otro')).getByLabelText('enviado')).toBeInTheDocument()
    await abrirMenu('Ya la reviso')
    await userEvent.click(screen.getByRole('button', { name: 'Más opciones' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Info' }))
    const menu = within(screen.getByRole('dialog', { name: 'Info. del mensaje' }))
    expect(menu.getByText('✓✓ Leído por 1 de 2')).toBeInTheDocument()
    expect(menu.getByText('Lo leyeron').nextElementSibling).toHaveTextContent('ANA')
    expect(menu.getByText('Todavía no').nextElementSibling).toHaveTextContent('LUIS')
  })

  it('cuando lo leyeron todos', async () => {
    poner([mio], { ANA: 2, LUIS: 9 })
    pintar()
    expect(await screen.findByLabelText('leído por todos')).toBeInTheDocument()
  })
})

describe('lo que trae un mensaje', () => {
  it('cita, reenviado y tarjeta con su enlace', async () => {
    poner([suyo, { ...mio, reenviado: true, cita: { id: 1, usuario: 'ANA', texto: 'Llegó la caja abierta' }, tarjeta: repuesto }])
    pintar()
    expect(await screen.findByText('↪ Reenviado')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ver en el almacén' })).toHaveAttribute('href', '/almacen?q=22749')
    const ir = vi.fn()
    Element.prototype.scrollIntoView = ir
    ir.mockClear()
    await userEvent.click(screen.getByRole('button', { name: 'ANA Llegó la caja abierta' }))
    expect(ir.mock.contexts).toEqual([document.querySelector('[data-id="1"]')])
  })

  it('con un servidor sin actualizar el mensaje solo se lee', async () => {
    vi.mocked(fotos.listarChat).mockResolvedValue({
      mensajes: [{ id: 1, usuario: 'ANA', texto: 'hola', modelo: null, creado_at: nada.creado_at, adjuntos: [] }],
    })
    pintar()
    expect(await screen.findByText('hola')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Opciones del mensaje/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Repuesto' })).not.toBeInTheDocument()
  })
})

describe('tarjetas', () => {
  it('se busca, se elige y se manda sin texto; Enter en el buscador no manda nada', async () => {
    vi.mocked(api.buscarTarjetas).mockResolvedValue({ tarjetas: [repuesto] })
    pintar()
    await userEvent.click(await screen.findByRole('button', { name: 'Repuesto' }))
    await userEvent.type(screen.getByLabelText('Buscar un repuesto'), 'muela{Enter}')
    await userEvent.click(await screen.findByRole('button', { name: 'Elegir MUELA P/ESMERIL' }))
    expect(api.buscarTarjetas).toHaveBeenLastCalledWith('repuesto', 'muela', expect.anything())
    expect(fotos.enviarChat).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Quitar MUELA P/ESMERIL' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Enviar' }))
    await waitFor(() => expect(fotos.enviarChat).toHaveBeenCalledWith('P2026', 88, '', undefined, expect.any(String),
      { adjuntos: [], responde_a: undefined, tarjeta: { tipo: 'repuesto', clave: '22749' } }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Quitar MUELA P/ESMERIL' })).not.toBeInTheDocument())
  })

  it('un modelo solo lo manda quien entra a los productos', async () => {
    role = 'SOLICITANTE'
    pintar()
    expect(await screen.findByRole('button', { name: 'Repuesto' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Modelo' })).not.toBeInTheDocument()
  })
})
