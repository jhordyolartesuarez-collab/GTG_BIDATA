import { apiRequest } from './client'

export type TipoFuente = 'MAN' | 'ESPEC' | 'ALLI'
export type EstadoFotos = Record<TipoFuente, { fotos: number; portal: boolean }>

const base = (modelo: string) => `/api/fotos-fuentes/${encodeURIComponent(modelo)}`

export const verFotos = (modelo: string) => apiRequest<EstadoFotos>(base(modelo))

export const agregarFoto = (modelo: string, tipo: TipoFuente, foto: Blob) =>
  apiRequest<EstadoFotos>(`${base(modelo)}/${tipo}`, { method: 'POST', body: foto })

export const eliminarFoto = (modelo: string, tipo: TipoFuente, indice: number) =>
  apiRequest<EstadoFotos>(`${base(modelo)}/${tipo}/eliminar/${indice}`, { method: 'POST' })
