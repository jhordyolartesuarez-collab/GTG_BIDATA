// Una lista que se mueve: entra en cascada, lo que se quita sale de costado y lo demás se acomoda.
import { useLayoutEffect, useRef, type HTMLAttributes } from 'react'
import { SALE, animar, cascada, puedeMoverse } from '../../utils/movimiento'

/** Con más filas que esto no se mide nada: se mueve solo la entrada. */
const MAXIMO = 60

interface Sitio { x: number; y: number; ancho: number; alto: number }

export function ListaViva({ como: Etiqueta = 'ul', className = '', ...props }: HTMLAttributes<HTMLElement> & { como?: 'ul' | 'ol' | 'div' | 'tbody' }) {
  const ref = useRef<HTMLElement>(null)
  const sitios = useRef<Map<HTMLElement, Sitio> | null>(null)

  // Sin dependencias a propósito: compara en cada pintada dónde quedó cada fila.
  useLayoutEffect(() => {
    const lista = ref.current
    if (!lista || !puedeMoverse()) return
    const hijos = [...lista.children].filter((h): h is HTMLElement => h instanceof HTMLElement && !h.dataset.seVa)
    const viejos = sitios.current
    if (!viejos) cascada(hijos)
    sitios.current = new Map()
    if (hijos.length > MAXIMO) return
    for (const h of hijos) sitios.current.set(h, { x: h.offsetLeft, y: h.offsetTop, ancho: h.offsetWidth, alto: h.offsetHeight })
    if (!viejos || viejos.size === 0) return
    const quitados = [...viejos.keys()].filter((h) => !sitios.current!.has(h))
    const nuevos = hijos.filter((h) => !viejos.has(h))
    // Cambió la lista entera (un filtro, otra página): no es quitar ni mover.
    if (quitados.length > 3 || nuevos.length > 3 || quitados.length + nuevos.length >= viejos.size + hijos.length) return
    for (const h of hijos) {
      const v = viejos.get(h)
      const s = sitios.current.get(h)!
      if (v && (v.x !== s.x || v.y !== s.y)) animar(h, [{ transform: `translate(${v.x - s.x}px, ${v.y - s.y}px)` }, {}])
    }
    for (const h of nuevos) animar(h, [{ opacity: 0, transform: 'translateY(60px) scale(0.8)' }, {}])
    // Una fila de tabla fuera de su tabla pierde las columnas: sale sin animarse.
    if (lista.tagName !== 'TBODY') for (const h of quitados) despedir(lista, h, viejos.get(h)!)
  })

  const E = Etiqueta as 'ul'
  // `relative`: las filas se miden siempre desde la lista, aunque lo de afuera se esté moviendo.
  return <E ref={ref as React.RefObject<HTMLUListElement>} className={`relative ${className}`} {...props} />
}

function despedir(lista: HTMLElement, fila: HTMLElement, s: Sitio) {
  if (fila.isConnected || fila.querySelector('video, iframe')) return
  fila.style.animation = 'none' // al volver repetiría su entrada
  const a = animar(fila, [{}, { opacity: 0, transform: 'translateX(120%)' }], SALE + 60, { easing: 'cubic-bezier(0.3, 0, 1, 1)', fill: 'both' })
  if (!a) return
  fila.dataset.seVa = '1'
  fila.inert = true
  fila.setAttribute('aria-hidden', 'true')
  // `offsetLeft/Top` se miden desde el mismo sitio que usa `position: absolute`.
  Object.assign(fila.style, { position: 'absolute', left: `${s.x}px`, top: `${s.y}px`, width: `${s.ancho}px`, height: `${s.alto}px`, margin: '0', pointerEvents: 'none' })
  lista.prepend(fila) // adelante: al final cambiaría el margen de la última
  a.onfinish = () => fila.remove()
  a.oncancel = () => fila.remove()
}
