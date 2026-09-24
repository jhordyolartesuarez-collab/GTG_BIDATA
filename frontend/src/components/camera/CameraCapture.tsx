// Cámara integrada a pantalla completa, estilo WhatsApp: cada toque del
// obturador captura al instante (sin el diálogo "aceptar/rechazar" de la
// cámara nativa del sistema, que es lo que dispara `<input capture>`).
// Reutilizable a propósito.
//
// Fase 2 (escáner en vivo, docs/CAPTURA_FUENTES_EQUIPO.md): cuando el grupo
// activo está en `escaneable`, detecta el contorno del documento sobre un
// frame reducido (~8fps) y dibuja el cuadrilátero encima del video. Al
// disparar, si hay un cuadrilátero reciente, ADEMÁS de la foto plana de
// siempre se genera una versión con perspectiva corregida (`corregida`) --
// nunca bloquea ni reemplaza la foto plana, que sigue siendo la que se ve en
// la tira de miniaturas.
//
// Fase 4 (2026-09-22): cada disparo se entrega al padre EN EL MOMENTO
// (`onCaptura`), ya no se retiene hasta un "Listo" final -- si el usuario
// saca 20 páginas y la pestaña se cierra o el celular se queda sin batería
// antes de tocar "Listo", ya no se pierde nada (todo lo disparado ya está en
// la cola de subida del padre). La `corregida` puede llegar un poco después
// (el cálculo de perspectiva es async) via `onCorregida`. Sin nada que
// "confirmar", ya no hay "quitar" acá -- borrar una foto ya subida se hace
// en la sección de lo subido, con el índice real del servidor.
//
// Fase 5 (2026-09-22): TODO lo que toca OpenCV.js corre en scannerWorker.ts
// (Web Worker de módulo, ver ese archivo para el motivo -- dos bugs reales
// del escáner que nunca se había probado en un navegador real: `cargarCv`
// llamaba mal el export, y el runtime de embind necesita `eval()`, que la
// CSP de la app bloquea a propósito fuera de ese worker). Este componente ya
// no importa nada de `cv` -- le manda `ImageData` al worker por
// `postMessage` (con transfer del buffer) y recibe el resultado por mensaje.
import { useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { useMediaQuery } from '../../hooks/useMediaQuery'
import { useVentanaApaisadaBaja } from '../technical-sheet/useVentanaApaisadaBaja'
import { escalarPuntosDeteccion, type Punto } from './documentScanner'
import {
  obtenerEstadoWorkerEscaner, obtenerWorkerEscaner, suscribirseEstadoWorkerEscaner,
} from './scannerWorkerSingleton'

// Tipos del protocolo del worker, duplicados a propósito (no importados de
// scannerWorker.ts): ese archivo vive en su propio tsconfig (lib WebWorker,
// sin DOM, ver tsconfig.scannerworker.json) -- importar sus tipos acá
// mezclaría los dos proyectos de TypeScript por una duplicación de unas
// pocas líneas que no vale la pena evitar.
type MensajeWorkerSaliente =
  | { tipo: 'listo'; tieneMat: boolean }
  | { tipo: 'error-carga' }
  | { tipo: 'contorno'; puntos: Punto[] | null }
  | { tipo: 'corregida'; id: string; imageData: ImageData }
  | { tipo: 'error'; id: string }

export interface GrupoCamara<T extends string> {
  valor: T
  etiqueta: string
}

type EstadoToma = 'pendiente' | 'subiendo' | 'error'

interface Toma {
  id: string
  url: string
}

interface CameraCaptureProps<T extends string> {
  /** Chips de grupo arriba de la cámara -- cambian el grupo de las fotos
   * SIGUIENTES, nunca de las ya tomadas. */
  grupos: GrupoCamara<T>[]
  grupoInicial: T
  /** Grupos con escáner en vivo activo (fase 2). Vacío u omitido: cámara
   * plana de siempre, OpenCV.js nunca se descarga. */
  escaneable?: T[]
  /** Cada disparo, apenas se genera el archivo -- el padre lo encola para
   * subir de inmediato (misma cola que la galería). `esperaCorregida`: hubo
   * un cuadrilátero vigente al disparar, así que una `onCorregida` para
   * este mismo `id` viene en camino (la cola espera un poco antes de subir
   * este item en particular; los demás no esperan nada). */
  onCaptura: (foto: { id: string; file: File; grupo: T; esperaCorregida: boolean }) => void
  /** La versión con perspectiva corregida de un disparo ya entregado por
   * `onCaptura` -- llega unos milisegundos después (el cálculo es async). */
  onCorregida: (id: string, corregida: File) => void
  /** Estado de subida de cada `id` ya entregado (dueño: el padre, misma
   * cola). Un id ausente se pinta como ya resuelto (subido con éxito). */
  estadoPorId: Record<string, EstadoToma>
  /** Ya no recibe nada -- solo cierra la cámara (nada que "confirmar", todo
   * lo disparado ya se entregó por `onCaptura`). */
  onCerrar: () => void
  /** `getUserMedia` no existe o el permiso se negó -- el padre decide el
   * fallback (hoy: el `<input capture>` de siempre), este componente no
   * intenta manejarlo solo. */
  onNoSoportado: () => void
}

const nuevoId = () => Math.random().toString(36).slice(2)
//: ~8fps -- suficiente para que el cuadrilátero se sienta "en vivo" sin
//: recalentar el teléfono con Canny+findContours en cada frame real (30-60fps).
const INTERVALO_DETECCION_MS = 125
//: Un cuadrilátero detectado hace más de esto se considera obsoleto (el
//: usuario movió la cámara) -- ni se dibuja ni se usa para corregir.
const QUAD_VIGENCIA_MS = 400

export function CameraCapture<T extends string>({
  grupos, grupoInicial, escaneable = [], onCaptura, onCorregida, estadoPorId, onCerrar, onNoSoportado,
}: CameraCaptureProps<T>) {
  const containerRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const overlayRef = useRef<HTMLCanvasElement>(null)
  const deteccionCanvasRef = useRef<HTMLCanvasElement | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const workerRef = useRef<Worker | null>(null)
  // Evita mandar una detección nueva mientras la anterior no volvió -- el
  // worker procesa de a una, así que apilar ticks solo generaría cola.
  const detectandoRef = useRef(false)
  // Tamaño del frame reducido de la ÚLTIMA detección mandada -- para escalar
  // los puntos que devuelve el worker a coordenadas reales del video (fijo
  // en la práctica una vez abierta la cámara, pero se recalcula por tick).
  const detTamRef = useRef({ ancho: 320, alto: 0 })
  // Una corrección de perspectiva pendiente por foto (`id`) -- el worker
  // procesa los mensajes en orden pero varias pueden estar en vuelo si el
  // usuario dispara rápido.
  const correccionesPendientesRef = useRef(new Map<string, { resolve: (img: ImageData) => void; reject: () => void }>())
  const quadRef = useRef<{ puntos: Punto[]; ts: number } | null>(null)
  const intervaloRef = useRef<number | null>(null)
  const [grupoActivo, setGrupoActivo] = useState<T>(grupoInicial)
  // Solo para pintar la tira -- la subida en sí la maneja el padre (`estadoPorId`).
  const [tomas, setTomas] = useState<Toma[]>([])
  const [destello, setDestello] = useState(false)
  const [cvListo, setCvListo] = useState(() => obtenerEstadoWorkerEscaner() === 'listo')
  const [cvError, setCvError] = useState(() => obtenerEstadoWorkerEscaner() === 'error')
  // Fase 6: apagar el escáner a mano (batería/CPU, o cuando el cuadrilátero
  // molesta más de lo que ayuda) sin tener que cambiar de grupo.
  const [escanerActivado, setEscanerActivado] = useState(true)
  // Fase 6: estado visible del último tick de detección -- antes solo se
  // veía el cuadrilátero (o nada) sobre el video, sin ningún texto.
  const [detectado, setDetectado] = useState(false)
  const apaisadaBaja = useVentanaApaisadaBaja()
  const escaneando = escaneable.includes(grupoActivo) && escanerActivado
  // Tanda C (2026-09-24, reporte de Jhordy: "el modo horizontal sigue sin
  // ser estricto"): toda foto de fuente tiene que salir más ancha que alta,
  // sin importar cómo sostengan el celular. `fallback: true` -- sin
  // `matchMedia` (jsdom en pruebas) nunca debe bloquear el disparador por
  // defecto, igual que el resto de esta pantalla se comportaba antes.
  const esLandscape = useMediaQuery('(orientation: landscape)', true)

  useFocusTrap(containerRef, onCerrar)

  // (a) Intento de bloqueo real de orientación -- funciona en Android
  // Chrome (requiere pantalla completa primero); en iOS Safari no existe
  // `screen.orientation.lock`, así que falla en silencio y queda solo el
  // aviso (b) + la garantía final sobre el dato (c, ver `disparar`).
  useEffect(() => {
    const contenedor = containerRef.current
    let bloqueado = false
    async function bloquearHorizontal() {
      try {
        if (contenedor && document.fullscreenElement !== contenedor) {
          await contenedor.requestFullscreen?.()
        }
        const orientation = screen.orientation as ScreenOrientation & { lock?: (o: string) => Promise<void> }
        await orientation.lock?.('landscape')
        bloqueado = true
      } catch {
        // iOS, o el usuario negó pantalla completa -- sin bloqueo real, se
        // depende del aviso (b) y de la garantía (c).
      }
    }
    void bloquearHorizontal()
    return () => {
      if (bloqueado) {
        try {
          const orientation = screen.orientation as ScreenOrientation & { unlock?: () => void }
          orientation.unlock?.()
        } catch {
          // nada que hacer si el navegador ya perdió el permiso/foco
        }
      }
      if (document.fullscreenElement === contenedor) {
        document.exitFullscreen?.().catch(() => undefined)
      }
    }
  }, [])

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

  const dibujarOverlay = () => {
    const overlay = overlayRef.current
    const video = videoRef.current
    if (!overlay || !video || video.videoWidth === 0) return
    if (overlay.width !== video.videoWidth) overlay.width = video.videoWidth
    if (overlay.height !== video.videoHeight) overlay.height = video.videoHeight
    const ctx = overlay.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, overlay.width, overlay.height)
    const q = quadRef.current
    if (!q || Date.now() - q.ts > QUAD_VIGENCIA_MS) return
    ctx.strokeStyle = '#22c55e'
    ctx.lineWidth = Math.max(3, overlay.width * 0.006)
    ctx.beginPath()
    q.puntos.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)))
    ctx.closePath()
    ctx.stroke()
  }

  // Fase 6: el Worker es un singleton de módulo (ver scannerWorkerSingleton.ts
  // -- medido: 3.4s de carga+compilación de OpenCV.js, no se paga de nuevo en
  // cada apertura de cámara). Acá solo se toma la referencia y se agrega UN
  // listener de mensajes propio de ESTA apertura (nunca `worker.onmessage =`,
  // que pisaría el de cualquier otra apertura) -- se quita al cerrar. El
  // estado de carga se sigue por separado (`obtenerEstadoWorkerEscaner`),
  // porque el worker puede haber terminado de cargar ANTES de esta apertura.
  useEffect(() => {
    if (escaneable.length === 0) return
    const worker = obtenerWorkerEscaner()
    workerRef.current = worker
    const handler = (e: MessageEvent<MensajeWorkerSaliente>) => {
      const msg = e.data
      if (msg.tipo === 'contorno') {
        detectandoRef.current = false
        const video = videoRef.current
        const { ancho, alto } = detTamRef.current
        setDetectado(Boolean(msg.puntos))
        quadRef.current = video && msg.puntos
          ? {
              puntos: escalarPuntosDeteccion(
                msg.puntos,
                { ancho, alto },
                { ancho: video.videoWidth, alto: video.videoHeight },
              ),
              ts: Date.now(),
            }
          : null
        dibujarOverlay()
        return
      }
      if (msg.tipo === 'corregida') {
        correccionesPendientesRef.current.get(msg.id)?.resolve(msg.imageData)
        correccionesPendientesRef.current.delete(msg.id)
        return
      }
      if (msg.tipo === 'error') {
        correccionesPendientesRef.current.get(msg.id)?.reject()
        correccionesPendientesRef.current.delete(msg.id)
      }
    }
    worker.addEventListener('message', handler)
    const desuscribirEstado = suscribirseEstadoWorkerEscaner((nuevoEstado) => {
      setCvListo(nuevoEstado === 'listo')
      setCvError(nuevoEstado === 'error')
    })
    return () => {
      worker.removeEventListener('message', handler)
      desuscribirEstado()
      workerRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const detectarTick = () => {
    const video = videoRef.current
    const worker = workerRef.current
    if (!video || !worker || video.videoWidth === 0 || detectandoRef.current) return
    if (!deteccionCanvasRef.current) deteccionCanvasRef.current = document.createElement('canvas')
    const detCanvas = deteccionCanvasRef.current
    const anchoDet = 320
    const altoDet = Math.round((video.videoHeight / video.videoWidth) * anchoDet)
    detCanvas.width = anchoDet
    detCanvas.height = altoDet
    const ctx = detCanvas.getContext('2d')
    ctx?.drawImage(video, 0, 0, anchoDet, altoDet)
    const imageData = ctx?.getImageData(0, 0, anchoDet, altoDet)
    if (!imageData) return

    detTamRef.current = { ancho: anchoDet, alto: altoDet }
    detectandoRef.current = true
    worker.postMessage({ tipo: 'detectar', imageData }, [imageData.data.buffer])
  }

  // Arranca/para el bucle de detección: solo con el chip escaneable activo,
  // OpenCV ya listo, la pestaña visible -- nunca sigue corriendo en
  // Producto, con la cámara cerrada, ni en segundo plano.
  useEffect(() => {
    const detener = () => {
      if (intervaloRef.current !== null) {
        window.clearInterval(intervaloRef.current)
        intervaloRef.current = null
      }
      quadRef.current = null
      setDetectado(false)
      dibujarOverlay()
    }
    if (!escaneando || !cvListo) {
      detener()
      return
    }
    intervaloRef.current = window.setInterval(detectarTick, INTERVALO_DETECCION_MS)
    const onVisibilidad = () => {
      if (document.hidden) detener()
      else if (intervaloRef.current === null) intervaloRef.current = window.setInterval(detectarTick, INTERVALO_DETECCION_MS)
    }
    document.addEventListener('visibilitychange', onVisibilidad)
    return () => {
      document.removeEventListener('visibilitychange', onVisibilidad)
      detener()
    }
  }, [escaneando, cvListo])

  const disparar = () => {
    const video = videoRef.current
    // (b) el botón ya queda disabled sin `esLandscape`, pero se repite acá
    // por si algo más lo dispara (p. ej. una tecla) -- nunca depender solo
    // del atributo `disabled` del DOM.
    if (!video || video.videoWidth === 0 || !esLandscape) return
    const id = nuevoId()
    const canvas = document.createElement('canvas')
    // Tamaño REAL del video, nunca el tamaño en pantalla (`object-cover`
    // puede mostrarlo recortado/escalado sin que eso afecte la resolución).
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    const ctx = canvas.getContext('2d')
    ctx?.drawImage(video, 0, 0, canvas.width, canvas.height)

    // (c) Garantía final sobre el dato: pase lo que pase con (a)/(b), ningún
    // archivo se guarda más alto que ancho. `canvasSalida` es un canvas
    // NUEVO y rotado solo para la foto PLANA que se entrega por
    // `onCaptura` -- el `canvas`/`ctx` original sigue intacto para la
    // corrección de perspectiva de abajo, porque el cuadrilátero detectado
    // (`q.puntos`) está en las coordenadas del video SIN rotar.
    const vertical = canvas.height > canvas.width
    const canvasSalida = vertical ? document.createElement('canvas') : canvas
    if (vertical) {
      canvasSalida.width = canvas.height
      canvasSalida.height = canvas.width
      const ctxSalida = canvasSalida.getContext('2d')
      ctxSalida?.translate(canvasSalida.width / 2, canvasSalida.height / 2)
      ctxSalida?.rotate(Math.PI / 2)
      ctxSalida?.drawImage(canvas, -canvas.width / 2, -canvas.height / 2)
    }

    const q = quadRef.current
    const worker = workerRef.current
    const conCorreccion = Boolean(escaneando && worker && cvListo && q && Date.now() - q.ts <= QUAD_VIGENCIA_MS)

    canvasSalida.toBlob((blob) => {
      if (!blob) return
      const file = new File([blob], `foto-${Date.now()}.jpg`, { type: 'image/jpeg' })
      setTomas((prev) => [...prev, { id, url: URL.createObjectURL(file) }])
      onCaptura({ id, file, grupo: grupoActivo, esperaCorregida: conCorreccion })

      if (!conCorreccion || !worker || !q || !ctx) return
      // La corrección corre en el worker (fase 5) -- se le manda la imagen a
      // resolución completa + las esquinas, y se espera SU respuesta para
      // este `id` en particular (nunca bloquea el resto de la cámara).
      // SIEMPRE sobre `ctx`/`canvas` ORIGINAL, nunca `canvasSalida` (ver
      // comentario de arriba).
      const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height)
      new Promise<ImageData>((resolve, reject) => {
        correccionesPendientesRef.current.set(id, { resolve, reject })
        worker.postMessage({ tipo: 'corregir', id, imageData, esquinas: q.puntos }, [imageData.data.buffer])
      })
        .then((corregidaData) => {
          const corrCanvas = document.createElement('canvas')
          corrCanvas.width = corregidaData.width
          corrCanvas.height = corregidaData.height
          corrCanvas.getContext('2d')?.putImageData(corregidaData, 0, 0)
          corrCanvas.toBlob((corregidoBlob) => {
            if (!corregidoBlob) return
            const corregida = new File([corregidoBlob], `foto-${Date.now()}-corregida.jpg`, { type: 'image/jpeg' })
            onCorregida(id, corregida)
          }, 'image/jpeg', 0.9)
        })
        .catch(() => {
          // La corrección falló -- la foto plana ya se entregó arriba, nunca bloquea.
        })
    }, 'image/jpeg', 0.9)
    navigator.vibrate?.(30)
    setDestello(true)
    setTimeout(() => setDestello(false), 120)
  }

  const cerrar = () => {
    tomas.forEach((t) => URL.revokeObjectURL(t.url))
    onCerrar()
  }

  const barraSuperior = (
    <div className="flex flex-wrap items-center justify-between gap-2 p-3">
      <div className="flex flex-wrap items-center gap-2">
        {grupos.map((g) => (
          <button
            key={g.valor} type="button"
            className={`btn-secondary ${g.valor === grupoActivo ? 'bg-[var(--color-info-bg)]' : ''}`}
            onClick={() => setGrupoActivo(g.valor)}
          >
            {g.etiqueta}
          </button>
        ))}
        {/* Fase 6: apagar el escáner a mano sin cambiar de grupo -- útil
         * cuando el cuadrilátero se equivoca seguido o solo se quiere ir
         * rápido con fotos planas. */}
        {escaneable.length > 0 && (
          <button
            type="button"
            className={`btn-secondary ${escanerActivado ? 'bg-[var(--color-info-bg)]' : ''}`}
            onClick={() => setEscanerActivado((v) => !v)}
            aria-pressed={escanerActivado}
          >
            Escáner {escanerActivado ? 'ON' : 'OFF'}
          </button>
        )}
      </div>
      <button type="button" className="btn-secondary" onClick={cerrar} aria-label="Cerrar cámara">✕</button>
    </div>
  )

  const estadoEscaner = escaneando && (
    <div className="px-3 pb-1" role="status">
      {!cvListo && !cvError && <span className="text-xs text-white/70">Cargando escáner…</span>}
      {cvError && (
        <span className="text-xs text-[var(--color-warning)]">
          No se pudo cargar el escáner -- podés seguir fotografiando sin corrección automática.
        </span>
      )}
      {cvListo && !cvError && (
        <span className={`text-xs ${detectado ? 'text-[var(--color-success)]' : 'text-white/70'}`}>
          {detectado ? 'Documento detectado' : 'Buscando documento…'}
        </span>
      )}
    </div>
  )

  const zonaVideo = (
    <div className="relative flex-1 overflow-hidden">
      {/* iOS: sin playsInline+muted+autoPlay, Safari abre el reproductor a
       * pantalla completa o directamente no arranca la vista previa. */}
      <video ref={videoRef} playsInline muted autoPlay className="h-full w-full object-cover" />
      <canvas ref={overlayRef} className="pointer-events-none absolute inset-0 h-full w-full object-cover" aria-hidden="true" />
      {destello && <div className="absolute inset-0 bg-white" aria-hidden="true" />}
      {/* (b) Tanda C: sin el bloqueo real de orientación (a) -- p. ej. iOS,
       * o el usuario lo rechazó -- este aviso es la única señal de que el
       * disparador está apagado. */}
      {!esLandscape && (
        <div
          role="status"
          className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/80 p-4 text-center text-white"
        >
          <span className="text-3xl" aria-hidden="true">↻</span>
          <p className="font-medium">Gira el celular a modo horizontal</p>
          <p className="text-sm text-white/70">Si la pantalla no gira, desactiva el bloqueo de rotación del celular.</p>
        </div>
      )}
    </div>
  )

  // Ya no hay "quitar" -- cada toma ya se entregó a la cola de subida del
  // padre apenas se disparó. Esta tira es solo el estado de esa subida (un
  // id ausente en `estadoPorId` ya se subió con éxito).
  const tiraTomas = tomas.length > 0 && (
    <div className="flex gap-2 overflow-x-auto p-3 pt-0">
      {tomas.map((t) => {
        const estado = estadoPorId[t.id]
        return (
          <div key={t.id} className="relative shrink-0">
            <img src={t.url} alt="" className="h-14 w-14 rounded object-cover" />
            {estado === 'error' && (
              <span className="absolute -right-1 -top-1 flex h-5 w-5 items-center justify-center rounded-full bg-[var(--color-danger)] text-xs text-white" aria-label="Error al subir">!</span>
            )}
            {(estado === 'pendiente' || estado === 'subiendo') && (
              <span className="absolute inset-0 flex items-center justify-center rounded bg-black/40 text-xs text-white" aria-label="Subiendo">…</span>
            )}
          </div>
        )
      })}
    </div>
  )

  const controles = (
    <div className="flex items-center justify-center gap-4 p-3">
      <button
        type="button" onClick={disparar} aria-label="Tomar foto" disabled={!esLandscape}
        className="h-16 w-16 shrink-0 rounded-full border-4 border-white bg-white/20 disabled:opacity-40"
      />
      <button type="button" className="btn-secondary" onClick={cerrar}>Listo</button>
    </div>
  )

  // Fase 6: en horizontal (celular apaisado o ventana de escritorio poco
  // alta, ver useVentanaApaisadaBaja) el video a toda altura no deja lugar
  // para apilar toolbar+tira+controles debajo -- pasan a una columna angosta
  // a la izquierda (mismo patrón de 256px que la ficha técnica en
  // TechnicalSheetPreview.tsx), el video ocupa el resto a toda altura.
  return (
    <div
      ref={containerRef} role="dialog" aria-modal="true" aria-label="Cámara"
      className={`fixed inset-0 z-50 flex bg-black ${apaisadaBaja ? 'flex-row' : 'flex-col'}`}
    >
      {apaisadaBaja ? (
        <>
          <div className="flex w-64 shrink-0 flex-col overflow-y-auto">
            {barraSuperior}
            {estadoEscaner}
            <div className="flex-1" />
            {tiraTomas}
            {controles}
          </div>
          {zonaVideo}
        </>
      ) : (
        <>
          {barraSuperior}
          {estadoEscaner}
          {zonaVideo}
          <div className="flex flex-col gap-2">
            {tiraTomas}
            {controles}
          </div>
        </>
      )}
    </div>
  )
}
