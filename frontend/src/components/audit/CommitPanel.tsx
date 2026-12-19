import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import * as saveApi from '../../api/save'
import * as reconciliationApi from '../../api/reconciliation'
import { useAuth } from '../../features/auth/AuthContext'
import { ErrorBanner } from '../feedback/StateViews'
import { girarMahoraga } from '../feedback/mahoraga'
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
  FILE_IN_USE: 'warning',
  BLOCKED_FOR_MAINTENANCE: 'neutral',
}

/**
 * Aviso de archivo no disponible + "Comprobar nuevamente" (secciones 11 a 13).
 *
 * Deliberadamente NO reanuda el guardado por su cuenta cuando el archivo
 * vuelve a estar libre: recalcula la disponibilidad, comprueba si la fuente
 * cambió y devuelve el control al usuario. Reanudar solo sería exactamente el
 * automatismo que este sistema existe para evitar.
 */
function PanelArchivoBloqueado({ previewId, onVolverAAuditoria }: { previewId: string; onVolverAAuditoria?: () => void }) {
  const comprobar = useMutation({
    mutationFn: () => reconciliationApi.comprobarDisponibilidad(previewId),
  })
  const r = comprobar.data

  return (
    <div className="space-y-3 rounded-md border-2 border-[var(--color-warning)] bg-[var(--color-warning-bg)] p-3 text-sm text-[var(--color-warning)]">
      <p className="font-semibold">
        <span aria-hidden="true">🔒</span> No se pudo guardar: el archivo está en uso
      </p>
      <p>
        No se puede guardar porque el archivo productivo está abierto en Microsoft Excel o bloqueado
        por otro proceso. Cierra el archivo y pulsa Comprobar nuevamente.
      </p>
      <p>
        <strong>Qué NO ocurrió: </strong>no se modificó nada, no se creó respaldo ni archivo temporal,
        y la auditoría que preparaste sigue vigente.
      </p>

      {r && (
        <dl role="status" aria-live="polite" className="grid grid-cols-1 gap-1 rounded-md bg-white/40 p-2">
          <div>
            <dt className="inline">Archivo disponible: </dt>
            <dd className="inline font-medium">{r.disponible ? '✔️ Sí' : '✖️ No'}</dd>
          </div>
          <div>
            <dt className="inline">Fuente sin cambios: </dt>
            <dd className="inline font-medium">
              {r.fuente_sin_cambios === null ? '➖ No verificable' : r.fuente_sin_cambios ? '✔️ Sí' : '✖️ No'}
            </dd>
          </div>
          <div>
            <dt className="inline">Auditoría vigente: </dt>
            <dd className="inline font-medium">
              {r.preview_vigente === null ? '➖ No verificable' : r.preview_vigente ? '✔️ Sí' : '✖️ No'}
            </dd>
          </div>
          {!r.disponible && r.pasos.length > 0 && (
            <ul className="mt-1 space-y-0.5">
              {r.pasos.map((p, i) => (
                <li key={i}>• {p}</li>
              ))}
            </ul>
          )}
          {r.disponible && r.preview_vigente === false && (
            <p className="mt-1">
              El archivo quedó libre, pero cambió desde que preparaste la auditoría: debes generar
              una auditoría nueva antes de guardar.
            </p>
          )}
          {r.disponible && r.preview_vigente && (
            <p className="mt-1 font-medium">
              El archivo está libre y sin cambios. Vuelve a la auditoría para continuar.
            </p>
          )}
          {r.bloqueo_pendiente && (
            <p className="mt-1">
              Además hay una operación pendiente de revisión que mantiene bloqueados los guardados.
            </p>
          )}
        </dl>
      )}

      {comprobar.isError && <ErrorBanner error={comprobar.error} />}

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => comprobar.mutate()}
          disabled={comprobar.isPending}
          className={`min-h-[44px] rounded-md border border-current px-4 py-2 font-medium disabled:opacity-40 ${comprobar.isPending ? 'button-loading' : ''}`}
        >
          {comprobar.isPending ? 'Comprobando…' : 'Comprobar nuevamente'}
        </button>
        {onVolverAAuditoria && (
          <button
            type="button"
            onClick={onVolverAAuditoria}
            className="min-h-[44px] rounded-md border border-current px-4 py-2 font-medium"
          >
            Volver a la auditoría
          </button>
        )}
        {r?.bloqueo_pendiente && (
          <Link
            to="/administracion/conciliacion"
            className="inline-flex min-h-[44px] items-center rounded-md border border-current px-4 py-2 font-medium"
          >
            Ir a conciliación
          </Link>
        )}
      </div>
    </div>
  )
}

/** Deja saber a otros paneles que hay un guardado real en curso. */
// eslint-disable-next-line react-refresh/only-export-components
export const GUARDADO_REAL_KEY = ['guardado-real']

/** Guardado REAL. Deliberadamente incómodo: dos confirmaciones separadas y el
 * detalle exacto de lo que se va a escribir. El backend rechaza igualmente si
 * sus interruptores están en false, así que esto es una barrera de interfaz
 * sobre otra de configuración, nunca la única. */
export function CommitPanel({
  previewId,
  puedeGuardarse,
  requiereRevision = false,
  productos,
  celdas,
  onCommitted,
}: {
  previewId: string
  puedeGuardarse: boolean
  /** Los únicos bloqueantes son Campo/Valor en productos existentes
   * (`resumen.requiere_revision`): escribir REVISADO habilita el guardado. */
  requiereRevision?: boolean
  productos: number
  celdas: number
  onCommitted?: () => void
}) {
  const { user } = useAuth()
  const [confirmadoPaso1, setConfirmadoPaso1] = useState(false)
  const [textoConfirmacion, setTextoConfirmacion] = useState('')
  const [textoRevisado, setTextoRevisado] = useState('')
  const revisado = !puedeGuardarse && requiereRevision && textoRevisado.trim().toUpperCase() === 'REVISADO'
  const habilitado = puedeGuardarse || revisado
  const mutation = useMutation({
    mutationKey: GUARDADO_REAL_KEY,
    meta: { visto: (r: { status: string }) => r.status === 'COMPLETED' },
    mutationFn: () =>
      revisado
        ? saveApi.commit(previewId, user?.username ?? 'desconocido', 'REVISADO')
        : saveApi.commit(previewId, user?.username ?? 'desconocido'),
    onSuccess: (resultado) => {
      if (resultado.status === 'COMPLETED') {
        girarMahoraga()
        onCommitted?.()
      }
    },
  })

  if (!saveApi.REAL_SAVE_ENABLED) {
    return (
      <div className="card-surface">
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
  const deshabilitado = !previewId || !habilitado || !listoParaConfirmar || mutation.isPending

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

      {!puedeGuardarse && !requiereRevision && (
        <p className="rounded-md bg-[var(--color-warning-bg)] p-2 text-sm text-[var(--color-warning)]">
          La auditoría previa tiene bloqueantes: no se puede guardar.
        </p>
      )}

      {!puedeGuardarse && requiereRevision && !resultado && (
        <div className="space-y-2 rounded-md bg-[var(--color-warning-bg)] p-2 text-sm text-[var(--color-warning)]">
          <p>
            La auditoría previa tiene bloqueantes, pero son solo de <strong>Campo/Valor incompleto</strong> en
            productos existentes. Si ya los revisaste y quieres guardar igual, escribe <strong>REVISADO</strong>.
          </p>
          <input
            aria-label="Escribe REVISADO para guardar con Campo/Valor incompleto"
            type="text"
            value={textoRevisado}
            onChange={(e) => setTextoRevisado(e.target.value)}
            autoComplete="off"
            className="rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-sm text-[var(--color-text)]"
          />
        </div>
      )}

      {habilitado && !resultado && (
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
          aria-busy={mutation.isPending}
          className="btn-danger"
        >
          {mutation.isPending ? 'Guardando…' : 'Guardar de verdad'}
        </button>
      )}

      {mutation.isError && <ErrorBanner error={mutation.error} />}

      {resultado?.status === 'FILE_IN_USE' && (
        <PanelArchivoBloqueado previewId={previewId} onVolverAAuditoria={() => mutation.reset()} />
      )}

      {resultado?.status === 'BLOCKED_FOR_MAINTENANCE' && (
        <div className="space-y-2 rounded-md border-2 border-[var(--color-info)] bg-[var(--color-info-bg)] p-3 text-sm text-[var(--color-info)]">
          <p className="font-semibold">
            <span aria-hidden="true">🛠️</span> Mantenimiento de integridad en curso
          </p>
          <p>
            Los guardados reales están temporalmente bloqueados. No se modificó nada y no se perdió
            ningún dato; la consulta, la búsqueda y el historial siguen disponibles.
          </p>
          <p>Vuelve a generar la auditoría cuando un administrador levante el bloqueo.</p>
        </div>
      )}

      {resultado?.status === 'BLOCKED_PENDING_RECONCILIATION' && (
        <div className="space-y-2 rounded-md border-2 border-[var(--color-danger)] bg-[var(--color-danger-bg)] p-3 text-sm text-[var(--color-danger)]">
          <p className="font-semibold">
            <span aria-hidden="true">🔒</span> Hay una operación pendiente de revisión
          </p>
          <p>
            Los nuevos guardados están bloqueados hasta resolverla. No se creó ninguna operación
            nueva ni se modificó el archivo.
          </p>
          <Link
            to="/administracion/conciliacion"
            className="inline-flex min-h-[44px] items-center rounded-md border border-current px-4 py-2 font-medium"
          >
            Ir al Centro de conciliación
          </Link>
        </div>
      )}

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
          {/* Los mensajes crudos del backend traen rutas del servidor y textos
              de excepción del sistema operativo: nunca se renderizan aquí
              (sección 15 del encargo). El detalle humanizado vive en la
              pantalla de la operación, que lo traduce con la taxonomía. */}
          {resultado.errors.length > 0 && resultado.status !== 'FILE_IN_USE' && (
            <div className="rounded-md bg-[var(--color-danger-bg)] p-2 text-[var(--color-danger)]">
              <p>El guardado no se completó. Revisa el detalle de la operación para saber qué hacer.</p>
              <Link
                to={`/historial/${encodeURIComponent(resultado.operation_id)}`}
                className="mt-1 inline-flex min-h-[44px] items-center font-medium underline"
              >
                Ver detalle de la operación
              </Link>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
