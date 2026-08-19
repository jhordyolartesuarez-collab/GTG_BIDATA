// Pantalla de cascarón cuando no se puede alcanzar el backend (sección 12
// del encargo de la fase PWA). Nunca muestra datos técnicos ni un dashboard
// cacheado -- solo un mensaje claro, sin traza técnica, con reintento
// manual. "Cogito, ergo sum" aparece aquí una sola vez, con moderación
// (sección 10: puede aparecer en el estado de servidor no disponible).
export function ServerUnavailableScreen({
  lastAttemptAt,
  retrying,
  onRetry,
}: {
  lastAttemptAt: Date | null
  retrying: boolean
  onRetry: () => void
}) {
  const sinInternet = typeof navigator !== 'undefined' && navigator.onLine === false
  const mensaje = sinInternet
    ? 'Este dispositivo no tiene conexión a Internet.'
    : 'No se pudo conectar con el servidor de GTG.BIDATA. Puede estar apagado o en la red local.'

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[var(--color-bg)] p-6 text-center text-[var(--color-text)]">
      <span aria-hidden="true" className="text-4xl">
        {sinInternet ? '📡' : '🔌'}
      </span>
      <h1 className="text-lg font-semibold">El servidor de GTG.BIDATA no está disponible</h1>
      <p className="max-w-sm text-sm text-[var(--color-text-muted)]">{mensaje}</p>
      <p className="text-xs text-[var(--color-text-muted)]" role="status" aria-live="polite">
        Estado: {sinInternet ? 'sin conexión a Internet' : 'sin respuesta del servidor'}
        {lastAttemptAt && ` · Último intento: ${lastAttemptAt.toLocaleTimeString('es-CO')}`}
      </p>
      <button
        type="button"
        onClick={onRetry}
        disabled={retrying}
        className="rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
      >
        {retrying ? 'Reintentando…' : 'Reintentar'}
      </button>
      <p className="mt-4 text-xs italic text-[var(--color-text-muted)]">Cogito, ergo sum</p>
    </div>
  )
}
