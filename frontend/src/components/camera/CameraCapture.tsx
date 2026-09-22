// Cámara integrada a pantalla completa, estilo WhatsApp: cada toque del
// obturador captura al instante (sin el diálogo "aceptar/rechazar" de la
// cámara nativa del sistema, que es lo que dispara `<input capture>`).
// Reutilizable a propósito -- Fase 2 (escáner en vivo) monta su
// procesamiento sobre el mismo <video>, no reimplementa esto.
import { useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'

export interface GrupoCamara<T extends string> {
  valor: T
  etiqueta: string
}

interface CapturaCamara<T extends string> {
  id: string
  file: File
  url: string
  grupo: T
}

interface CameraCaptureProps<T extends string> {
  /** Chips de grupo arriba de la cámara -- cambian el grupo de las fotos
   * SIGUIENTES, nunca de las ya tomadas (esas se reasignan en la bandeja). */
  grupos: GrupoCamara<T>[]
  grupoInicial: T
  onListo: (fotos: { file: File; grupo: T }[]) => void
  onCerrar: () => void
  /** `getUserMedia` no existe o el permiso se negó -- el padre decide el
   * fallback (hoy: el `<input capture>` de siempre), este componente no
   * intenta manejarlo solo. */
  onNoSoportado: () => void
}

const nuevoId = () => Math.random().toString(36).slice(2)

export function CameraCapture<T extends string>({
  grupos, grupoInicial, onListo, onCerrar, onNoSoportado,
}: CameraCaptureProps<T>) {
  const containerRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const [grupoActivo, setGrupoActivo] = useState<T>(grupoInicial)
  const [capturas, setCapturas] = useState<CapturaCamara<T>[]>([])
  const [destello, setDestello] = useState(false)

  useFocusTrap(containerRef, onCerrar)

  useEffect(() => {
    let cancelado = false
    async function abrir() {
      if (!navigator.mediaDevices?.getUserMedia) {
        onNoSoportado()
        return
      }
      try {
        // Sin restricciones, getUserMedia suele entregar 640x480 -- ideal
        // alto para que una página de manual salga legible. El servidor ya
        // reduce a 2000px, así que no hace falta reducir en el cliente.
        const stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'environment', width: { ideal: 3840 }, height: { ideal: 2160 } },
          audio: false,
        })
        if (cancelado) {
          stream.getTracks().forEach((t) => t.stop())
          return
        }
        streamRef.current = stream
        if (videoRef.current) {
          videoRef.current.srcObject = stream
          videoRef.current.play().catch(() => undefined)
        }
      } catch {
        if (!cancelado) onNoSoportado()
      }
    }
    abrir()
    return () => {
      cancelado = true
      streamRef.current?.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const disparar = () => {
    const video = videoRef.current
    if (!video || video.videoWidth === 0) return
    const canvas = document.createElement('canvas')
    // Tamaño REAL del video, nunca el tamaño en pantalla (`object-cover`
    // puede mostrarlo recortado/escalado sin que eso afecte la resolución).
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height)
    canvas.toBlob((blob) => {
      if (!blob) return
      const file = new File([blob], `foto-${Date.now()}.jpg`, { type: 'image/jpeg' })
      setCapturas((prev) => [...prev, { id: nuevoId(), file, url: URL.createObjectURL(file), grupo: grupoActivo }])
    }, 'image/jpeg', 0.9)
    navigator.vibrate?.(30)
    setDestello(true)
    setTimeout(() => setDestello(false), 120)
  }

  const quitarCaptura = (id: string) => {
    setCapturas((prev) => {
      const item = prev.find((c) => c.id === id)
      if (item) URL.revokeObjectURL(item.url)
      return prev.filter((c) => c.id !== id)
    })
  }

  const cerrar = () => {
    capturas.forEach((c) => URL.revokeObjectURL(c.url))
    onCerrar()
  }

  const listo = () => {
    onListo(capturas.map((c) => ({ file: c.file, grupo: c.grupo })))
    capturas.forEach((c) => URL.revokeObjectURL(c.url))
  }

  return (
    <div ref={containerRef} role="dialog" aria-modal="true" aria-label="Cámara" className="fixed inset-0 z-50 flex flex-col bg-black">
      <div className="flex items-center justify-between gap-2 p-3">
        <div className="flex flex-wrap gap-2">
          {grupos.map((g) => (
            <button
              key={g.valor} type="button"
              className={`btn-secondary ${g.valor === grupoActivo ? 'bg-[var(--color-info-bg)]' : ''}`}
              onClick={() => setGrupoActivo(g.valor)}
            >
              {g.etiqueta}
            </button>
          ))}
        </div>
        <button type="button" className="btn-secondary" onClick={cerrar} aria-label="Cerrar cámara">✕</button>
      </div>

      <div className="relative flex-1 overflow-hidden">
        {/* iOS: sin playsInline+muted+autoPlay, Safari abre el reproductor a
         * pantalla completa o directamente no arranca la vista previa. */}
        <video ref={videoRef} playsInline muted autoPlay className="h-full w-full object-cover" />
        {destello && <div className="absolute inset-0 bg-white" aria-hidden="true" />}
      </div>

      <div className="flex flex-col gap-2 p-3">
        {capturas.length > 0 && (
          <div className="flex gap-2 overflow-x-auto">
            {capturas.map((c) => (
              <button
                key={c.id} type="button" onClick={() => quitarCaptura(c.id)}
                className="shrink-0" aria-label="Quitar foto"
              >
                <img src={c.url} alt="" className="h-14 w-14 rounded object-cover" />
              </button>
            ))}
          </div>
        )}
        <div className="flex items-center justify-center gap-4">
          <button
            type="button" onClick={disparar} aria-label="Tomar foto"
            className="h-16 w-16 rounded-full border-4 border-white bg-white/20"
          />
          <button type="button" className="btn-secondary" disabled={capturas.length === 0} onClick={listo}>
            Listo ({capturas.length})
          </button>
        </div>
      </div>
    </div>
  )
}
