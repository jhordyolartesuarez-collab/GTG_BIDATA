// Con el dedo, sobre un mensaje: mantenerlo apretado abre su menú y arrastrarlo a la derecha lo responde.
import { useRef, type PointerEvent } from 'react'

const APRETADO_MS = 450
const SE_MOVIO = 10
const RESPONDE = 60

/** Al abrir el menú con el dedo todavía apoyado, el toque que sigue no es para lo que aparece debajo. */
function ignorarEsteToque() {
  const tragar = (e: Event) => { e.preventDefault(); e.stopPropagation() }
  document.addEventListener('click', tragar, { capture: true, once: true })
  document.addEventListener('pointerdown', () => document.removeEventListener('click', tragar, true), { capture: true, once: true })
}

export function useGestos(onMenu: () => void, onResponder: () => void) {
  const toque = useRef<{ x: number; y: number; dx: number; reloj: number } | null>(null)
  const soltar = (e: PointerEvent<HTMLElement>) => {
    if (toque.current) clearTimeout(toque.current.reloj)
    toque.current = null
    e.currentTarget.style.transform = ''
  }
  return {
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      if (e.pointerType !== 'touch' || !e.isPrimary) return
      const reloj = window.setTimeout(() => {
        toque.current = null
        navigator.vibrate?.(12)
        ignorarEsteToque()
        onMenu()
      }, APRETADO_MS)
      toque.current = { x: e.clientX, y: e.clientY, dx: 0, reloj }
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      const t = toque.current
      if (!t) return
      const dx = e.clientX - t.x
      const dy = Math.abs(e.clientY - t.y)
      if (Math.abs(dx) > SE_MOVIO || dy > SE_MOVIO) clearTimeout(t.reloj)
      t.dx = dx > SE_MOVIO && dx > dy * 1.5 ? dx : 0
      e.currentTarget.style.transform = t.dx ? `translateX(${Math.min(t.dx - SE_MOVIO, RESPONDE + 10)}px)` : ''
    },
    onPointerUp: (e: PointerEvent<HTMLElement>) => {
      if (toque.current && toque.current.dx >= RESPONDE) onResponder()
      soltar(e)
    },
    onPointerCancel: soltar,
  }
}
