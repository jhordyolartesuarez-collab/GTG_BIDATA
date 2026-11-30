import { useEffect, useRef, useState } from 'react'

/** Fase 7E (docs/MASCOTA.md): dictar con el reconocimiento de voz del propio navegador (Chrome, Edge, Android,
 * Safari). Chrome lo resuelve en los servidores de Google, igual que el dictado del teclado del celular. Sin soporte
 * (Firefox), el botón no aparece. Una frase por toque: al terminar de hablar se envía sola. */
interface Reconocedor {
  lang: string
  interimResults: boolean
  onresult: ((e: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}
type ClaseReconocedor = new () => Reconocedor

const SIN_PERMISO = 'El navegador no tiene permiso para usar el micrófono.'
const ERRORES: Record<string, string> = {
  'not-allowed': SIN_PERMISO,
  'service-not-allowed': SIN_PERMISO,
  'no-speech': 'No te escuché; vuelve a intentarlo.',
  'audio-capture': 'No encontré un micrófono.',
  network: 'El dictado necesita internet.',
}

const claseReconocedor = () => {
  const w = window as unknown as Record<string, ClaseReconocedor | undefined>
  return w.SpeechRecognition ?? w.webkitSpeechRecognition
}

export function Microfono({ disabled, onParcial, onFinal, onError }: {
  disabled: boolean
  onParcial: (texto: string) => void
  onFinal: (texto: string) => void
  onError: (mensaje: string) => void
}) {
  const [Clase] = useState(claseReconocedor)
  const [oyendo, setOyendo] = useState(false)
  const rec = useRef<Reconocedor | null>(null)
  const manos = useRef({ onParcial, onFinal, onError }) // el reconocedor vive más que un render
  useEffect(() => { manos.current = { onParcial, onFinal, onError } })
  useEffect(() => () => rec.current?.abort(), [])
  if (!Clase) return null

  function alternar() {
    if (rec.current) return rec.current.stop()
    const r = new Clase!()
    r.lang = navigator.language?.startsWith('es') ? navigator.language : 'es'
    r.interimResults = true
    r.onresult = (e) => {
      const partes = Array.from(e.results)
      const texto = partes.map((p) => p[0].transcript).join('').trim()
      if (partes.every((p) => p.isFinal)) manos.current.onFinal(texto)
      else manos.current.onParcial(texto)
    }
    r.onerror = (e) => { if (e.error !== 'aborted') manos.current.onError(ERRORES[e.error] ?? `No se pudo dictar (${e.error}).`) }
    r.onend = () => { rec.current = null; setOyendo(false) }
    try {
      r.start()
      rec.current = r
      setOyendo(true)
    } catch {
      manos.current.onError('No se pudo encender el micrófono.')
    }
  }

  return (
    <button type="button" className="btn-secondary" aria-pressed={oyendo} disabled={disabled && !oyendo} onClick={alternar}
      aria-label={oyendo ? 'Dejar de escuchar' : 'Dictar por voz'} title={oyendo ? 'Escuchando… toca para parar' : 'Dictar por voz'}>
      {oyendo ? '⏹ Escucho' : '🎤 Hablar'}
    </button>
  )
}
