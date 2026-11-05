import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as saveApi from '../../api/save'
import { useAuth } from '../../features/auth/AuthContext'
import { ErrorBanner } from '../feedback/StateViews'
import { StatusBadge } from '../common/StatusBadge'
import { CommitPanel } from './CommitPanel'

const ESTADO_FINAL_TONE: Record<string, 'success' | 'danger' | 'warning' | 'neutral'> = {
  COMPLETED: 'success',
  REPLACE_DISABLED: 'neutral',
  ROLLED_BACK: 'warning',
  FAILED: 'danger',
  TEMP_VERIFICATION_FAILED: 'danger',
  VALIDATION_FAILED: 'danger',
  PREVIEW_EXPIRED: 'danger',
  CONCURRENT_SOURCE_CHANGE: 'warning',
}

/** Ensayo del guardado. Si se le pasan `productos`/`celdas`, muestra debajo el
 * panel de guardado REAL (`CommitPanel`).
 *
 * Antes había aquí un botón fijo "GUARDAR EN EXCEL — PRÓXIMAMENTE",
 * permanentemente deshabilitado, con el texto "La escritura real permanece
 * deshabilitada durante esta etapa". Desde el despliegue productivo
 * (2026-08-07) eso es FALSO: `WRITE_ENABLED`/`ALLOW_ORIGINAL_REPLACEMENT` están
 * activos y la cabecera de la aplicación anuncia "PRODUCCIÓN — ESCRITURA REAL
 * HABILITADA". Dejar ambos mensajes a la vez era la combinación incoherente que
 * el encargo prohíbe expresamente, así que ese bloque muerto se sustituyó por el
 * `CommitPanel` real, que ya existía y ya se usaba en ACTUALIZAR DATA.
 *
 * `CommitPanel` se autogestiona: si el build se compiló con
 * `VITE_ENABLE_REAL_SAVE=false` explica esa situación en vez de ofrecer el
 * botón, y el backend rechaza igualmente si sus interruptores están en false.
 * Nunca es la única barrera. */
export function DryRunPanel({
  previewId,
  puedeGuardarse,
  requiereRevision,
  productos,
  celdas,
  onCommitted,
}: {
  previewId: string
  puedeGuardarse: boolean
  /** Ver CommitPanel: bloqueantes solo de Campo/Valor, se guarda con REVISADO. */
  requiereRevision?: boolean
  productos?: number
  celdas?: number
  onCommitted?: () => void
}) {
  const { user } = useAuth()
  const [confirmado, setConfirmado] = useState(false)
  const mutation = useMutation({
    mutationFn: () => saveApi.dryRun(previewId, user?.username ?? 'desconocido'),
  })

  const deshabilitado = !previewId || !puedeGuardarse

  return (
    <div className="space-y-3 card-surface">
      <h2 className="font-semibold">Dry-run (prueba de guardado)</h2>

      <div className="rounded-md bg-[var(--color-info-bg)] p-3 text-sm text-[var(--color-info)]">
        <p>
          Este proceso <strong>no modificará</strong> el Excel original.
        </p>
        <p>Se trabajará sobre una copia aislada del servidor.</p>
        <p>Se generará un temporal y un respaldo de prueba, ambos descartables.</p>
      </div>

      {!puedeGuardarse && (
        <p className="text-sm text-[var(--color-danger)]">
          El preview tiene errores bloqueantes o no quedan cambios aplicables -- no se puede ejecutar dry-run.
        </p>
      )}

      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          checked={confirmado}
          onChange={(e) => setConfirmado(e.target.checked)}
          disabled={deshabilitado}
        />
        Entiendo que esto solo simula el guardado, sin tocar el Excel original.
      </label>

      <button
        type="button"
        disabled={deshabilitado || !confirmado || mutation.isPending}
        onClick={() => mutation.mutate()}
        aria-busy={mutation.isPending}
        className="btn-primary"
      >
        {mutation.isPending ? 'Ejecutando dry-run…' : 'Ejecutar dry-run'}
      </button>

      {mutation.isError && <ErrorBanner error={mutation.error} />}

      {mutation.data && (
        <div className="space-y-2 rounded-md border border-[var(--color-border)] p-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              label={mutation.data.status}
              tone={ESTADO_FINAL_TONE[mutation.data.status] ?? 'neutral'}
            />
            <span>
              {mutation.data.status === 'COMPLETED' || mutation.data.status === 'REPLACE_DISABLED'
                ? 'PRUEBA COMPLETADA'
                : 'PRUEBA FINALIZADA CON PROBLEMAS'}
            </span>
          </div>
          <ul className="grid grid-cols-2 gap-1 sm:grid-cols-3">
            <li>
              Operación: <span className="font-mono text-xs">{mutation.data.operation_id}</span>
            </li>
            <li>
              Respaldo creado: <strong>{mutation.data.backup_created ? 'SÍ' : 'NO'}</strong>
            </li>
            <li>
              Temporal creado: <strong>{mutation.data.temporary_created ? 'SÍ' : 'NO'}</strong>
            </li>
            <li>
              Temporal verificado: <strong>{mutation.data.temporary_verified ? 'SÍ' : 'NO'}</strong>
            </li>
            <li className="font-semibold text-[var(--color-success)]">
              Original modificado: {mutation.data.original_modified ? 'SÍ' : 'NO'}
            </li>
            <li>
              Reemplazo ejecutado: <strong>{mutation.data.replacement_performed ? 'SÍ' : 'NO'}</strong>
            </li>
          </ul>

          {mutation.data.errors.length > 0 && (
            <div className="rounded-md bg-[var(--color-danger-bg)] p-2 text-[var(--color-danger)]">
              {mutation.data.errors.map((e, i) => (
                <p key={i}>{e}</p>
              ))}
            </div>
          )}
          {mutation.data.warnings.length > 0 && (
            <div className="rounded-md bg-[var(--color-warning-bg)] p-2 text-[var(--color-warning)]">
              {mutation.data.warnings.map((w, i) => (
                <p key={i}>{w}</p>
              ))}
            </div>
          )}

          <details>
            <summary className="cursor-pointer font-medium">
              Transiciones de estado ({mutation.data.transitions.length})
            </summary>
            <ol className="mt-1 list-inside list-decimal">
              {mutation.data.transitions.map((t, i) => (
                <li key={i}>
                  <span className="font-mono text-xs">{t.timestamp}</span> — {t.estado}
                  {t.detalle ? `: ${t.detalle}` : ''}
                </li>
              ))}
            </ol>
          </details>
        </div>
      )}

      {productos !== undefined && celdas !== undefined && (
        <CommitPanel
          previewId={previewId}
          puedeGuardarse={puedeGuardarse}
          requiereRevision={requiereRevision}
          productos={productos}
          celdas={celdas}
          onCommitted={onCommitted}
        />
      )}
    </div>
  )
}
