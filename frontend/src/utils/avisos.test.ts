import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  avisoNoEnviado, avisoRespondido, borrarRespuesta, construirAviso, guardarLeido, guardarRespuesta, leerLeido,
  leerRespuesta, motivoNoEnviado, rutaDeAviso, rutaDeFoto, vaciarBuzon, type ChatDelAviso, type Linea,
} from './avisos'

const CHAT: ChatDelAviso = {
  id: 'packing:P2026-88', nombre: 'Packing P2026-88', quien: 'JSERNA', texto: 'Falta la etiqueta', mensaje_id: 7,
  modelo: 'TID1', responder: '/api/fotos-fuentes/packing/P2026/88/chat',
}

/** Doble mínimo de la Cache API (jsdom no la trae). */
function cacheFalsa() {
  const datos = new Map<string, Response>()
  return {
    open: async () => ({
      put: async (k: string, v: Response) => void datos.set(k, v),
      match: async (k: string) => datos.get(k)?.clone(),
      delete: async (k: string) => datos.delete(k),
    }),
    delete: async () => { datos.clear(); return true },
  }
}

describe('construirAviso', () => {
  it('un aviso sin chat sale como siempre, ahora con el logo', () => {
    const { titulo, opciones } = construirAviso({ titulo: 'GTG.BIDATA', mensaje: 'Guardado incierto', enlace: '/x' })
    expect(titulo).toBe('GTG.BIDATA')
    expect(opciones).toEqual({ icon: '/icons/icon-192.png', badge: '/icons/badge-96.png', body: 'Guardado incierto', data: { enlace: '/x' } })
  })

  it('el primer mensaje dice quién y de qué chat, con responder y marcar leído', () => {
    const { titulo, opciones } = construirAviso({ enlace: '/c', chat: CHAT })
    expect(titulo).toBe('JSERNA · Packing P2026-88')
    expect(opciones.body).toBe('Falta la etiqueta')
    expect(opciones.tag).toBe('packing:P2026-88')
    expect(opciones.actions?.map((a) => [a.action, a.type])).toEqual([['responder', 'text'], ['leido', undefined]])
  })

  it('los siguientes se juntan en el mismo aviso, como mucho cinco', () => {
    let lineas: Linea[] | undefined = construirAviso({ chat: CHAT }).opciones.data.lineas
    for (let i = 2; i <= 6; i++) lineas = construirAviso({ chat: { ...CHAT, quien: 'MLUIS', texto: `m${i}` } }, lineas).opciones.data.lineas
    expect(lineas?.map((l) => l.texto)).toEqual(['m2', 'm3', 'm4', 'm5', 'm6'])
    expect(construirAviso({ chat: { ...CHAT, quien: null, texto: 'Aprobada' } }, [{ quien: 'A', texto: 'hola' }]).opciones.body)
      .toBe('A: hola\nAprobada')
  })

  it('al responder se ve lo escrito, sin sonar otra vez y sin perder los datos del chat', () => {
    const datos = construirAviso({ enlace: '/c', chat: CHAT }).opciones.data
    const { opciones } = avisoRespondido({ ...datos, chat: CHAT }, 'Ya voy')
    expect(opciones.body).toBe('JSERNA: Falta la etiqueta\nTú: Ya voy')
    expect([opciones.silent, opciones.renotify]).toEqual([true, false])
    expect(opciones.data.chat).toEqual(CHAT)
  })

  it('con foto, va la de quien escribe; si no llegó, el logo', () => {
    expect(construirAviso({ chat: CHAT }, [], 'data:image/jpeg;base64,x').opciones.icon).toBe('data:image/jpeg;base64,x')
    expect(construirAviso({ chat: CHAT }).opciones.icon).toBe('/icons/icon-192.png')
    expect(rutaDeFoto('/api/mis-avisos/foto/JSERNA?v=abc123')).toBe(true)
    for (const mala of ['https://otro.com/x?v=1', '/api/mis-avisos/foto/../usuarios?v=1', '/api/mis-avisos/foto/A', null]) expect(rutaDeFoto(mala)).toBe(false)
  })

  it('con el texto escondido solo cuenta los mensajes, también los que ya se veían y lo que se responde', () => {
    const oculto = { ...CHAT, quien: null, texto: 'Mensaje nuevo', oculto: true }
    const primero = construirAviso({ chat: oculto }).opciones
    expect(primero.body).toBe('Mensaje nuevo')
    let lineas: Linea[] = [{ quien: 'JSERNA', texto: 'secreto' }]
    for (let i = 0; i < 6; i++) lineas = construirAviso({ chat: oculto }, lineas).opciones.data.lineas!
    expect(construirAviso({ chat: oculto }, lineas).opciones.body).toBe('8 mensajes nuevos')
    const { titulo, opciones } = avisoRespondido({ enlace: '/c', chat: oculto, lineas }, 'mi respuesta')
    expect([titulo, opciones.body, opciones.data.lineas]).toEqual(['Packing P2026-88', 'Respondiste', []])
  })

  it('si no salió, dice por qué y abre el chat', () => {
    const { titulo, opciones } = avisoNoEnviado({ enlace: '/c', chat: CHAT }, motivoNoEnviado(401))
    expect(titulo).toContain('No se envió')
    expect(opciones.body).toContain('Tu sesión venció.')
    expect(opciones.data).toEqual({ enlace: '/c' })
    expect(opciones.tag).not.toBe(CHAT.id) // un mensaje nuevo no lo tapa
    expect([motivoNoEnviado(null), motivoNoEnviado(504)]).toEqual(['No hay conexión.', 'El servidor no responde.'])
  })
})

it('desde un aviso solo se llama a las rutas del chat y de la campana', () => {
  expect(['/api/fotos-fuentes/packing/P2026/88/chat', '/api/almacen/solicitudes/5/mensajes', '/api/notifications/ab12/leer'].every(rutaDeAviso)).toBe(true)
  expect(['https://otro.com/api/almacen/solicitudes/5/mensajes', '/api/save/commit', '/api/fotos-fuentes/packing/../88/x', undefined].some(rutaDeAviso)).toBe(false)
})

describe('buzón entre el aviso y la app', () => {
  beforeEach(() => { vi.stubGlobal('caches', cacheFalsa()) })

  it('una respuesta que no salió se recupera con su número; dos se suman con número nuevo', async () => {
    await guardarRespuesta(CHAT.id, { texto: 'uno', clienteId: 'a' })
    expect(await leerRespuesta(CHAT.id)).toEqual({ texto: 'uno', clienteId: 'a' })
    await guardarRespuesta(CHAT.id, { texto: 'dos', clienteId: 'b' })
    const juntas = await leerRespuesta(CHAT.id)
    expect(juntas?.texto).toBe('uno\ndos')
    expect(['a', 'b']).not.toContain(juntas?.clienteId)
    await borrarRespuesta(CHAT.id)
    expect(await leerRespuesta(CHAT.id)).toBeNull()
  })

  it('recuerda hasta dónde se marcó leído, y al salir se vacía', async () => {
    await guardarLeido(CHAT.id, 7)
    expect(await leerLeido(CHAT.id)).toBe(7)
    await vaciarBuzon()
    expect(await leerLeido(CHAT.id)).toBeNull()
  })
})
