import { useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../api/misAvisos'

const CHATS = ['mis-avisos', 'chats']

/** Silencio, marca de leído y personalización de un chat, guardados en el servidor: valen en todos los dispositivos. */
export const useAjustesChat = (chat: string) => useQuery({
  queryKey: ['mis-avisos', 'chat', chat], queryFn: ({ signal }) => api.ajustesChat(chat, signal),
  refetchInterval: 30_000, retry: false,
})

/** Todos los chats de la persona. Con un servidor sin actualizar falla: quien lo use no muestra nada o lo explica. */
export const useChats = (enabled: boolean, cada = 30_000) => useQuery({
  queryKey: CHATS, queryFn: ({ signal }) => api.listarChats(signal), refetchInterval: cada, retry: false, enabled,
})

/** Recibe lo que el servidor devolvió para un chat: lo que se ve cambia al momento, también en la lista. */
export function useRecibirAjustes(chat: string) {
  const qc = useQueryClient()
  return (ajustes: api.AjustesChat) => {
    qc.setQueryData(['mis-avisos', 'chat', chat], ajustes)
    void qc.invalidateQueries({ queryKey: CHATS })
  }
}

/** Con el chat a la vista, avisa al servidor hasta dónde se leyó. Mejor esfuerzo: si no sale, se vuelve a intentar con
 * el próximo mensaje o al abrir el chat otra vez. Devuelve lo leído según el servidor (undefined si no se sabe). */
export function useLeerChat(chat: string, visible: boolean, ultimoId: number) {
  const qc = useQueryClient()
  const leido = useAjustesChat(chat).data?.leido_hasta
  useEffect(() => {
    if (!visible || leido === undefined || ultimoId <= leido) return
    api.marcarLeido(chat, ultimoId).then((r) => {
      qc.setQueryData(['mis-avisos', 'chat', chat], r)
      void qc.invalidateQueries({ queryKey: CHATS })
    }).catch(() => undefined)
  }, [chat, visible, ultimoId, leido, qc])
  return leido
}
