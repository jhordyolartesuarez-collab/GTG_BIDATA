// Lo que comparten el botón del visor y la conversación del packing.
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'

export function leer(clave: string): string {
  try {
    return localStorage.getItem(clave) ?? ''
  } catch {
    return ''
  }
}

export function guardar(clave: string, valor: string) {
  try {
    if (valor) localStorage.setItem(clave, valor)
    else localStorage.removeItem(clave)
  } catch {
    // Sin almacenamiento: solo se pierde el borrador o la marca de leído.
  }
}

export const claveVisto = (prefijo: string, numero: number) => `fotos-fuentes:chat-visto:${prefijo}-${numero}`

export const useMensajesPacking = (prefijo: string, numero: number) => useQuery({
  queryKey: ['fotos-fuentes-chat', prefijo, numero], queryFn: () => api.listarChat(prefijo, numero),
  refetchInterval: 3000, refetchIntervalInBackground: false,
})
