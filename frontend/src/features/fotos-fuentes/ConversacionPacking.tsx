// La conversación del packing (2026-10-02, diseño nuevo 2026-12-02): como un grupo de WhatsApp por packing; un mensaje
// puede ir sobre el modelo que se está viendo y tocar su etiqueta lleva a esa hoja. La usan el visor (ChatPacking) y
// la página de chats.
//
// ponytail: con el chat abierto se pide la lista entera cada 3 s y al volver a la ventana (tope 500 mensajes por
// packing en el servidor); pasar a `desde` incremental o a SSE si un packing llega a tener cientos de mensajes.
import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { useAuth } from '../auth/AuthContext'
import { CajaChat } from '../../components/chat/CajaChat'
import { MarcoChat, type PropsDelMarco } from '../../components/chat/MarcoChat'
import { Mensajes } from '../../components/chat/Mensajes'
import { useEnvioChat } from '../../components/chat/useEnvioChat'
import { describeApiError } from '../../components/feedback/StateViews'
import { PUSH_SOPORTADO, suscribirPush, suscripcionActual } from '../../utils/pushSuscripcion'
import { useAjustesChat, useLeerChat } from '../../hooks/useAjustesChat'
import { useAvisosDelChat } from '../../hooks/useAvisosDelChat'
import { claveVisto, guardar, leer, useMensajesPacking } from './mensajesPacking'

function ActivarAvisos() {
  const qc = useQueryClient()
  const clave = ['mis-avisos', 'este-celular']
  const activos = useQuery({ queryKey: clave, queryFn: async () => Boolean(await suscripcionActual()), enabled: PUSH_SOPORTADO })
  const activar = useMutation({
    mutationFn: async () => {
      const { public_key } = await api.obtenerClavePush()
      await api.registrarPushChat(await suscribirPush(public_key))
    },
    onSuccess: () => qc.setQueryData(clave, true),
  })
  if (activos.data !== false) return null
  return (
    <div className="chat-aviso">
      <button type="button" className="btn-primary" disabled={activar.isPending} onClick={() => activar.mutate()}>
        🔔 Activar avisos en este celular
      </button>
      <p>Te llega cada mensaje del equipo aunque tengas la app cerrada.</p>
      {activar.error && <p role="alert">{describeApiError(activar.error)}</p>}
    </div>
  )
}

export function ConversacionPacking({ prefijo, numero, modeloActual, onIrAModelo, irA, ...marco }: {
  prefijo: string; numero: number
  /** Modelo de la hoja que se está viendo: el mensaje nuevo va sobre él (se puede quitar). */
  modeloActual: string | null
  onIrAModelo: (modelo: string) => void
  /** Mensaje al que se llega desde los destacados. */
  irA?: number
} & Pick<PropsDelMarco, 'onVolver' | 'volver' | 'enlace'>) {
  const { user } = useAuth()
  const chatId = `packing:${prefijo}-${numero}`
  const visto = claveVisto(prefijo, numero)
  const claveBorrador = `fotos-fuentes:chat-borrador:${prefijo}-${numero}`
  // Lo tipeado sobrevive a cerrar el chat y a recargar la ventana.
  const [texto, setTexto] = useState(() => leer(claveBorrador))
  const [sobreModelo, setSobreModelo] = useState(true)
  const [vistoAqui] = useState(() => Number(leer(visto)) || 0)
  const chat = useMensajesPacking(prefijo, numero)
  const { mensajes = [], leidos } = chat.data ?? {}
  // Quienes están en el chat del packing: los mismos a los que el servidor les acepta un @.
  const personas = Object.keys(leidos ?? {})
  const ultimoId = mensajes.at(-1)?.id ?? 0
  const leido = useLeerChat(chatId, true, ultimoId)
  const ajustes = useAjustesChat(chatId)

  useEffect(() => { guardar(claveBorrador, texto) }, [claveBorrador, texto])
  useEffect(() => { if (ultimoId > 0) guardar(visto, String(ultimoId)) }, [visto, ultimoId])
  const envio = useEnvioChat({
    chat: chatId, usuario: user?.username, texto, setTexto, alEnviar: () => void chat.refetch(), completo: leidos !== undefined,
    mandar: (t, clienteId, con) => api.enviarChat(prefijo, numero, t, sobreModelo ? modeloActual ?? undefined : undefined, clienteId, con),
  })
  useAvisosDelChat(chatId, { visible: true, ultimoId, alRecuperar: envio.alRecuperar })
  return (
    <MarcoChat tipo="packing" chat={chatId} titulo={`Packing ${prefijo}-${numero}`} detalle="Equipo de calidad" {...marco}>
      <ActivarAvisos />
      <Mensajes
        chat={chatId} mensajes={mensajes} yo={user?.username} cargando={chat.isLoading} error={chat.error}
        vacio="Todavía no hay mensajes en este packing." onModelo={onIrAModelo}
        leidos={leidos} irA={irA} onResponder={envio.responder} alCambiar={() => void chat.refetch()} personas={personas}
        // Con el servidor viejo vale lo leído en este navegador.
        leidoHasta={ajustes.isLoading ? undefined : Math.max(vistoAqui, leido ?? 0)}
      />
      <CajaChat envio={envio} indicacion="Escribe un mensaje (menciona con @)" personas={personas.filter((n) => n !== user?.username)}>
        {modeloActual && (
          <label className="chat-sobre">
            <input type="checkbox" checked={sobreModelo} onChange={(e) => setSobreModelo(e.target.checked)} />
            Sobre {modeloActual}
          </label>
        )}
      </CajaChat>
    </MarcoChat>
  )
}
