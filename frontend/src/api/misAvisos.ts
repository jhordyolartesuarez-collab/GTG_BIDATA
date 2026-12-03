import { BASE_URL, apiRequest } from './client'

export interface Preferencias {
  packing: 'TODOS' | 'PARTICIPO' | 'NINGUNO'
  almacen: boolean
  administracion: boolean
  ocultar_texto: boolean
}
export type Cuanto = '8H' | '1SEM' | 'SIEMPRE'
export interface Silenciado { chat: string; nombre: string; enlace: string; hasta: string }
export interface MisAvisos { preferencias: Preferencias; silenciados: Silenciado[]; foto: string | null }
export type ColorChat = 'tinta' | 'verde' | 'azul' | 'morado' | 'rosa' | 'naranja' | 'dorado' | 'turquesa'
/** 'foto': la que subió la persona (`foto_fondo`). */
export type FondoChat = 'dibujos' | 'cuadros' | 'puntos' | 'liso' | 'foto'
export type LetraChat = 'chica' | 'normal' | 'grande'
/** Cómo ve esta persona un chat; null = como viene. */
export interface Personalizacion {
  nombre: string | null; color: ColorChat | null; fondo: FondoChat | null; letra: LetraChat | null; fijado: boolean
}
/** `silenciado_hasta`: 'SIEMPRE', una fecha, o null si avisa. La personalización falta en un servidor sin actualizar. */
export interface AjustesChat extends Partial<Personalizacion> {
  silenciado_hasta: string | null
  leido_hasta: number
  /** Direcciones de las imágenes que esta persona le puso al chat. Faltan en un servidor que todavía no recibe archivos. */
  foto?: string | null
  foto_fondo?: string | null
}
/** Una foto o un archivo de un mensaje; las medidas, solo si es foto. */
export interface Adjunto { id: string; nombre: string; foto: boolean; bytes: number; ancho: number | null; alto: number | null }
export type ClaseImagen = 'FOTO' | 'FONDO'
export type ChatDeLista = AjustesChat & Personalizacion & {
  /** «packing:P2026-88» o «solicitud:39». */
  chat: string
  tipo: 'packing' | 'solicitud'
  titulo: string
  /** Estado de la solicitud. */
  detalle: string | null
  ultimo: { id: number; tipo: 'MENSAJE' | 'EVENTO'; usuario: string; texto: string; modelo: string | null; creado_at: string }
  sin_leer: number
}

const RAIZ = '/api/mis-avisos'
/** Cabe en una dirección: el id trae «:» («packing:P2026-88»). */
const id = encodeURIComponent

export const obtener = (signal?: AbortSignal) => apiRequest<MisAvisos>(RAIZ, { signal })
export const guardar = (cambios: Partial<Preferencias>) =>
  apiRequest<{ preferencias: Preferencias }>(RAIZ, { method: 'POST', body: cambios })
export const probar = () => apiRequest<{ dispositivos: number }>(`${RAIZ}/probar`, { method: 'POST' })

export const listarChats = (signal?: AbortSignal) => apiRequest<{ chats: ChatDeLista[] }>(`${RAIZ}/chats`, { signal })
export const personalizar = (chat: string, cambios: Partial<Personalizacion>) =>
  apiRequest<AjustesChat>(`${RAIZ}/chats/${id(chat)}/personalizar`, { method: 'POST', body: cambios })
export const ajustesChat = (chat: string, signal?: AbortSignal) => apiRequest<AjustesChat>(`${RAIZ}/chats/${id(chat)}`, { signal })
export const silenciar = (chat: string, cuanto: Cuanto | null) =>
  apiRequest<AjustesChat>(`${RAIZ}/silenciar`, { method: 'POST', body: { chat, cuanto } })
export const marcarLeido = (chat: string, hasta: number) =>
  apiRequest<AjustesChat>(`${RAIZ}/leido/${id(chat)}/${hasta}`, { method: 'POST' })

/** Con una red lenta y 10 MB; después el error deja reintentar. */
const TOPE_SUBIDA_MS = 4 * 60_000
export const subirAdjunto = (chat: string, archivo: File, foto: boolean) =>
  apiRequest<Adjunto>(`${RAIZ}/chats/${id(chat)}/adjuntos`, {
    method: 'POST', body: archivo, query: { nombre: archivo.name, foto }, signal: AbortSignal.timeout?.(TOPE_SUBIDA_MS),
  })
export const urlAdjunto = (adjunto: string, mini = false) => urlFoto(`${RAIZ}/adjuntos/${adjunto}${mini ? '?mini=1' : ''}`)
export const subirImagen = (chat: string, clase: ClaseImagen, foto: Blob) =>
  apiRequest<AjustesChat>(`${RAIZ}/chats/${id(chat)}/imagen/${clase}`, { method: 'POST', body: foto })
export const quitarImagen = (chat: string, clase: ClaseImagen) =>
  apiRequest<AjustesChat>(`${RAIZ}/chats/${id(chat)}/imagen/${clase}/quitar`, { method: 'POST' })

/** usuario -> dirección de su foto. */
export const fotos = (signal?: AbortSignal) => apiRequest<{ fotos: Record<string, string> }>(`${RAIZ}/fotos`, { signal })
export const urlFoto = (ruta: string) => new URL(ruta, BASE_URL).toString()
export const subirFoto = (foto: Blob) => apiRequest<{ foto: string }>(`${RAIZ}/foto`, { method: 'POST', body: foto })
export const quitarFoto = () => apiRequest<{ ok: boolean }>(`${RAIZ}/foto/quitar`, { method: 'POST' })
