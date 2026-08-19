import { QueryClient } from '@tanstack/react-query'
import { NotAuthenticatedError } from '../api/client'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: (failureCount, error) => {
        // Un 401 no se reintenta -- el listener de abajo (providers.tsx) ya
        // redirige a /login; reintentar solo repetiría el mismo 401.
        if (error instanceof NotAuthenticatedError) return false
        return failureCount < 2
      },
    },
    mutations: {
      retry: false,
    },
  },
})
