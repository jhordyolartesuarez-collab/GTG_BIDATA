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
import { describeApiError } from '../../components/feedback/StateViews'
import { PUSH_SOPORTADO, suscribirPush, suscripcionActual } from '../../utils/pushSuscripcion'
import { useAjustesChat, useLeerChat } from '../../hooks/useAjustesChat'
import { useAvisosDelChat } from '../../hooks/useAvisosDelChat'
import type { RespuestaGuardada } from '../../utils/avisos'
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

export function ConversacionPacking({ prefijo, numero, modeloActual, onIrAModelo, ...marco }: {
  prefijo: string; numero: number
  /** Modelo de la hoja que se está viendo: el mensaje nuevo va sobre él (se puede quitar). */
  modeloActual: string | null
  onIrAModelo: (modelo: string) => void
} & Pick<PropsDelMarco, 'onVolver' | 'volver' | 'enlace'>) {
  const { user } = useAuth()
  const chatId = `packing:${prefijo}-${numero}`
  const visto = claveVisto(prefijo, numero)
  const claveBorrador = `fotos-fuentes:chat-borrador:${prefijo}-${numero}`
  // Lo tipeado sobrevive a cerrar el chat y a recargar la ventana.
  const [texto, setTexto] = useState(() => leer(claveBorrador))
  const [sobreModelo, setSobreModelo] = useState(true)
  const [vistoAqui] = useState(() => Number(leer(visto)) || 0)
  // Respuesta escrita en el aviso que no salió: vuelve a la caja y, si se envía tal cual, con su mismo número
  // (el servidor no la duplica si en realidad sí le había llegado).
  const [recuperada, setRecuperada] = useState<RespuestaGuardada | null>(null)
  const chat = useMensajesPacking(prefijo, numero)
  const mensajes = chat.data?.mensajes ?? []
  const ultimoId = mensajes.at(-1)?.id ?? 0
  const leido = useLeerChat(chatId, true, ultimoId)
  const ajustes = useAjustesChat(chatId)

  useEffect(() => { guardar(claveBorrador, texto) }, [claveBorrador, texto])
  useEffect(() => { if (ultimoId > 0) guardar(visto, String(ultimoId)) }, [visto, ultimoId])
  useAvisosDelChat(chatId, {
    visible: true, ultimoId,
    alRecuperar: (r) => {
      setRecuperada(r)
      setTexto((t) => (t.trim() ? `${t}\n${r.texto}` : r.texto))
    },
  })
  const enviar = useMutation({
    mutationFn: (enviado: string) => api.enviarChat(prefijo, numero, enviado, sobreModelo ? modeloActual ?? undefined : undefined,
      enviado === recuperada?.texto ? recuperada.clienteId : undefined),
    onSuccess: (_, enviado) => {
      setTexto((t) => (t === enviado ? '' : t)) // lo que se siguió escribiendo no se pierde
      setRecuperada(null)
      void chat.refetch()
    },
  })
  return (
    <MarcoChat tipo="packing" chat={chatId} titulo={`Packing ${prefijo}-${numero}`} detalle="Equipo de calidad" {...marco}>
      <ActivarAvisos />
      <Mensajes
        mensajes={mensajes} yo={user?.username} cargando={chat.isLoading} error={chat.error}
        vacio="Todavía no hay mensajes en este packing." onModelo={onIrAModelo}
        // Con el servidor viejo vale lo leído en este navegador.
        leidoHasta={ajustes.isLoading ? undefined : Math.max(vistoAqui, leido ?? 0)}
      />
      <CajaChat texto={texto} onTexto={setTexto} onEnviar={() => enviar.mutate(texto)} enviando={enviar.isPending} error={enviar.error}
        indicacion="Escribe un mensaje">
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
