// El chat de una solicitud de repuestos con el almacén: en su pantalla y en la página de chats.
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import { CajaChat } from '../../components/chat/CajaChat'
import { MarcoChat, type PropsDelMarco } from '../../components/chat/MarcoChat'
import { Mensajes } from '../../components/chat/Mensajes'
import { useAjustesChat, useLeerChat } from '../../hooks/useAjustesChat'
import { useAvisosDelChat } from '../../hooks/useAvisosDelChat'
import type { RespuestaGuardada } from '../../utils/avisos'
import { useAuth } from '../auth/AuthContext'
import { usePersistente } from './comun'

export function ChatSolicitud({ solicitudId, titulo, ...marco }: {
  solicitudId: number; titulo: string
} & Pick<PropsDelMarco, 'detalle' | 'onVolver' | 'volver' | 'enlace'>) {
  const { user } = useAuth()
  const qc = useQueryClient()
  const chatId = `solicitud:${solicitudId}`
  const [texto, setTexto] = usePersistente(`almacen.chat.${solicitudId}`, '')
  // Respuesta escrita en el aviso que no salió: vuelve a la caja (ver ConversacionPacking).
  const [recuperada, setRecuperada] = useState<RespuestaGuardada | null>(null)
  // Al escribir @ se sugieren los mismos usuarios que el servidor acepta (`mencionables`).
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal), staleTime: 300_000 })
  const personas = catalogos.data?.mencionables ?? []
  // ponytail: sondeo cada 5 s con la pantalla abierta (como el chat del packing); SSE si hiciera falta inmediatez.
  const chat = useQuery({
    queryKey: ['almacen', 'mensajes', solicitudId],
    queryFn: ({ signal }) => api.listarMensajes(solicitudId, 0, signal),
    refetchInterval: 5_000,
  })
  const mensajes = chat.data?.mensajes ?? []
  const ultimoId = mensajes.at(-1)?.id ?? 0
  const leido = useLeerChat(chatId, true, ultimoId)
  const ajustes = useAjustesChat(chatId)
  useAvisosDelChat(chatId, {
    visible: true, ultimoId,
    alRecuperar: (r) => {
      setRecuperada(r)
      setTexto((t) => (t.trim() ? `${t}\n${r.texto}` : r.texto))
    },
  })
  const enviar = useMutation({
    mutationFn: (enviado: string) => api.enviarMensaje(solicitudId, enviado.trim(), enviado === recuperada?.texto ? recuperada.clienteId : undefined),
    onSuccess: (_, enviado) => {
      setTexto((t) => (t === enviado ? '' : t)) // lo que se siguió escribiendo no se pierde
      setRecuperada(null)
      void qc.invalidateQueries({ queryKey: ['almacen', 'mensajes', solicitudId] })
    },
  })
  return (
    <MarcoChat tipo="solicitud" chat={chatId} titulo={titulo} {...marco}>
      <Mensajes
        mensajes={mensajes} yo={user?.username} cargando={chat.isLoading} error={chat.error} vacio="Todavía no hay mensajes."
        personas={personas} leidoHasta={ajustes.isLoading ? undefined : leido ?? 0}
      />
      <CajaChat texto={texto} onTexto={setTexto} onEnviar={() => enviar.mutate(texto)} enviando={enviar.isPending} error={enviar.error}
        indicacion="Escribe un mensaje (menciona con @)" personas={personas.filter((n) => n !== user?.username)} />
    </MarcoChat>
  )
}
