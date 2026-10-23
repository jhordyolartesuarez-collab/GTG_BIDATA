import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { reportUnsavedChanges } from '../../app/unsavedChanges'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import * as productsApi from '../../api/products'
import * as auditApi from '../../api/audit'
import * as dashboardApi from '../../api/dashboard'
import { useAuth } from '../auth/AuthContext'
import { parseProductEditSearch, buildProductEditUrl } from '../../utils/productRoutes'
import { useVolver } from '../../utils/useVolver'
import {
  discardLocalChanges,
  markRevisado,
  saveLocalChanges,
  setSelectedIndex,
  useSearchWorkspace,
} from '../search/searchWorkspace'
import { LoadingBlock, ErrorBanner } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { CalculatedTag, StatusBadge, toneForFtWeb, toneForVigente } from '../../components/common/StatusBadge'
import { AuditPreviewPanel } from '../../components/audit/AuditPreviewPanel'
import { DryRunPanel } from '../../components/audit/DryRunPanel'
import { TechnicalSheetPreview, type TechnicalSheetPreviewProduct } from '../../components/technical-sheet/TechnicalSheetPreview'
import { buildTechnicalSheetData } from '../../utils/technicalSheetMapping'
import type { Product } from '../../types/api'

// Nombres lógicos alineados con backend/app/utils/editable_columns.py --
// nunca se inventan aquí, deben coincidir letra por letra con lo que el
// backend espera en `filas`.
const SINGLE_FIELDS = [
  ['modelo', 'Modelo'],
  ['sku', 'SKU'],
  ['descripcion', 'Descripción'],
  ['marca', 'Marca'],
  ['codigo_familia', 'Código familia'],
  ['familia', 'Familia'],
  ['codigo_subfamilia', 'Código subfamilia'],
  ['subfamilia', 'Subfamilia'],
  ['lnegocio', 'L. Negocio'],
  ['orden', 'Orden'],
] as const

const TEXT_FIELDS = [
  ['aplicacion', 'Aplicación'],
  ['recomendaciones', 'Recomendaciones'],
  ['observaciones', 'Observaciones'],
] as const

function buildInitialForm(producto: Product | null): Record<string, string> {
  if (!producto) return {}
  const form: Record<string, string> = {}
  for (const [name] of SINGLE_FIELDS) {
    const value = (producto as unknown as Record<string, unknown>)[name === 'lnegocio' ? 'l_negocio' : name]
    form[name] = value == null ? '' : String(value)
  }
  for (const [name] of TEXT_FIELDS) {
    const value = (producto as unknown as Record<string, unknown>)[name]
    form[name] = value == null ? '' : String(value)
  }
  for (const item of producto.especificaciones) {
    form[`campo${item.numero}`] = item.campo ?? ''
    form[`valor${item.numero}`] = item.valor ?? ''
  }
  for (const item of producto.caracteristicas) {
    form[`carac${item.numero}`] = item.carac ?? ''
    if (item.valor_header) form[`valorpunto${item.numero}`] = item.valor ?? ''
  }
  return form
}

function useProductoActual(modelo: string | null) {
  return useQuery({
    queryKey: ['product', modelo],
    queryFn: ({ signal }) => productsApi.buscarPorModelo(modelo as string, signal),
    enabled: modelo !== null,
  })
}

function Section({
  title,
  defaultOpen,
  children,
}: {
  title: string
  defaultOpen?: boolean
  children: ReactNode
}) {
  return (
    <details className="table-shell" open={defaultOpen}>
      <summary className="cursor-pointer px-4 py-3 font-semibold">{title}</summary>
      <div className="border-t border-[var(--color-border)] p-4">{children}</div>
    </details>
  )
}

function Field({
  label,
  name,
  value,
  original,
  onChange,
  onReset,
}: {
  label: string
  name: string
  value: string
  original: string
  onChange: (v: string) => void
  onReset: () => void
}) {
  const dirty = value !== original
  return (
    <div>
      <label htmlFor={name} className="flex items-center justify-between text-sm font-medium">
        <span>{label}</span>
        {dirty && (
          <button type="button" onClick={onReset} className="text-xs text-[var(--color-info)] underline">
            Restaurar
          </button>
        )}
      </label>
      <input
        id={name}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={`mt-1 w-full rounded-md border px-3 py-2 text-sm ${
          dirty
            ? 'border-[var(--color-warning)] bg-[var(--color-warning-bg)]'
            : 'border-[var(--color-border)] bg-transparent'
        }`}
      />
    </div>
  )
}

export function ProductEditPage() {
  const [searchParams] = useSearchParams()
  const { modelo, pendiente } = parseProductEditSearch(searchParams)

  if (!modelo) {
    return (
      <ErrorBanner
        error={new Error('Falta el parámetro "modelo" en la URL. Vuelve a la búsqueda o al listado de productos.')}
      />
    )
  }

  // `key={modelo}` fuerza un remontaje completo al navegar entre productos
  // (Anterior/Siguiente) -- misma ruta, mismo componente, pero el estado de
  // edición de un producto nunca debe sobrevivir al cambiar de Modelo. Con
  // esto el formulario/paneles nacen limpios en cada producto sin necesitar
  // un efecto que los reinicie a mano.
  return <ProductEditPageInner key={modelo} modelo={modelo} pendiente={pendiente} />
}

/** "Llévame a corregirlo" (mascota, docs/MASCOTA.md): con `?pendiente=<id>` abre
 * la sección del campo donde se corrige ese pendiente, lo enfoca y lo deja marcado
 * para que la mascota explique qué falta. El campo sale del catálogo del servidor
 * (`campo_editor`); aquí no se decide nada. En Campo/Valor salta a la pareja que el
 * editor ya marcó como inválida, si hay una. */
function useLlevarAlPendiente(pendiente: string | null, producto: Product | null) {
  const catalogo = useQuery({
    queryKey: ['dashboard', 'filtros'],
    queryFn: ({ signal }) => dashboardApi.catalogoFiltros(signal),
    staleTime: Infinity,
    enabled: pendiente !== null,
  })
  const def = catalogo.data?.find((f) => f.id === pendiente)
  useEffect(() => {
    const campo = def?.campo_editor
    if (!producto || !def || !campo) return
    let destino: HTMLElement | null = null
    const t = setTimeout(() => {
      destino =
        (campo.startsWith('campo') ? document.querySelector<HTMLElement>('[id^="campo"][aria-invalid="true"]') : null) ??
        document.getElementById(campo)
      if (!destino) return
      const seccion = destino.closest('details')
      if (seccion) seccion.open = true
      destino.dataset.mascotaAviso = `Aquí: ${def.etiqueta}`
      destino.dataset.mascotaDetalle = def.tooltip
      destino.dataset.mascotaGravedad = def.severidad === 'error' ? 'media' : 'baja'
      destino.scrollIntoView({ block: 'center' })
      destino.focus({ preventScroll: true })
    }, 50)
    return () => {
      clearTimeout(t)
      if (destino) {
        delete destino.dataset.mascotaAviso
        delete destino.dataset.mascotaDetalle
        delete destino.dataset.mascotaGravedad
      }
    }
  }, [producto, def])
}

function ProductEditPageInner({ modelo, pendiente }: { modelo: string; pendiente: string | null }) {
  useDocumentTitle(`Editar ${modelo}`)
  const navigate = useNavigate()
  const volver = useVolver()
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const query = useProductoActual(modelo)
  const producto = query.data?.producto ?? null
  useLlevarAlPendiente(pendiente, producto)
  const workspace = useSearchWorkspace()
  const [guardado, setGuardado] = useState(false)
  const [borradorGuardado, setBorradorGuardado] = useState(false)

  const initialForm = useMemo(() => buildInitialForm(producto), [producto])
  // Semilla perezosa: los cambios acumulados de este Modelo en el workspace
  // (si el usuario ya lo había editado antes en esta misma búsqueda) se
  // recuperan una sola vez al montar -- el remontaje por `key` de arriba
  // garantiza que esto corre de nuevo en cada producto distinto.
  const [form, setForm] = useState<Record<string, string>>(() => workspace.cambiosLocales[modelo] ?? {})
  const effectiveForm = Object.keys(form).length ? form : initialForm
  const [previewOpen, setPreviewOpen] = useState(false)
  const [forceEspecOpen, setForceEspecOpen] = useState(false)

  // Deshacer/rehacer para "Editar en ficha" (sección 3 del encargo). Solo
  // cubre ediciones que entran POR LA FICHA -- el formulario lateral ya tiene
  // su propio "Restaurar" campo a campo y no necesitaba esto. Escribe en el
  // MISMO `form` de siempre (vía `setField`), nunca un estado paralelo.
  const [fichaPast, setFichaPast] = useState<{ name: string; prev: string }[][]>([])
  const [fichaFuture, setFichaFuture] = useState<{ name: string; prev: string }[][]>([])

  const previewMutation = useMutation({
    mutationFn: () =>
      auditApi.previewEdit({ filas: [effectiveForm], usuario: user?.username ?? 'desconocido' }),
  })

  const cambios = Object.entries(effectiveForm).filter(([k, v]) => (initialForm[k] ?? '') !== v)

  const unsavedKey = useId()
  useEffect(() => {
    reportUnsavedChanges(unsavedKey, cambios.length > 0)
  }, [unsavedKey, cambios.length])
  useEffect(() => () => reportUnsavedChanges(unsavedKey, false), [unsavedKey])

  // Al salir de la página por completo (no por Anterior/Siguiente/Volver a
  // resultados, que ya persisten explícitamente) -- p. ej. un enlace del
  // sidebar -- se guardan igual los cambios en memoria del workspace, nunca
  // se pierden en silencio. Vía ref porque el cleanup de un efecto montado
  // una sola vez ve variables congeladas del primer render.
  const latestRef = useRef({ modelo, cambiosLength: cambios.length, effectiveForm, guardado })
  useEffect(() => {
    latestRef.current = { modelo, cambiosLength: cambios.length, effectiveForm, guardado }
  })
  useEffect(() => {
    return () => {
      const { modelo: m, cambiosLength, effectiveForm: ef, guardado: g } = latestRef.current
      if (!m || g) return
      if (cambiosLength > 0) saveLocalChanges(m, ef)
      else discardLocalChanges(m)
    }
  }, [])

  const productosEncontrados = useMemo(
    () => workspace.resultados.filter((r) => r.producto).map((r) => r.producto!),
    [workspace.resultados],
  )
  const posActual = modelo ? productosEncontrados.findIndex((p) => String(p.modelo) === modelo) : -1
  const tieneWorkspace = posActual !== -1
  const anterior = tieneWorkspace && posActual > 0 ? productosEncontrados[posActual - 1] : null
  const siguiente =
    tieneWorkspace && posActual < productosEncontrados.length - 1 ? productosEncontrados[posActual + 1] : null
  const revisado = modelo ? workspace.revisados.includes(modelo) : false

  // Tras un guardado real (guardado=true), initialForm todavía no refleja lo
  // recién escrito hasta que termine el refetch invalidado en handleGuardado
  // -- en esa ventana `cambios` puede seguir viendo el mismo diff de antes
  // del guardado. Sin este guard, Anterior/Siguiente/Volver justo después de
  // guardar reescribirían ese diff ya guardado en cambiosLocales (hallazgo 3
  // del plan: "vuelve a guardar el borrador... aunque ya se guardó").
  function persistCurrentChanges() {
    if (!modelo || guardado) return
    if (cambios.length > 0) saveLocalChanges(modelo, effectiveForm)
    else discardLocalChanges(modelo)
  }

  function handleGuardado() {
    discardLocalChanges(modelo)
    void queryClient.invalidateQueries({ queryKey: ['product', modelo] })
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    void queryClient.invalidateQueries({ queryKey: ['products'] })
    setGuardado(true)
  }

  // Explícito (antes esto solo pasaba implícitamente al salir de la página
  // sin guardar, sección "Borradores acumulados de ficha", 2026-09-18): no
  // toca producción, solo dice explícitamente "no audito esto todavía". Queda
  // visible en /buscar hasta que se audite o se descarte a mano.
  function handleGuardarBorrador() {
    saveLocalChanges(modelo, effectiveForm)
    setBorradorGuardado(true)
  }

  function irA(destinoModelo: string, indice: number) {
    persistCurrentChanges()
    setSelectedIndex(indice)
    navigate(buildProductEditUrl(destinoModelo), { replace: true })
  }

  function volverAResultados() {
    persistCurrentChanges()
    volver()
  }

  function handlePreviewFocusField(_productoId: string, numero: number) {
    setPreviewOpen(false)
    setForceEspecOpen(true)
    setTimeout(() => {
      const el = document.getElementById(`campo${numero}`)
      el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      el?.focus()
    }, 50)
  }
  const previewProductos: TechnicalSheetPreviewProduct[] = useMemo(() => {
    if (!producto) return []
    return [
      {
        id: `producto-${producto.excel_row}`,
        etiqueta: `${String(producto.modelo)} / ${String(producto.sku)}`,
        actual: buildTechnicalSheetData((l) => initialForm[l]),
        // Siempre definida (antes solo con cambios.length > 0): "Editar en
        // ficha" (sección 3) debe poder arrancar sin haber editado nada
        // todavía en el formulario lateral. Cuando no hay cambios, PROPUESTA
        // == ACTUAL -- technicalSheetDataEquals ya lo señala en el overlay.
        propuesta: buildTechnicalSheetData((l) => effectiveForm[l]),
        edicion: {
          onEditField: setFieldFromFicha,
          onRestoreField: resetField,
          onRestoreFields: resetFields,
          onUndo: fichaUndo,
          onRedo: fichaRedo,
          canUndo: fichaPast.length > 0,
          canRedo: fichaFuture.length > 0,
          cambiosPendientes: cambios.length,
        },
      },
    ]
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [producto, initialForm, effectiveForm, cambios.length, fichaPast.length, fichaFuture.length])

  if (query.isLoading) return <LoadingBlock label="Cargando producto…" />
  if (query.isError) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  if (!producto) return <ErrorBanner error={new Error(`No se encontró el producto "${modelo}".`)} />

  function setField(name: string, value: string) {
    setForm((prev) => ({ ...(Object.keys(prev).length ? prev : initialForm), [name]: value }))
  }
  function resetField(name: string) {
    setForm((prev) => ({
      ...(Object.keys(prev).length ? prev : initialForm),
      [name]: initialForm[name] ?? '',
    }))
  }
  function resetFields(names: string[]) {
    for (const name of names) resetField(name)
  }
  function discardAll() {
    setForm({})
    if (modelo) discardLocalChanges(modelo)
  }

  // "Editar en ficha": cada campo comprometido (blur/Enter en el campo
  // editable de la ficha) es UNA entrada de deshacer -- igual granularidad
  // que una celda de ProductExcelGrid (que tampoco comete por tecla).
  function setFieldFromFicha(name: string, value: string) {
    const prev = effectiveForm[name] ?? ''
    if (prev === value) return
    setFichaPast((p) => [...p, [{ name, prev }]])
    setFichaFuture([])
    setField(name, value)
  }
  function fichaUndo() {
    setFichaPast((p) => {
      if (p.length === 0) return p
      const batch = p[p.length - 1]
      const redoBatch = batch.map(({ name }) => ({ name, prev: effectiveForm[name] ?? '' }))
      for (const { name, prev } of batch) setField(name, prev)
      setFichaFuture((f) => [redoBatch, ...f])
      return p.slice(0, -1)
    })
  }
  function fichaRedo() {
    setFichaFuture((f) => {
      if (f.length === 0) return f
      const batch = f[0]
      const undoBatch = batch.map(({ name }) => ({ name, prev: effectiveForm[name] ?? '' }))
      for (const { name, prev } of batch) setField(name, prev)
      setFichaPast((p) => [...p, undoBatch])
      return f.slice(1)
    })
  }

  return (
    <div className="page-shell space-y-4">
      {tieneWorkspace ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={volverAResultados}
              className="btn-secondary"
            >
              ← Volver a resultados
            </button>
            <span className="text-[var(--color-text-muted)]">
              Producto {posActual + 1} de {productosEncontrados.length}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!anterior}
              onClick={() => anterior && irA(String(anterior.modelo), posActual - 1)}
              title={anterior ? `${String(anterior.modelo)} / SKU ${String(anterior.sku)}` : undefined}
              className="btn-secondary"
            >
              ← Anterior
            </button>
            <button
              type="button"
              disabled={!siguiente}
              onClick={() => siguiente && irA(String(siguiente.modelo), posActual + 1)}
              title={siguiente ? `${String(siguiente.modelo)} / SKU ${String(siguiente.sku)}` : undefined}
              className="btn-secondary"
            >
              Siguiente →
            </button>
            <button
              type="button"
              onClick={() => markRevisado(modelo)}
              disabled={revisado}
              className="btn-secondary"
            >
              {revisado ? 'Revisado ✓' : 'Marcar como revisado'}
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => {
            persistCurrentChanges()
            volver()
          }}
          className="btn-secondary"
        >
          ← Volver
        </button>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="page-title">{String(producto.modelo)}</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            SKU {String(producto.sku)} · Fila Excel {producto.excel_row}
          </p>
          <Link
            to={`/historial?${new URLSearchParams({ modelo }).toString()}`}
            onClick={persistCurrentChanges}
            className="text-sm text-[var(--color-info)] underline"
          >
            Historial de este producto
          </Link>
        </div>
        <div className="flex items-center gap-2 text-sm">
          <span>{cambios.length} cambio(s) sin guardar</span>
          {cambios.length > 0 && (
            <button
              type="button"
              onClick={discardAll}
              className="btn-secondary"
            >
              Descartar cambios
            </button>
          )}
          <button
            type="button"
            onClick={() => setPreviewOpen(true)}
            className="btn-secondary"
          >
            Vista previa de ficha
          </button>
        </div>
      </div>

      <Section title="Identificación y clasificación" defaultOpen>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {SINGLE_FIELDS.map(([name, label]) => (
            <Field
              key={name}
              name={name}
              label={label}
              value={effectiveForm[name] ?? ''}
              original={initialForm[name] ?? ''}
              onChange={(v) => setField(name, v)}
              onReset={() => resetField(name)}
            />
          ))}
        </div>
      </Section>

      <Section title="Textos">
        <div className="grid grid-cols-1 gap-3">
          {TEXT_FIELDS.map(([name, label]) => (
            <Field
              key={name}
              name={name}
              label={label}
              value={effectiveForm[name] ?? ''}
              original={initialForm[name] ?? ''}
              onChange={(v) => setField(name, v)}
              onReset={() => resetField(name)}
            />
          ))}
        </div>
      </Section>

      <Section
        key={forceEspecOpen ? 'espec-open' : 'espec-closed'}
        defaultOpen={forceEspecOpen}
        title={`Especificaciones técnicas (${producto.especificaciones.length} parejas Campo/Valor)`}
      >
        <p className="mb-3 text-xs text-[var(--color-text-muted)]">
          Campo con contenido y Valor vacío (o viceversa) es un error bloqueante. Ambos vacíos es válido. El
          orden no se altera ni se compacta. La validación final la aplica el servidor al generar la auditoría
          previa.
        </p>
        <div className="max-h-[28rem] space-y-2 overflow-y-auto pr-1">
          {producto.especificaciones.map((item) => {
            const campo = effectiveForm[`campo${item.numero}`] ?? ''
            const valor = effectiveForm[`valor${item.numero}`] ?? ''
            const error = (campo.trim() === '') !== (valor.trim() === '')
            return (
              <div key={item.numero} className="grid grid-cols-[2rem_1fr_1fr_auto] items-center gap-2">
                <span className="text-xs text-[var(--color-text-muted)]">#{item.numero}</span>
                <input
                  id={`campo${item.numero}`}
                  aria-invalid={error || undefined}
                  aria-label={`${item.campo_header} (pareja ${item.numero})`}
                  value={campo}
                  onChange={(e) => setField(`campo${item.numero}`, e.target.value)}
                  placeholder={item.campo_header}
                  className={`rounded-md border px-2 py-1.5 text-sm ${error ? 'border-[var(--color-danger)]' : 'border-[var(--color-border)]'} bg-transparent`}
                />
                <input
                  aria-invalid={error || undefined}
                  aria-label={`${item.valor_header} (pareja ${item.numero})`}
                  value={valor}
                  onChange={(e) => setField(`valor${item.numero}`, e.target.value)}
                  placeholder={item.valor_header}
                  className={`rounded-md border px-2 py-1.5 text-sm ${error ? 'border-[var(--color-danger)]' : 'border-[var(--color-border)]'} bg-transparent`}
                />
                <button
                  type="button"
                  onClick={() => {
                    setField(`campo${item.numero}`, '')
                    setField(`valor${item.numero}`, '')
                  }}
                  className="text-xs text-[var(--color-danger)] underline"
                >
                  Borrar
                </button>
              </div>
            )
          })}
        </div>
      </Section>

      <Section title="Características web">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {producto.caracteristicas.map((item) => (
            <div key={item.numero}>
              <label htmlFor={`carac${item.numero}`} className="text-sm font-medium">
                {item.carac_header}
              </label>
              <input
                id={`carac${item.numero}`}
                value={effectiveForm[`carac${item.numero}`] ?? ''}
                onChange={(e) => setField(`carac${item.numero}`, e.target.value)}
                className="input-field mt-1 w-full text-sm"
              />
              {item.valor_header && (
                <input
                  id={`valorpunto${item.numero}`}
                  aria-label={item.valor_header}
                  value={effectiveForm[`valorpunto${item.numero}`] ?? ''}
                  onChange={(e) => setField(`valorpunto${item.numero}`, e.target.value)}
                  placeholder={item.valor_header}
                  className="input-field mt-1 w-full text-sm"
                />
              )}
            </div>
          ))}
        </div>
      </Section>

      <Section title="Estado calculado (solo lectura)">
        <div className="flex flex-wrap items-center gap-2">
          <CalculatedTag />
        </div>
        <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div>
            <p className="text-xs text-[var(--color-text-muted)]">Nº ORDEN</p>
            <p className="font-semibold">{String(producto.n_orden ?? '—')}</p>
          </div>
          <div>
            <p className="text-xs text-[var(--color-text-muted)]">AVANCE</p>
            <p className="font-semibold">{producto.avance_actual || '(vacío)'}</p>
          </div>
          <div>
            <p className="text-xs text-[var(--color-text-muted)]">VIGENTE</p>
            <StatusBadge
              label={producto.vigente_actual ?? '—'}
              tone={toneForVigente(producto.vigente_actual)}
            />
          </div>
          <div>
            <p className="text-xs text-[var(--color-text-muted)]">FT.WEB</p>
            <StatusBadge label={producto.ft_web_actual ?? '—'} tone={toneForFtWeb(producto.ft_web_actual)} />
          </div>
        </div>
      </Section>

      <div className="sticky bottom-0 flex flex-wrap items-center justify-end gap-2 border-t border-[var(--color-border)] bg-[var(--color-bg)] py-3">
        {borradorGuardado && cambios.length > 0 && (
          <span className="text-sm text-[var(--color-info)]">Borrador guardado ✓</span>
        )}
        <button type="button" disabled={cambios.length === 0} onClick={handleGuardarBorrador} className="btn-secondary">
          Guardar borrador
        </button>
        <button
          type="button"
          disabled={previewMutation.isPending}
          onClick={() => previewMutation.mutate()}
          aria-busy={previewMutation.isPending}
          className="btn-primary"
        >
          {previewMutation.isPending ? 'Generando auditoría…' : 'Generar auditoría previa'}
        </button>
      </div>

      {previewMutation.isError && <ErrorBanner error={previewMutation.error} />}

      {previewMutation.data && (
        <>
          <AuditPreviewPanel preview={previewMutation.data.data} onViewTechnicalSheet={() => setPreviewOpen(true)} />
          <DryRunPanel
            previewId={previewMutation.data.previewId}
            puedeGuardarse={previewMutation.data.data.resumen.puede_guardarse}
            productos={previewMutation.data.data.resumen.total_recibidos}
            celdas={previewMutation.data.data.resumen.celdas_modificadas}
            onCommitted={handleGuardado}
          />
          {guardado && (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--color-success)] bg-[var(--color-success-bg)] px-3 py-2 text-sm text-[var(--color-success)]"
            >
              <span className="font-medium">Guardado ✓</span>
              {siguiente ? (
                <button
                  type="button"
                  onClick={() => irA(String(siguiente.modelo), posActual + 1)}
                  className="rounded-md border border-current px-3 py-1.5 font-medium"
                >
                  Siguiente producto →
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => volver()}
                  className="rounded-md border border-current px-3 py-1.5 font-medium"
                >
                  ← Volver
                </button>
              )}
            </div>
          )}
        </>
      )}

      {previewOpen && (
        <TechnicalSheetPreview
          productos={previewProductos}
          vistaInicial={cambios.length > 0 ? 'PROPUESTA' : 'ACTUAL'}
          onClose={() => setPreviewOpen(false)}
          onFocusField={handlePreviewFocusField}
        />
      )}
    </div>
  )
}
