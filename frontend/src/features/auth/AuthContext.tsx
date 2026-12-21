import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import * as authApi from '../../api/auth'
import { onUnauthenticated } from '../../api/authEvents'
import { ApiClientError } from '../../api/client'
import { lecturaDisponible } from '../../api/supabaseLectura'
import { ModoLectura } from '../../components/pwa/ModoLectura'
import { ServerUnavailableScreen } from '../../components/pwa/ServerUnavailableScreen'
import { clearSearchWorkspace } from '../search/searchWorkspace'
import { apagarAvisos } from '../../utils/pushSuscripcion'
import { olvidarRuta } from '../../app/ultimaRuta'
import { hayVerComo, quitarVerComo } from './verComo'
import type { UserPublic } from '../../types/api'

interface AuthContextValue {
  user: UserPublic | null
  loading: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => Promise<void>
  /** Vuelve a pedir /me (p. ej. tras cambiar una contraseña temporal). Opcional
   * solo para que los dobles de prueba existentes no tengan que declararla. */
  refrescarUsuario?: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

/** Sin respuesta del backend: fetch falló (0) o Cloudflare no llegó a la PC: 502/503/504 con el backend detenido, 530
 * con la PC apagada (túnel caído, error 1033) y 521 a 523 si no logra conectarse. */
const sinBackend = (err: unknown) =>
  err instanceof ApiClientError && [0, 502, 503, 504, 521, 522, 523, 530].includes(err.status)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserPublic | null>(null)
  const [loading, setLoading] = useState(true)
  // Distingue "no hay servidor" de "no hay sesión" (sección 12 del encargo
  // de la fase PWA) -- status===0 en ApiClientError significa que fetch()
  // ni siquiera obtuvo una respuesta (backend caído o sin red), nunca un
  // 401 normal de "no autenticado" (ese sí es un resultado válido de status()).
  const [serverUnreachable, setServerUnreachable] = useState(false)
  const [lastAttemptAt, setLastAttemptAt] = useState<Date | null>(null)
  const [retrying, setRetrying] = useState(false)

  // Deliberadamente NO es un useCallback compartido con el efecto de abajo
  // (react-hooks/set-state-in-effect marca como antipatrón encadenar
  // setState directamente desde una función invocada en un efecto) -- el
  // efecto de montaje de abajo tiene su propia función async inline con su
  // propio guard `active`; esta versión la usa únicamente el botón
  // "Reintentar" de ServerUnavailableScreen, disparada desde un manejador de
  // evento, nunca desde un efecto.
  const checkConnection = useCallback(async (): Promise<void> => {
    setLastAttemptAt(new Date())
    try {
      const s = await authApi.status()
      const u = s.authenticated ? await authApi.me() : null
      setUser(u)
      setServerUnreachable(false)
    } catch (err) {
      if (sinBackend(err)) {
        setServerUnreachable(true)
      } else {
        setUser(null)
        setServerUnreachable(false)
      }
    }
  }, [])

  useEffect(() => {
    let active = true
    async function checkOnMount() {
      setLastAttemptAt(new Date())
      try {
        const s = await authApi.status()
        const u = s.authenticated ? await authApi.me() : null
        if (!active) return
        setUser(u)
        setServerUnreachable(false)
      } catch (err) {
        if (!active) return
        if (sinBackend(err)) {
          setServerUnreachable(true)
        } else {
          setUser(null)
          setServerUnreachable(false)
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    void checkOnMount()
    return () => {
      active = false
    }
  }, [])

  useEffect(
    () =>
      onUnauthenticated(() => {
        setUser(null)
        clearSearchWorkspace() // sesión perdida de forma inesperada -- nunca dejar el workspace de otro usuario a la vista
      }),
    [],
  )

  // «Ver como» terminado en otra pestaña: esta ya guardaría de verdad, así que no puede seguir diciendo que no.
  const viendoComo = user?.viendo_como
  useEffect(() => {
    if (!viendoComo) return
    const alVolver = () => { if (document.visibilityState === 'visible' && !hayVerComo()) location.reload() }
    document.addEventListener('visibilitychange', alVolver)
    return () => document.removeEventListener('visibilitychange', alVolver)
  }, [viendoComo])

  const login = useCallback(async (username: string, password: string) => {
    const result = await authApi.login(username, password)
    setUser(result.user)
  }, [])

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } finally {
      // Mejor esfuerzo: cerrar sesión nunca espera ni falla por los avisos.
      void apagarAvisos(user?.username).catch(() => undefined)
      olvidarRuta()
      quitarVerComo()
      setUser(null)
      clearSearchWorkspace()
    }
  }, [user?.username])

  const refrescarUsuario = useCallback(async () => {
    setUser(await authApi.me())
  }, [])

  const retry = useCallback(async () => {
    setRetrying(true)
    try {
      await checkConnection()
    } finally {
      setRetrying(false)
    }
  }, [checkConnection])

  if (!loading && serverUnreachable) {
    if (lecturaDisponible) return <ModoLectura retrying={retrying} onRetry={() => void retry()} />
    return (
      <ServerUnavailableScreen lastAttemptAt={lastAttemptAt} retrying={retrying} onRetry={() => void retry()} />
    )
  }

  return <AuthContext.Provider value={{ user, loading, login, logout, refrescarUsuario }}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth debe usarse dentro de <AuthProvider>')
  return ctx
}
