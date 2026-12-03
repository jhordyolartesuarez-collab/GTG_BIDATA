import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { crecerFoto } from '../../utils/movimiento'
import {
  escalaReal, limitarDesplazamiento, zoomAlrededorDe, zoomOriginal, type Medidas, type Vista,
} from './zoomPan'
import { ZonasPaso } from './ZonasPaso'

/** Una foto del visor. `src` es la que se ve de entrada; `srcInicial` la miniatura
 * que el usuario ya tenía en pantalla (y el navegador ya tiene en caché) para no
 * dejar el visor negro mientras baja la grande; `srcOriginal` el archivo guardado
 * sin reducir, que se pide recién cuando el usuario toca "Tamaño original". Sin
 * `srcOriginal`, `src` ya ES el original. */
export interface ItemVisor {
  src: string
  srcInicial?: string
  srcOriginal?: string
  /** Nombre sugerido al descargar. */
  nombre?: string
}

const VISTA_AJUSTADA: Vista = { zoom: 1, x: 0, y: 0 }
const PASO_ZOOM = 1.5
const TAP_DOBLE_MS = 300
const MOVIMIENTO_TAP_PX = 8
const SWIPE_MIN_PX = 60

/** Visor de fotos a pantalla completa, para ver la foto tal cual se guardó:
 * acercar con pellizco o rueda, arrastrar, doble toque para pasar del ajuste al
 * tamaño original (1 píxel de la foto por píxel de pantalla), pasar a la
 * siguiente con un deslizamiento o las flechas, y descargar el archivo. */
export function VisorImagen({ items, inicio = 0, onCerrar }: { items: ItemVisor[]; inicio?: number; onCerrar: () => void }) {
  const contenedorRef = useRef<HTMLDivElement>(null)
  const areaRef = useRef<HTMLDivElement>(null)
  const [indice, setIndice] = useState(Math.min(Math.max(inicio, 0), Math.max(items.length - 1, 0)))
  const item = items[indice]
  // Índice de la foto cuyo original ya se pidió (al pasar a otra vuelve a la versión normal).
  const [originalDe, setOriginalDe] = useState<number | null>(null)
  const [cargadas, setCargadas] = useState<ReadonlySet<string>>(new Set())
  const [nat, setNat] = useState({ w: 0, h: 0 })
  const [caja, setCaja] = useState({ ancho: 0, alto: 0 })
  const [vista, setVista] = useState<Vista>(VISTA_AJUSTADA)
  const [pista, setPista] = useState(true)
  const originalPendiente = useRef(false)
  useFocusTrap(contenedorRef, onCerrar)
  useLayoutEffect(() => crecerFoto(areaRef.current!, contenedorRef.current!), [])

  const usarOriginal = originalDe === indice && Boolean(item?.srcOriginal)
  const objetivo = usarOriginal ? item.srcOriginal! : item?.src
  const medidas: Medidas = { ancho: caja.ancho, alto: caja.alto, imgAncho: nat.w, imgAlto: nat.h }
  const escala = escalaReal(medidas, vista.zoom)

  // Precarga lo que se quiere ver: mientras baja se sigue mostrando lo anterior.
  useEffect(() => {
    if (!objetivo) return
    let cancelado = false
    const img = new Image()
    img.onload = () => { if (!cancelado) setCargadas((prev) => new Set(prev).add(objetivo)) }
    img.src = objetivo
    return () => { cancelado = true }
  }, [objetivo])

  useEffect(() => {
    const id = window.setTimeout(() => setPista(false), 5000)
    return () => window.clearTimeout(id)
  }, [])

  // Tamaño del área visible (para saber cuánto es "ajustar a la pantalla").
  useEffect(() => {
    const area = areaRef.current
    if (!area) return
    const medir = () => setCaja({ ancho: area.clientWidth, alto: area.clientHeight })
    medir()
    if (typeof ResizeObserver === 'undefined') return
    const observador = new ResizeObserver(medir)
    observador.observe(area)
    return () => observador.disconnect()
  }, [])

  const ajustar = useCallback(() => setVista(VISTA_AJUSTADA), [])

  const ir = useCallback((destino: number) => {
    if (destino < 0 || destino >= items.length) return
    setIndice(destino)
    setVista(VISTA_AJUSTADA)
    setNat({ w: 0, h: 0 })
    originalPendiente.current = false
  }, [items.length])

  const acercar = (factor: number) => setVista((v) => zoomAlrededorDe(medidas, v, v.zoom * factor, 0, 0))

  const verOriginal = () => {
    if (!item) return
    if (item.srcOriginal && originalDe !== indice) {
      // El archivo grande todavía no está aquí: se pide y, al cargar, se pasa a 1:1.
      originalPendiente.current = !cargadas.has(item.srcOriginal)
      setOriginalDe(indice)
      if (!originalPendiente.current) setVista((v) => zoomAlrededorDe(medidas, v, zoomOriginal(medidas), 0, 0))
      return
    }
    setVista((v) => zoomAlrededorDe(medidas, v, zoomOriginal(medidas), 0, 0))
  }

  const alCargar = (e: React.SyntheticEvent<HTMLImageElement>) => {
    const img = e.currentTarget
    const nuevo = { w: img.naturalWidth, h: img.naturalHeight }
    setNat(nuevo)
    if (originalPendiente.current && usarOriginal && img.getAttribute('src') === item.srcOriginal) {
      originalPendiente.current = false
      const m = { ...medidas, imgAncho: nuevo.w, imgAlto: nuevo.h }
      setVista((v) => zoomAlrededorDe(m, v, zoomOriginal(m), 0, 0))
    }
  }

  // Teclado: flechas para pasar de foto, + - 0 1 para el zoom (Escape ya lo maneja useFocusTrap).
  useEffect(() => {
    const alTeclear = (e: KeyboardEvent) => {
      if (e.key === 'ArrowLeft') ir(indice - 1)
      else if (e.key === 'ArrowRight') ir(indice + 1)
      else if (e.key === '+' || e.key === '=') setVista((v) => zoomAlrededorDe(medidas, v, v.zoom * PASO_ZOOM, 0, 0))
      else if (e.key === '-') setVista((v) => zoomAlrededorDe(medidas, v, v.zoom / PASO_ZOOM, 0, 0))
      else if (e.key === '0') ajustar()
    }
    window.addEventListener('keydown', alTeclear)
    return () => window.removeEventListener('keydown', alTeclear)
  })

  // Rueda del ratón: acerca o aleja donde está el cursor. Sin `passive` para poder
  // evitar que la página de abajo se desplace.
  useEffect(() => {
    const area = areaRef.current
    if (!area) return
    const alRodar = (e: WheelEvent) => {
      e.preventDefault()
      const r = area.getBoundingClientRect()
      const px = e.clientX - r.left - r.width / 2
      const py = e.clientY - r.top - r.height / 2
      setVista((v) => zoomAlrededorDe(medidas, v, v.zoom * Math.exp(-e.deltaY * 0.0015), px, py))
    }
    area.addEventListener('wheel', alRodar, { passive: false })
    return () => area.removeEventListener('wheel', alRodar)
  })

  // Gestos con el dedo o el ratón: un puntero arrastra (si está ampliada) o desliza a la
  // otra foto (si no); dos punteros pellizcan; dos toques seguidos alternan ajuste / original.
  const punteros = useRef(new Map<number, { x: number; y: number }>())
  const pellizco = useRef<{ distancia: number; zoom: number } | null>(null)
  const arrastre = useRef<{ x: number; y: number; vx: number; vy: number; movido: boolean } | null>(null)
  const ultimoToque = useRef(0)

  const relativoAlCentro = (clientX: number, clientY: number) => {
    const r = areaRef.current!.getBoundingClientRect()
    return { x: clientX - r.left - r.width / 2, y: clientY - r.top - r.height / 2 }
  }

  const alBajar = (e: React.PointerEvent) => {
    e.currentTarget.setPointerCapture?.(e.pointerId)
    punteros.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    if (punteros.current.size === 2) {
      const [a, b] = [...punteros.current.values()]
      pellizco.current = { distancia: Math.hypot(a.x - b.x, a.y - b.y) || 1, zoom: vista.zoom }
      arrastre.current = null
    } else {
      arrastre.current = { x: e.clientX, y: e.clientY, vx: vista.x, vy: vista.y, movido: false }
    }
  }

  const alMover = (e: React.PointerEvent) => {
    if (!punteros.current.has(e.pointerId)) return
    punteros.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    if (punteros.current.size === 2 && pellizco.current) {
      const [a, b] = [...punteros.current.values()]
      const distancia = Math.hypot(a.x - b.x, a.y - b.y)
      const centro = relativoAlCentro((a.x + b.x) / 2, (a.y + b.y) / 2)
      const zoomNuevo = pellizco.current.zoom * (distancia / pellizco.current.distancia)
      setVista((v) => zoomAlrededorDe(medidas, v, zoomNuevo, centro.x, centro.y))
      return
    }
    const ar = arrastre.current
    if (!ar) return
    const dx = e.clientX - ar.x
    const dy = e.clientY - ar.y
    if (Math.hypot(dx, dy) > MOVIMIENTO_TAP_PX) ar.movido = true
    if (vista.zoom > 1) setVista((v) => ({ ...v, ...limitarDesplazamiento(medidas, v.zoom, ar.vx + dx, ar.vy + dy) }))
  }

  const alSoltar = (e: React.PointerEvent) => {
    const estaba = punteros.current.delete(e.pointerId)
    pellizco.current = null
    const ar = arrastre.current
    if (!estaba || !ar || punteros.current.size > 0) return
    arrastre.current = null
    const dx = e.clientX - ar.x
    const dy = e.clientY - ar.y
    if (!ar.movido) {
      // Un toque: dos seguidos pasan del ajuste al tamaño original (en el punto tocado) y vuelta.
      const ahora = Date.now()
      if (ahora - ultimoToque.current < TAP_DOBLE_MS) {
        ultimoToque.current = 0
        const c = relativoAlCentro(e.clientX, e.clientY)
        setVista((v) => (v.zoom > 1 ? VISTA_AJUSTADA : zoomAlrededorDe(medidas, v, zoomOriginal(medidas), c.x, c.y)))
      } else {
        ultimoToque.current = ahora
      }
      return
    }
    if (vista.zoom === 1 && Math.abs(dx) > SWIPE_MIN_PX && Math.abs(dx) > Math.abs(dy) * 2) ir(indice + (dx < 0 ? 1 : -1))
  }

  if (!item) return null
  const visible = cargadas.has(objetivo)
    ? objetivo
    : item.srcInicial && !cargadas.has(item.src) ? item.srcInicial : item.src
  const cargandoOriginal = usarOriginal && !cargadas.has(item.srcOriginal!)
  const hayVarias = items.length > 1
  const porcentaje = nat.w > 0 ? `${Math.round(escala * 100)} %` : ''
  const enOriginal = nat.w > 0 && Math.abs(escala - 1) < 0.01
  const boton = 'btn-secondary min-h-11 min-w-11 bg-black/60 px-2 text-white'

  return (
    <div
      ref={contenedorRef} data-quieto="" role="dialog" aria-modal="true" aria-label="Vista previa de la foto"
      className="fixed inset-0 z-50 flex select-none flex-col bg-black text-white"
    >
      <div className="flex items-center justify-end gap-1 p-2">
        <button type="button" className={boton} aria-label="Alejar" onClick={() => acercar(1 / PASO_ZOOM)}>−</button>
        <button type="button" className={boton} aria-label="Acercar" onClick={() => acercar(PASO_ZOOM)}>+</button>
        <button type="button" className={boton} aria-label="Ajustar a la pantalla" onClick={ajustar}>
          <span aria-hidden="true">⤢</span><span className="ml-1 hidden sm:inline">Ajustar</span>
        </button>
        <button type="button" className={`${boton} ${enOriginal ? 'ring-2 ring-[var(--color-accent-gold)]' : ''}`} aria-label="Tamaño original" aria-pressed={enOriginal} onClick={verOriginal}>
          1:1<span className="ml-1 hidden sm:inline">Original</span>
        </button>
        <a
          className={`${boton} inline-flex items-center justify-center`} aria-label="Descargar foto"
          href={item.srcOriginal ?? item.src} download={item.nombre ?? true}
        >
          ⬇
        </a>
        <button type="button" className={boton} aria-label="Cerrar vista previa" onClick={onCerrar}>✕</button>
      </div>

      <div
        ref={areaRef} data-testid="area-visor"
        className="relative flex flex-1 touch-none items-center justify-center overflow-hidden"
        style={{ cursor: vista.zoom > 1 ? 'grab' : 'zoom-in' }}
        onPointerDown={alBajar} onPointerMove={alMover} onPointerUp={alSoltar} onPointerCancel={alSoltar}
      >
        <img
          src={visible} alt="" draggable={false} onLoad={alCargar}
          className="max-h-none max-w-none shrink-0"
          style={{
            transform: `translate(${vista.x}px, ${vista.y}px) scale(${escala})`,
            opacity: nat.w > 0 ? 1 : 0,
          }}
        />
        {cargandoOriginal && (
          <p className="absolute bottom-3 rounded bg-black/70 px-3 py-1 text-sm" role="status">Cargando el original…</p>
        )}
        {/* Ampliada, los lados son para arrastrar la foto: las zonas vuelven al ajustarla. */}
        {hayVarias && vista.zoom === 1 && (
          <ZonasPaso onMover={(paso) => ir(indice + paso)} anterior={indice > 0} siguiente={indice < items.length - 1} />
        )}
      </div>

      {/* Dónde estoy (foto N de M), a cuánto está (100 % = tamaño original) y qué tan grande es el archivo. */}
      <p className="flex flex-wrap items-center justify-center gap-x-3 p-1 text-xs text-white/80" aria-live="polite">
        {hayVarias && <span className="font-medium text-white">{indice + 1} de {items.length}</span>}
        {porcentaje && <span>{enOriginal ? '100 % · tamaño original' : porcentaje}</span>}
        {nat.w > 0 && <span>{nat.w} × {nat.h} px</span>}
        {pista && <span className="text-white/60">Pellizca o usa la rueda para acercar · doble toque = tamaño original{hayVarias ? ' · toca un lado o desliza para cambiar de foto' : ''}</span>}
      </p>
    </div>
  )
}
