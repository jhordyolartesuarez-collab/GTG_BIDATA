// Aviso discreto cuando se cae el tiempo real de los casos (no por un
// parpadeo: ver `useAvisoSinConexion`).
import { useAvisoSinConexion, type EstadoConexion } from './useCasosEnVivo'

export function AvisoConexion({ estado }: { estado: EstadoConexion }) {
  const mostrar = useAvisoSinConexion(estado)
  if (!mostrar) return null
  return (
    <p role="alert" className="rounded-md border border-[var(--color-warning)] bg-[var(--color-warning-bg)] px-3 py-2 text-sm text-[var(--color-warning)]">
      {estado === 'sin-red'
        ? 'Sin conexión a internet: los cambios de otras personas no llegan. Se reconectará solo al volver la red.'
        : 'Se perdió la conexión en tiempo real. Reconectando… (lo que hagas igual se guarda)'}
    </p>
  )
}
