import { useEffect, useRef, useState } from 'react'
import { DURA, puedeMoverse } from '../utils/movimiento'

/** Cuenta hasta `n` desde lo último que mostró (sin animaciones, de una vez). */
export function useContador(n: number): number {
  const [valor, setValor] = useState(() => (puedeMoverse() ? 0 : n))
  const desde = useRef(valor)
  useEffect(() => {
    const duracion = puedeMoverse() ? DURA * 2.2 : 0
    const inicio = desde.current
    let t0 = 0
    let raf = 0
    const paso = (t: number) => {
      t0 ||= t
      const p = duracion ? Math.min(1, (t - t0) / duracion) : 1
      const v = Math.round(inicio + (n - inicio) * (1 - (1 - p) ** 3))
      setValor(v)
      desde.current = v
      if (p < 1) raf = requestAnimationFrame(paso)
    }
    raf = requestAnimationFrame(paso)
    return () => cancelAnimationFrame(raf)
  }, [n])
  return valor
}
