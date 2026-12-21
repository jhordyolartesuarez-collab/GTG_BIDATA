import { useState, type ImgHTMLAttributes } from 'react'
import { ApiClientError } from '../../api/client'

export function Skeleton({ className = 'h-24 w-full' }: { className?: string }) {
  // Tamaño fijo desde `className` (alto/ancho ya vienen del llamador) --
  // nunca causa layout shift al desmontarse y dejar el contenido real en su
  // lugar. `skeleton-loading` centraliza duración/opacidad (index.css).
  return <div className={`skeleton-loading ${className}`} aria-hidden="true" />
}

/** Una foto que tarda en llegar (carpeta de red, datos del celular): late como `Skeleton`
 * hasta que carga, así nunca queda un hueco vacío que parezca que no hay nada. Mismas props que `<img>`. */
export function ImagenCargando({ className = '', onLoad, onError, ...props }: ImgHTMLAttributes<HTMLImageElement>) {
  const [cargada, setCargada] = useState<string | undefined>()
  return (
    <img
      {...props}
      className={`${className}${cargada === props.src ? '' : ' skeleton-loading'}`}
      onLoad={(e) => { setCargada(props.src); onLoad?.(e) }}
      onError={(e) => { setCargada(props.src); onError?.(e) }}
    />
  )
}

export function LoadingBlock({ label = 'Cargando…' }: { label?: string }) {
  return (
    <div className="space-y-2 py-6" role="status" aria-live="polite">
      <span className="sr-only">{label}</span>
      <Skeleton />
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-24 w-2/3" />
    </div>
  )
}

export function EmptyState({ title, description }: { title: string; description?: string }) {
  return (
    <div className="section-enter rounded-md border border-dashed border-[var(--color-border)] p-8 text-center">
      <p className="font-semibold text-[var(--color-text)]">{title}</p>
      {description && <p className="mt-1 text-sm text-[var(--color-text-muted)]">{description}</p>}
    </div>
  )
}

/** Traduce un error del cliente HTTP a un mensaje entendible por un usuario
 * de negocio (sección 30: la interfaz nunca debe mostrar un stack trace ni
 * un código HTTP crudo sin contexto). */
export function describeApiError(err: unknown): string {
  if (err instanceof ApiClientError) {
    switch (err.status) {
      case 401:
        return 'Tu sesión expiró o no has iniciado sesión. Vuelve a iniciar sesión.'
      case 403:
        // DISPOSITIVO_NO_AUTORIZADO trae su propio mensaje explicando que hay
        // que volver a iniciar sesión -- distinto de "no tienes permiso" (rol
        // insuficiente), que sí es genérico a propósito.
        return err.codigo === 'DISPOSITIVO_NO_AUTORIZADO'
          ? err.message
          : 'No tienes permiso para realizar esta acción.'
      case 404:
        return err.message || 'No se encontró el recurso solicitado.'
      case 409:
        return `Conflicto: ${err.message}`
      case 422:
        return `Datos inválidos: ${err.message}`
      case 503:
        return `El servicio no está disponible en este momento: ${err.message}`
      case 0:
        return err.codigo === 'SIN_INTERNET' ? err.message : 'No se pudo conectar con el backend. Verifica que esté en ejecución.'
      case 530: // Cloudflare: túnel caído. Al recargar se abre el modo sin PC (AuthContext).
        return 'La PC de GTG.BIDATA está apagada. Recarga la página para seguir sin ella.'
      default:
        return err.message
    }
  }
  return err instanceof Error ? err.message : 'Ocurrió un error inesperado.'
}

export function ErrorBanner({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const requestId = error instanceof ApiClientError ? error.requestId : undefined
  return (
    <div
      role="alert"
      className="section-enter error-feedback rounded-md border border-[var(--color-danger)] bg-[var(--color-danger-bg)] p-4 text-[var(--color-danger)]"
    >
      <p className="font-semibold">No se pudo completar la operación</p>
      <p className="mt-1 text-sm">{describeApiError(error)}</p>
      {requestId && <p className="mt-1 text-xs opacity-80">Referencia para soporte: {requestId}</p>}
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 rounded-md border border-current px-3 py-1.5 text-sm font-medium hover:bg-[var(--color-neutral-bg)]"
        >
          Reintentar
        </button>
      )}
    </div>
  )
}
