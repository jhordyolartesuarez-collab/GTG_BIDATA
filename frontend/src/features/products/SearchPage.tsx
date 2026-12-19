import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import * as productsApi from '../../api/products'
import * as auditApi from '../../api/audit'
import { buildCreateFromZkUrl, buildProductEditUrl, buildTechnicalSheetUrl } from '../../utils/productRoutes'
import { useDebouncedValue } from '../../utils/useDebouncedValue'
import { ErrorBanner, EmptyState } from '../../components/feedback/StateViews'
import { StatusBadge, toneForFtWeb, toneForVigente } from '../../components/common/StatusBadge'
import { useAuth } from '../auth/AuthContext'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AuditSelectionPanel } from '../../components/audit/AuditSelectionPanel'
import { ProductResultActions } from '../../components/export/ProductResultActions'
import type { ProductFilters } from '../../utils/productFilters'
import {
  agregarASeleccion,
  alternarSeleccion,
  discardLocalChanges,
  limpiarSeleccion,
  setScrollPosition,
  setSearchResults,
  setSelectedIndex,
  useSearchWorkspace,
} from '../search/searchWorkspace'
import type { TipoBusqueda } from '../../types/api'

/** Búsqueda masiva pegada: no hay marca/familia/etc. que filtrar (es una
 * lista libre de Modelos/SKU), así que `ProductResultActions` recibe un
 * `ProductFilters` vacío -- solo sirve para que el tipo encaje; la vía real
 * de "exportar todo" en esta pantalla es marcar todos los encontrados. */
const SIN_FILTROS: ProductFilters = {}

const ESTADO_LABEL: Record<string, string> = {
  ENCONTRADO_POR_MODELO: 'Encontrado por Modelo',
  ENCONTRADO_POR_SKU: 'Encontrado por SKU',
  NO_ENCONTRADO: 'No encontrado',
  DUPLICADO_EN_CONSULTA: 'Duplicado en la consulta',
  AMBIGUO: 'Ambiguo (Modelo y SKU de productos distintos)',
  ENTRADA_INVALIDA: 'Entrada inválida',
}

// ALTA DESDE ZK: mensaje corto por clasificación, para el badge de la fila de
// búsqueda masiva. Solo SOLO_EN_ZK_COINCIDENCIA_UNICA permite crear.
const ZK_ESTADO_LABEL: Record<string, string> = {
  SOLO_EN_ZK_COINCIDENCIA_UNICA: 'Solo en ZK',
  NO_EXISTE_EN_BD_NI_ZK: 'No encontrado (ni ZK)',
  MODELO_AMBIGUO_EN_ZK: 'Modelo ambiguo en ZK',
  SKU_AMBIGUO_EN_ZK: 'SKU ambiguo en ZK',
  MODELO_Y_SKU_APUNTAN_A_REGISTROS_DISTINTOS: 'Conflicto en ZK',
  ZK_NO_DISPONIBLE: 'ZK no disponible',
}

/** Mínimo de caracteres antes de consultar. El backend no impone ninguno
 * sobre `q`, así que este umbral es solo para no pedir la primera página
 * entera con una sola pulsación. */
const MIN_CARACTERES_BUSQUEDA = 2
const MAX_RESULTADOS_VISIBLES = 25

/** CONTROL_CALIDAD (equipo de calidad) solo revisa fichas en modo lectura --
 * nunca guarda ni edita, así que su enlace va a `/ficha` (solo lectura) en
 * vez de al editor. */
function IndividualSearch({ soloLectura }: { soloLectura: boolean }) {
  const navigate = useNavigate()
  const [valor, setValor] = useState('')
  const [resaltado, setResaltado] = useState(0)
  // El término "reposado" viaja en la queryKey: TanStack aborta la petición
  // de la clave anterior y guarda cada término en su propia entrada de
  // caché, así que una respuesta lenta de un término ya descartado nunca
  // sobrescribe los resultados del término actual.
  const termino = useDebouncedValue(valor.trim(), 300)
  const habilitada = termino.length >= MIN_CARACTERES_BUSQUEDA

  const query = useQuery({
    queryKey: ['search-individual', termino],
    // Automático: lo escrito vale como Modelo o como SKU (el servidor pone primero la coincidencia exacta).
    queryFn: ({ signal }) =>
      productsApi.listarProductos(
        { page: 1, page_size: MAX_RESULTADOS_VISIBLES, q: termino, q_campo: 'auto' },
        signal,
      ),
    enabled: habilitada,
    placeholderData: (anterior) => anterior, // evita el parpadeo entre pulsaciones
  })

  const items = query.data?.items ?? []
  const listaId = 'resultados-busqueda-individual'

  // Enter abre el resaltado (el único resultado, si hay uno solo); flechas
  // mueven el resaltado cuando hay varios. Se reinicia a 0 con cada término
  // nuevo -- nunca deja un índice viejo apuntando a un resultado que ya no
  // está en la lista. Ajustar el estado DURANTE el render (no en un efecto)
  // evita el repintado extra de un efecto encadenado.
  const [terminoResaltado, setTerminoResaltado] = useState(termino)
  if (termino !== terminoResaltado) {
    setTerminoResaltado(termino)
    setResaltado(0)
  }

  function alBajarTecla(e: React.KeyboardEvent<HTMLInputElement>) {
    if (items.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setResaltado((i) => Math.min(i + 1, items.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setResaltado((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      // `items` puede ser el `placeholderData` de una búsqueda ANTERIOR --
      // mientras el debounce no venció (`valor` ya cambió pero `termino`
      // todavía no) o mientras la consulta del término actual sigue en
      // curso, nunca navegar: sería a un resultado de otra búsqueda.
      if (valor.trim() !== termino || query.isFetching) return
      const elegido = items[resaltado]
      if (elegido) navigate(soloLectura ? buildTechnicalSheetUrl(elegido.modelo) : buildProductEditUrl(elegido.modelo))
    }
  }

  // ALTA DESDE ZK (sección 2 del encargo): solo se consulta ZK cuando la
  // búsqueda exacta en BD_PRODUCTOS ya llegó y no encontró nada -- nunca en
  // paralelo ni antes de saber que faltó en BD. CONTROL_CALIDAD nunca da de
  // alta nada, así que ni siquiera se consulta (el backend le daría 403).
  const sinResultadosEnBd = habilitada && !query.isFetching && query.data !== undefined && items.length === 0
  const zkQuery = useQuery({
    queryKey: ['zk-identidad', termino],
    // Primero como Modelo y, solo si ahí no hay ningún indicio, como SKU (mismo orden que la búsqueda masiva automática).
    queryFn: async ({ signal }) => {
      const comoModelo = await productsApi.zkIdentidad({ modelo: termino }, signal)
      return comoModelo.clasificacion === 'NO_EXISTE_EN_BD_NI_ZK' ? productsApi.zkIdentidad({ sku: termino }, signal) : comoModelo
    },
    enabled: sinResultadosEnBd && !soloLectura,
  })

  return (
    <div className="card-surface">
      <h2 className="font-semibold">Búsqueda individual</h2>
      <form
        className="mt-3 flex flex-col gap-2 sm:flex-row"
        onSubmit={(e) => e.preventDefault()}
        role="search"
      >
        <input
          type="search"
          aria-label="Valor a buscar"
          aria-controls={listaId}
          aria-describedby="ayuda-busqueda-individual"
          value={valor}
          onChange={(e) => setValor(e.target.value)}
          onKeyDown={alBajarTecla}
          placeholder="Modelo o SKU, ej. 241208"
          className="input-field flex-1 text-base"
          autoFocus
        />
      </form>
      <p id="ayuda-busqueda-individual" className="mt-1 text-xs text-[var(--color-text-muted)]">
        Escribe un Modelo o un SKU: se detecta solo y los resultados se filtran mientras escribes (mínimo{' '}
        {MIN_CARACTERES_BUSQUEDA} caracteres).
      </p>

      {/* Estado discreto y anunciado a lectores de pantalla, sin desmontar la
          lista anterior mientras llega la nueva. */}
      <p aria-live="polite" className="mt-2 min-h-5 text-sm text-[var(--color-text-muted)]">
        {query.isFetching && habilitada
          ? 'Buscando…'
          : habilitada && query.data
            ? `${query.data.total_items} resultado(s)`
            : ''}
      </p>

      {query.isError && (
        <div className="mt-1">
          <ErrorBanner error={query.error} />
        </div>
      )}

      <div id={listaId}>
        {sinResultadosEnBd && (
          <>
            <EmptyState title="No se encontró en BD_PRODUCTOS" description={`Búsqueda: "${termino}"`} />
            {zkQuery.isFetching && (
              <p className="mt-2 text-sm text-[var(--color-text-muted)]">Consultando ZK_ORDENAMIENTO.xlsx…</p>
            )}
            {zkQuery.data?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA' && (
              <div className="mt-2 rounded-md border border-[var(--color-info)] bg-[var(--color-info-bg)] p-3 text-sm">
                <p className="font-medium">Se encontró en ZK_ORDENAMIENTO.xlsx.</p>
                <p className="text-[var(--color-text-muted)]">{zkQuery.data.datos?.descripcion}</p>
                <Link
                  to={`/productos/nuevo-desde-zk?modelo=${encodeURIComponent(zkQuery.data.datos?.modelo ?? termino)}`}
                  className="btn-primary mt-2 inline-block"
                >
                  Crear desde ZK
                </Link>
              </div>
            )}
            {zkQuery.data?.clasificacion === 'MODELO_AMBIGUO_EN_ZK' && (zkQuery.data.candidatos?.length ?? 0) > 0 && (
              <div className="mt-2 rounded-md border border-[var(--color-warning)] bg-[var(--color-warning-bg)] p-3 text-sm">
                <p className="font-medium text-[var(--color-warning)]">{zkQuery.data.mensaje}</p>
                <ul className="mt-2 space-y-2">
                  {zkQuery.data.candidatos!.map((c) => (
                    <li key={c.sku}>
                      <Link
                        to={`/productos/nuevo-desde-zk?sku=${encodeURIComponent(c.sku ?? '')}`}
                        className="inline-block rounded-md border border-[var(--color-info)] px-3 py-1.5 font-medium text-[var(--color-info)]"
                      >
                        SKU {c.sku ?? '—'} · {c.descripcion ?? '(sin descripción)'}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {zkQuery.data &&
              zkQuery.data.clasificacion !== 'SOLO_EN_ZK_COINCIDENCIA_UNICA' &&
              !(zkQuery.data.clasificacion === 'MODELO_AMBIGUO_EN_ZK' && (zkQuery.data.candidatos?.length ?? 0) > 0) && (
                <p className="mt-2 text-sm text-[var(--color-warning)]">{zkQuery.data.mensaje}</p>
              )}
          </>
        )}

        {items.map((p, indice) => (
          <div
            key={p.modelo}
            className={`mt-2 rounded-md border p-3 ${
              indice === resaltado ? 'border-[var(--color-info)] bg-[var(--color-info-bg)]' : 'border-[var(--color-border)]'
            }`}
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold">{p.modelo}</span>
              <span className="text-[var(--color-text-muted)]">SKU {p.sku}</span>
              <StatusBadge label={p.vigente_actual ?? 'SIN DATO'} tone={toneForVigente(p.vigente_actual)} />
              <StatusBadge label={`FT.WEB ${p.ft_web_actual ?? '—'}`} tone={toneForFtWeb(p.ft_web_actual)} />
              {p.tiene_errores_campo_valor && <StatusBadge label="Error Campo/Valor" tone="danger" />}
            </div>
            <p className="mt-1 text-sm text-[var(--color-text-muted)]">{p.descripcion}</p>
            <Link
              to={soloLectura ? buildTechnicalSheetUrl(p.modelo) : buildProductEditUrl(p.modelo)}
              className="mt-2 inline-block text-sm font-medium text-[var(--color-info)] underline"
            >
              {soloLectura ? 'Ver ficha' : 'Ver / editar detalle'}
            </Link>
          </div>
        ))}

        {query.data && query.data.total_items > items.length && (
          <p className="mt-2 text-xs text-[var(--color-text-muted)]">
            Mostrando los primeros {items.length} de {query.data.total_items}. Afina la búsqueda para ver
            menos.
          </p>
        )}
      </div>
    </div>
  )
}

/** Bandeja de borradores sin auditar (sección "Borradores acumulados de
 * ficha", 2026-09-18): productos editados desde la ficha individual o desde
 * Fichas TOGroup ("Enviar a grilla") que todavía no se mandaron a auditoría.
 * A propósito NO depende de `workspace.resultados` -- antes esta lista
 * desaparecía en cuanto se hacía una búsqueda nueva (o si no había ninguna
 * búsqueda activa), aunque los borradores siguieran ahí. Ahora se acumulan
 * durante el día entero, de cualquier búsqueda, hasta que el usuario elige
 * auditarlos o descartarlos a mano. */
function AccumulatedChangesPanel() {
  const workspace = useSearchWorkspace()
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const modelos = Object.keys(workspace.cambiosLocales)
  // No todo-o-nada (sección "flexible a las opciones que tenemos",
  // 2026-09-18): se guardan los EXCLUIDOS, no los seleccionados, para que un
  // borrador nuevo que aparezca mientras el panel está abierto entre ya
  // marcado por defecto, sin tener que sincronizar la lista a mano.
  const [excluidos, setExcluidos] = useState<Set<string>>(new Set())
  const seleccionados = modelos.filter((m) => !excluidos.has(m))
  const auditarFilas = (filas: Record<string, string | null>[]) =>
    auditApi.previewEdit({ filas, usuario: user?.username ?? 'desconocido' })
  // Se recuerda qué se auditó: los borradores siguen cambiando por detrás.
  const auditMutation = useMutation({
    mutationFn: (auditado: { modelos: string[]; filas: Record<string, string>[] }) => auditarFilas(auditado.filas),
  })

  if (modelos.length === 0) return null

  function formatHora(iso: string | undefined): string {
    if (!iso) return '—'
    return new Date(iso).toLocaleString('es-PE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
  }

  function toggle(m: string) {
    setExcluidos((prev) => {
      const next = new Set(prev)
      if (next.has(m)) next.delete(m)
      else next.add(m)
      return next
    })
  }

  function descartar(m: string) {
    discardLocalChanges(m)
    setExcluidos((prev) => {
      if (!prev.has(m)) return prev
      const next = new Set(prev)
      next.delete(m)
      return next
    })
  }

  // Solo se descarta lo que entró en el guardado. Antes se descartaba lo
  // marcado en ese momento: un borrador llegado después de auditar se perdía.
  function handleCommitted(indicesGuardados: number[]) {
    for (const i of indicesGuardados) {
      const modelo = auditMutation.variables?.modelos[i - 1]
      if (modelo) discardLocalChanges(modelo)
    }
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    void queryClient.invalidateQueries({ queryKey: ['products'] })
    auditMutation.reset()
  }

  return (
    <div className="card-surface space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Pendientes de auditar ({modelos.length})</h2>
        <label className="flex items-center gap-2 text-sm text-[var(--color-text-muted)]">
          <input
            type="checkbox"
            checked={excluidos.size === 0}
            onChange={(e) => setExcluidos(e.target.checked ? new Set() : new Set(modelos))}
          />
          {seleccionados.length} de {modelos.length} seleccionados
        </label>
      </div>
      <p className="text-sm text-[var(--color-text-muted)]">
        Borradores guardados sin enviar todavía a producción, de cualquier búsqueda o pantalla. Elegí
        cuáles auditar ahora; el resto sigue esperando.
      </p>
      <ul className="divide-y divide-[var(--color-border)] text-sm">
        {modelos.map((m) => (
          <li key={m} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={!excluidos.has(m)} onChange={() => toggle(m)} />
              <strong>{m}</strong>{' '}
              <span className="text-[var(--color-text-muted)]">
                {formatHora(workspace.cambiosLocalesInfo[m]?.hora)} ·{' '}
                {workspace.cambiosLocalesInfo[m]?.origen ?? 'Ficha individual'}
              </span>
            </label>
            <button type="button" onClick={() => descartar(m)} className="text-[var(--color-danger)] underline">
              Descartar
            </button>
          </li>
        ))}
      </ul>
      {!auditMutation.data && (
        <button
          type="button"
          disabled={auditMutation.isPending || seleccionados.length === 0}
          onClick={() =>
            auditMutation.mutate({
              modelos: seleccionados,
              filas: seleccionados.map((m) => workspace.cambiosLocales[m]),
            })
          }
          aria-busy={auditMutation.isPending}
          className="btn-primary"
        >
          {auditMutation.isPending ? 'Auditando…' : `Auditar los ${seleccionados.length} cambio(s) seleccionados`}
        </button>
      )}
      {auditMutation.isError && <ErrorBanner error={auditMutation.error} />}
      {auditMutation.data && (
        <AuditSelectionPanel
          auditoria={auditMutation.data}
          obtenerFilas={() => auditMutation.variables.filas}
          auditar={auditarFilas}
          onCommitted={handleCommitted}
        />
      )}
    </div>
  )
}

function BulkSearch() {
  const navigate = useNavigate()
  const workspace = useSearchWorkspace()
  const seleccionados = workspace.seleccion
  const encontrados = workspace.resultados.filter((r) => r.producto)
  // T7: mismos "Solo en ZK" que ya cuenta el resumen de abajo, en un lote --
  // los enlaces por fila (sección "Solo en ZK" de la tabla) se mantienen.
  const soloEnZkModelos = workspace.resultados
    .filter((r) => r.zk?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA')
    .map((r) => r.zk!.datos?.modelo)
    .filter((m): m is string => Boolean(m))
  const [texto, setTexto] = useState(workspace.textoOriginal)
  const [tipo, setTipo] = useState<TipoBusqueda>(workspace.tipo)
  const mutation = useMutation({
    mutationFn: (vars: { texto: string; tipo: TipoBusqueda }) =>
      productsApi.busquedaMasiva({ textoPegado: vars.texto, tipo: vars.tipo }),
    onSuccess: (data, vars) => setSearchResults(vars.texto, vars.tipo, data),
  })

  // Restaura la posición de scroll UNA vez, al volver de un editor (sección 7
  // del encargo UX) -- nunca en cada render, para no pelear con el usuario
  // mientras lee la lista.
  const restoredScroll = useRef(false)
  useEffect(() => {
    if (restoredScroll.current || workspace.resultados.length === 0) return
    restoredScroll.current = true
    window.scrollTo(0, workspace.scrollY)
  }, [workspace.resultados.length, workspace.scrollY])

  useEffect(() => {
    function onScroll() {
      setScrollPosition(window.scrollY)
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  return (
    <div className="card-surface">
      <h2 className="font-semibold">Búsqueda masiva por Modelo/SKU</h2>
      <p className="mt-1 text-sm text-[var(--color-text-muted)]">
        Pega una columna copiada desde Excel (una entrada por línea). Admite saltos de línea Windows/Unix y
        filas vacías.
      </p>
      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end">
        <label className="flex-1">
          <span className="sr-only">Texto pegado</span>
          <textarea
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            rows={6}
            placeholder={'241208\n10006\n...'}
            className="input-field w-full font-mono text-sm"
          />
        </label>
        <div className="flex flex-col gap-2">
          <select
            aria-label="Tipo de búsqueda masiva"
            value={tipo}
            onChange={(e) => setTipo(e.target.value as TipoBusqueda)}
            className="input-field text-sm"
          >
            <option value="auto">Automático</option>
            <option value="modelo">Modelo</option>
            <option value="sku">SKU</option>
          </select>
          <button
            type="button"
            disabled={!texto.trim() || mutation.isPending}
            onClick={() => mutation.mutate({ texto, tipo })}
            aria-busy={mutation.isPending}
            className="btn-primary"
          >
            {mutation.isPending ? 'Filtrando…' : 'Filtrar'}
          </button>
        </div>
      </div>

      {mutation.isError && (
        <div className="mt-3">
          <ErrorBanner error={mutation.error} />
        </div>
      )}

      {workspace.resultados.length > 0 && (
        <div className="mt-4">
          <div className="flex flex-wrap gap-3 text-sm">
            <span>
              Recibidas: <strong>{workspace.resultados.length}</strong>
            </span>
            <span className="text-[var(--color-success)]">
              Encontradas: <strong>{workspace.resultados.filter((r) => r.producto).length}</strong>
            </span>
            <span className="text-[var(--color-danger)]">
              No encontradas:{' '}
              <strong>{workspace.resultados.filter((r) => r.estado === 'NO_ENCONTRADO').length}</strong>
            </span>
            <span className="text-[var(--color-warning)]">
              Duplicadas:{' '}
              <strong>{workspace.resultados.filter((r) => r.estado === 'DUPLICADO_EN_CONSULTA').length}</strong>
            </span>
            <span className="text-[var(--color-warning)]">
              Ambiguas: <strong>{workspace.resultados.filter((r) => r.estado === 'AMBIGUO').length}</strong>
            </span>
            <span className="text-[var(--color-text-muted)]">
              Inválidas:{' '}
              <strong>{workspace.resultados.filter((r) => r.estado === 'ENTRADA_INVALIDA').length}</strong>
            </span>
            <span className="text-[var(--color-info)]">
              Solo en ZK:{' '}
              <strong>
                {
                  workspace.resultados.filter((r) => r.zk?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA')
                    .length
                }
              </strong>
            </span>
          </div>

          {encontrados.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
              <button
                type="button"
                onClick={() => agregarASeleccion(encontrados.map((r) => String(r.producto!.modelo)))}
                className="btn-secondary"
              >
                Marcar los {encontrados.length} encontrados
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
                {seleccionados.length.toLocaleString('es')} marcado(s) · se conservan al abrir un producto y
                volver
              </span>
            </div>
          )}

          {soloEnZkModelos.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Link
                to={buildCreateFromZkUrl(soloEnZkModelos)}
                className="inline-flex min-h-11 items-center rounded-md border border-[var(--color-info)] px-3 text-sm font-medium text-[var(--color-info)]"
              >
                Crear los {soloEnZkModelos.length} "Solo en ZK" en un lote
              </Link>
              {/* Para exportarlos a Excel: el exportador ya los busca en ZK. */}
              <button type="button" onClick={() => agregarASeleccion(soloEnZkModelos)} className="btn-secondary">
                Marcar los {soloEnZkModelos.length} "Solo en ZK"
              </button>
            </div>
          )}

          <ProductResultActions
            seleccionados={seleccionados}
            totalEncontrado={0}
            filtros={SIN_FILTROS}
            workspaceId={workspace.workspaceId}
            totalParaGrilla={encontrados.length}
            onEditarEnGrilla={() => navigate('/productos-grilla?origen=workspace')}
          />

          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="text-left text-[var(--color-text-muted)]">
                  <th scope="col" className="pb-2 px-2">
                    <span className="sr-only">Seleccionar</span>
                  </th>
                  <th scope="col" className="pb-2">
                    #
                  </th>
                  <th scope="col" className="pb-2">
                    Entrada
                  </th>
                  <th scope="col" className="pb-2">
                    Estado
                  </th>
                  <th scope="col" className="pb-2">
                    Modelo
                  </th>
                  <th scope="col" className="pb-2" />
                </tr>
              </thead>
              <tbody>
                {workspace.resultados.map((r, indice) => {
                  const modelo = r.producto ? String(r.producto.modelo) : null
                  // ALTA DESDE ZK: un candidato "Solo en ZK" también se puede
                  // marcar y exportar -- la MISMA exportación por Modelo lo
                  // busca en ZK cuando no está en BD_PRODUCTOS (sección 6,
                  // antes pendiente, de docs/ADD_FROM_ZK.md).
                  const identificadorZk =
                    r.zk?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA' ? (r.zk.datos?.modelo ?? null) : null
                  const identificador = modelo ?? identificadorZk
                  const modificado = modelo ? modelo in workspace.cambiosLocales : false
                  const revisado = modelo ? workspace.revisados.includes(modelo) : false
                  return (
                    <tr
                      key={r.posicion}
                      className={`border-t border-[var(--color-border)] ${
                        indice === workspace.indiceSeleccionado ? 'bg-[var(--color-info-bg)]' : ''
                      }`}
                    >
                      <td className="py-1.5 px-2">
                        {identificador && (
                          <input
                            type="checkbox"
                            aria-label={`Seleccionar ${identificador}`}
                            checked={seleccionados.includes(identificador)}
                            onChange={() => alternarSeleccion(identificador)}
                          />
                        )}
                      </td>
                      <td className="py-1.5">{r.posicion}</td>
                      <td className="py-1.5 font-mono">{r.entrada_original}</td>
                      <td className="py-1.5">
                        <StatusBadge
                          label={ESTADO_LABEL[r.estado] ?? r.estado}
                          tone={
                            r.estado.startsWith('ENCONTRADO')
                              ? 'success'
                              : r.estado === 'NO_ENCONTRADO'
                                ? 'danger'
                                : 'warning'
                          }
                        />
                        {modificado && <StatusBadge label="Modificado" tone="warning" />}
                        {revisado && <StatusBadge label="Revisado" tone="success" />}
                        {r.zk && (
                          <StatusBadge
                            label={ZK_ESTADO_LABEL[r.zk.clasificacion] ?? r.zk.clasificacion}
                            tone={r.zk.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA' ? 'success' : 'warning'}
                          />
                        )}
                      </td>
                      <td className="py-1.5">{modelo ?? r.zk?.datos?.modelo ?? '—'}</td>
                      <td className="py-1.5">
                        {modelo && (
                          <Link
                            to={buildProductEditUrl(modelo)}
                            onClick={() => setSelectedIndex(indice)}
                            className="text-[var(--color-info)] underline"
                          >
                            Ver / editar
                          </Link>
                        )}
                        {!modelo && r.zk?.clasificacion === 'SOLO_EN_ZK_COINCIDENCIA_UNICA' && r.zk.datos?.modelo && (
                          <Link
                            to={`/productos/nuevo-desde-zk?modelo=${encodeURIComponent(r.zk.datos.modelo)}`}
                            className="text-[var(--color-info)] underline"
                          >
                            Crear desde ZK
                          </Link>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

export function SearchPage() {
  useDocumentTitle('Buscar productos')
  const { user } = useAuth()
  // CONTROL_CALIDAD (equipo de calidad) e IMPORTACIONES solo revisan fichas en modo lectura --
  // búsqueda masiva, borradores acumulados y "editar en grilla" son todos
  // caminos hacia edición/auditoría, fuera de su alcance (backend 403 si se
  // intentaran).
  if (user?.role !== 'ADMINISTRADOR') {
    return (
      <div className="page-shell space-y-4">
        <h1 className="page-title">Buscar productos</h1>
        <p className="text-sm text-[var(--color-text-muted)]">Escribe un Modelo o un SKU y abre su ficha en solo lectura.</p>
        <IndividualSearch soloLectura />
      </div>
    )
  }

  return (
    <div className="page-shell space-y-4">
      <h1 className="page-title">Buscar productos</h1>
      <p className="text-sm text-[var(--color-text-muted)]">Búsqueda individual o masiva por Modelo/SKU, con alta desde ZK si no existe.</p>
      <IndividualSearch soloLectura={false} />
      <BulkSearch />
      <AccumulatedChangesPanel />
    </div>
  )
}
