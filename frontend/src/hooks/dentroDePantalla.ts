// Un menú o cuadro flotante (`absolute` junto a su botón) que se abre cerca del borde queda cortado
// en el celular (visto 2026-12-01: el "⋯" de una foto de la columna izquierda abría su menú fuera de
// la pantalla). Se usa como `ref` del cuadro: al montarse, si se sale, lo corre hacia adentro con
// `translate`, que no pisa el `transform` de la animación `dropdown-enter`.
const MARGEN = 8

export function dentroDePantalla(el: HTMLElement | null): void {
  if (!el) return
  el.style.translate = ''
  const r = el.getBoundingClientRect()
  if (r.width === 0) return // sin diseño (oculto o en pruebas)
  const ancho = document.documentElement.clientWidth
  const alto = window.innerHeight
  const dx = r.left < MARGEN ? MARGEN - r.left : r.right > ancho - MARGEN ? Math.max(MARGEN - r.left, ancho - MARGEN - r.right) : 0
  const dy = r.bottom > alto - MARGEN ? Math.max(MARGEN - r.top, alto - MARGEN - r.bottom) : 0
  if (dx || dy) el.style.translate = `${Math.round(dx)}px ${Math.round(dy)}px`
}
