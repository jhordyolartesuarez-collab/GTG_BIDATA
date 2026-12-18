// Avisos de un chat en el celular (2026-12-02): lo que comparten el service worker (`src/sw.ts`) y la app.
// Sin nada de React ni de `window`: corre en los dos lados.

/** Lo que manda el servidor (`notification_service._payload`). */
export interface DatosPush {
  titulo?: string; mensaje?: string; enlace?: string | null; chat?: ChatDelAviso
  /** Ese chat se leyó en otro equipo (2026-12-18): se quita su aviso, sin mostrar nada, hasta el mensaje `hasta`. */
  cerrar?: string; hasta?: number
}

export interface ChatDelAviso {
  /** Un aviso por chat: los nuevos reemplazan al anterior con el mismo id (`tag`). */
  id: string
  nombre: string
  /** Quién escribió; null si es un cambio de estado (ahí `texto` ya lo dice todo). */
  quien?: string | null
  texto: string
  responder: string
  /** Ruta que lo marca como leído: el aviso de la campana (almacén) o el chat (packing). */
  leer?: string
  /** Foto de quien escribió (`/api/mis-avisos/foto/...`). */
  foto?: string | null
  /** La persona pidió esconder el texto: solo se dice cuántos mensajes hay. */
  oculto?: boolean
  /** Último mensaje del aviso (packing): hasta ahí queda leído. */
  mensaje_id?: number
  modelo?: string | null
}


export interface Linea { quien?: string | null; texto: string }
export interface DatosDelAviso { enlace: string; chat?: ChatDelAviso; lineas?: Linea[] }

/** Las opciones que lib.dom todavía no declara y Chrome sí usa. */
export type OpcionesAviso = NotificationOptions & {
  data: DatosDelAviso
  renotify?: boolean
  actions?: { action: string; title: string; type?: 'button' | 'text'; placeholder?: string }[]
}

const MAX_LINEAS = 5
const ICONOS = { icon: '/icons/icon-192.png', badge: '/icons/badge-96.png' }

/** Solo estas rutas propias se llaman desde un aviso. */
export const rutaDeAviso = (ruta: string | undefined): ruta is string =>
  /^\/api\/(fotos-fuentes\/packing\/[^/]+\/\d+\/chat|almacen\/solicitudes\/\d+\/mensajes|notifications\/\w+\/leer|mis-avisos\/leido\/[^/]+\/\d+)$/.test(ruta ?? '')

/** Solo se pide una foto propia del servidor. */
export const rutaDeFoto = (ruta: string | null | undefined): ruta is string => /^\/api\/mis-avisos\/foto\/[^/?]+\?v=\w+$/.test(ruta ?? '')

function textoDeLineas(chat: ChatDelAviso, lineas: Linea[]): { titulo: string; body: string } {
  if (chat.oculto) return { titulo: chat.nombre, body: lineas.length === 1 ? 'Mensaje nuevo' : `${lineas.length} mensajes nuevos` }
  if (lineas.length === 1) {
    const { quien, texto } = lineas[0]
    return { titulo: quien ? `${quien} · ${chat.nombre}` : chat.nombre, body: texto }
  }
  return { titulo: chat.nombre, body: lineas.map((l) => (l.quien ? `${l.quien}: ${l.texto}` : l.texto)).join('\n') }
}

/** El aviso a mostrar: los de un chat se juntan con las líneas que ya estaban a la vista. */
export function construirAviso(datos: DatosPush, previas: Linea[] = [], foto?: string): { titulo: string; opciones: OpcionesAviso } {
  const enlace = datos.enlace ?? '/'
  const { chat } = datos
  if (!chat) return { titulo: datos.titulo ?? 'GTG.BIDATA', opciones: { ...ICONOS, body: datos.mensaje, data: { enlace } } }
  const todas = [...previas, { quien: chat.quien, texto: chat.texto }]
  const lineas = chat.oculto ? todas : todas.slice(-MAX_LINEAS)
  const { titulo, body } = textoDeLineas(chat, lineas)
  return {
    titulo,
    opciones: {
      ...ICONOS, icon: foto ?? ICONOS.icon, body, tag: chat.id, renotify: true, data: { enlace, chat, lineas },
      actions: [
        { action: 'responder', type: 'text', title: 'Responder', placeholder: 'Escribe un mensaje' },
        { action: 'leido', title: 'Marcar leído' },
      ],
    },
  }
}

/** Después de responder: el mismo aviso con lo que escribió la persona, sin volver a sonar. */
export function avisoRespondido(datos: DatosDelAviso & { chat: ChatDelAviso }, texto: string) {
  const { chat } = datos
  const aviso = construirAviso({ enlace: datos.enlace, chat: { ...chat, quien: 'Tú', texto } }, chat.oculto ? [] : datos.lineas)
  const opciones = { ...aviso.opciones, renotify: false, silent: true, data: { ...aviso.opciones.data, chat } }
  return { titulo: aviso.titulo, opciones: chat.oculto ? { ...opciones, body: 'Respondiste', data: { ...opciones.data, lineas: [] } } : opciones }
}

/** Aparte del aviso del chat: un mensaje nuevo no debe tapar que la respuesta no salió. */
export const tagNoEnviado = (chatId: string) => `${chatId}:no-enviado`

/** La respuesta no salió: se dice por qué y al tocar se abre el chat con el texto guardado. */
export function avisoNoEnviado(datos: DatosDelAviso & { chat: ChatDelAviso }, motivo: string) {
  return {
    titulo: `No se envió tu respuesta · ${datos.chat.nombre}`,
    opciones: {
      ...ICONOS, body: `${motivo} Toca para abrir el chat: tu texto está guardado.`,
      tag: tagNoEnviado(datos.chat.id), renotify: true, data: { enlace: datos.enlace },
    } satisfies OpcionesAviso,
  }
}

export function motivoNoEnviado(status: number | null): string {
  if (status === null) return 'No hay conexión.'
  if (status === 401) return 'Tu sesión venció.'
  if (status >= 500) return 'El servidor no responde.'
  return 'El servidor no la aceptó.'
}

// --- Buzón entre el service worker y la app -------------------------------------------------------------------
// El service worker no tiene localStorage; la Cache API la ven los dos. Solo en este dispositivo.

const BUZON = 'gtg-avisos'
export interface RespuestaGuardada { texto: string; clienteId: string }

const clave = (clase: 'respuesta' | 'leido', chatId: string) => `/__avisos/${clase}/${encodeURIComponent(chatId)}`

async function poner(ruta: string, valor: unknown): Promise<void> {
  const buzon = await caches.open(BUZON)
  await buzon.put(ruta, new Response(JSON.stringify(valor)))
}

async function leer<T>(ruta: string): Promise<T | null> {
  if (typeof caches === 'undefined') return null
  const guardado = await (await caches.open(BUZON)).match(ruta)
  return guardado ? ((await guardado.json()) as T) : null
}

/** Se suma a lo que ya hubiera sin enviar en ese chat: una segunda respuesta no borra la primera. Las dos juntas son
 * otro mensaje, con número nuevo: con el de una sola, el servidor podría dar por repetido el texto completo. */
export async function guardarRespuesta(chatId: string, respuesta: RespuestaGuardada): Promise<void> {
  const previa = await leerRespuesta(chatId)
  await poner(clave('respuesta', chatId), previa
    ? { texto: `${previa.texto}\n${respuesta.texto}`, clienteId: crypto.randomUUID() } : respuesta)
}
export const leerRespuesta = (chatId: string) => leer<RespuestaGuardada>(clave('respuesta', chatId))
export async function borrarRespuesta(chatId: string): Promise<void> {
  if (typeof caches !== 'undefined') await (await caches.open(BUZON)).delete(clave('respuesta', chatId))
}
export const guardarLeido = (chatId: string, mensajeId: number) => poner(clave('leido', chatId), mensajeId)
export const leerLeido = (chatId: string) => leer<number>(clave('leido', chatId))

export async function vaciarBuzon(): Promise<void> {
  if (typeof caches !== 'undefined') await caches.delete(BUZON)
}
