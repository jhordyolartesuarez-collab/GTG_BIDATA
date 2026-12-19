import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './AuthContext'
import { LoadingBlock } from '../../components/feedback/StateViews'
import { AppShell } from '../../components/layout/AppShell'
import { RUTA_CAMBIO_PASSWORD, rutaBasePorRol } from './rutas'

function useSesionVerificada(): { listo: false } | { listo: true; autenticado: boolean; debeCambiar: boolean } {
  const { user, loading } = useAuth()
  if (loading) return { listo: false }
  return { listo: true, autenticado: user != null, debeCambiar: Boolean(user?.debe_cambiar_password) }
}

/** Rol por defecto de una ruta sin `roles` explícito: solo ADMINISTRADOR --
 * preserva el comportamiento de antes de CONTROL_CALIDAD (sección "rol
 * CONTROL_CALIDAD" del encargo) sin tener que tocar cada <ProtectedRoute>
 * existente en router.tsx, solo las pocas que se abren explícitamente. */
const ROLES_POR_DEFECTO = ['ADMINISTRADOR']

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

  // Contraseña temporal (Fase 3): solo la pantalla para cambiarla, y SIN el
  // menú (sus consultas darían 403 CAMBIO_DE_CONTRASENA_REQUERIDO). El backend
  // aplica la misma barrera por su cuenta.
  if (user.debe_cambiar_password) {
    if (location.pathname !== RUTA_CAMBIO_PASSWORD) return <Navigate to={RUTA_CAMBIO_PASSWORD} replace />
    return <>{children}</>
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
  const viendoComo = useAuth().user?.viendo_como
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

  if (sesion.debeCambiar) return <Navigate to={RUTA_CAMBIO_PASSWORD} replace />

  return (
    <>
      {viendoComo && (
        // Flotante: la ventana del packing ocupa toda la pantalla y taparía una franja normal.
        <p className="pointer-events-none fixed left-1/2 top-16 z-50 w-max max-w-[calc(100%-2rem)] -translate-x-1/2 rounded-full bg-[var(--color-warning-bg)] px-4 py-1 text-center text-xs font-medium text-[var(--color-warning)] shadow print:hidden">
          VIENDO COMO {viendoComo.replaceAll('_', ' ')} — NO SE GUARDA NADA
        </p>
      )}
      {children}
    </>
  )
}
