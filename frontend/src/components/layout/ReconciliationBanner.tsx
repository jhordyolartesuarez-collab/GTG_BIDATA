import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import * as reconciliationApi from '../../api/reconciliation'
import { useAuth } from '../../features/auth/AuthContext'

/**
 * Aviso global de conciliación pendiente (sección 18 del encargo).
 *
 * Informa, NO bloquea la navegación: leer, buscar, ver el dashboard, el
 * historial y el propio diagnóstico siguen disponibles. Lo único bloqueado es
 * un guardado nuevo, y eso lo impone el backend, no este banner.
 *
 * Comparte `queryKey` con el Centro de conciliación, así que al resolver una
 * operación desaparece solo (la página invalida esa clave) sin recargar.
 */
export function ReconciliationBanner() {
  const { user } = useAuth()
  const query = useQuery({
    queryKey: ['reconciliation', 'pending'],
    queryFn: ({ signal }) => reconciliationApi.pendientes(signal),
    // Un fallo aquí no debe llenar la pantalla de errores: sin dato, no hay
    // banner, y el backend sigue bloqueando igual el guardado.
    retry: false,
    // Admin-only en el backend (Tanda 1, 2026-09-24): CONTROL_CALIDAD nunca
    // guarda, así que ni consulta el endpoint (evita el 403 en bucle).
    enabled: user?.role === 'ADMINISTRADOR',
  })

  // El mantenimiento tiene prioridad: es un bloqueo deliberado y en curso, no
  // una duda sobre los datos. Mostrar los dos avisos a la vez solo confundiría
  // sobre qué hay que hacer.
  if (query.data?.mantenimiento_activo) {
    return (
      <div
        role="status"
        data-mascota-aviso="Mantenimiento en curso"
        data-mascota-gravedad="media"
        data-mascota-detalle="Los guardados reales están bloqueados un rato. Puedes seguir consultando."
        className="flex flex-wrap items-center gap-2 border-b border-[var(--color-info)] bg-[var(--color-info-bg)] px-4 py-2 text-sm text-[var(--color-info)]"
      >
        <span className="font-medium">
          <span aria-hidden="true">🛠️</span>{' '}
          {query.data.mantenimiento_mensaje ??
            'Mantenimiento de integridad en curso. Los guardados reales están temporalmente bloqueados.'}
        </span>
        <span>
          La consulta, la búsqueda, el dashboard, la ficha y el historial siguen disponibles.
        </span>
      </div>
    )
  }

  if (!query.data?.bloqueo_activo) return null
  const revisar = query.data.operacion_bloqueante
    ? `/administracion/conciliacion/${encodeURIComponent(query.data.operacion_bloqueante)}`
    : '/administracion/conciliacion'

  return (
    <div
      role="status"
      data-mascota-aviso="Hay una operación pendiente de revisión"
      data-mascota-gravedad="alta"
      data-mascota-detalle="Los guardados nuevos están bloqueados hasta revisarla. Toca «Revisar operación»."
      data-mascota-ir={revisar}
      className="flex flex-wrap items-center gap-2 border-b border-[var(--color-danger)] bg-[var(--color-danger-bg)] px-4 py-2 text-sm text-[var(--color-danger)]"
    >
      <span className="font-medium">
        <span aria-hidden="true">🔒</span> Hay una operación pendiente de revisión. Los nuevos
        guardados están temporalmente bloqueados.
      </span>
      <Link
        to={revisar}
        className="min-h-[32px] rounded-md border border-current px-2.5 py-1 font-medium"
      >
        Revisar operación
      </Link>
      <Link to="/historial" className="min-h-[32px] px-1 py-1 underline">
        Ver historial
      </Link>
    </div>
  )
}
