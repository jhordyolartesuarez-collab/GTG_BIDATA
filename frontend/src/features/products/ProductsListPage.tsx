import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import * as productsApi from '../../api/products'
import * as dashboardApi from '../../api/dashboard'
import { buildProductEditUrl } from '../../utils/productRoutes'
import type { ProductListItem } from '../../types/api'
import {
  ORIGEN_DASHBOARD,
  contarFiltros,
  parseProductFilters,
  quitarFiltro,
  type ProductFilters,
} from '../../utils/productFilters'
import {
  agregarASeleccion,
  alternarSeleccion,
  limpiarSeleccion,
  setSearchResults,
  useSearchWorkspace,
} from '../search/searchWorkspace'
import { ProductResultActions, LIMITE_GRILLA } from '../../components/export/ProductResultActions'
import { LoadingBlock, ErrorBanner, EmptyState } from '../../components/feedback/StateViews'
import { StatusBadge, toneForFtWeb, toneForVigente, toneForBool } from '../../components/common/StatusBadge'
import { ListaViva } from '../../components/common/ListaViva'
import { useDebouncedValue } from '../../utils/useDebouncedValue'

const PAGE_SIZE = 25

export function ProductsListPage() {
  useDocumentTitle('Lista de productos')
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const page = Number(params.get('page') ?? '1')
  const desdeDashboard = params.get('origen') === ORIGEN_DASHBOARD

  // La URL es la ÚNICA fuente de verdad del filtro, y se lee por el mismo
  // módulo que la escribe -- nunca campo a campo aquí, que es como
  // `subfamilia` y `pendiente` se quedaban fuera sin que nadie lo notara.
  const filters = useMemo(() => parseProductFilters(params), [params])

  const facetsQuery = useQuery({
    queryKey: ['products', 'facets'],
    queryFn: ({ signal }) => productsApi.opcionesFiltro(signal),
  })
  const catalogoQuery = useQuery({
    queryKey: ['dashboard', 'filtros'],
    queryFn: ({ signal }) => dashboardApi.catalogoFiltros(signal),
    staleTime: Infinity,
  })
  const etiquetaPendiente = (id: string) =>
    catalogoQuery.data?.find((f) => f.id === id)?.etiqueta ?? id
  /** Lo que la mascota señala en una fila (docs/MASCOTA.md) y adónde lleva
   * "Llévame a corregirlo": lo que el usuario filtró o, sin filtro, el primer
   * error que se corrige a mano. Solo banderas y catálogo del servidor. */
  const avisoMascota = (p: ProductListItem) => {
    const corregibles = (catalogoQuery.data ?? []).filter((f) => f.campo_editor && p.banderas?.includes(f.id))
    const filtrados = filters.pendiente ?? []
    const f = filtrados.length > 0
      ? corregibles.find((c) => filtrados.includes(c.id))
      : corregibles.find((c) => c.severidad === 'error')
    if (!f) return {}
    return {
      'data-mascota-aviso': `${p.modelo}: ${f.etiqueta}`,
      'data-mascota-gravedad': f.severidad === 'error' ? 'media' : 'baja',
      'data-mascota-detalle': f.tooltip,
      'data-mascota-ir': buildProductEditUrl(String(p.modelo), f.id),
    }
  }

  // La selección vive en el workspace, no en estado local: así sobrevive a
  // abrir un producto y volver, que es el mismo problema que ese módulo ya
  // resolvió para los resultados de búsqueda.
  const workspace = useSearchWorkspace()
  const seleccionados = workspace.seleccion
  const listQuery = useQuery({
    queryKey: ['products', 'list', page, filters],
    queryFn: ({ signal }) =>
      productsApi.listarProductos({ page, page_size: PAGE_SIZE, orden: 'excel_row', ...filters }, signal),
    placeholderData: (prev) => prev,
  })

  // "Editar resultados en grilla" / "Revisar uno por uno" (sección 13 del
  // encargo): reconstruye el conjunto FILTRADO (nunca solo la página de 25
  // visibles) pidiendo las filas que coinciden con el filtro actual, y lo
  // hace pasar por el MISMO camino que una búsqueda masiva pegada a mano
  // (search-bulk) -- así el workspace, ProductExcelGrid y la auditoría no
  // distinguen el origen. `page_size` se topa en LIMITE_GRILLA (el backend
  // no acepta más): "Editar en grilla" ya lo bloquea antes del clic si el
  // total lo supera, "Revisar uno por uno" en cambio toma los primeros 500
  // (avisado en el botón) porque ahí no hay una grilla de 500 columnas que
  // reventar.
  const editarEnGrillaMutation = useMutation({
    mutationFn: async (destino: 'grilla' | 'uno-por-uno') => {
      const total = listQuery.data?.total_items ?? 0
      const completo = await productsApi.listarProductos({
        page: 1,
        page_size: Math.min(total, LIMITE_GRILLA),
        orden: 'excel_row',
        ...filters,
      })
      const modelos = completo.items.map((p) => String(p.modelo))
      const data = await productsApi.busquedaMasiva({ textoPegado: modelos.join('\n'), tipo: 'modelo' })
      return { destino, data }
    },
    onSuccess: ({ destino, data }) => {
      setSearchResults(data.resultados.map((r) => r.entrada_original).join('\n'), 'modelo', data)
      if (destino === 'grilla') {
        navigate('/productos-grilla?origen=workspace')
        return
      }
      const primerEncontrado = data.resultados.find((r) => r.producto)?.producto
      if (primerEncontrado) navigate(buildProductEditUrl(String(primerEncontrado.modelo)))
    },
  })

  function updateParam(key: string, value: string | undefined, opciones?: { replace?: boolean }) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    next.set('page', '1')
    setParams(next, opciones)
  }

  // Consulta sola al dejar de escribir (2026-12-12), sin llenar el historial del navegador. `qPedido` distingue
  // lo que pidió este campo de un cambio que vino de fuera (quitar el filtro, "atrás"): solo ese lo reescribe.
  const qUrl = params.get('q') ?? ''
  const qPedido = useRef(qUrl)
  const escrito = useDebouncedValue(q.trim(), 350)
  const buscar = (texto: string) => {
    if (texto === qUrl) return
    qPedido.current = texto
    updateParam('q', texto || undefined, { replace: true })
  }
  useEffect(() => {
    buscar(escrito)
    // Solo lo escrito dispara la consulta.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [escrito])
  useEffect(() => {
    if (qUrl === qPedido.current) return
    qPedido.current = qUrl
    setQ(qUrl)
  }, [qUrl])

  function goToPage(p: number) {
    const next = new URLSearchParams(params)
    next.set('page', String(p))
    setParams(next)
  }

  /** Quita UN filtro conservando el resto (sección 12). */
  function removeFilter(clave: keyof ProductFilters, valor?: string) {
    setParams(quitarFiltro(params, clave, valor))
  }

  const chips: { clave: keyof ProductFilters; valor?: string; texto: string }[] = [
    ...(filters.marca ? [{ clave: 'marca' as const, texto: `Marca: ${filters.marca}` }] : []),
    ...(filters.familia ? [{ clave: 'familia' as const, texto: `Familia: ${filters.familia}` }] : []),
    ...(filters.subfamilia
      ? [{ clave: 'subfamilia' as const, texto: `Subfamilia: ${filters.subfamilia}` }]
      : []),
    ...(filters.l_negocio ? [{ clave: 'l_negocio' as const, texto: `Línea: ${filters.l_negocio}` }] : []),
    ...(filters.vigente_actual
      ? [{ clave: 'vigente_actual' as const, texto: filters.vigente_actual }]
      : []),
    ...(filters.ft_web_actual
      ? [{ clave: 'ft_web_actual' as const, texto: `FT.WEB = ${filters.ft_web_actual}` }]
      : []),
    ...(filters.con_errores ? [{ clave: 'con_errores' as const, texto: 'Con errores Campo/Valor' }] : []),
    ...(filters.q ? [{ clave: 'q' as const, texto: `Texto: ${filters.q}` }] : []),
    ...(filters.pendiente ?? []).map((id) => ({
      clave: 'pendiente' as const,
      valor: id,
      texto: etiquetaPendiente(id),
    })),
  ]

  return (
    <div className="space-y-4">
      <h1 className="page-title">Lista de productos</h1>
      <p className="text-sm text-[var(--color-text-muted)]">
        Todos los productos de BD_PRODUCTOS, con filtros por marca, familia y pendientes.
      </p>

      {chips.length > 0 && (
        <div className="rounded-lg border border-[var(--color-info)] bg-[var(--color-info-bg)] p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">Filtro activo:</span>
            {chips.map((c) => (
              <button
                key={`${c.clave}:${c.valor ?? ''}`}
                type="button"
                onClick={() => removeFilter(c.clave, c.valor)}
                title={`Quitar «${c.texto}» y conservar los demás filtros`}
                className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-[var(--color-info)] bg-[var(--color-surface)] px-3 py-1 text-sm"
              >
                {c.texto}
                <span aria-hidden="true">×</span>
                <span className="sr-only">Quitar este filtro</span>
              </button>
            ))}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-3 text-sm">
            <span className="text-[var(--color-text-muted)]">
              {listQuery.data
                ? `${listQuery.data.total_items.toLocaleString('es')} producto(s) encontrado(s)`
                : 'Contando…'}
              {contarFiltros(filters) > 1 && ' · los filtros se combinan (Y)'}
            </span>
            <Link to="/productos" className="font-medium text-[var(--color-info)] underline">
              Quitar todos los filtros
            </Link>
            {desdeDashboard && (
              <Link to="/" className="font-medium text-[var(--color-info)] underline">
                ← Volver al dashboard
              </Link>
            )}
          </div>
        </div>
      )}

      <div className="flex flex-col gap-2 card-surface sm:flex-row sm:flex-wrap sm:items-end">
        <form
          className="flex min-w-48 flex-1 gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            buscar(q.trim())
          }}
        >
          <label className="flex-1">
            <span className="sr-only">Buscar dentro de resultados</span>
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Buscar por Modelo, SKU o descripción…"
              className="input-field w-full text-sm"
            />
          </label>
        </form>

        <select
          aria-label="Filtrar por marca"
          value={params.get('marca') ?? ''}
          onChange={(e) => updateParam('marca', e.target.value || undefined)}
          className="input-field text-sm"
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
          className="input-field text-sm"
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
          className="input-field text-sm"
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

      {listQuery.data && listQuery.data.items.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <button
              type="button"
              onClick={() => agregarASeleccion(listQuery.data.items.map((p) => p.modelo))}
              className="btn-secondary"
            >
              Marcar los {listQuery.data.items.length} de esta página
            </button>
            <button
              type="button"
              disabled={seleccionados.length === 0}
              onClick={() => limpiarSeleccion()}
              className="btn-secondary"
            >
              Desmarcar todo
            </button>
            <span className="text-[var(--color-text-muted)]">
              {seleccionados.length.toLocaleString('es')} marcado(s) · se conservan al abrir un
              producto y volver
            </span>
          </div>

          <ProductResultActions
            seleccionados={seleccionados}
            totalEncontrado={listQuery.data.total_items}
            filtros={filters}
            workspaceId={workspace.workspaceId}
            totalParaGrilla={listQuery.data.total_items}
            editarEnGrillaEnCurso={editarEnGrillaMutation.isPending}
            onEditarEnGrilla={() => editarEnGrillaMutation.mutate('grilla')}
            onRevisarUnoPorUno={() => editarEnGrillaMutation.mutate('uno-por-uno')}
          />
          {editarEnGrillaMutation.isError && <ErrorBanner error={editarEnGrillaMutation.error} />}
        </>
      )}

      {listQuery.isLoading && <LoadingBlock label="Cargando productos…" />}
      {listQuery.isError && <ErrorBanner error={listQuery.error} onRetry={() => void listQuery.refetch()} />}

      {listQuery.data && listQuery.data.items.length === 0 && (
        <EmptyState title="Sin resultados" description="Ajusta los filtros o el texto de búsqueda." />
      )}

      {listQuery.data && listQuery.data.items.length > 0 && (
        <>
          {/* Escritorio: tabla con scroll horizontal y encabezados fijos */}
          <div className="table-shell hidden overflow-auto md:block md:max-h-[60vh]">
            <table className="table-sticky-header w-full min-w-[900px] text-sm">
              <thead>
                <tr className="text-left text-[var(--color-text-muted)]">
                  <th scope="col" className="px-2 py-2">
                    <span className="sr-only">Seleccionar</span>
                  </th>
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
              <ListaViva como="tbody">
                {listQuery.data.items.map((p) => (
                  <tr
                    key={p.excel_row}
                    className="border-t border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]"
                    {...avisoMascota(p)}
                  >
                    <td className="px-2 py-2">
                      <input
                        type="checkbox"
                        checked={seleccionados.includes(p.modelo)}
                        onChange={() => alternarSeleccion(p.modelo)}
                        aria-label={`Seleccionar ${p.modelo}`}
                      />
                    </td>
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
                      {/* Por qué esta fila salió en el filtro. Sale de las
                          banderas que ya calculó el servidor: la regla no se
                          vuelve a evaluar en TypeScript. */}
                      {(filters.pendiente ?? []).length > 0 && (
                        <p className="mt-1 text-xs text-[var(--color-text-muted)]">
                          {(filters.pendiente ?? [])
                            .filter((id) => p.banderas?.includes(id))
                            .map(etiquetaPendiente)
                            .join(' · ')}
                        </p>
                      )}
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
              </ListaViva>
            </table>
          </div>

          {/* Celular: tarjetas resumidas -- nunca una tabla de 12 columnas imposible de usar */}
          <ListaViva className="space-y-2 md:hidden">
            {listQuery.data.items.map((p) => (
              <li
                key={p.excel_row}
                className="card-surface"
                {...avisoMascota(p)}
              >
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 font-semibold">
                    <input
                      type="checkbox"
                      className="h-5 w-5"
                      checked={seleccionados.includes(p.modelo)}
                      onChange={() => alternarSeleccion(p.modelo)}
                      aria-label={`Seleccionar ${p.modelo}`}
                    />
                    {p.modelo}
                  </label>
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
          </ListaViva>

          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <span className="text-[var(--color-text-muted)]">
              Página {listQuery.data.page} de {listQuery.data.total_pages} ·{' '}
              {listQuery.data.total_items.toLocaleString('es')} productos
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => goToPage(page - 1)}
                className="btn-secondary"
              >
                Anterior
              </button>
              <button
                type="button"
                disabled={page >= listQuery.data.total_pages}
                onClick={() => goToPage(page + 1)}
                className="btn-secondary"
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
