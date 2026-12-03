// Una pantalla que se abre sin cambiar de dirección (un packing, un modelo): se desliza como las demás.
import { useLayoutEffect, useRef, type HTMLAttributes } from 'react'
import { entrarDentro, irseDentro } from '../../utils/movimiento'

/** `ruta`: cuál es, de afuera hacia adentro (`/a/b`); de `/a/b` a `/a` se vuelve, lo demás es avanzar.
 * Dos seguidas en el mismo sitio llevan `key` distinta. */
export function PantallaInterna({ ruta, ...props }: HTMLAttributes<HTMLDivElement> & { ruta: string }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    entrarDentro(el, ruta)
    return () => irseDentro(el)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- al aparecer y al irse, no en cada cambio.
  }, [])
  return <div ref={ref} {...props} />
}
