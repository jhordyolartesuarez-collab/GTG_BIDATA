import { useEffect, useEffectEvent } from 'react'
import { borrarRespuesta, leerLeido, leerRespuesta, type RespuestaGuardada } from '../utils/avisos'
import { cerrarAvisosDe } from '../utils/pushSuscripcion'

/** Une un chat con sus avisos del celular, al abrirlo y cada vez que se vuelve a la ventana: recupera una respuesta
 * escrita en el aviso que no salió, toma hasta dónde se marcó leído y, si el chat está a la vista, quita su aviso. */
export function useAvisosDelChat(chatId: string, { visible, ultimoId, alRecuperar, alLeer }: {
  visible: boolean
  ultimoId: number
  alRecuperar: (respuesta: RespuestaGuardada) => void
  alLeer?: (mensajeId: number) => void
}) {
  const recuperar = useEffectEvent(alRecuperar)
  const leer = useEffectEvent((id: number) => alLeer?.(id))
  useEffect(() => {
    let vigente = true
    let revisando = false
    const revisar = async () => {
      if (document.hidden || revisando) return
      revisando = true
      if (visible) await cerrarAvisosDe(chatId)
      const leido = await leerLeido(chatId)
      if (vigente && leido) leer(leido)
      const respuesta = await leerRespuesta(chatId)
      if (!vigente || !respuesta) return
      recuperar(respuesta)  // recién con el texto en la caja se borra del buzón: nunca se pierde
      await borrarRespuesta(chatId)
    }
    const alVolver = () => void revisar().catch(() => undefined).finally(() => { revisando = false })
    alVolver()
    document.addEventListener('visibilitychange', alVolver)
    return () => { vigente = false; document.removeEventListener('visibilitychange', alVolver) }
  }, [chatId, visible, ultimoId])
}
