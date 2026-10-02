import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useQuery } from '@tanstack/react-query'
import * as statusApi from '../../api/status'
import { LoadingBlock, ErrorBanner } from '../../components/feedback/StateViews'
import { StatusBadge } from '../../components/common/StatusBadge'
import { useTheme, type ThemePreference } from '../../hooks/useThemePreference'

const THEME_OPTIONS: { id: ThemePreference; label: string }[] = [
  { id: 'sol', label: 'Sol' },
  { id: 'terra', label: 'Terra' },
  { id: 'luna', label: 'Luna' },
  { id: 'cristal', label: 'Cristal' },
  { id: 'auto', label: 'Predeterminado del dispositivo' },
]

/** También en la página de cuenta: es la única que ven todos los roles. */
export function ThemeCard() {
  const { preference, setPreference } = useTheme()
  return (
    <div className="card-surface">
      <h2 className="font-semibold">Preferencias</h2>
      <p className="mt-1 text-sm text-[var(--color-text-muted)]">Tema visual, guardado solo en este dispositivo.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {THEME_OPTIONS.map((opt) => (
          <button
            key={opt.id}
            type="button"
            aria-pressed={preference === opt.id}
            onClick={() => setPreference(opt.id)}
            className={`min-h-11 rounded-md border px-3 text-sm ${
              preference === opt.id
                ? 'border-[var(--color-info)] bg-[var(--color-info-bg)] font-medium text-[var(--color-info)]'
                : 'border-[var(--color-border)]'
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>
    </div>
  )
}

function Row({
  label,
  ok,
  okLabel = 'SÍ',
  badLabel = 'NO',
}: {
  label: string
  ok: boolean
  okLabel?: string
  badLabel?: string
}) {
  return (
    <div className="flex items-center justify-between border-t border-[var(--color-border)] py-2 text-sm first:border-t-0">
      <span>{label}</span>
      <StatusBadge label={ok ? okLabel : badLabel} tone={ok ? 'success' : 'neutral'} />
    </div>
  )
}

export function StatusPage() {
  useDocumentTitle('Estado técnico')
  const query = useQuery({
    queryKey: ['status', 'technical'],
    queryFn: ({ signal }) => statusApi.technicalStatus(signal),
  })

  if (query.isLoading) return <LoadingBlock label="Cargando estado técnico…" />
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  const s = query.data!

  return (
    <div className="page-shell space-y-4">
      <h1 className="page-title">Estado técnico</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        Solo informativo. Las rutas, `WRITE_ENABLED`, `ALLOW_ORIGINAL_REPLACEMENT` y la ruta de producción son
        configuración administrativa del servidor -- no se pueden cambiar desde aquí.
      </p>

      <ThemeCard />

      <div className="card-surface">
        <h2 className="font-semibold">Backend</h2>
        <Row label="Backend disponible" ok={s.backend_disponible} />
        <div className="flex items-center justify-between border-t border-[var(--color-border)] py-2 text-sm">
          <span>Versión de backend</span>
          <span className="font-mono text-xs">{s.version_backend}</span>
        </div>
        <div className="flex items-center justify-between border-t border-[var(--color-border)] py-2 text-sm">
          <span>Versión de frontend</span>
          <span className="font-mono text-xs">{import.meta.env.VITE_APP_NAME ?? 'GTG.BIDATA'} 0.6.0</span>
        </div>
        <Row label="Caché de BD_PRODUCTOS activa" ok={s.cache_bd_productos_activa} />
        <Row label="Caché de ZK activa" ok={s.cache_zk_activa} />
        <div className="flex items-center justify-between border-t border-[var(--color-border)] py-2 text-sm">
          <span>Locks activos</span>
          <span className="font-semibold">{s.locks_activos}</span>
        </div>
      </div>

      <div className="card-surface">
        <h2 className="font-semibold">Fuentes de datos</h2>
        <Row label={`${s.excel_principal.nombre_archivo} accesible`} ok={s.excel_principal.disponible} />
        <Row label={`${s.excel_zk.nombre_archivo} accesible`} ok={s.excel_zk.disponible} />
        {s.excel_principal.hash_prefijo && (
          <div className="flex items-center justify-between border-t border-[var(--color-border)] py-2 text-sm">
            <span>Prefijo de hash (Excel principal)</span>
            <span className="font-mono text-xs">{s.excel_principal.hash_prefijo}</span>
          </div>
        )}
      </div>

      <div className="card-surface">
        <h2 className="font-semibold">Guardado seguro</h2>
        <Row label="Modo solo lectura" ok={s.modo_solo_lectura} />
        <Row label="WRITE_ENABLED" ok={s.write_enabled} okLabel="true" badLabel="false" />
        <Row
          label="ALLOW_ORIGINAL_REPLACEMENT"
          ok={s.allow_original_replacement}
          okLabel="true"
          badLabel="false"
        />
        <Row label="DRY_RUN" ok={s.dry_run} okLabel="true" badLabel="false" />
        <Row label="Commit habilitado" ok={s.commit_habilitado} />
        {s.ultima_operacion && (
          <div className="flex items-center justify-between border-t border-[var(--color-border)] py-2 text-sm">
            <span>Última operación</span>
            <span className="font-mono text-xs">
              {s.ultima_operacion} ({s.ultima_operacion_estado})
            </span>
          </div>
        )}
      </div>
    </div>
  )
}
