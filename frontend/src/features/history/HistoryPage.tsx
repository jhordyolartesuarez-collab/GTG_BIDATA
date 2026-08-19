import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import * as historyApi from '../../api/history'
import { LoadingBlock, ErrorBanner, EmptyState } from '../../components/feedback/StateViews'
import { StatusBadge } from '../../components/common/StatusBadge'

const ESTADO_TONE: Record<string, 'success' | 'danger' | 'warning' | 'neutral'> = {
  COMPLETED: 'success',
  REPLACE_DISABLED: 'neutral',
  ROLLED_BACK: 'warning',
  FAILED: 'danger',
  VALIDATION_FAILED: 'danger',
  PREVIEW_EXPIRED: 'danger',
}

export function HistoryPage() {
  const [params, setParams] = useSearchParams()
  const [modelo, setModelo] = useState(params.get('modelo') ?? '')
  const page = Number(params.get('page') ?? '1')

  const query = useQuery({
    queryKey: [
      'history',
      'operations',
      page,
      params.get('usuario'),
      params.get('estado'),
      params.get('modelo'),
      params.get('sku'),
      params.get('desde'),
      params.get('hasta'),
    ],
    queryFn: ({ signal }) =>
      historyApi.listarOperaciones(
        {
          page,
          page_size: 20,
          usuario: params.get('usuario') || undefined,
          estado: params.get('estado') || undefined,
          modelo: params.get('modelo') || undefined,
          sku: params.get('sku') || undefined,
          desde: params.get('desde') || undefined,
          hasta: params.get('hasta') || undefined,
        },
        signal,
      ),
  })

  function updateParam(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    next.set('page', '1')
    setParams(next)
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Historial</h1>

      <form
        className="flex flex-wrap gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4"
        onSubmit={(e) => {
          e.preventDefault()
          updateParam('modelo', modelo)
        }}
      >
        <input
          value={modelo}
          onChange={(e) => setModelo(e.target.value)}
          placeholder="Filtrar por Modelo"
          className="rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
        />
        <select
          value={params.get('estado') ?? ''}
          onChange={(e) => updateParam('estado', e.target.value)}
          className="rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
          aria-label="Filtrar por estado"
        >
          <option value="">Todos los estados</option>
          <option value="COMPLETED">COMPLETED</option>
          <option value="REPLACE_DISABLED">REPLACE_DISABLED</option>
          <option value="ROLLED_BACK">ROLLED_BACK</option>
          <option value="FAILED">FAILED</option>
          <option value="VALIDATION_FAILED">VALIDATION_FAILED</option>
        </select>
        <button
          type="submit"
          className="rounded-md bg-[var(--color-info)] px-4 py-2 text-sm font-medium text-white"
        >
          Filtrar
        </button>
      </form>

      {query.isLoading && <LoadingBlock label="Cargando historial…" />}
      {query.isError && <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />}
      {query.data && query.data.items.length === 0 && (
        <EmptyState title="Sin operaciones registradas" description="Ajusta los filtros." />
      )}

      {query.data && query.data.items.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
          <table className="w-full min-w-[820px] text-sm">
            <thead>
              <tr className="text-left text-[var(--color-text-muted)]">
                <th scope="col" className="px-3 py-2">
                  Inicio
                </th>
                <th scope="col" className="px-3 py-2">
                  Usuario
                </th>
                <th scope="col" className="px-3 py-2">
                  Modo
                </th>
                <th scope="col" className="px-3 py-2">
                  Estado
                </th>
                <th scope="col" className="px-3 py-2">
                  Altas
                </th>
                <th scope="col" className="px-3 py-2">
                  Actualiz.
                </th>
                <th scope="col" className="px-3 py-2">
                  Dry-run
                </th>
                <th scope="col" className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {query.data.items.map((op) => (
                <tr key={op.operation_id} className="border-t border-[var(--color-border)]">
                  <td className="px-3 py-2 font-mono text-xs">{op.inicio}</td>
                  <td className="px-3 py-2">{op.usuario}</td>
                  <td className="px-3 py-2">{op.modo}</td>
                  <td className="px-3 py-2">
                    <StatusBadge label={op.estado} tone={ESTADO_TONE[op.estado] ?? 'neutral'} />
                  </td>
                  <td className="px-3 py-2">{op.altas}</td>
                  <td className="px-3 py-2">{op.actualizaciones}</td>
                  <td className="px-3 py-2">{op.dry_run ? 'Sí' : 'No'}</td>
                  <td className="px-3 py-2">
                    <Link to={`/historial/${op.operation_id}`} className="text-[var(--color-info)] underline">
                      Ver detalle
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
