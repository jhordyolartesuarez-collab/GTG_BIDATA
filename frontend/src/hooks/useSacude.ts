import { useEffect, useRef } from 'react'
import { sacudir } from '../utils/movimiento'

/** El ícono se sacude y su número rebota cuando `n` sube (no al abrir la pantalla). */
export function useSacude(n: number | undefined) {
  const icono = useRef<HTMLSpanElement>(null)
  const numero = useRef<HTMLSpanElement>(null)
  const antes = useRef(n)
  useEffect(() => {
    if (n !== undefined && antes.current !== undefined && n > antes.current) sacudir(icono.current, numero.current)
    antes.current = n
  }, [n])
  return { icono, numero }
}
