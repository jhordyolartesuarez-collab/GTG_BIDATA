// Mantener presionada una foto y arrastrarla la cambia de lugar, con el dedo o el mouse (2026-12-01).
// Mismo gesto que la tira de la cámara (CameraCapture): un toque corto sigue siendo un toque y la
// página se desplaza como siempre; recién al mantener presionado se "levanta" la foto y, mientras se
// arrastra, la lista se reordena a la vista. Al soltar, `onSoltar(desde, hasta)` con las posiciones
// originales; el orden provisional se ve hasta `reiniciar()` (cuando el servidor confirma).
import { useEffect, useId, useRef, useState } from 'react'
import type { CSSProperties, MouseEvent, PointerEvent } from 'react'

export const MANTENER_PRESIONADO_MS = 450
const bloquearDesplazamiento = (e: TouchEvent) => { if (e.cancelable) e.preventDefault() }

/** Lleva `a` al lugar que ocupa `sobre` (antes o después según de dónde venga). */
export function moverEnOrden(orden: number[], a: number, sobre: number): number[] {
  const destino = orden.indexOf(sobre)
  const nuevo = orden.filter((x) => x !== a)
  nuevo.splice(destino, 0, a)
  return nuevo
}

export function useArrastrarParaOrdenar(cantidad: number, onSoltar: (desde: number, hasta: number) => void, activo = true) {
  const lista = useId()
  const base = Array.from({ length: cantidad }, (_, i) => i)
  const [provisional, setProvisional] = useState<number[] | null>(null)
  const orden = provisional?.length === cantidad ? provisional : base
  const ordenRef = useRef(orden)
  const [arrastrando, setArrastrando] = useState<number | null>(null)
  const arrastre = useRef<number | null>(null)
  const presion = useRef<{ x: number; y: number; timer: number } | null>(null)
  const recienArrastro = useRef(false)

  useEffect(() => () => document.removeEventListener('touchmove', bloquearDesplazamiento), [])

  const ordenar = (nuevo: number[] | null) => {
    ordenRef.current = nuevo ?? base
    setProvisional(nuevo)
  }

  const terminar = () => {
    if (presion.current) window.clearTimeout(presion.current.timer)
    presion.current = null
    document.removeEventListener('touchmove', bloquearDesplazamiento)
    const desde = arrastre.current
    arrastre.current = null
    setArrastrando(null)
    if (desde === null) return
    const hasta = ordenRef.current.indexOf(desde)
    if (hasta === desde) ordenar(null)
    else onSoltar(desde, hasta)
  }

  const props = (i: number) => ({
    'data-lista-arrastre': lista,
    'data-indice': i,
    style: { WebkitTouchCallout: 'none', userSelect: 'none' } as CSSProperties,
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      recienArrastro.current = false
      if (!activo || e.button > 0 || (e.target as Element).closest('[data-no-arrastrar]')) return
      const el = e.currentTarget
      const puntero = e.pointerId
      const timer = window.setTimeout(() => {
        arrastre.current = i
        ordenRef.current = orden
        recienArrastro.current = true
        setArrastrando(i)
        document.addEventListener('touchmove', bloquearDesplazamiento, { passive: false })
        // Recién ahora: capturar en el pointerdown le robaría el clic al botón de adentro.
        try { el.setPointerCapture(puntero) } catch { /* el dedo ya lo captura solo */ }
        navigator.vibrate?.(20)
      }, MANTENER_PRESIONADO_MS)
      presion.current = { x: e.clientX, y: e.clientY, timer }
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      const a = arrastre.current
      if (a === null) {
        // Se movió antes de cumplir el tiempo: es un desplazamiento, no un arrastre.
        const p = presion.current
        if (p && Math.hypot(e.clientX - p.x, e.clientY - p.y) > 10) terminar()
        return
      }
      const sobre = (document.elementFromPoint(e.clientX, e.clientY)
        ?.closest(`[data-lista-arrastre="${lista}"]`) as HTMLElement | null)?.dataset.indice
      if (sobre === undefined || Number(sobre) === a) return
      ordenar(moverEnOrden(ordenRef.current, a, Number(sobre)))
    },
    onPointerUp: terminar,
    onPointerCancel: terminar,
    // Lo que hace el navegador con una pulsación larga o al arrastrar una imagen cortaría el gesto.
    onContextMenu: (e: MouseEvent) => e.preventDefault(),
    onDragStart: (e: MouseEvent) => e.preventDefault(),
    // El clic que sigue a soltar no debe abrir la foto.
    onClickCapture: (e: MouseEvent) => {
      if (!recienArrastro.current) return
      recienArrastro.current = false
      e.preventDefault()
      e.stopPropagation()
    },
  })

  return { orden, arrastrando, props, reiniciar: () => ordenar(null) }
}
