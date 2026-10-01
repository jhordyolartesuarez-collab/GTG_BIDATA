import { useEffect, useRef } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { listarBorradores } from '../../api/drafts'
import { hidratarBorradores } from './searchWorkspace'

// ponytail: polling cada 5 s de un endpoint barato, no SSE. Un guardado o un
// borrador ajeno tarda hasta 5 s en verse; migrar al stream de TOGroup si eso
// molesta.
const CADA_MS = 5000

/** Mantiene los borradores del store iguales a los del servidor y refresca los
 * datos de producto cuando OTRO dispositivo guarda un cambio real (cambia
 * `version`, el fin del ultimo reemplazo productivo).
 *
 * `/api/drafts` es admin-only (Tanda 1, 2026-09-24): CONTROL_CALIDAD nunca
 * edita fichas, así que `enabled=false` evita el 403 en bucle. */
export function useDraftsSync(enabled: boolean = true): void {
  const qc = useQueryClient()
  const versionPrevia = useRef<string | null>(null)
  const { data } = useQuery({
    queryKey: ['drafts'],
    queryFn: ({ signal }) => listarBorradores(signal),
    refetchInterval: CADA_MS,
    // Batería (2026-10-01): con la pantalla apagada o la app en segundo plano no se
    // consulta. Al volver, TanStack refetchea solo (refetchOnWindowFocus, dato viejo).
    refetchIntervalInBackground: false,
    enabled,
  })
  useEffect(() => {
    if (!data) return
    hidratarBorradores(data.borradores)
    if (versionPrevia.current !== null && versionPrevia.current !== data.version) {
      for (const key of ['product', 'products', 'dashboard']) void qc.invalidateQueries({ queryKey: [key] })
    }
    versionPrevia.current = data.version
  }, [data, qc])
}
