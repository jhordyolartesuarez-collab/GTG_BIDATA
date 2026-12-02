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
/** `silenciado_hasta`: 'SIEMPRE', una fecha, o null si avisa. */
export interface AjustesChat { silenciado_hasta: string | null; leido_hasta: number }

const RAIZ = '/api/mis-avisos'
/** Cabe en una dirección: el id trae «:» («packing:P2026-88»). */
const id = encodeURIComponent

export const obtener = (signal?: AbortSignal) => apiRequest<MisAvisos>(RAIZ, { signal })
export const guardar = (cambios: Partial<Preferencias>) =>
  apiRequest<{ preferencias: Preferencias }>(RAIZ, { method: 'POST', body: cambios })
export const probar = () => apiRequest<{ dispositivos: number }>(`${RAIZ}/probar`, { method: 'POST' })

export const ajustesChat = (chat: string, signal?: AbortSignal) => apiRequest<AjustesChat>(`${RAIZ}/chats/${id(chat)}`, { signal })
export const silenciar = (chat: string, cuanto: Cuanto | null) =>
  apiRequest<AjustesChat>(`${RAIZ}/silenciar`, { method: 'POST', body: { chat, cuanto } })
export const marcarLeido = (chat: string, hasta: number) =>
  apiRequest<AjustesChat>(`${RAIZ}/leido/${id(chat)}/${hasta}`, { method: 'POST' })

/** usuario -> dirección de su foto. */
export const fotos = (signal?: AbortSignal) => apiRequest<{ fotos: Record<string, string> }>(`${RAIZ}/fotos`, { signal })
export const urlFoto = (ruta: string) => new URL(ruta, BASE_URL).toString()
export const subirFoto = (foto: Blob) => apiRequest<{ foto: string }>(`${RAIZ}/foto`, { method: 'POST', body: foto })
export const quitarFoto = () => apiRequest<{ ok: boolean }>(`${RAIZ}/foto/quitar`, { method: 'POST' })
