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

/** Rol por defecto de una ruta sin `roles` explícito: solo ADMINISTRADOR --
 * preserva el comportamiento de antes de CONTROL_CALIDAD (sección "rol
 * CONTROL_CALIDAD" del encargo) sin tener que tocar cada <ProtectedRoute>
 * existente en router.tsx, solo las pocas que se abren explícitamente. */
const ROLES_POR_DEFECTO = ['ADMINISTRADOR']

/** A dónde mandar a un usuario autenticado que cayó en una ruta que su rol no
 * puede ver -- nunca una pantalla en blanco ni un 403 dentro de la app.
 * CONTROL_CALIDAD no tiene Dashboard ('/'), así que su base es fotos-fuentes. */
function rutaBasePorRol(role: string | undefined): string {
  return role === 'CONTROL_CALIDAD' ? '/fotos-fuentes' : '/'
}

export function ProtectedRoute({ children, roles }: { children: ReactNode; roles?: string[] }) {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingBlock label="Verificando sesión…" />
      </div>
    )
  }

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  }

  if (!(roles ?? ROLES_POR_DEFECTO).includes(user.role)) {
    return <Navigate to={rutaBasePorRol(user.role)} replace />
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
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  }

  return <>{children}</>
}
