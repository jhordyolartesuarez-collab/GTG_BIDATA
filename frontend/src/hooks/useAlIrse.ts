import { useLayoutEffect, type RefObject } from 'react'
import { alIrse } from '../utils/movimiento'

/** Lo que se cierra (ventana, menú, hoja) se va con movimiento en vez de desaparecer. */
export function useAlIrse(ref: RefObject<HTMLElement | null>) {
  useLayoutEffect(() => {
    const el = ref.current
    return () => alIrse(el)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- una vez por apertura, como useFocusTrap.
  }, [])
}
