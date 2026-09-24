import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import * as historyApi from '../../api/history'
import * as actualizarDataApi from '../../api/actualizarData'
import { LoadingBlock, ErrorBanner } from '../../components/feedback/StateViews'
import { StatusBadge } from '../../components/common/StatusBadge'
import { buildProductEditUrl } from '../../utils/productRoutes'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'

const MODO_PLAN_LABEL: Record<actualizarDataApi.ModoPlan, string> = {
  SOLO_CAMBIOS_SUSTANTIVOS: 'Solo cambios sustantivos',
  SOLO_NORMALIZACIONES: 'Solo normalizaciones',
  CAMBIOS_Y_NORMALIZACIONES: 'Cambios y normalizaciones',
}

const TONO_SEVERIDAD: Record<string, string> = {
  INFO: 'border-[var(--color-info)] bg-[var(--color-info-bg)] text-[var(--color-info)]',
  WARNING: 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] text-[var(--color-warning)]',
  ERROR: 'border-[var(--color-danger)] bg-[var(--color-danger-bg)] text-[var(--color-danger)]',
  CRITICAL: 'border-[var(--color-danger)] bg-[var(--color-danger-bg)] text-[var(--color-danger)]',
}

function triEstado(valor: boolean, indeterminado: boolean) {
  if (indeterminado) return '❓ Indeterminado'
  return valor ? '✔️ Sí' : '✖️ No'
}

export function OperationDetailPage() {
  const { operationId } = useParams<{ operationId: string }>()
  useDocumentTitle(operationId ? `Operación ${operationId.slice(0, 12)}` : 'Detalle de operación')
  const query = useQuery({
    queryKey: ['history', 'detail', operationId],
    queryFn: ({ signal }) => historyApi.detalleOperacion(operationId ?? '', signal),
  })
  const previewId = query.data?.operacion.preview_id ?? null
  // No toda operación viene de ACTUALIZAR DATA: si `preview_id` no corresponde
  // a ningún plan (400 del backend), no hay nada que mostrar -- no es un error
  // real de esta pantalla, así que el fallo se ignora en silencio.
  const planQuery = useQuery({
    queryKey: ['actualizar-data', 'plan', previewId],
    queryFn: () => actualizarDataApi.obtenerPlan(previewId as string),
    enabled: previewId !== null,
    retry: false,
  })

  if (query.isLoading) return <LoadingBlock label="Cargando operación…" />
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  if (!query.data) return null

  const { operacion, eventos, cambios, advertencias, diagnostico } = query.data
  // Un desenlace incierto es el único caso donde "no hubo reemplazo" no puede
  // afirmarse: la bandera vale 0 porque nunca se pudo confirmar, no porque se
  // sepa que no ocurrió. Mostrarla como "No" sería mentir con precisión.
  const incierto = operacion.estado === 'UNCERTAIN_REQUIRES_RECONCILIATION'
  const requiereRevision = Boolean(diagnostico?.requiere_conciliacion)

  return (
    <div className="page-shell space-y-4">
      <Link to="/historial" className="text-sm text-[var(--color-info)] underline">
        ← Volver al historial
      </Link>

      <header>
        <h1 className="page-title">
          {requiereRevision ? 'Operación requiere revisión' : 'Detalle de la operación'}
        </h1>
        <p className="font-mono text-xs text-[var(--color-text-muted)]">
          {operacion.operation_id.slice(0, 12)}…
        </p>
      </header>

      {planQuery.data && (
        <div className="rounded-md border border-[var(--color-info)] bg-[var(--color-info-bg)] p-3 text-sm">
          <p className="font-medium">Esta operación viene de un plan de ACTUALIZAR DATA.</p>
          <p className="text-[var(--color-text-muted)]">
            {MODO_PLAN_LABEL[planQuery.data.modo]} · {planQuery.data.productos.toLocaleString('es')} productos ·{' '}
            {planQuery.data.celdas.toLocaleString('es')} celdas
            {planQuery.data.excluidas > 0 ? ` · ${planQuery.data.excluidas} excluidas` : ''}
          </p>
          <Link to="/administracion/actualizar-data" className="mt-1 inline-block underline">
            Ir a ACTUALIZAR DATA
          </Link>
        </div>
      )}

      {diagnostico && (
        <div className={`rounded-lg border-2 p-4 ${TONO_SEVERIDAD[diagnostico.severidad] ?? ''}`}>
          <p className="font-semibold">{diagnostico.titulo}</p>
          <p className="mt-2 text-sm">{diagnostico.mensaje}</p>
          <p className="mt-2 text-sm">
            <strong>Qué NO ocurrió: </strong>
            {diagnostico.que_no_ocurrio}
          </p>
          {diagnostico.pasos.length > 0 && (
            <ul className="mt-2 space-y-1 text-sm">
              {diagnostico.pasos.map((p, i) => (
                <li key={i}>• {p}</li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-xs">
            Referencia para soporte: <strong>{diagnostico.referencia_soporte}</strong>
          </p>
        </div>
      )}

      {requiereRevision && (
        <Link
          to={`/administracion/conciliacion/${encodeURIComponent(operacion.operation_id)}`}
          className="btn-danger inline-flex w-full items-center justify-center sm:w-auto"
        >
          Revisar y resolver operación
        </Link>
      )}

      <dl className="grid grid-cols-2 gap-3 card-surface text-sm sm:grid-cols-4">
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Estado</dt>
          <dd>
            <StatusBadge label={operacion.estado} tone={requiereRevision ? 'danger' : 'info'} />
          </dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Fecha</dt>
          <dd>{operacion.inicio ? new Date(operacion.inicio).toLocaleString('es-PE') : '—'}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Usuario</dt>
          <dd className="font-medium">{operacion.usuario}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Modo</dt>
          <dd className="font-medium">{operacion.modo}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Cambios previstos</dt>
          <dd>
            {operacion.celdas_modificadas} celdas · {operacion.altas} altas ·{' '}
            {operacion.actualizaciones} actualizaciones
          </dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Reemplazo confirmado</dt>
          <dd className="font-medium">
            {triEstado(operacion.replacement_performed, incierto && !operacion.replacement_performed)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Rollback confirmado</dt>
          <dd className="font-medium">
            {triEstado(operacion.rollback_performed, incierto && !operacion.rollback_performed)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Modo de prueba</dt>
          <dd className="font-medium">{operacion.dry_run ? 'Sí' : 'No'}</dd>
        </div>
      </dl>

      {advertencias.length > 0 && (
        <div className="rounded-md bg-[var(--color-warning-bg)] p-3 text-sm text-[var(--color-warning)]">
          <p className="font-semibold">Advertencias</p>
          {advertencias.map((w, i) => (
            <p key={i}>{w}</p>
          ))}
        </div>
      )}

      {cambios.length > 0 && (
        <section className="card-surface">
          <h2 className="font-semibold">Cambios por producto</h2>
          <ul className="mt-2 space-y-2">
            {cambios.map((c, i) => (
              <li key={i} className="rounded-md border border-[var(--color-border)] p-3 text-sm">
                <p className="font-medium">
                  {c.modelo ? (
                    <Link to={buildProductEditUrl(c.modelo)} className="underline">
                      {c.modelo}
                    </Link>
                  ) : (
                    c.modelo
                  )}{' '}
                  <span className="text-[var(--color-text-muted)]">· {c.encabezado}</span>
                </p>
                <p className="text-xs">
                  <span className="text-[var(--color-text-muted)]">{c.valor_anterior || '(vacío)'}</span>
                  {' → '}
                  <strong>{c.valor_nuevo || '(vacío)'}</strong>
                  <span className="ml-2 text-[var(--color-text-muted)]">{c.tipo_cambio}</span>
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Sección técnica: transiciones y estados, nunca rutas del servidor ni
          textos de excepción -- `errores` crudo se queda deliberadamente sin
          renderizar (sección 17 del encargo). */}
      <details className="card-surface">
        <summary className="min-h-[44px] cursor-pointer py-2 font-semibold">
          Ver información técnica
        </summary>
        <ol className="mt-2 space-y-1 text-sm">
          {eventos.map((e, i) => (
            <li key={i}>
              <span className="font-mono text-xs">{new Date(e.timestamp).toLocaleString('es-PE')}</span>{' '}
              — {e.estado}
            </li>
          ))}
        </ol>
        {diagnostico && (
          <p className="mt-3 font-mono text-xs text-[var(--color-text-muted)]">
            código={diagnostico.codigo} · severidad={diagnostico.severidad} · reintento=
            {diagnostico.reintento_permitido ? 'sí' : 'no'} · conciliación=
            {diagnostico.requiere_conciliacion ? 'sí' : 'no'}
          </p>
        )}
      </details>
    </div>
  )
}
