// Copia de seguridad en el celular de lo que todavía no llegó al servidor (IndexedDB: guarda
// fotos/videos enteros y sobrevive a recargas, a que Android cierre la pestaña y a reinicios del
// backend; las cookies y localStorage no sirven, no caben unos MB).
//
// Una foto entra aquí al tomarla y sale SOLO cuando el servidor respondió que la guardó. Nada de
// este archivo puede romper la subida: si IndexedDB no existe o falla, todo queda como antes
// (cola solo en memoria) y no se lanza ningún error.
import type { CapturaParams, ChipObservacion, TipoFuente } from '../../api/fotosFuentes'

export interface RegistroOffline {
  /** El mismo `id` que viaja al servidor como `foto_id`: es lo que evita duplicar al reintentar. */
  id: string
  params: CapturaParams
  modelo: string
  tipo: TipoFuente
  motivo?: ChipObservacion
  file: Blob
  video?: boolean
  /** La versión con perspectiva corregida, si ya se calculó. */
  corregida?: Blob
  creado: number
}

const BD = 'gtg-subida-fotos'
const TABLA = 'pendientes'

function abrir(): Promise<IDBDatabase | null> {
  return new Promise((resolve) => {
    if (typeof indexedDB === 'undefined') return resolve(null)
    try {
      const pedido = indexedDB.open(BD, 1)
      pedido.onupgradeneeded = () => pedido.result.createObjectStore(TABLA, { keyPath: 'id' })
      pedido.onsuccess = () => resolve(pedido.result)
      pedido.onerror = () => resolve(null)
      pedido.onblocked = () => resolve(null)
    } catch {
      resolve(null)
    }
  })
}

async function conTabla<T>(modo: IDBTransactionMode, operacion: (t: IDBObjectStore) => IDBRequest<T>): Promise<T | undefined> {
  const db = await abrir()
  if (!db) return undefined
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(TABLA, modo)
      const pedido = operacion(tx.objectStore(TABLA))
      tx.oncomplete = () => { db.close(); resolve(pedido.result) }
      tx.onerror = tx.onabort = () => { db.close(); resolve(undefined) }
    } catch {
      db.close()
      resolve(undefined)
    }
  })
}

export const guardarOffline = async (r: RegistroOffline): Promise<void> => { await conTabla('readwrite', (t) => t.put(r)) }
export const borrarOffline = async (id: string): Promise<void> => { await conTabla('readwrite', (t) => t.delete(id)) }
export const listarOffline = async (): Promise<RegistroOffline[]> =>
  ((await conTabla('readonly', (t) => t.getAll())) as RegistroOffline[] | undefined)?.sort((a, b) => a.creado - b.creado) ?? []

/** Pide al navegador que no borre esta copia si falta espacio. Mejor esfuerzo. */
export const pedirAlmacenamientoPersistente = () => {
  try { void navigator.storage?.persist?.() } catch { /* sin soporte: da igual */ }
}
