import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import * as historyApi from '../../api/history'
import { LoadingBlock, ErrorBanner } from '../../components/feedback/StateViews'
import { StatusBadge } from '../../components/common/StatusBadge'

export function OperationDetailPage() {
  const { operationId } = useParams<{ operationId: string }>()
  const query = useQuery({
    queryKey: ['history', 'detail', operationId],
    queryFn: ({ signal }) => historyApi.detalleOperacion(operationId ?? '', signal),
  })

  if (query.isLoading) return <LoadingBlock label="Cargando operación…" />
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  if (!query.data) return null

  const { operacion, eventos, cambios, errores, advertencias } = query.data

  return (
    <div className="space-y-4">
      <Link to="/historial" className="text-sm text-[var(--color-info)] underline">
        ← Volver al historial
      </Link>
      <h1 className="text-xl font-semibold">Operación {operacion.operation_id}</h1>

      <div className="grid grid-cols-2 gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm sm:grid-cols-4">
        <p>
          Usuario: <strong>{operacion.usuario}</strong>
        </p>
        <p>
          Modo: <strong>{operacion.modo}</strong>
        </p>
        <p>
          Estado: <StatusBadge label={operacion.estado} tone="info" />
        </p>
        <p>
          Dry-run: <strong>{operacion.dry_run ? 'Sí' : 'No'}</strong>
        </p>
        <p>Altas: {operacion.altas}</p>
        <p>Actualizaciones: {operacion.actualizaciones}</p>
        <p>Bloqueados: {operacion.bloqueados}</p>
        <p>Celdas modificadas: {operacion.celdas_modificadas}</p>
        <p>Celdas borradas: {operacion.celdas_borradas}</p>
        <p>
          Reemplazo ejecutado: <strong>{operacion.replacement_performed ? 'SÍ' : 'NO'}</strong>
        </p>
        <p>
          Rollback: <strong>{operacion.rollback_performed ? 'SÍ' : 'NO'}</strong>
        </p>
      </div>

      {errores.length > 0 && (
        <div className="rounded-md bg-[var(--color-danger-bg)] p-3 text-sm text-[var(--color-danger)]">
          <p className="font-semibold">Errores</p>
          {errores.map((e, i) => (
            <p key={i}>{e}</p>
          ))}
        </div>
      )}
      {advertencias.length > 0 && (
        <div className="rounded-md bg-[var(--color-warning-bg)] p-3 text-sm text-[var(--color-warning)]">
          <p className="font-semibold">Advertencias</p>
          {advertencias.map((w, i) => (
            <p key={i}>{w}</p>
          ))}
        </div>
      )}

      <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        <h2 className="font-semibold">Transiciones</h2>
        <ol className="mt-2 list-inside list-decimal text-sm">
          {eventos.map((e, i) => (
            <li key={i}>
              <span className="font-mono text-xs">{e.timestamp}</span> — {e.estado}
            </li>
          ))}
        </ol>
      </div>

      {cambios.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
          <h2 className="font-semibold">Cambios por producto</h2>
          <table className="mt-2 w-full min-w-[600px] text-sm">
            <thead>
              <tr className="text-left text-[var(--color-text-muted)]">
                <th scope="col" className="py-1">
                  Modelo
                </th>
                <th scope="col" className="py-1">
                  Columna
                </th>
                <th scope="col" className="py-1">
                  Anterior
                </th>
                <th scope="col" className="py-1">
                  Nuevo
                </th>
                <th scope="col" className="py-1">
                  Tipo
                </th>
              </tr>
            </thead>
            <tbody>
              {cambios.map((c, i) => (
                <tr key={i} className="border-t border-[var(--color-border)]">
                  <td className="py-1">{c.modelo}</td>
                  <td className="py-1">{c.encabezado}</td>
                  <td className="py-1 text-[var(--color-text-muted)]">{c.valor_anterior || '(vacío)'}</td>
                  <td className="py-1">{c.valor_nuevo || '(vacío)'}</td>
                  <td className="py-1">{c.tipo_cambio}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
