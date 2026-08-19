// Mide el tamaño real renderizado de un nodo -- usado para "Ajustar al
// ancho" (sección 34) y para detectar si el contenido excede el alto de una
// página A4 (sección 10/43 del encargo: "mostrar una advertencia externa" sin
// cortar el contenido).
import { useEffect, useRef, useState } from 'react'

export function useElementSize<T extends HTMLElement>() {
  const ref = useRef<T | null>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })

  useEffect(() => {
    const node = ref.current
    if (!node) return
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (!entry) return
      const box = entry.borderBoxSize?.[0]
      if (box) setSize({ width: box.inlineSize, height: box.blockSize })
      else setSize({ width: entry.contentRect.width, height: entry.contentRect.height })
    })
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  return { ref, size }
}
