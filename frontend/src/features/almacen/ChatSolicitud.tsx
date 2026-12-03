// El chat de una solicitud de repuestos con el almacén: en su pantalla y en la página de chats.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import { CajaChat } from '../../components/chat/CajaChat'
import { MarcoChat, type PropsDelMarco } from '../../components/chat/MarcoChat'
import { Mensajes } from '../../components/chat/Mensajes'
import { useEnvioChat } from '../../components/chat/useEnvioChat'
import { useAjustesChat, useLeerChat } from '../../hooks/useAjustesChat'
import { useAvisosDelChat } from '../../hooks/useAvisosDelChat'
import { useAuth } from '../auth/AuthContext'
import { usePersistente } from './comun'

export function ChatSolicitud({ solicitudId, titulo, irA, ...marco }: {
  solicitudId: number; titulo: string
  /** Mensaje al que se llega desde los destacados. */
  irA?: number
} & Pick<PropsDelMarco, 'detalle' | 'onVolver' | 'volver' | 'enlace'>) {
  const { user } = useAuth()
  const qc = useQueryClient()
  const chatId = `solicitud:${solicitudId}`
  const [texto, setTexto] = usePersistente(`almacen.chat.${solicitudId}`, '')
  // Al escribir @ se sugieren los mismos usuarios que el servidor acepta (`mencionables`).
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal), staleTime: 300_000 })
  const personas = catalogos.data?.mencionables ?? []
  // ponytail: sondeo cada 5 s con la pantalla abierta (como el chat del packing); SSE si hiciera falta inmediatez.
  const chat = useQuery({
    queryKey: ['almacen', 'mensajes', solicitudId],
    queryFn: ({ signal }) => api.listarMensajes(solicitudId, 0, signal),
    refetchInterval: 5_000,
  })
  const { mensajes = [], leidos } = chat.data ?? {}
  const ultimoId = mensajes.at(-1)?.id ?? 0
  const leido = useLeerChat(chatId, true, ultimoId)
  const ajustes = useAjustesChat(chatId)
  const envio = useEnvioChat({
    chat: chatId, usuario: user?.username, texto, setTexto,
    alEnviar: () => void qc.invalidateQueries({ queryKey: ['almacen', 'mensajes', solicitudId] }),
    mandar: (t, clienteId, con) => api.enviarMensaje(solicitudId, t.trim(), clienteId, con), completo: leidos !== undefined,
  })
  useAvisosDelChat(chatId, { visible: true, ultimoId, alRecuperar: envio.alRecuperar })
  return (
    <MarcoChat tipo="solicitud" chat={chatId} titulo={titulo} {...marco}>
      <Mensajes
        chat={chatId} mensajes={mensajes} yo={user?.username} cargando={chat.isLoading} error={chat.error} vacio="Todavía no hay mensajes."
        personas={personas} leidoHasta={ajustes.isLoading ? undefined : leido ?? 0}
        leidos={leidos} irA={irA} onResponder={envio.responder} alCambiar={() => void chat.refetch()}
      />
      <CajaChat envio={envio} indicacion="Escribe un mensaje (menciona con @)" personas={personas.filter((n) => n !== user?.username)} />
    </MarcoChat>
  )
}
