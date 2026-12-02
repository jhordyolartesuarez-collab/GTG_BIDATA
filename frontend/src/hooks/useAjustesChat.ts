import { useQuery } from '@tanstack/react-query'
import * as api from '../api/misAvisos'

/** Silencio y marca de leído de un chat, guardados en el servidor: valen en todos los dispositivos de la persona. */
export const useAjustesChat = (chat: string) => useQuery({
  queryKey: ['mis-avisos', 'chat', chat], queryFn: ({ signal }) => api.ajustesChat(chat, signal),
  refetchInterval: 30_000, retry: false,
})
