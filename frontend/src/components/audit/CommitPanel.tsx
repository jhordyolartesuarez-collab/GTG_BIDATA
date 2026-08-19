import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as saveApi from '../../api/save'
import { useAuth } from '../../features/auth/AuthContext'
import { ErrorBanner } from '../feedback/StateViews'
import { StatusBadge } from '../common/StatusBadge'

const ESTADO_TONE: Record<string, 'success' | 'danger' | 'warning' | 'neutral'> = {
  COMPLETED: 'success',
  ROLLED_BACK: 'warning',
  FAILED: 'danger',
  REPLACE_DISABLED: 'neutral',
  TEMP_VERIFICATION_FAILED: 'danger',
  VALIDATION_FAILED: 'danger',
  PREVIEW_EXPIRED: 'danger',
  CONCURRENT_SOURCE_CHANGE: 'warning',
  UNCERTAIN_REQUIRES_RECONCILIATION: 'danger',
  BLOCKED_PENDING_RECONCILIATION: 'danger',
}

/** Guardado REAL. Deliberadamente incómodo: dos confirmaciones separadas y el
 * detalle exacto de lo que se va a escribir. El backend rechaza igualmente si
 * sus interruptores están en false, así que esto es una barrera de interfaz
 * sobre otra de configuración, nunca la única. */
export function CommitPanel({
  previewId,
  puedeGuardarse,
  productos,
  celdas,
  onCommitted,
}: {
  previewId: string
  puedeGuardarse: boolean
  productos: number
  celdas: number
  onCommitted?: () => void
}) {
  const { user } = useAuth()
  const [confirmadoPaso1, setConfirmadoPaso1] = useState(false)
  const [textoConfirmacion, setTextoConfirmacion] = useState('')
  const mutation = useMutation({
    mutationFn: () => saveApi.commit(previewId, user?.username ?? 'desconocido'),
    onSuccess: () => onCommitted?.(),
  })

  if (!saveApi.REAL_SAVE_ENABLED) {
    return (
      <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        <h2 className="font-semibold">Guardado real</h2>
        <p className="mt-2 text-sm text-[var(--color-text-muted)]">
          Este build se compiló con el guardado real deshabilitado. Usa el dry-run para verificar la
          operación; para aplicarla hace falta un build con el guardado real habilitado y los
          interruptores del servidor activos.
        </p>
      </div>
    )
  }

  const resultado = mutation.data
  const listoParaConfirmar = confirmadoPaso1 && textoConfirmacion.trim().toUpperCase() === 'GUARDAR'
  const deshabilitado = !previewId || !puedeGuardarse || !listoParaConfirmar || mutation.isPending

  return (
    <div className="space-y-3 rounded-lg border-2 border-[var(--color-danger)] bg-[var(--color-surface)] p-4">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold text-[var(--color-danger)]">Guardado real</h2>
        {resultado && (
          <StatusBadge label={resultado.status} tone={ESTADO_TONE[resultado.status] ?? 'neutral'} />
        )}
      </div>

      <div className="rounded-md bg-[var(--color-danger-bg)] p-3 text-sm text-[var(--color-danger)]">
        <p>
          Esto <strong>modifica el archivo Excel real</strong> configurado en el servidor.
        </p>
        <p className="mt-1">
          Se creará un respaldo verificado antes de escribir, y la operación se revierte
          automáticamente si la verificación posterior falla — pero el cambio es real.
        </p>
      </div>

      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4">
        <dt className="text-[var(--color-text-muted)]">Productos</dt>
        <dd className="tabular-nums">{productos}</dd>
        <dt className="text-[var(--color-text-muted)]">Celdas</dt>
        <dd className="tabular-nums">{celdas}</dd>
        <dt className="text-[var(--color-text-muted)]">Usuario</dt>
        <dd>{user?.username ?? '—'}</dd>
        <dt className="text-[var(--color-text-muted)]">Preview</dt>
        <dd className="truncate font-mono text-xs">{previewId.slice(0, 12)}…</dd>
      </dl>

      {!puedeGuardarse && (
        <p className="rounded-md bg-[var(--color-warning-bg)] p-2 text-sm text-[var(--color-warning)]">
          La auditoría previa tiene bloqueantes: no se puede guardar.
        </p>
      )}

      {puedeGuardarse && !resultado && (
        <div className="space-y-2">
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              checked={confirmadoPaso1}
              onChange={(e) => setConfirmadoPaso1(e.target.checked)}
              className="mt-0.5 h-4 w-4 accent-[var(--color-danger)]"
            />
            <span>
              He revisado la auditoría previa y confirmo que estos {celdas} cambios deben aplicarse al
              archivo real.
            </span>
          </label>
          <div>
            <label htmlFor="confirmar-guardar" className="block text-sm text-[var(--color-text-muted)]">
              Escribe <strong>GUARDAR</strong> para habilitar el botón
            </label>
            <input
              id="confirmar-guardar"
              type="text"
              value={textoConfirmacion}
              onChange={(e) => setTextoConfirmacion(e.target.value)}
              autoComplete="off"
              className="mt-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-sm"
            />
          </div>
        </div>
      )}

      {!resultado && (
        <button
          type="button"
          onClick={() => mutation.mutate()}
          disabled={deshabilitado}
          className="rounded-md bg-[var(--color-danger)] px-4 py-2 font-medium text-white hover:opacity-90 disabled:opacity-40"
        >
          {mutation.isPending ? 'Guardando…' : 'Guardar de verdad'}
        </button>
      )}

      {mutation.isError && <ErrorBanner error={mutation.error} />}

      {resultado && (
        <div className="space-y-2 text-sm">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
            <dt className="text-[var(--color-text-muted)]">Reemplazo realizado</dt>
            <dd>{resultado.replacement_performed ? 'Sí' : 'No'}</dd>
            <dt className="text-[var(--color-text-muted)]">Rollback</dt>
            <dd>{resultado.rollback_performed ? 'Sí' : 'No'}</dd>
            <dt className="text-[var(--color-text-muted)]">Respaldo creado</dt>
            <dd>{resultado.backup_created ? 'Sí' : 'No'}</dd>
            <dt className="text-[var(--color-text-muted)]">Operación</dt>
            <dd className="truncate font-mono text-xs">{resultado.operation_id}</dd>
          </dl>
          <details>
            <summary className="cursor-pointer text-[var(--color-text-muted)]">Transiciones</summary>
            <ol className="mt-1 space-y-0.5 text-xs">
              {resultado.transitions.map((t, i) => (
                <li key={`${t.estado}-${i}`}>
                  <span className="font-mono">{t.timestamp}</span> — {t.estado}
                </li>
              ))}
            </ol>
          </details>
          {resultado.errors.length > 0 && (
            <ul className="rounded-md bg-[var(--color-danger-bg)] p-2 text-[var(--color-danger)]">
              {resultado.errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
