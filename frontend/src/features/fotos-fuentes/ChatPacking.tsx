// El chat del packing dentro del visor: el botón con lo que falta leer y el panel con la conversación.
//
// Cada mensaje avisa por push al celular del resto del equipo (lo manda el servidor); tocar el aviso abre el packing
// con el chat (`?chat=1`).
import { useEffect, useState } from 'react'
import * as api from '../../api/fotosFuentes'
import { useAuth } from '../auth/AuthContext'
import { suscripcionActual } from '../../utils/pushSuscripcion'
import { useAjustesChat } from '../../hooks/useAjustesChat'
import { useAltoVisible } from '../../hooks/useAltoVisible'
import { alIrse } from '../../utils/movimiento'
import { useAvisosDelChat } from '../../hooks/useAvisosDelChat'
import { ConversacionPacking } from './ConversacionPacking'
import { claveVisto, guardar, leer, useMensajesPacking } from './mensajesPacking'

const irse = (el: HTMLElement | null) => () => alIrse(el)

export function ChatPacking({ prefijo, numero, modeloActual, onIrAModelo }: {
  prefijo: string; numero: number
  modeloActual: string | null
  onIrAModelo: (modelo: string) => void
}) {
  const { user } = useAuth()
  const chatId = `packing:${prefijo}-${numero}`
  const clave = claveVisto(prefijo, numero)
  // Desde un aviso push (`?chat=1`) la ventana abre con el chat a la vista.
  const [abierto, setAbierto] = useState(() => new URLSearchParams(window.location.search).has('chat'))
  const [visto, setVisto] = useState(() => Number(leer(clave)) || 0)
  useAltoVisible()

  const mensajes = useMensajesPacking(prefijo, numero).data?.mensajes ?? []
  const ultimoId = mensajes.at(-1)?.id ?? 0
  // Lo leído en otro dispositivo también cuenta (lo guarda el servidor; sin él, vale lo de este navegador).
  const leidoServidor = useAjustesChat(chatId).data?.leido_hasta
  // Con el panel abierto todo está leído; al cerrarlo se fija hasta dónde.
  const vistoHasta = abierto ? ultimoId : Math.max(visto, leidoServidor ?? 0)
  const sinLeer = mensajes.filter((m) => m.id > vistoHasta && m.usuario !== user?.username).length

  useAvisosDelChat(chatId, {
    visible: abierto, ultimoId,
    alLeer: (id) => {
      setVisto((v) => Math.max(v, id))
      if (id > (Number(leer(clave)) || 0)) guardar(clave, String(id))
    },
  })
  // Si este navegador ya tiene avisos, se vuelven a registrar a nombre de la
  // sesión: así nunca le llega el aviso de su propio mensaje.
  useEffect(() => {
    suscripcionActual().then((sub) => sub && api.registrarPushChat(sub.toJSON())).catch(() => undefined)
  }, [])
  const alternar = (abrir: boolean) => {
    if (!abrir) setVisto(ultimoId)
    setAbierto(abrir)
  }

  return (
    <>
      <button
        type="button" className="btn-secondary relative" aria-label={sinLeer ? `Chat del packing, ${sinLeer} sin leer` : 'Chat del packing'}
        aria-expanded={abierto} onClick={() => alternar(!abierto)}
      >
        💬
        {sinLeer > 0 && (
          <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-[var(--color-danger)] px-1 text-xs text-white" aria-hidden="true">
            {sinLeer}
          </span>
        )}
      </button>
      {abierto && (
        <aside ref={irse} role="dialog" aria-label="Chat del packing" className="chat-pantalla visor-oscuro visor-no-imprimir right-0 z-40 w-full shadow-xl sm:w-[26rem]">
          <ConversacionPacking
            prefijo={prefijo} numero={numero} modeloActual={modeloActual}
            onIrAModelo={(m) => { onIrAModelo(m); if (window.innerWidth < 640) alternar(false) }}
            onVolver={() => alternar(false)} volver={{ icono: 'cerrar', texto: 'Cerrar chat' }}
          />
        </aside>
      )}
    </>
  )
}
