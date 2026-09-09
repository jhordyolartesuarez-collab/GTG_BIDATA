import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import * as api from '../../api/actualizarData'
import { DryRunPanel } from '../../components/audit/DryRunPanel'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { StatusBadge } from '../../components/common/StatusBadge'
import { DetalleProductoPlan, type ProductoDelPlan } from './DetalleProductoPlan'

const MODO_LABEL: Record<api.ModoPlan, string> = {
  SOLO_CAMBIOS_SUSTANTIVOS: 'Solo cambios sustantivos',
  SOLO_NORMALIZACIONES: 'Solo normalizaciones',
  CAMBIOS_Y_NORMALIZACIONES: 'Cambios y normalizaciones',
}

const PAGE_SIZE = 100

/** Pasos 4 a 10 del encargo: elegir modo, filtrar/incluir-excluir, crear el
 * plan INMUTABLE, ejecutar su auditoría final y, si puede continuar, pasar al
 * dry-run/commit ya existentes. `plan.plan_id` ES un `preview_id` real (lo
 * arma el backend reutilizando el pipeline EDIT), así que `DryRunPanel` y su
 * `CommitPanel` interno se reciclan tal cual -- ninguna vía de escritura
 * nueva. */
export function PlanPanel({ analisisId, usuario }: { analisisId: string; usuario: string }) {
  const [modo, setModo] = useState<api.ModoPlan>('SOLO_CAMBIOS_SUSTANTIVOS')
  const [clasificacion, setClasificacion] = useState('')
  const [excluidos, setExcluidos] = useState<Set<string>>(new Set())
  const [offset, setOffset] = useState(0)
  const [plan, setPlan] = useState<api.PlanInmutable | null>(null)
  const [revalidacion, setRevalidacion] = useState<api.Revalidacion | null>(null)
  const [dryRun, setDryRun] = useState<api.DryRunResultado | null>(null)
  const [detalleIndice, setDetalleIndice] = useState<number | null>(null)

  const modosQuery = useQuery({
    queryKey: ['actualizar-data', analisisId, 'modos'],
    queryFn: () => api.obtenerModos(analisisId),
  })

  const candidatasQuery = useQuery({
    queryKey: ['actualizar-data', analisisId, 'candidatas', modo, clasificacion, offset],
    queryFn: () =>
      api.obtenerCandidatas(analisisId, {
        modo,
        clasificacion: clasificacion || undefined,
        offset,
        limit: PAGE_SIZE,
      }),
  })

  const planMutation = useMutation({
    mutationFn: () => api.crearPlan(analisisId, usuario, modo, [...excluidos]),
    onSuccess: (r) => {
      setPlan(r)
      setRevalidacion(null)
      setDryRun(null)
    },
  })

  const revalidarMutation = useMutation({
    mutationFn: () => api.revalidarPlan(plan!.plan_id),
    onSuccess: setRevalidacion,
  })

  const dryRunMutation = useMutation({
    mutationFn: () => api.ejecutarDryRun(plan!.plan_id, usuario),
    onSuccess: setDryRun,
  })

  const clasificacionesDisponibles = useMemo(
    () => [...new Set((candidatasQuery.data?.items ?? []).map((c) => c.clasificacion))],
    [candidatasQuery.data],
  )

  /** Un producto por clave, con TODAS sus celdas candidatas de la pagina.
   * El detalle necesita las celdas completas, no solo los nombres de campo. */
  const productosEnPagina = useMemo<ProductoDelPlan[]>(() => {
    const vistos = new Map<string, { modelo: string; sku: string | null; celdas: api.CeldaCandidata[] }>()
    for (const c of candidatasQuery.data?.items ?? []) {
      const previo = vistos.get(c.clave)
      if (previo) previo.celdas.push(c)
      else vistos.set(c.clave, { modelo: c.modelo, sku: c.sku, celdas: [c] })
    }
    return [...vistos.entries()].map(([clave, info]) => ({ clave, ...info }))
  }, [candidatasQuery.data])

  function alternarExclusion(clave: string) {
    setExcluidos((prev) => {
      const next = new Set(prev)
      if (next.has(clave)) next.delete(clave)
      else next.add(clave)
      return next
    })
  }

  function elegirModo(nuevoModo: api.ModoPlan) {
    setModo(nuevoModo)
    setOffset(0)
    setDetalleIndice(null)
    setClasificacion('')
    setPlan(null)
    setRevalidacion(null)
    setDryRun(null)
  }

  const RESULTADO_TONO: Record<api.ResultadoDryRun, 'success' | 'danger' | 'warning'> = {
    OK: 'success',
    BLOQUEADO: 'danger',
    INVARIANTE_ROTA: 'danger',
    SIN_CAMBIOS_APLICABLES: 'warning',
  }
  const RESULTADO_LABEL: Record<api.ResultadoDryRun, string> = {
    OK: 'Ensayo correcto',
    BLOQUEADO: 'Bloqueado por conflicto',
    INVARIANTE_ROTA: 'Invariante rota',
    SIN_CAMBIOS_APLICABLES: 'Sin cambios aplicables',
  }

  return (
    <section
      aria-labelledby="plan-titulo"
      className="space-y-4 card-surface"
    >
      <div>
        <h2 id="plan-titulo" className="font-semibold">
          Plan de actualización
        </h2>
        <p className="text-sm text-[var(--color-text-muted)]">
          Elige el modo, revisa qué productos incluye y congela un plan inmutable antes de ensayarlo.
        </p>
      </div>

      {modosQuery.isPending && <LoadingBlock label="Calculando modos…" />}
      {modosQuery.isError && <ErrorBanner error={modosQuery.error} />}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Modo del plan">
        {(modosQuery.data ?? []).map((m) => (
          <label
            key={m.modo}
            className={`cursor-pointer rounded-lg border p-3 text-sm ${
              modo === m.modo
                ? 'border-[var(--color-info)] bg-[var(--color-info-bg)]'
                : 'border-[var(--color-border)]'
            }`}
          >
            <input
              type="radio"
              name="modo-plan"
              className="sr-only"
              checked={modo === m.modo}
              onChange={() => elegirModo(m.modo)}
            />
            <p className="font-medium">{MODO_LABEL[m.modo]}</p>
            <p className="mt-1 tabular-nums text-[var(--color-text-muted)]">
              {m.productos.toLocaleString('es')} productos · {m.celdas.toLocaleString('es')} celdas
            </p>
            {m.campos.length > 0 && (
              <p className="mt-1 text-xs text-[var(--color-text-muted)]">Campos: {m.campos.join(', ')}</p>
            )}
            {m.advertencia && (
              <p className="mt-2 rounded-md bg-[var(--color-warning-bg)] p-2 text-xs text-[var(--color-warning)]">
                {m.advertencia}
              </p>
            )}
          </label>
        ))}
      </div>

      <details className="rounded-md border border-[var(--color-border)] p-3" open>
        <summary className="cursor-pointer text-sm font-medium">
          Celdas de este modo ({(candidatasQuery.data?.total ?? 0).toLocaleString('es')}) — filtrar, incluir o
          excluir productos
        </summary>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <label htmlFor="plan-clasificacion" className="text-xs text-[var(--color-text-muted)]">
            Clasificación
          </label>
          <select
            id="plan-clasificacion"
            value={clasificacion}
            onChange={(e) => {
              setClasificacion(e.target.value)
              setOffset(0)
              setDetalleIndice(null)
            }}
            className="rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-sm"
          >
            <option value="">Todas</option>
            {clasificacionesDisponibles.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        {candidatasQuery.isPending && <LoadingBlock label="Cargando candidatas…" />}
        {candidatasQuery.isError && <ErrorBanner error={candidatasQuery.error} />}

        <ul className="mt-2 max-h-80 space-y-2 overflow-y-auto text-sm">
          {productosEnPagina.map((info, i) => (
            <li
              key={info.clave}
              className={`rounded-md border p-2 ${
                excluidos.has(info.clave) ? 'border-[var(--color-warning)] bg-[var(--color-warning-bg)]' : 'border-[var(--color-border)]'
              }`}
            >
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  id={`incluir-${info.clave}`}
                  checked={!excluidos.has(info.clave)}
                  onChange={() => alternarExclusion(info.clave)}
                />
                <label htmlFor={`incluir-${info.clave}`} className="flex-1 font-medium">
                  {info.modelo}
                  {info.sku ? ` · SKU ${info.sku}` : ''}
                </label>
                {excluidos.has(info.clave) && <StatusBadge label="Excluido" tone="warning" />}
                <button
                  type="button"
                  data-testid="ver-detalle-producto"
                  onClick={() => setDetalleIndice(i)}
                  className="rounded-md border border-[var(--color-border)] px-2 py-0.5 text-xs"
                >
                  Ver detalle
                </button>
              </div>
              <p className="mt-1 flex flex-wrap gap-1 pl-6 text-xs text-[var(--color-text-muted)]">
                {info.celdas.map((celda) => (
                  <span key={celda.campo} className="rounded bg-[var(--color-neutral-bg)] px-1.5 py-0.5">
                    {celda.campo}
                  </span>
                ))}
              </p>
            </li>
          ))}
          {productosEnPagina.length === 0 && !candidatasQuery.isPending && (
            <li className="text-[var(--color-text-muted)]">Ningún producto en esta página.</li>
          )}
        </ul>

        {detalleIndice !== null && productosEnPagina[detalleIndice] && (
          <div className="mt-3">
            <DetalleProductoPlan
              productos={productosEnPagina}
              indice={detalleIndice}
              onIndice={setDetalleIndice}
              excluido={excluidos.has(productosEnPagina[detalleIndice].clave)}
              onAlternarExclusion={() => alternarExclusion(productosEnPagina[detalleIndice].clave)}
              onCerrar={() => setDetalleIndice(null)}
            />
          </div>
        )}

        {candidatasQuery.data && candidatasQuery.data.total > PAGE_SIZE && (
          <div className="mt-2 flex items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => {
                setOffset(Math.max(0, offset - PAGE_SIZE))
                setDetalleIndice(null)
              }}
              disabled={offset === 0}
              className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50"
            >
              Anterior
            </button>
            <button
              type="button"
              onClick={() => {
                setOffset(offset + PAGE_SIZE)
                setDetalleIndice(null)
              }}
              disabled={offset + PAGE_SIZE >= candidatasQuery.data.total}
              className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50"
            >
              Siguiente
            </button>
          </div>
        )}

        {excluidos.size > 0 && (
          <p className="mt-2 text-xs text-[var(--color-text-muted)]">
            {excluidos.size} producto(s) excluido(s) en todas las páginas.
          </p>
        )}
      </details>

      <button
        type="button"
        onClick={() => planMutation.mutate()}
        disabled={planMutation.isPending || !modosQuery.data}
        className="rounded-md bg-[var(--color-info)] px-4 py-2 font-medium text-white hover:opacity-90 disabled:opacity-50"
      >
        {planMutation.isPending ? 'Creando plan…' : 'Crear plan inmutable'}
      </button>
      {planMutation.isError && <ErrorBanner error={planMutation.error} />}

      {plan && (
        <div className="space-y-3 rounded-md border border-[var(--color-border)] p-3">
          <h3 className="font-medium">Plan {plan.plan_id.slice(0, 8)}…</h3>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4">
            <dt className="text-[var(--color-text-muted)]">Modo</dt>
            <dd>{MODO_LABEL[plan.modo]}</dd>
            <dt className="text-[var(--color-text-muted)]">Productos</dt>
            <dd className="tabular-nums">{plan.productos.toLocaleString('es')}</dd>
            <dt className="text-[var(--color-text-muted)]">Celdas</dt>
            <dd className="tabular-nums">{plan.celdas.toLocaleString('es')}</dd>
            <dt className="text-[var(--color-text-muted)]">Excluidas</dt>
            <dd className="tabular-nums">{plan.excluidas.toLocaleString('es')}</dd>
            <dt className="text-[var(--color-text-muted)]">Hash XLSM</dt>
            <dd data-testid="plan-hash-xlsm" className="truncate font-mono" title={plan.source_hash}>
              {plan.source_hash.slice(0, 12)}…
            </dd>
            <dt className="text-[var(--color-text-muted)]">Hash ZK</dt>
            <dd className="truncate font-mono" title={plan.zk_hash}>
              {plan.zk_hash.slice(0, 12)}…
            </dd>
            <dt className="text-[var(--color-text-muted)]">Huella del plan</dt>
            <dd className="truncate font-mono" title={plan.plan_fingerprint}>
              {plan.plan_fingerprint.slice(0, 12)}…
            </dd>
            <dt className="text-[var(--color-text-muted)]">Regla / versión</dt>
            <dd className="truncate" title={`${plan.rules_version} · ${plan.code_version}`}>
              {plan.code_version}
            </dd>
          </dl>

          <button
            type="button"
            onClick={() => revalidarMutation.mutate()}
            disabled={revalidarMutation.isPending}
            className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm hover:bg-[var(--color-neutral-bg)]"
          >
            {revalidarMutation.isPending ? 'Ejecutando auditoría final…' : 'Ejecutar auditoría final'}
          </button>
          {revalidarMutation.isError && <ErrorBanner error={revalidarMutation.error} />}

          {revalidacion && (
            <div className="space-y-2 rounded-md bg-[var(--color-neutral-bg)] p-3 text-sm">
              <div className="flex flex-wrap gap-2">
                <StatusBadge
                  label={revalidacion.puede_continuar ? 'Puede continuar' : 'Bloqueado'}
                  tone={revalidacion.puede_continuar ? 'success' : 'danger'}
                />
                {revalidacion.fuente_cambio && <StatusBadge label="XLSM cambió desde el plan" tone="warning" />}
                {revalidacion.zk_cambio && <StatusBadge label="ZK cambió desde el plan" tone="warning" />}
              </div>
              <p className="tabular-nums">
                {revalidacion.aplicables} aplicables · {revalidacion.bloqueantes} bloqueantes
              </p>
              {revalidacion.procedencia.some((t) => t.tipo === 'CAMBIO_EXTERNO_NO_REGISTRADO') && (
                <p className="rounded-md bg-[var(--color-warning-bg)] p-2 text-[var(--color-warning)]">
                  El historial no explica todo el intervalo desde que se creó el plan: hay un tramo{' '}
                  <strong>CAMBIO_EXTERNO_NO_REGISTRADO</strong> (un guardado hecho fuera de GTG.BIDATA). No
                  equivale a una operación COMPLETED.
                </p>
              )}
              {revalidacion.productos_desaparecidos.length > 0 && (
                <p className="text-[var(--color-danger)]">
                  {revalidacion.productos_desaparecidos.length} producto(s) del plan ya no existen en el libro.
                </p>
              )}
            </div>
          )}

          <div className="space-y-2 border-t border-[var(--color-border)] pt-3">
            <h4 className="text-sm font-medium">Ensayo aislado (Fase 5)</h4>
            <p className="text-xs text-[var(--color-text-muted)]">
              Corre sobre una copia descartable del XLSM: nunca toca el archivo productivo y se puede repetir
              cuantas veces haga falta.{' '}
              <strong>
                Con varios cientos de celdas puede tardar varios minutos (medido: ~8 min para 491 celdas contra el
                archivo real) — no cierres esta pantalla mientras dice "Ejecutando ensayo…".
              </strong>
            </p>
            <button
              type="button"
              onClick={() => dryRunMutation.mutate()}
              disabled={dryRunMutation.isPending}
              className="rounded-md border border-[var(--color-border)] px-3 py-1 text-sm hover:bg-[var(--color-neutral-bg)]"
            >
              {dryRunMutation.isPending ? 'Ejecutando ensayo…' : 'Ejecutar ensayo aislado'}
            </button>
            {dryRunMutation.isError && <ErrorBanner error={dryRunMutation.error} />}

            {dryRun && (
              <div
                data-testid="ensayo-aislado-resultado"
                className="space-y-2 rounded-md bg-[var(--color-neutral-bg)] p-3 text-sm"
              >
                <StatusBadge label={RESULTADO_LABEL[dryRun.resultado]} tone={RESULTADO_TONO[dryRun.resultado]} />
                <dl className="grid grid-cols-2 gap-x-4 gap-y-1 tabular-nums sm:grid-cols-4">
                  <dt className="text-[var(--color-text-muted)]">Previstas</dt>
                  <dd>{dryRun.celdas_previstas.toLocaleString('es')}</dd>
                  <dt className="text-[var(--color-text-muted)]">Escritas</dt>
                  <dd>{dryRun.celdas_escritas.toLocaleString('es')}</dd>
                  <dt className="text-[var(--color-text-muted)]">Omitidas</dt>
                  <dd>{dryRun.celdas_omitidas.toLocaleString('es')}</dd>
                  <dt className="text-[var(--color-text-muted)]">Conflictos</dt>
                  <dd>{dryRun.conflictos.toLocaleString('es')}</dd>
                  <dt className="text-[var(--color-text-muted)]">Sustantivos</dt>
                  <dd>{dryRun.cambios_sustantivos.toLocaleString('es')}</dd>
                  <dt className="text-[var(--color-text-muted)]">Normalizaciones</dt>
                  <dd>{dryRun.normalizaciones.toLocaleString('es')}</dd>
                  <dt className="text-[var(--color-text-muted)]">Duración</dt>
                  <dd>{Math.round(dryRun.duracion_ms).toLocaleString('es')} ms</dd>
                  <dt className="text-[var(--color-text-muted)]">Operación</dt>
                  <dd data-testid="ensayo-operation-id" className="truncate font-mono" title={dryRun.operation_id}>
                    {dryRun.operation_id.slice(0, 8)}…
                  </dd>
                </dl>
                {dryRun.invariantes_fallos.length > 0 && (
                  <ul className="list-disc space-y-1 pl-5 text-[var(--color-danger)]">
                    {dryRun.invariantes_fallos.map((f, i) => (
                      <li key={i}>{f}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          {revalidacion?.puede_continuar && (
            <DryRunPanel
              previewId={plan.plan_id}
              puedeGuardarse={revalidacion.puede_continuar}
              productos={plan.productos}
              celdas={revalidacion.aplicables}
            />
          )}
        </div>
      )}

      <p className="text-xs text-[var(--color-text-muted)]">
        El historial completo de planes y operaciones está en{' '}
        <Link to="/historial" className="underline">
          Historial
        </Link>
        .
      </p>
    </section>
  )
}
