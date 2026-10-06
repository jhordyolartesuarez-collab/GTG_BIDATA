// Tiempo real de los casos (Fase 4, docs/CASOS_FOTOS_FUENTES.md): UNA conexión
// Server-Sent Events por pantalla; el servidor empuja solo lo nuevo (sin
// sondeo). Este hook:
// - descarta un evento que ya llegó (por id) -- nunca se pinta dos veces;
// - deja que el navegador reconecte solo (manda `Last-Event-ID` y el
//   servidor sigue desde ahí); si la conexión queda CERRADA (p. ej. el
//   servidor respondió error), la reabre él con espera creciente (3 s -> 30 s)
//   desde el último id recibido;
// - reconecta en el acto al volver la red (`online`);
// - informa el estado para el aviso "Sin conexión en tiempo real".
import { useEffect, useRef, useState } from 'react'
import { streamUrl, type EventoCaso } from '../../api/casos'

export type EstadoConexion = 'conectando' | 'conectado' | 'reconectando' | 'sin-red'

interface Opciones {
  casoId?: number
  /** Último id que la pantalla ya tiene (del detalle recién cargado). */
  desde?: number
  /** Sin `enabled`, no abre nada (p. ej. hasta que cargue el detalle). */
  enabled?: boolean
  onEvento: (evento: EventoCaso) => void
  onPresencia?: (usuarios: string[]) => void
}

const ESPERA_INICIAL_MS = 3000
const ESPERA_MAXIMA_MS = 30000

export function useCasosEnVivo({ casoId, desde, enabled = true, onEvento, onPresencia }: Opciones): EstadoConexion {
  const [estado, setEstado] = useState<EstadoConexion>('conectando')
  const onEventoRef = useRef(onEvento)
  const onPresenciaRef = useRef(onPresencia)
  useEffect(() => {
    onEventoRef.current = onEvento
    onPresenciaRef.current = onPresencia
  }, [onEvento, onPresencia])

  useEffect(() => {
    if (!enabled || typeof EventSource === 'undefined') return
    let ultimo = desde ?? -1
    const vistos = new Set<number>()
    let fuente: EventSource | null = null
    let reintento: number | null = null
    let espera = ESPERA_INICIAL_MS
    let terminado = false

    const programar = (ms: number) => {
      if (reintento !== null) window.clearTimeout(reintento)
      reintento = window.setTimeout(() => {
        reintento = null
        abrir()
      }, ms)
    }

    function abrir() {
      if (terminado) return
      fuente?.close()
      fuente = new EventSource(streamUrl(casoId, ultimo >= 0 ? ultimo : undefined))
      fuente.onopen = () => {
        espera = ESPERA_INICIAL_MS
        setEstado('conectado')
      }
      fuente.addEventListener('caso', (e) => {
        const mensaje = e as MessageEvent<string>
        let evento: EventoCaso
        try {
          evento = JSON.parse(mensaje.data) as EventoCaso
        } catch {
          return
        }
        if (vistos.has(evento.id) || evento.id <= ultimo) return
        vistos.add(evento.id)
        ultimo = evento.id
        onEventoRef.current(evento)
      })
      fuente.addEventListener('presencia', (e) => {
        try {
          const datos = JSON.parse((e as MessageEvent<string>).data) as { usuarios: string[] }
          onPresenciaRef.current?.(datos.usuarios)
        } catch {
          // un aviso de presencia mal formado no importa
        }
      })
      fuente.onerror = () => {
        if (terminado || !fuente) return
        if (typeof navigator !== 'undefined' && navigator.onLine === false) setEstado('sin-red')
        else setEstado('reconectando')
        // CONNECTING: el navegador ya está reintentando solo (con Last-Event-ID).
        // CLOSED: no lo hará; se reabre desde acá con espera creciente.
        if (fuente.readyState === EventSource.CLOSED) {
          programar(espera)
          espera = Math.min(espera * 2, ESPERA_MAXIMA_MS)
        }
      }
    }

    const alVolverLaRed = () => {
      espera = ESPERA_INICIAL_MS
      setEstado('reconectando')
      programar(0)
    }
    const alPerderLaRed = () => setEstado('sin-red')

    window.addEventListener('online', alVolverLaRed)
    window.addEventListener('offline', alPerderLaRed)
    abrir()
    return () => {
      terminado = true
      window.removeEventListener('online', alVolverLaRed)
      window.removeEventListener('offline', alPerderLaRed)
      if (reintento !== null) window.clearTimeout(reintento)
      fuente?.close()
    }
    // `desde` solo importa al abrir: después manda el último id recibido.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [casoId, enabled])

  return estado
}

/** El aviso no aparece por un parpadeo de un segundo: solo si sigue sin
 * conexión pasado `msGracia`. */
export function useAvisoSinConexion(estado: EstadoConexion, msGracia = 4000): boolean {
  const [mostrar, setMostrar] = useState(false)
  useEffect(() => {
    if (estado === 'conectado' || estado === 'conectando') {
      const t = window.setTimeout(() => setMostrar(false), 0)
      return () => window.clearTimeout(t)
    }
    const t = window.setTimeout(() => setMostrar(true), estado === 'sin-red' ? 0 : msGracia)
    return () => window.clearTimeout(t)
  }, [estado, msGracia])
  return mostrar
}

/** Al volver a conectar se recarga lo de la pantalla: cubre lo que pudo pasar
 * en el hueco (p. ej. el corte de cada 5 minutos del servidor antes de haber
 * recibido ningún evento, sin `Last-Event-ID` desde donde seguir). */
export function useRecargarAlReconectar(estado: EstadoConexion, recargar: () => void): void {
  const previo = useRef<EstadoConexion>('conectando')
  useEffect(() => {
    if (estado === 'conectado' && (previo.current === 'reconectando' || previo.current === 'sin-red')) recargar()
    previo.current = estado
  }, [estado, recargar])
}
