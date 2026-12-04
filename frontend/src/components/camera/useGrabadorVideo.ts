// Grabadora de video DENTRO del sistema (MediaRecorder sobre el mismo flujo de la
// cámara de la app) -- nunca la cámara nativa del teléfono (`<input capture>`), que saca
// al usuario de la aplicación. El archivo sale tal cual lo arma el navegador: MP4 donde
// se pueda (se ve en todos los celulares), si no WebM; el servidor lo reconoce por sus
// primeros bytes, no por lo que diga el cliente.
import { useCallback, useEffect, useRef, useState } from 'react'

// Sin tope de tiempo (pedido del usuario, 2026-10-16): a ~2,5 Mbps una hora son ~1,1 GB y el servidor
// admite hasta 2 GB por video.
// 2026-11-07: 2,5 -> 1,5 Mbps: el video pesa 40 % menos y sube y se ve antes por los datos del
// celular; para mostrar un ruido o una pieza sigue alcanzando. Subirlo si se necesita más detalle.
const BITS_POR_SEGUNDO = 1_500_000

/** Los formatos que se prefieren, en orden: MP4 primero porque se reproduce en todo. */
const FORMATOS = [
  'video/mp4;codecs=avc1.42E01E,mp4a.40.2',
  'video/mp4',
  'video/webm;codecs=vp9,opus',
  'video/webm;codecs=vp8,opus',
  'video/webm',
]

/** El primer formato que este navegador sabe grabar, o `undefined` (que el navegador elija). */
export function elegirFormato(): string | undefined {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') return undefined
  return FORMATOS.find((f) => MediaRecorder.isTypeSupported(f))
}

export const grabacionSoportada = (): boolean => typeof MediaRecorder !== 'undefined'

export interface VideoGrabado {
  blob: Blob
  segundos: number
  /** El micrófono no se pudo usar: el video no tiene sonido. */
  sinAudio: boolean
}

export function useGrabadorVideo(obtenerFlujo: () => MediaStream | null) {
  const [grabando, setGrabando] = useState(false)
  const [segundos, setSegundos] = useState(0)
  const [sinAudio, setSinAudio] = useState(false)
  const grabadora = useRef<MediaRecorder | null>(null)
  const trozos = useRef<Blob[]>([])
  const audioRef = useRef<MediaStream | null>(null)
  const reloj = useRef<number | null>(null)
  const inicio = useRef(0)
  const alTerminar = useRef<((v: VideoGrabado | null) => void) | null>(null)

  const liberar = useCallback(() => {
    if (reloj.current !== null) window.clearInterval(reloj.current)
    reloj.current = null
    audioRef.current?.getTracks().forEach((t) => t.stop())
    audioRef.current = null
  }, [])

  const detener = useCallback((): Promise<VideoGrabado | null> => {
    const g = grabadora.current
    if (!g || g.state === 'inactive') return Promise.resolve(null)
    return new Promise((resolve) => {
      alTerminar.current = resolve
      g.stop()
    })
  }, [])

  const iniciar = useCallback(async (): Promise<boolean> => {
    const flujo = obtenerFlujo()
    if (!flujo || !grabacionSoportada() || grabadora.current?.state === 'recording') return false
    // El sonido se pide recién al grabar el primer video: una foto no necesita el micrófono.
    let pistas: MediaStreamTrack[] = flujo.getVideoTracks()
    let sinMic = false
    try {
      // Sin los filtros de voz del navegador (2026-12-04): la supresión de ruido apagaba el fondo entre
      // palabras (~50 dB, hasta 240 ms medidos) y se oía entrecortado; además borraba el ruido del producto,
      // que es justo lo que el video tiene que mostrar.
      const mic = await navigator.mediaDevices.getUserMedia({
        audio: { noiseSuppression: false, echoCancellation: false, autoGainControl: false },
      })
      audioRef.current = mic
      const sonido = mic.getAudioTracks()
      pistas = [...pistas, ...sonido]
      sinMic = sonido.length === 0
    } catch {
      sinMic = true
    }
    setSinAudio(sinMic)
    try {
      const formato = elegirFormato()
      const g = new MediaRecorder(new MediaStream(pistas), { ...(formato ? { mimeType: formato } : {}), videoBitsPerSecond: BITS_POR_SEGUNDO })
      trozos.current = []
      g.ondataavailable = (e) => { if (e.data.size > 0) trozos.current.push(e.data) }
      g.onstop = () => {
        const duracion = Math.max(1, Math.round((Date.now() - inicio.current) / 1000))
        const blob = new Blob(trozos.current, { type: g.mimeType || formato || 'video/webm' })
        trozos.current = []
        liberar()
        setGrabando(false)
        const resolver = alTerminar.current
        alTerminar.current = null
        resolver?.(blob.size > 0 ? { blob, segundos: duracion, sinAudio: sinMic } : null)
      }
      grabadora.current = g
      inicio.current = Date.now()
      setSegundos(0)
      g.start(1000) // trozos de 1 s: no se acumula todo en un solo bloque al final
      setGrabando(true)
      reloj.current = window.setInterval(() => setSegundos(Math.round((Date.now() - inicio.current) / 1000)), 500)
      return true
    } catch {
      liberar()
      return false
    }
  }, [liberar, obtenerFlujo])

  // Al cerrar la cámara con una grabación en curso se descarta (nunca queda grabando a escondidas).
  useEffect(() => () => {
    alTerminar.current = null
    const g = grabadora.current
    if (g && g.state !== 'inactive') {
      g.onstop = null
      g.stop()
    }
    liberar()
  }, [liberar])

  return { soportada: grabacionSoportada(), grabando, segundos, sinAudio, iniciar, detener }
}
