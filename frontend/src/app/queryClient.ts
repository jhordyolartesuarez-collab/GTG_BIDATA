import { MutationCache, QueryClient } from '@tanstack/react-query'
import { ForbiddenError, NotAuthenticatedError } from '../api/client'
import { botonRecienTocado, celebrar } from '../utils/movimiento'

/** ✓ en el botón que guardó. Solo donde la operación lo pide con `meta.visto`: `true`, o una función que
 * mira la respuesta (un 200 puede traer un guardado a medias y eso no se celebra). */
const botones = new WeakMap<object, ReturnType<typeof botonRecienTocado>>()
const mutationCache = new MutationCache({
  onMutate: (_datos, mutacion) => {
    if (mutacion.meta?.visto) botones.set(mutacion, botonRecienTocado())
  },
  onSuccess: (respuesta, _datos, _contexto, mutacion) => {
    const visto = mutacion.meta?.visto as boolean | ((r: unknown) => boolean) | undefined
    if (typeof visto === 'function' ? visto(respuesta) : visto) celebrar(botones.get(mutacion) ?? null)
  },
})

export const queryClient = new QueryClient({
  mutationCache,
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: (failureCount, error) => {
        // Un 401 no se reintenta -- el listener de abajo (providers.tsx) ya
        // redirige a /login; reintentar solo repetiría el mismo 401. Un 403
        // tampoco -- es un permiso que no cambia entre reintentos (hallazgo
        // de la prueba de navegador 2026-09-18: /dispositivos tardaba 5-8s
        // en mostrar "no tienes permiso" porque reintentaba el 403 dos veces).
        if (error instanceof NotAuthenticatedError || error instanceof ForbiddenError) return false
        return failureCount < 2
      },
    },
    mutations: {
      retry: false,
    },
  },
})
