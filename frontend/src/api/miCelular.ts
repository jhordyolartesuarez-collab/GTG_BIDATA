import { apiRequest } from './client'

export interface IngresoPorConfirmar {
  id: number
  tipo: string | null
  navegador: string | null
  sistema_operativo: string | null
  ip: string | null
  creado_at: string
}

export interface MiCelular {
  /** Este dispositivo es un celular o tableta. */
  es_celular: boolean
  /** Este dispositivo es el que marqué como mío. */
  es_este: boolean
  celular: { nombre: string | null; desde: string } | null
  /** Solo llegan al celular marcado. Sin el número: hay que leerlo en la otra pantalla. */
  pendientes: IngresoPorConfirmar[]
}

export const verMiCelular = (signal?: AbortSignal) => apiRequest<MiCelular>('/api/mi-celular', { signal })
export const marcarMiCelular = () => apiRequest<MiCelular>('/api/mi-celular/marcar', { method: 'POST' })
export const quitarMiCelular = () => apiRequest<MiCelular>('/api/mi-celular/quitar', { method: 'POST' })
export const responderIngreso = (id: number, aceptar: boolean, numero = '') =>
  apiRequest<MiCelular>(`/api/mi-celular/ingresos/${id}`, { method: 'POST', body: { aceptar, numero } })

/** Lo pregunta la pantalla de ingreso, todavía sin sesión: ¿ya se respondió en el celular? */
export const estadoConfirmacion = () =>
  apiRequest<{ estado: 'PENDIENTE' | 'ACEPTADA' | 'RECHAZADA' | null }>('/api/auth/confirmacion')
