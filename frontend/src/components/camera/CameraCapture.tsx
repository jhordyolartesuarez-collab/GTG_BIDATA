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
//
// 2026-10-05, reglas por tipo de foto (pedido del usuario):
//  - Cada grupo declara su regla (`regla`, `consejos`), que se ve sobre la imagen y en el
//    desplegable de tipos, para que quien fotografía sepa qué se espera de cada uno.
//  - Manual (`exigeHoja`): solo se aceptan hojas. El disparador espera a que el escáner
//    vea la hoja ENTERA, llenando la pantalla, de frente, quieta y enfocada
//    (`evaluarHoja`), y la guía dice qué corregir; con "Auto" dispara solo al estar lista.
//  - Producto (`video`): foto o video, grabado AQUÍ (`useGrabadorVideo`), no con la cámara
//    nativa del teléfono.
//  - La cámara del celular se aprovecha sin salir de la app: zoom (también con pellizco),
//    linterna y cambio de lente (`useCamara`), donde el celular lo permita.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { useVentanaApaisadaBaja } from '../technical-sheet/useVentanaApaisadaBaja'
import { escalarPuntosDeteccion, type Punto } from './documentScanner'
import { evaluarHoja, type ResultadoHoja } from './evaluarHoja'
import {
  obtenerEstadoWorkerEscaner, obtenerWorkerEscaner, suscribirseEstadoWorkerEscaner,
} from './scannerWorkerSingleton'
import { useCamara } from './useCamara'
import { useGrabadorVideo } from './useGrabadorVideo'
import { animar, SALE } from '../../utils/movimiento'

// Tipos del protocolo del worker, duplicados a propósito (no importados de
// scannerWorker.ts): ese archivo vive en su propio tsconfig (lib WebWorker,
// sin DOM, ver tsconfig.scannerworker.json) -- importar sus tipos acá
// mezclaría los dos proyectos de TypeScript por una duplicación de unas
// pocas líneas que no vale la pena evitar.
type MensajeWorkerSaliente =
  | { tipo: 'listo'; tieneMat: boolean }
  | { tipo: 'error-carga' }
  | { tipo: 'contorno'; puntos: Punto[] | null; nitidez: number | null }
  | { tipo: 'corregida'; id: string; imageData: ImageData }
  | { tipo: 'error'; id: string }

export interface GrupoCamara<T extends string> {
  valor: T
  etiqueta: string
  /** Va dentro del desplegable (2026-10-02: Producto/Manual/Especificaciones
   * en un solo botón, para que la barra quepa en una fila en el celular). El
   * botón muestra el activo, o el primero del desplegable si el activo es otro. */
  enMenu?: boolean
  /** La regla de este tipo de foto, en una línea: se ve sobre la imagen y en el desplegable. */
  regla?: string
  /** El detalle de la regla: qué fotografiar y cómo (se abre con "ⓘ"). */
  consejos?: string[]
  /** Solo se aceptan hojas: el disparador espera a que el escáner vea una hoja entera y legible. */
  exigeHoja?: boolean
  /** Además de foto, admite video (grabado dentro de la app). */
  video?: boolean
}

type EstadoToma = 'pendiente' | 'subiendo' | 'error'

interface Toma {
  id: string
  url: string
  grupo: string
  /** Un video (la miniatura es un recuadro con su duración, no una imagen). */
  video?: { segundos: number }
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
  /** Un video grabado (solo en grupos con `video`), apenas se detiene la grabación. Sin esto no
   * se ofrece grabar. */
  onVideo?: (video: { id: string; blob: Blob; segundos: number; sinAudio: boolean; grupo: T }) => void
  /** Abrir directo en la grabadora de video (si el grupo inicial la admite). */
  empezarEnVideo?: boolean
  /** Estado de subida de cada `id` ya entregado (dueño: el padre, misma
   * cola; fotos y videos). Un id ausente se pinta como ya resuelto (subido con éxito). */
  estadoPorId: Record<string, EstadoToma>
  /** Ya no recibe nada -- solo cierra la cámara (nada que "confirmar", todo
   * lo disparado ya se entregó por `onCaptura`). */
  onCerrar: () => void
  /** `getUserMedia` no existe o el permiso se negó -- el padre decide el
   * fallback (hoy: el `<input capture>` de siempre), este componente no
   * intenta manejarlo solo. */
  onNoSoportado: () => void
  /** Fotos de referencia del modelo (la del scrapeo o SAFARI), para comparar
   * mientras se fotografía: miniatura junto a los grupos; tocarla abre una pasarela que se
   * recorre deslizando (sin flechas) sobre la imagen en vivo. Una que no carga se salta. */
  referencias?: string[]
  /** Descripción completa del modelo (ZK), debajo de la pasarela: ayuda a comprobar que lo
   * que llegó cumple con lo pedido. */
  descripcion?: string | null
  /** Fotos de ESTA sesión que todavía no llegaron al servidor (copia guardada en el celular):
   * se ve siempre, también con la cámara abierta. `conError`: la cola se detuvo y pide una acción. */
  sinSubir?: { total: number; conError: boolean }
  /** Mantener presionada una miniatura ya subida y arrastrarla la mueve
   * `pasos` lugares dentro de su grupo (negativo = antes). Omitido: sin reordenar. */
  onReordenar?: (id: string, pasos: number) => void
  /** Modelo que se está fotografiando: siempre a la vista, arriba, para no confundirse de caja. */
  modelo?: string
  /** Ficha técnica del modelo (solo lectura): botón «Ficha» arriba y pestaña en el panel de referencia. */
  ficha?: ReactNode
  /** Arrastrar una miniatura ya subida a la papelera la borra. Omitido: sin papelera. */
  onBorrar?: (id: string) => void
}

const nuevoId = () => Math.random().toString(36).slice(2)
//: ~8fps -- suficiente para que el cuadrilátero se sienta "en vivo" sin
//: recalentar el teléfono con Canny+findContours en cada frame real (30-60fps).
const INTERVALO_DETECCION_MS = 125
//: Un cuadrilátero detectado hace más de esto se considera obsoleto (el
//: usuario movió la cámara) -- ni se dibuja ni se usa para corregir.
const QUAD_VIGENCIA_MS = 400
//: Ancho del cuadro que se le manda al detector: el de la guía de hoja es mayor porque la
//: nitidez de un texto chico no se mide bien a 320 px.
const ANCHO_DETECCION = 320
const ANCHO_DETECCION_GUIA = 480
const MANTENER_PRESIONADO_MS = 450
//: Mediciones seguidas con la hoja lista antes de disparar solo (~0,6 s a 8 fps) y pausa entre disparos.
const LISTAS_PARA_AUTO = 5
const PAUSA_AUTO_MS = 1500
//: Si la guía no logra ver una hoja lista en este tiempo, se ofrece fotografiar sin ella.
const ESPERA_ANTES_DE_LIBRE_MS = 8000
//: Cada cuánto se aplica el zoom mientras se pellizca (cada aplicación es una llamada al celular).
const ZOOM_PELLIZCO_CADA_MS = 80

/** Identidad fija: React la llama solo al aparecer la papelera, no en cada pintado. */
const entrarPapelera = (el: HTMLElement | null) => {
  if (el) animar(el, [{ opacity: 0, transform: 'translate(-50%, 24px) scale(0.6)' }, {}], 320)
}

const formatoTiempo = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

export function CameraCapture<T extends string>({
  grupos, grupoInicial, escaneable = [], onCaptura, onCorregida, onVideo, empezarEnVideo = false, estadoPorId, onCerrar, onNoSoportado,
  referencias = [], descripcion, sinSubir, onReordenar, modelo, ficha, onBorrar,
}: CameraCaptureProps<T>) {
  const [vistaPrevia, setVistaPrevia] = useState<{ url: string; video: boolean } | null>(null)
  const [arrastrando, setArrastrando] = useState<string | null>(null)
  const [sobrePapelera, setSobrePapelera] = useState(false)
  const sobrePapeleraRef = useRef(false)
  const arrastreRef = useRef<{ id: string; grupo: string; inicial: number } | null>(null)
  const presionRef = useRef<{ x: number; y: number; timer: number } | null>(null)
  const recienArrastroRef = useRef(false)
  // Panel sobre el video: la foto de referencia o la ficha técnica (una a la vez).
  const [panel, setPanel] = useState<'referencia' | 'ficha' | null>(null)
  const referenciaGrande = panel === 'referencia'
  const alternarPanel = (cual: 'referencia' | 'ficha') => setPanel((p) => (p === cual ? null : cual))
  const [referenciasFallidas, setReferenciasFallidas] = useState<string[]>([])
  const [referenciaActual, setReferenciaActual] = useState(0)
  const visibles = referencias.filter((u) => !referenciasFallidas.includes(u))
  const conReferencia = visibles.length > 0
  // Con foto o solo con descripción, el panel se abre igual.
  const conPanel = conReferencia || Boolean(descripcion)
  const containerRef = useRef<HTMLDivElement>(null)
  const overlayRef = useRef<HTMLCanvasElement>(null)
  const deteccionCanvasRef = useRef<HTMLCanvasElement | null>(null)
  const workerRef = useRef<Worker | null>(null)
  // Evita mandar una detección nueva mientras la anterior no volvió -- el
  // worker procesa de a una, así que apilar ticks solo generaría cola.
  const detectandoRef = useRef(false)
  // Tamaño del frame reducido de la ÚLTIMA detección mandada -- para escalar
  // los puntos que devuelve el worker a coordenadas reales del video (fijo
  // en la práctica una vez abierta la cámara, pero se recalcula por tick).
  const detTamRef = useRef({ ancho: ANCHO_DETECCION, alto: Math.round((ANCHO_DETECCION * 4) / 3) })
  // Una corrección de perspectiva pendiente por foto (`id`) -- el worker
  // procesa los mensajes en orden pero varias pueden estar en vuelo si el
  // usuario dispara rápido.
  const correccionesPendientesRef = useRef(new Map<string, { resolve: (img: ImageData) => void; reject: () => void }>())
  const quadRef = useRef<{ puntos: Punto[]; ts: number } | null>(null)
  const intervaloRef = useRef<number | null>(null)
  const [grupoActivo, setGrupoActivo] = useState<T>(grupoInicial)
  const [verTira, setVerTira] = useState(false)
  // Estilo C (2026-12-18): todos los tipos en una fila; el primero del menú, los sueltos y el resto del menú.
  const enMenu = grupos.filter((g) => g.enMenu)
  const tipos = [...enMenu.slice(0, 1), ...grupos.filter((g) => !g.enMenu), ...enMenu.slice(1)]
  const grupoObj = grupos.find((g) => g.valor === grupoActivo)
  // Solo para pintar la tira -- la subida en sí la maneja el padre (`estadoPorId`).
  const [tomas, setTomas] = useState<Toma[]>([])
  const [destello, setDestello] = useState(false)
  const [cvListo, setCvListo] = useState(() => obtenerEstadoWorkerEscaner() === 'listo')
  const [cvErrorCarga, setCvError] = useState(() => obtenerEstadoWorkerEscaner() === 'error')
  // Sin Web Workers el escáner no puede correr: cuenta como un escáner que no cargó (la cámara
  // sigue funcionando, sin guía ni corrección).
  const cvError = cvErrorCarga || typeof Worker === 'undefined'
  // Fase 6: apagar el escáner a mano (batería/CPU, o cuando el cuadrilátero
  // molesta más de lo que ayuda) sin tener que cambiar de grupo.
  const [escanerActivado, setEscanerActivado] = useState(true)
  // Fase 6: estado visible del último tick de detección -- antes solo se
  // veía el cuadrilátero (o nada) sin ningún texto.
  const [hoja, setHoja] = useState<ResultadoHoja | null>(null)
  const hojaRef = useRef<ResultadoHoja | null>(null)
  const apaisadaBaja = useVentanaApaisadaBaja()
  const [consejosAbiertos, setConsejosAbiertos] = useState(false)
  const [modo, setModo] = useState<'foto' | 'video'>(empezarEnVideo && grupos.find((g) => g.valor === grupoInicial)?.video ? 'video' : 'foto')
  const [auto, setAuto] = useState(true)
  const [progresoAuto, setProgresoAuto] = useState(0)
  const [libre, setLibre] = useState(false)
  const [ofrecerLibre, setOfrecerLibre] = useState(false)

  const camara = useCamara(onNoSoportado)
  const { videoRef } = camara
  const grabador = useGrabadorVideo(camara.obtenerFlujo)

  const exigeHoja = Boolean(grupoObj?.exigeHoja)
  const conVideo = Boolean(onVideo && grupoObj?.video && grabador.soportada)
  const enModoVideo = conVideo && modo === 'video'
  const escaneando = (escaneable.includes(grupoActivo) || exigeHoja) && escanerActivado && !enModoVideo
  const guiando = exigeHoja && escaneando && cvListo && !cvError
  // La regla del Manual: solo hojas. El disparador espera a la hoja lista -- también mientras
  // carga el escáner -- salvo que el escáner no se pueda cargar o se haya optado por "sin guía".
  const reglaDeHoja = exigeHoja && escaneando && !cvError && !libre
  const esperaHoja = reglaDeHoja && !(cvListo && hoja?.estado === 'lista')

  useFocusTrap(containerRef, onCerrar)

  // Al cambiar de tipo de foto cada uno empieza de cero: sin "sin guía", sin video si no lo admite.
  const elegirGrupo = (valor: T) => {
    if (grabador.grabando) return
    setGrupoActivo(valor)
    setLibre(false)
    setOfrecerLibre(false)
    setConsejosAbiertos(false)
    if (!grupos.find((g) => g.valor === valor)?.video) setModo('foto')
  }

  // Mientras se arrastra una miniatura, el dedo no debe desplazar la tira ni la página.
  useEffect(() => {
    const el = containerRef.current
    const bloquear = (e: TouchEvent) => { if (arrastreRef.current && e.cancelable) e.preventDefault() }
    el?.addEventListener('touchmove', bloquear, { passive: false })
    return () => el?.removeEventListener('touchmove', bloquear)
  }, [])

  // Las miniaturas se deslizan a su lugar nuevo al reordenar (y la recién tomada entra creciendo):
  // se compara la posición de cada una con la del pintado anterior.
  const tiraRef = useRef<HTMLDivElement>(null)
  const posicionesRef = useRef(new Map<string, number>())
  useLayoutEffect(() => {
    const ahora = new Map<string, number>()
    tiraRef.current?.querySelectorAll<HTMLElement>('[data-toma]').forEach((el) => {
      const id = el.dataset.toma ?? ''
      const previa = posicionesRef.current.get(id)
      ahora.set(id, el.offsetLeft)
      if (previa === undefined) animar(el, [{ opacity: 0, transform: 'scale(0.4)' }, {}], 320)
      else if (previa !== el.offsetLeft) animar(el, [{ transform: `translateX(${previa - el.offsetLeft}px)` }, {}], 320)
    })
    posicionesRef.current = ahora
  }, [tomas])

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
    // Verde con la hoja lista; ámbar mientras falte algo (con guía) o siempre en el escáner sin guía.
    const lista = hojaRef.current?.estado === 'lista' || !hojaRef.current
    ctx.strokeStyle = lista ? '#22c55e' : '#f59e0b'
    ctx.lineWidth = Math.max(3, overlay.width * 0.006)
    ctx.beginPath()
    q.puntos.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)))
    ctx.closePath()
    ctx.stroke()
  }

  // Disparo automático: el handler de mensajes del worker vive en un efecto de una sola vez, así
  // que llama a `disparar` por una referencia siempre al día.
  const dispararRef = useRef<() => void>(() => undefined)
  const guiaRef = useRef({ guiando: false, auto: true, libre: false })
  const listasRef = useRef(0)
  const puedeAutoRef = useRef(true)
  const bloqueoAutoRef = useRef(0)
  const anteriorRef = useRef<Punto[] | null>(null)
  const picoRef = useRef<number | null>(null)

  // Fase 6: el Worker es un singleton de módulo (ver scannerWorkerSingleton.ts
  // -- medido: 3.4s de carga+compilación de OpenCV.js, no se paga de nuevo en
  // cada apertura de cámara). Acá solo se toma la referencia y se agrega UN
  // listener de mensajes propio de ESTA apertura (nunca `worker.onmessage =`,
  // que pisaría el de cualquier otra apertura) -- se quita al cerrar. El
  // estado de carga se sigue por separado (`obtenerEstadoWorkerEscaner`),
  // porque el worker puede haber terminado de cargar ANTES de esta apertura.
  useEffect(() => {
    if (escaneable.length === 0 && !grupos.some((g) => g.exigeHoja)) return
    if (typeof Worker === 'undefined') return
    const worker = obtenerWorkerEscaner()
    workerRef.current = worker
    const handler = (e: MessageEvent<MensajeWorkerSaliente>) => {
      const msg = e.data
      if (msg.tipo === 'contorno') {
        detectandoRef.current = false
        const video = videoRef.current
        const { ancho, alto } = detTamRef.current
        quadRef.current = video && msg.puntos
          ? {
              puntos: escalarPuntosDeteccion(msg.puntos, { ancho, alto }, { ancho: video.videoWidth, alto: video.videoHeight }),
              ts: Date.now(),
            }
          : null
        const evaluacion = evaluarHoja(
          { puntos: msg.puntos, cuadro: { ancho, alto }, nitidez: msg.nitidez, pico: picoRef.current },
          anteriorRef.current,
        )
        anteriorRef.current = msg.puntos
        // El mejor enfoque de los últimos segundos (decae de a poco para no quedar atado a un valor viejo).
        if (msg.puntos && msg.nitidez !== null) picoRef.current = Math.max(msg.nitidez, (picoRef.current ?? 0) * 0.97)
        else if (!msg.puntos) picoRef.current = null
        if (hojaRef.current?.estado !== evaluacion.estado || hojaRef.current?.mensaje !== evaluacion.mensaje) setHoja(evaluacion)
        hojaRef.current = evaluacion
        dibujarOverlay()

        const g = guiaRef.current
        if (g.guiando && !g.libre) {
          if (evaluacion.estado === 'lista') {
            listasRef.current += 1
            setProgresoAuto(g.auto ? Math.min(1, listasRef.current / LISTAS_PARA_AUTO) : 0)
            if (g.auto && listasRef.current >= LISTAS_PARA_AUTO && puedeAutoRef.current && Date.now() > bloqueoAutoRef.current) {
              puedeAutoRef.current = false // hasta que la hoja deje de estar lista (otra página, o se movió)
              bloqueoAutoRef.current = Date.now() + PAUSA_AUTO_MS
              listasRef.current = 0
              setProgresoAuto(0)
              dispararRef.current()
            }
          } else {
            listasRef.current = 0
            puedeAutoRef.current = true
            setProgresoAuto(0)
          }
        }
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

  useEffect(() => {
    guiaRef.current = { guiando, auto, libre }
  }, [guiando, auto, libre])

  const detectarTick = () => {
    const video = videoRef.current
    const worker = workerRef.current
    if (!video || !worker || video.videoWidth === 0 || detectandoRef.current) return
    if (!deteccionCanvasRef.current) deteccionCanvasRef.current = document.createElement('canvas')
    const detCanvas = deteccionCanvasRef.current
    const anchoDet = exigeHoja ? ANCHO_DETECCION_GUIA : ANCHO_DETECCION
    const altoDet = Math.round((video.videoHeight / video.videoWidth) * anchoDet)
    detCanvas.width = anchoDet
    detCanvas.height = altoDet
    const ctx = detCanvas.getContext('2d', { willReadFrequently: true })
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
      hojaRef.current = null
      anteriorRef.current = null
      picoRef.current = null
      listasRef.current = 0
      puedeAutoRef.current = true
      setHoja(null)
      setProgresoAuto(0)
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [escaneando, cvListo, exigeHoja])

  // Si en un rato la guía no logra ver una hoja lista, se ofrece fotografiar sin ella: una
  // portada oscura o un papel casi sin texto pueden no pasar nunca, y no se puede dejar al
  // usuario sin salida.
  const hojaLista = hoja?.estado === 'lista'
  useEffect(() => {
    if (!reglaDeHoja || hojaLista) return
    const id = window.setTimeout(() => setOfrecerLibre(true), ESPERA_ANTES_DE_LIBRE_MS)
    return () => { window.clearTimeout(id); setOfrecerLibre(false) }
  }, [reglaDeHoja, hojaLista])

  const disparar = () => {
    const video = videoRef.current
    if (!video || video.videoWidth === 0) return
    const id = nuevoId()
    const canvas = document.createElement('canvas')
    // Tamaño REAL del video, nunca el tamaño en pantalla (`object-cover`
    // puede mostrarlo recortado/escalado sin que eso afecte la resolución).
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    const ctx = canvas.getContext('2d')
    ctx?.drawImage(video, 0, 0, canvas.width, canvas.height)

    const q = quadRef.current
    const worker = workerRef.current
    const conCorreccion = Boolean(escaneando && worker && cvListo && q && Date.now() - q.ts <= QUAD_VIGENCIA_MS)

    canvas.toBlob((blob) => {
      if (!blob) return
      const file = new File([blob], `foto-${Date.now()}.jpg`, { type: 'image/jpeg' })
      setTomas((prev) => [...prev, { id, url: URL.createObjectURL(file), grupo: grupoActivo }])
      onCaptura({ id, file, grupo: grupoActivo, esperaCorregida: conCorreccion })

      if (!conCorreccion || !worker || !q || !ctx) return
      // La corrección corre en el worker (fase 5) -- se le manda la imagen a
      // resolución completa + las esquinas, y se espera SU respuesta para
      // este `id` en particular (nunca bloquea el resto de la cámara).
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

  useEffect(() => {
    dispararRef.current = disparar
  })

  // --- Video: se graba aquí mismo, con el flujo de la cámara de la app ---------------------

  const terminarVideo = async () => {
    const v = await grabador.detener()
    if (!v || !onVideo) return
    const id = nuevoId()
    setTomas((prev) => [...prev, { id, url: URL.createObjectURL(v.blob), grupo: grupoActivo, video: { segundos: v.segundos } }])
    onVideo({ id, blob: v.blob, segundos: v.segundos, sinAudio: v.sinAudio, grupo: grupoActivo })
    navigator.vibrate?.(30)
  }

  const alTocarObturador = () => {
    if (enModoVideo) {
      if (grabador.grabando) void terminarVideo()
      else void grabador.iniciar()
      return
    }
    disparar()
  }

  const cerrar = async () => {
    if (grabador.grabando) await terminarVideo() // lo grabado hasta ahora no se pierde
    tomas.forEach((t) => URL.revokeObjectURL(t.url))
    onCerrar()
  }

  // --- Zoom con dos dedos sobre la imagen -------------------------------------------------

  const punterosVideo = useRef(new Map<number, { x: number; y: number }>())
  const pellizcoRef = useRef<{ distancia: number; zoom: number; ultimo: number } | null>(null)
  const alBajarVideo = (e: React.PointerEvent) => {
    punterosVideo.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    if (punterosVideo.current.size === 2 && camara.rangoZoom) {
      const [a, b] = [...punterosVideo.current.values()]
      pellizcoRef.current = { distancia: Math.hypot(a.x - b.x, a.y - b.y) || 1, zoom: camara.zoom, ultimo: 0 }
    }
  }
  const alMoverVideo = (e: React.PointerEvent) => {
    if (!punterosVideo.current.has(e.pointerId)) return
    punterosVideo.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    const p = pellizcoRef.current
    if (!p || punterosVideo.current.size !== 2 || Date.now() - p.ultimo < ZOOM_PELLIZCO_CADA_MS) return
    const [a, b] = [...punterosVideo.current.values()]
    p.ultimo = Date.now()
    void camara.setZoom(p.zoom * (Math.hypot(a.x - b.x, a.y - b.y) / p.distancia))
  }
  const alSoltarVideo = (e: React.PointerEvent) => {
    punterosVideo.current.delete(e.pointerId)
    pellizcoRef.current = null
  }

  // --- Piezas de la pantalla ---------------------------------------------------------------

  // Estilo C (pedido de Jhordy, 2026-12-18): arriba solo el modelo y «Listo»; todo lo demás abajo, al
  // alcance del pulgar, para que la imagen use todo el ancho también en celulares chicos.
  const barraSuperior = (
    <div className="flex min-h-11 items-center justify-between gap-2 py-1 pl-3 pr-1">
      {modelo ? (
        <p className="min-w-0 break-all rounded-2xl bg-[var(--color-accent-gold)] px-3 py-1 text-base font-bold text-black">
          <span className="sr-only">Modelo: </span>{modelo}
        </p>
      ) : <span />}
      <button type="button" className="min-h-11 shrink-0 px-3 text-base font-semibold" onClick={() => void cerrar()}>Listo</button>
    </div>
  )

  // Lo que se le dice al usuario sobre la imagen: la guía de la hoja (Manual), la regla del
  // tipo de foto, o el estado del escáner.
  const mensajeGuia = guiando && !libre
    ? { texto: hoja?.mensaje ?? 'Busca la hoja: ponla sobre una superficie lisa y de otro color.', tono: hoja?.estado === 'lista' ? 'ok' : 'aviso' as const }
    : null
  const textoRegla = libre && exigeHoja
    ? 'Sin guía: asegúrate de que la hoja se lea completa.'
    : exigeHoja && escaneando && !cvListo && !cvError
      ? 'Cargando el escáner de hojas…'
      : exigeHoja && cvError
        ? 'No se pudo cargar el escáner: fotografía la hoja entera y legible.'
        : grupoObj?.regla
  const tieneConsejos = Boolean(grupoObj?.consejos?.length)

  const zonaVideo = (
    <div
      className={`relative flex-1 overflow-hidden ${guiando && !libre && hoja?.estado === 'lista' ? 'ring-4 ring-inset ring-[#22c55e]' : ''}`}
      style={{ touchAction: 'none' }}
      onPointerDown={alBajarVideo} onPointerMove={alMoverVideo} onPointerUp={alSoltarVideo} onPointerCancel={alSoltarVideo}
    >
      {/* iOS: sin playsInline+muted+autoPlay, Safari abre el reproductor a
       * pantalla completa o directamente no arranca la vista previa. */}
      {/* `object-contain`, no `cover`: la foto guarda el cuadro ENTERO del sensor, y con `cover` en
       * una pantalla alta (iPhone) la vista previa lo recortaba y se veía más grande que la foto
       * real. El canvas del escáner tiene el mismo tamaño intrínseco, así que sigue alineado. */}
      <video ref={videoRef} playsInline muted autoPlay className="h-full w-full object-contain" />
      <canvas ref={overlayRef} className="pointer-events-none absolute inset-0 h-full w-full object-contain" aria-hidden="true" />

      {/* Arriba: una sola franja con lo que hay que saber ahora (grabando, guía de la hoja o regla)
       * y, a la derecha, la foto de referencia. */}
      <div className="absolute inset-x-2 top-2 flex items-start gap-2">
      <div className="flex min-w-0 flex-1 flex-col items-start gap-1">
        {grabador.grabando ? (
          <p className="camara-vidrio flex items-center gap-2 rounded px-2 py-1 text-sm text-white" role="timer" aria-label="Grabando">
            <span className="h-3 w-3 animate-pulse rounded-full bg-red-500" aria-hidden="true" />
            {formatoTiempo(grabador.segundos)}
            {grabador.sinAudio && <span className="text-[var(--color-warning)]">· sin sonido</span>}
          </p>
        ) : (
          <>
            {mensajeGuia && (
              <p
                role="status"
                className={`camara-vidrio rounded px-2 py-1 text-sm font-medium text-white ${mensajeGuia.tono === 'ok' ? 'bg-[#15803d]/90' : ''}`}
              >
                {mensajeGuia.tono === 'ok' ? '' : '● '}{mensajeGuia.texto}
              </p>
            )}
            {textoRegla && !enModoVideo && (
              <button
                type="button" onClick={() => setConsejosAbiertos((v) => !v)} aria-expanded={consejosAbiertos}
                className="camara-vidrio flex max-w-full items-start gap-1 rounded-2xl px-2.5 py-1.5 text-left text-xs text-white/90"
              >
                <span className={consejosAbiertos ? '' : 'truncate'}>{textoRegla}</span>
                <span className="shrink-0 font-semibold" aria-hidden="true">{consejosAbiertos ? '▴' : 'ⓘ'}</span>
              </button>
            )}
            {enModoVideo && (
              <p className="camara-vidrio rounded px-2 py-1 text-xs text-white/90">
                Video sin límite de tiempo, con sonido: muestra el producto completo y en buen estado. Toca el círculo para empezar y para terminar.
              </p>
            )}
            {consejosAbiertos && tieneConsejos && (
              <ul className="camara-vidrio list-disc rounded py-1 pl-6 pr-2 text-xs text-white">
                {grupoObj!.consejos!.map((c) => <li key={c}>{c}</li>)}
              </ul>
            )}
          </>
        )}
        {ofrecerLibre && !libre && (
          <button type="button" className="btn-secondary text-xs" onClick={() => { setLibre(true); setOfrecerLibre(false) }}>
            No detecta mi hoja: fotografiar sin guía
          </button>
        )}
      </div>
        {conPanel && (
          <button
            type="button" aria-label={referenciaGrande ? 'Ocultar foto de referencia' : 'Ver foto de referencia'}
            aria-pressed={referenciaGrande} onClick={() => alternarPanel('referencia')}
            className={`h-12 w-12 shrink-0 overflow-hidden rounded-lg border-2 bg-white ${referenciaGrande ? 'border-[var(--color-accent-gold)]' : 'border-white'}`}
          >
            {conReferencia
              ? <img src={visibles[0]} alt="" className="h-full w-full object-contain" />
              : <span aria-hidden="true" className="text-lg">ℹ️</span>}
          </button>
        )}
      </div>

      {sinSubir && sinSubir.total > 0 && (
        // Sobre la imagen (abajo a la izquierda), no en la barra: así no empuja los botones ni achica la cámara.
        <span
          role="status" title="Guardadas en el celular hasta que lleguen al servidor"
          className={`camara-vidrio absolute bottom-2 left-2 rounded px-2 py-1 text-xs font-medium text-white ${sinSubir.conError ? 'bg-[var(--color-danger)]' : ''}`}
        >
          {sinSubir.conError ? `⚠ ${sinSubir.total} sin subir: toca Listo` : `⏳ ${sinSubir.total} sin subir`}
        </span>
      )}
      {((conPanel && referenciaGrande) || (ficha && panel === 'ficha')) && (
        // Arriba a la derecha. Las fotos se recorren deslizando de lado (scroll-snap nativo, sin flechas).
        <div className="absolute right-2 top-16 flex max-h-[75%] w-[min(92%,26rem)] flex-col overflow-hidden rounded border-2 border-[var(--color-accent-gold)] bg-white text-black shadow-lg">
          <div className="flex items-start justify-between bg-white">
            {referenciaGrande && visibles.length > 1 && (
              <span className="px-2 py-1 text-xs text-black/70" aria-live="polite">
                Foto {Math.min(referenciaActual + 1, visibles.length)} de {visibles.length} · desliza
              </span>
            )}
            {conPanel && ficha && (
              <div role="tablist" aria-label="Qué ver" className="flex gap-1 p-1">
                {(['referencia', 'ficha'] as const).map((cual) => (
                  <button
                    key={cual} type="button" role="tab" aria-selected={panel === cual} onClick={() => setPanel(cual)}
                    className={`min-h-9 rounded px-3 text-sm font-semibold ${panel === cual ? 'bg-[#fde68a]' : 'bg-black/5'}`}
                  >
                    {cual === 'referencia' ? 'Foto' : 'Ficha técnica'}
                  </button>
                ))}
              </div>
            )}
            <button type="button" aria-label={panel === 'ficha' ? 'Ocultar ficha' : 'Ocultar foto de referencia'} onClick={() => setPanel(null)} className="ml-auto px-3 py-1 text-lg leading-none">✕</button>
          </div>
          {panel === 'ficha' && <div className="overflow-y-auto">{ficha}</div>}
          {referenciaGrande && conReferencia && (
            <div
              className="flex snap-x snap-mandatory overflow-x-auto"
              style={{ touchAction: 'pan-x', scrollbarWidth: 'none' }}
              onScroll={(e) => setReferenciaActual(Math.round(e.currentTarget.scrollLeft / Math.max(1, e.currentTarget.clientWidth)))}
            >
              {visibles.map((url) => (
                <img
                  key={url} src={url} alt="Foto de referencia" draggable={false}
                  className="max-h-[40vh] w-full shrink-0 snap-center object-contain"
                  onError={() => setReferenciasFallidas((f) => [...f, url])}
                />
              ))}
            </div>
          )}
          {referenciaGrande && descripcion && (
            <p className="max-h-[25vh] overflow-y-auto whitespace-pre-line break-words border-t border-black/10 p-2 text-sm">{descripcion}</p>
          )}
        </div>
      )}

      {progresoAuto > 0 && (
        <div className="absolute inset-x-0 bottom-0 h-1 bg-black/40" aria-hidden="true">
          <div className="h-full bg-[#22c55e] transition-[width]" style={{ width: `${progresoAuto * 100}%` }} />
        </div>
      )}
      {destello && <div className="camara-destello absolute inset-0 bg-white" aria-hidden="true" />}
    </div>
  )

  // Solo se reordena entre fotos YA subidas del mismo grupo: las demás todavía no tienen lugar en el servidor.
  const subidasDelGrupo = (grupo: string) => tomas.filter((t) => t.grupo === grupo && !t.video && !estadoPorId[t.id]).map((t) => t.id)

  // Se va hacia arriba girando y achicándose; el borrado en el servidor sale en el acto.
  const borrarToma = (id: string) => {
    onBorrar?.(id)
    navigator.vibrate?.([10, 40, 10])
    const el = [...(tiraRef.current?.querySelectorAll<HTMLElement>('[data-toma]') ?? [])].find((x) => x.dataset.toma === id)
    const quitar = () => setTomas((prev) => prev.filter((t) => t.id !== id))
    const salida = el && animar(el, [{}, { opacity: 0, transform: 'translateY(-56px) scale(0.2) rotate(-25deg)' }], SALE,
      { easing: 'cubic-bezier(0.3, 0, 1, 1)', fill: 'forwards' })
    if (salida) { salida.onfinish = quitar; salida.oncancel = quitar } else quitar()
  }

  const soltar = () => {
    if (presionRef.current) window.clearTimeout(presionRef.current.timer)
    presionRef.current = null
    const a = arrastreRef.current
    arrastreRef.current = null
    setArrastrando(null)
    const aLaPapelera = sobrePapeleraRef.current
    sobrePapeleraRef.current = false
    setSobrePapelera(false)
    if (!a) return
    if (aLaPapelera) { borrarToma(a.id); return }
    const pasos = subidasDelGrupo(a.grupo).indexOf(a.id) - a.inicial
    if (pasos !== 0) onReordenar?.(a.id, pasos)
  }

  const moverSobre = (x: number, y: number) => {
    const a = arrastreRef.current
    if (!a) return
    const bajo = document.elementFromPoint(x, y)
    const enPapelera = Boolean(onBorrar && bajo?.closest('[data-papelera]'))
    if (enPapelera !== sobrePapeleraRef.current) {
      sobrePapeleraRef.current = enPapelera
      setSobrePapelera(enPapelera)
      if (enPapelera) navigator.vibrate?.(15)
    }
    const sobre = (bajo?.closest('[data-toma]') as HTMLElement | null)?.dataset.toma
    if (!onReordenar || enPapelera || !sobre || sobre === a.id || !subidasDelGrupo(a.grupo).includes(sobre)) return
    setTomas((prev) => {
      const copia = [...prev]
      const [movida] = copia.splice(copia.findIndex((t) => t.id === a.id), 1)
      copia.splice(copia.findIndex((t) => t.id === sobre), 0, movida)
      return copia
    })
  }

  // Tocar una miniatura la abre en grande; mantenerla presionada y arrastrar la cambia de lugar
  // o, soltada en la papelera que aparece encima, la borra. Sin botones extra.
  const tiraTomas = tomas.length > 0 && (
    <div className="relative">
    {arrastrando && onBorrar && (
      <div
        ref={entrarPapelera} data-papelera="" role="status"
        className={`camara-vidrio absolute bottom-full left-1/2 z-10 mb-3 flex -translate-x-1/2 items-center gap-2 whitespace-nowrap rounded-full px-5 py-3 text-sm font-semibold text-white transition-transform ${sobrePapelera ? 'scale-125 bg-[var(--color-danger)]' : ''}`}
      >
        <span aria-hidden="true">🗑</span>{sobrePapelera ? 'Suelta para borrar' : 'Arrastra aquí para borrar'}
      </div>
    )}
    <div ref={tiraRef} className="flex gap-2 overflow-x-auto px-2 pb-1">
      {tomas.map((t, i) => {
        const estado = estadoPorId[t.id]
        return (
          <button
            key={t.id} type="button" data-toma={t.id} aria-label={t.video ? `Ver video ${formatoTiempo(t.video.segundos)}` : `Ver foto ${i + 1}`}
            className={`relative shrink-0 select-none rounded ${arrastrando === t.id ? 'scale-110 ring-2 ring-[var(--color-accent-gold)]' : ''}`}
            onContextMenu={(e) => e.preventDefault()}
            onClick={() => {
              if (recienArrastroRef.current) { recienArrastroRef.current = false; return }
              setVistaPrevia({ url: t.url, video: Boolean(t.video) })
            }}
            onPointerDown={(e) => {
              recienArrastroRef.current = false
              if ((!onReordenar && !onBorrar) || estado || t.video) return
              const boton = e.currentTarget
              const puntero = e.pointerId
              const timer = window.setTimeout(() => {
                // El dedo puede salir de la tira (hacia la papelera): los eventos siguen llegando a esta miniatura.
                try { boton.setPointerCapture(puntero) } catch { /* el puntero ya se soltó */ }
                arrastreRef.current = { id: t.id, grupo: t.grupo, inicial: subidasDelGrupo(t.grupo).indexOf(t.id) }
                recienArrastroRef.current = true
                setArrastrando(t.id)
                navigator.vibrate?.(20)
              }, MANTENER_PRESIONADO_MS)
              presionRef.current = { x: e.clientX, y: e.clientY, timer }
            }}
            onPointerMove={(e) => {
              const p = presionRef.current
              if (arrastreRef.current) moverSobre(e.clientX, e.clientY)
              else if (p && Math.hypot(e.clientX - p.x, e.clientY - p.y) > 10) soltar()
            }}
            onPointerUp={soltar}
            onPointerCancel={soltar}
          >
            {t.video ? (
              <span className="flex h-12 w-12 flex-col items-center justify-center rounded bg-white/15 text-xs text-white">
                <span aria-hidden="true">🎥</span>{formatoTiempo(t.video.segundos)}
              </span>
            ) : (
              <img src={t.url} alt="" draggable={false} className="pointer-events-none h-12 w-12 rounded object-cover" style={{ WebkitTouchCallout: 'none' }} />
            )}
            {estado === 'error' && (
              <span className="absolute -right-1 -top-1 flex h-5 w-5 items-center justify-center rounded-full bg-[var(--color-danger)] text-xs text-white" aria-label="Error al subir">!</span>
            )}
            {(estado === 'pendiente' || estado === 'subiendo') && (
              <span className="absolute inset-0 flex items-center justify-center rounded bg-black/40 text-xs text-white" aria-label="Subiendo">…</span>
            )}
          </button>
        )
      })}
    </div>
    </div>
  )

  const textoObturador = enModoVideo
    ? (grabador.grabando ? 'Detener grabación' : 'Grabar video')
    : 'Tomar foto'
  const obturadorBloqueado = !enModoVideo && esperaHoja

  // Zoom como en la cámara del celular: solo los pasos que el celular ofrece (el pellizco sigue andando).
  const rango = camara.rangoZoom
  const pasosZoom = rango ? [0.6, 1, 2, 5, 10].filter((v) => v >= rango.min - 0.01 && v <= rango.max + 0.01) : []
  const pasoActivo = [...pasosZoom].reverse().find((v) => camara.zoom >= v - 0.05) ?? pasosZoom[0]
  const cambiaLente = camara.hayVariasCamaras && !grabador.grabando
  const barraLente = (camara.tieneLinterna || pasosZoom.length > 1 || cambiaLente) && (
    <div className="flex justify-center px-2">
      <div className="camara-vidrio flex items-center gap-0.5 rounded-full p-0.5 text-white">
        {camara.tieneLinterna && (
          <button
            type="button" aria-label={camara.linterna ? 'Apagar linterna' : 'Encender linterna'} aria-pressed={camara.linterna}
            className={`${REDONDO} ${camara.linterna ? 'bg-[var(--color-accent-gold)] text-black' : ''}`}
            onClick={() => void camara.alternarLinterna()}
          >
            <Icono d="M8 3h8v4l-2 3v11h-4V10L8 7zM12 13v2" />
          </button>
        )}
        {pasosZoom.length > 1 && (
          <div role="group" aria-label="Zoom" className="flex gap-0.5">
            {pasosZoom.map((v) => {
              const activo = v === pasoActivo
              const texto = formatoZoom(activo ? camara.zoom : v)
              return (
                <button
                  key={v} type="button" aria-label={`Zoom ${texto}×`} aria-pressed={activo} onClick={() => void camara.setZoom(v)}
                  className={`h-11 min-w-10 rounded-full px-2 text-sm tabular-nums ${activo ? 'bg-white font-bold text-black' : ''}`}
                >
                  {activo ? `${texto}×` : texto}
                </button>
              )
            })}
          </div>
        )}
        {cambiaLente && (
          <button type="button" aria-label="Cambiar de cámara" title={camara.nombreCamara} className={REDONDO} onClick={() => void camara.cambiarCamara()}>
            <Icono d="M4 12a8 8 0 0 1 14-5.3M20 12a8 8 0 0 1-14 5.3M18 3v4h-4M6 21v-4h4" />
          </button>
        )}
      </div>
    </div>
  )

  const conEscaner = escaneable.includes(grupoActivo) && !exigeHoja && !enModoVideo
  const filaTipos = (tipos.length > 1 || ficha || conEscaner || guiando) && (
    <div className="flex gap-1.5 overflow-x-auto px-3" style={{ scrollbarWidth: 'none' }}>
      {ficha && (
        <button
          type="button" aria-pressed={panel === 'ficha'} onClick={() => alternarPanel('ficha')}
          className={`${CHIP} ${panel === 'ficha' ? 'bg-[var(--color-accent-gold)] text-black' : 'border border-white/25'}`}
        >
          <span aria-hidden="true">📄</span> Ficha
        </button>
      )}
      {tipos.length > 1 && (
        <div role="radiogroup" aria-label="Tipo de foto" className="flex gap-1.5">
          {tipos.map((g) => (
            <button
              key={g.valor} type="button" role="radio" aria-checked={g.valor === grupoActivo} disabled={grabador.grabando}
              className={`${CHIP} ${g.valor === grupoActivo ? 'bg-[var(--color-accent-gold)] font-bold text-black' : 'bg-white/10'}`}
              onClick={() => elegirGrupo(g.valor)}
            >
              {g.etiqueta}
            </button>
          ))}
        </div>
      )}
      {/* Fase 6: apagar el escáner a mano sin cambiar de grupo. En el Manual, "Auto" dispara solo
       * cuando la hoja está lista. */}
      {conEscaner && (
        <button
          type="button" aria-pressed={escanerActivado} onClick={() => setEscanerActivado((v) => !v)}
          className={`${CHIP} ${escanerActivado ? 'bg-[var(--color-info-bg)]' : 'border border-white/25'}`}
        >
          Escáner {escanerActivado ? 'ON' : 'OFF'}
        </button>
      )}
      {guiando && (
        <button
          type="button" aria-pressed={auto} onClick={() => setAuto((v) => !v)} title="Dispara solo cuando la hoja está lista"
          className={`${CHIP} ${auto ? 'bg-[var(--color-info-bg)]' : 'border border-white/25'}`}
        >
          Auto {auto ? 'ON' : 'OFF'}
        </button>
      )}
    </div>
  )

  // La última toma con el total: al tocarla se abre la tira (ver, reordenar, borrar).
  const ultima = tomas.at(-1)
  const conErrorDeSubida = tomas.some((t) => estadoPorId[t.id] === 'error')
  const controles = (
    <div className="flex items-center justify-between px-7">
      <button
        type="button" aria-label={`Ver lo tomado: ${tomas.length}`} aria-expanded={verTira} disabled={!ultima}
        onClick={() => setVerTira((v) => !v)}
        className={`relative h-[52px] w-[52px] shrink-0 rounded-full border-2 bg-white/10 ${ultima ? 'border-white' : 'border-white/30'} ${conErrorDeSubida ? 'ring-2 ring-[var(--color-danger)]' : ''}`}
      >
        {ultima && (ultima.video
          ? <span aria-hidden="true" className="flex h-full w-full items-center justify-center text-xs text-white">{formatoTiempo(ultima.video.segundos)}</span>
          : <img src={ultima.url} alt="" draggable={false} className="h-full w-full rounded-full object-cover" />)}
        {ultima && (
          <span aria-hidden="true" className="absolute -right-1.5 -top-1.5 flex h-[22px] min-w-[22px] items-center justify-center rounded-full bg-[var(--color-accent-gold)] px-1 text-xs font-bold text-black">
            {tomas.length}
          </span>
        )}
      </button>
      <button
        type="button" onClick={alTocarObturador} aria-label={textoObturador} disabled={obturadorBloqueado}
        className={`camara-obturador flex h-[72px] w-[72px] shrink-0 items-center justify-center rounded-full border-4 border-white ${
          enModoVideo ? 'bg-red-600/80' : obturadorBloqueado ? 'bg-white/5 opacity-50' : hojaLista && guiando ? 'bg-[#22c55e]/70' : 'bg-white/20'
        }`}
      >
        {grabador.grabando && <span className="h-6 w-6 rounded-sm bg-white" aria-hidden="true" />}
      </button>
      {conVideo ? (
        <button
          type="button" aria-label="Video" aria-pressed={enModoVideo} disabled={grabador.grabando}
          onClick={() => setModo((m) => (m === 'video' ? 'foto' : 'video'))}
          className={`${REDONDO} h-[52px] w-[52px] text-white ${enModoVideo ? 'bg-red-600' : 'bg-white/15'}`}
        >
          <Icono d="M3 7h12v10H3zM15 11l6-3v8l-6-3" />
        </button>
      ) : <span className="w-[52px]" aria-hidden="true" />}
    </div>
  )

  const abajo = (
    <div className="flex flex-col gap-2.5 pb-3 pt-2.5">
      {verTira && tiraTomas}
      {barraLente}
      {filaTipos}
      {controles}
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
      className={`visor-oscuro camara-marco fixed inset-0 z-50 flex bg-black text-[var(--color-text)] ${apaisadaBaja ? 'flex-row' : 'flex-col'}`}
    >
      {vistaPrevia && (
        <button
          type="button" aria-label="Cerrar vista previa" onClick={() => setVistaPrevia(null)}
          className="absolute inset-0 z-10 flex items-center justify-center bg-black/90 p-2"
        >
          {vistaPrevia.video
            ? <video src={vistaPrevia.url} controls autoPlay playsInline className="max-h-full max-w-full" onClick={(e) => e.stopPropagation()} />
            : <img src={vistaPrevia.url} alt="Vista previa de la foto" className="max-h-full max-w-full object-contain" />}
        </button>
      )}
      {apaisadaBaja ? (
        <>
          <div className="flex w-72 shrink-0 flex-col overflow-y-auto">
            {barraSuperior}
            <div className="flex-1" />
            {abajo}
          </div>
          {zonaVideo}
        </>
      ) : (
        <>
          {barraSuperior}
          {zonaVideo}
          {abajo}
        </>
      )}
    </div>
  )
}

const REDONDO = 'flex h-11 w-11 shrink-0 items-center justify-center rounded-full'
const CHIP = 'min-h-10 shrink-0 whitespace-nowrap rounded-full px-3.5 text-sm'
const formatoZoom = (v: number) => (v < 1 ? v.toFixed(1).replace(/^0/, '') : Number.isInteger(v) ? String(v) : v.toFixed(1))

function Icono({ d }: { d: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  )
}
