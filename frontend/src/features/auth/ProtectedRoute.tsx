import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './AuthContext'
import { LoadingBlock } from '../../components/feedback/StateViews'
import { AppShell } from '../../components/layout/AppShell'

function useSesionVerificada(): { listo: false } | { listo: true; autenticado: boolean } {
  const { user, loading } = useAuth()
  if (loading) return { listo: false }
  return { listo: true, autenticado: user != null }
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const sesion = useSesionVerificada()
  const location = useLocation()

  if (!sesion.listo) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingBlock label="Verificando sesión…" />
      </div>
    )
  }

  if (!sesion.autenticado) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }

  return <AppShell>{children}</AppShell>
}

/** Fase 7 (plantilla de fotos-fuentes en ventana propia): misma barrera de
 * sesión que `ProtectedRoute`, pero SIN `AppShell` -- ni menú, ni header, ni
 * banners. Para rutas que se abren en una ventana propia y quieren todo el
 * espacio para su propio contenido. */
export function ProtectedRouteSinShell({ children }: { children: ReactNode }) {
  const sesion = useSesionVerificada()
  const location = useLocation()

  if (!sesion.listo) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingBlock label="Verificando sesión…" />
      </div>
    )
  }

  if (!sesion.autenticado) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }

  return <>{children}</>
}
