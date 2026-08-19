import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import * as productsApi from '../../api/products'
import { buildProductEditUrl } from '../../utils/productRoutes'
import { LoadingBlock, ErrorBanner, EmptyState } from '../../components/feedback/StateViews'
import { StatusBadge, toneForFtWeb, toneForVigente, toneForBool } from '../../components/common/StatusBadge'

const PAGE_SIZE = 25

export function ProductsListPage() {
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const page = Number(params.get('page') ?? '1')

  const filters = useMemo(
    () => ({
      marca: params.get('marca') ?? undefined,
      familia: params.get('familia') ?? undefined,
      l_negocio: params.get('l_negocio') ?? undefined,
      ft_web_actual: params.get('ft_web_actual') ?? undefined,
      vigente_actual: params.get('vigente_actual') ?? undefined,
      con_errores: params.get('con_errores') === 'true' ? true : undefined,
      q: params.get('q') || undefined,
    }),
    [params],
  )

  const facetsQuery = useQuery({
    queryKey: ['products', 'facets'],
    queryFn: ({ signal }) => productsApi.opcionesFiltro(signal),
  })
  const listQuery = useQuery({
    queryKey: ['products', 'list', page, filters],
    queryFn: ({ signal }) =>
      productsApi.listarProductos({ page, page_size: PAGE_SIZE, orden: 'excel_row', ...filters }, signal),
    placeholderData: (prev) => prev,
  })

  function updateParam(key: string, value: string | undefined) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    next.set('page', '1')
    setParams(next)
  }

  function goToPage(p: number) {
    const next = new URLSearchParams(params)
    next.set('page', String(p))
    setParams(next)
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Editar productos</h1>

      <div className="flex flex-col gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 sm:flex-row sm:flex-wrap sm:items-end">
        <form
          className="flex flex-1 gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            updateParam('q', q || undefined)
          }}
        >
          <label className="flex-1">
            <span className="sr-only">Buscar dentro de resultados</span>
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Buscar por Modelo, SKU o descripción…"
              className="w-full rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
            />
          </label>
          <button
            type="submit"
            className="rounded-md bg-[var(--color-info)] px-3 py-2 text-sm font-medium text-white"
          >
            Buscar
          </button>
        </form>

        <select
          aria-label="Filtrar por marca"
          value={params.get('marca') ?? ''}
          onChange={(e) => updateParam('marca', e.target.value || undefined)}
          className="rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
        >
          <option value="">Todas las marcas</option>
          {facetsQuery.data?.marcas.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>

        <select
          aria-label="Filtrar por línea de negocio"
          value={params.get('l_negocio') ?? ''}
          onChange={(e) => updateParam('l_negocio', e.target.value || undefined)}
          className="rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
        >
          <option value="">Toda línea de negocio</option>
          {facetsQuery.data?.lineas_negocio.map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </select>

        <select
          aria-label="Filtrar por VIGENTE"
          value={params.get('vigente_actual') ?? ''}
          onChange={(e) => updateParam('vigente_actual', e.target.value || undefined)}
          className="rounded-md border border-[var(--color-border)] bg-transparent px-3 py-2 text-sm"
        >
          <option value="">VIGENTE (todos)</option>
          <option value="VIGENTE">VIGENTE</option>
          <option value="DESCONTINUADO">DESCONTINUADO</option>
        </select>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={params.get('con_errores') === 'true'}
            onChange={(e) => updateParam('con_errores', e.target.checked ? 'true' : undefined)}
          />
          Solo con errores Campo/Valor
        </label>
      </div>

      {listQuery.isLoading && <LoadingBlock label="Cargando productos…" />}
      {listQuery.isError && <ErrorBanner error={listQuery.error} onRetry={() => void listQuery.refetch()} />}

      {listQuery.data && listQuery.data.items.length === 0 && (
        <EmptyState title="Sin resultados" description="Ajusta los filtros o el texto de búsqueda." />
      )}

      {listQuery.data && listQuery.data.items.length > 0 && (
        <>
          {/* Escritorio: tabla con scroll horizontal y encabezados fijos */}
          <div className="hidden overflow-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] md:block md:max-h-[60vh]">
            <table className="table-sticky-header w-full min-w-[900px] text-sm">
              <thead>
                <tr className="text-left text-[var(--color-text-muted)]">
                  <th scope="col" className="table-sticky-col px-3 py-2">
                    Modelo
                  </th>
                  <th scope="col" className="px-3 py-2">
                    SKU
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Descripción
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Marca
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Familia
                  </th>
                  <th scope="col" className="px-3 py-2">
                    L. Negocio
                  </th>
                  <th scope="col" className="px-3 py-2">
                    AVANCE
                  </th>
                  <th scope="col" className="px-3 py-2">
                    VIGENTE
                  </th>
                  <th scope="col" className="px-3 py-2">
                    FT.WEB
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Nº ORDEN
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Validación
                  </th>
                  <th scope="col" className="px-3 py-2" />
                </tr>
              </thead>
              <tbody>
                {listQuery.data.items.map((p) => (
                  <tr
                    key={p.excel_row}
                    className="border-t border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]"
                  >
                    <td className="table-sticky-col px-3 py-2 font-medium">{p.modelo}</td>
                    <td className="px-3 py-2">{p.sku}</td>
                    <td className="max-w-xs truncate px-3 py-2">{p.descripcion}</td>
                    <td className="px-3 py-2">{p.marca}</td>
                    <td className="px-3 py-2">{p.familia}</td>
                    <td className="px-3 py-2">{p.l_negocio}</td>
                    <td className="px-3 py-2">{p.avance_actual || '—'}</td>
                    <td className="px-3 py-2">
                      <StatusBadge label={p.vigente_actual ?? '—'} tone={toneForVigente(p.vigente_actual)} />
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge label={p.ft_web_actual ?? '—'} tone={toneForFtWeb(p.ft_web_actual)} />
                    </td>
                    <td className="px-3 py-2">{p.n_orden}</td>
                    <td className="px-3 py-2">
                      <StatusBadge
                        label={p.tiene_errores_campo_valor ? 'Con errores' : 'Válido'}
                        tone={toneForBool(p.tiene_errores_campo_valor)}
                      />
                    </td>
                    <td className="px-3 py-2">
                      <Link
                        to={buildProductEditUrl(String(p.modelo))}
                        className="font-medium text-[var(--color-info)] underline"
                      >
                        Ver / editar
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Celular: tarjetas resumidas -- nunca una tabla de 12 columnas imposible de usar */}
          <ul className="space-y-2 md:hidden">
            {listQuery.data.items.map((p) => (
              <li
                key={p.excel_row}
                className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">{p.modelo}</span>
                  <StatusBadge
                    label={p.tiene_errores_campo_valor ? 'Con errores' : 'Válido'}
                    tone={toneForBool(p.tiene_errores_campo_valor)}
                  />
                </div>
                <p className="mt-0.5 text-sm text-[var(--color-text-muted)]">{p.descripcion}</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  <StatusBadge label={p.vigente_actual ?? '—'} tone={toneForVigente(p.vigente_actual)} />
                  <StatusBadge
                    label={`FT.WEB ${p.ft_web_actual ?? '—'}`}
                    tone={toneForFtWeb(p.ft_web_actual)}
                  />
                </div>
                <Link
                  to={buildProductEditUrl(String(p.modelo))}
                  className="mt-3 inline-flex min-h-11 w-full items-center justify-center rounded-md border border-[var(--color-info)] text-sm font-medium text-[var(--color-info)]"
                >
                  Ver / editar
                </Link>
              </li>
            ))}
          </ul>

          <div className="flex items-center justify-between text-sm">
            <span className="text-[var(--color-text-muted)]">
              Página {listQuery.data.page} de {listQuery.data.total_pages} ·{' '}
              {listQuery.data.total_items.toLocaleString('es')} productos
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => goToPage(page - 1)}
                className="min-h-11 rounded-md border border-[var(--color-border)] px-3 disabled:opacity-40"
              >
                Anterior
              </button>
              <button
                type="button"
                disabled={page >= listQuery.data.total_pages}
                onClick={() => goToPage(page + 1)}
                className="min-h-11 rounded-md border border-[var(--color-border)] px-3 disabled:opacity-40"
              >
                Siguiente
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
