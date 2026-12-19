// Operaciones (2026-12-18; docs/OPERACIONES.md): tablero, agenda y calidad de datos de las descargas de
// contenedores. Una sola consulta para las tres vistas; el periodo y los filtros se recuerdan en este equipo.
// Movimiento: las cifras suben (Numero), las tarjetas entran en cascada (stagger-in / ListaViva), las barras
// crecen (ops-sube, alm-crece) y cada acordeón se abre deslizando (alm-acordeon). Con «Animaciones: apagadas»
// todo queda en su estado final de una vez (bloque data-movimiento de index.css).
import { useMemo, useState, type ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/operaciones'
import { ListaViva } from '../../components/common/ListaViva'
import { Numero } from '../../components/common/Numero'
import { StatusBadge } from '../../components/common/StatusBadge'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { describeApiError, EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useToast } from '../../components/feedback/ToastProvider'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { usePersistente } from '../almacen/comun'
import { ALERTA, ESTADO, MESES, PUNTUALIDAD, cajasDe, corto, errores, fechaCorta, margen, mesDe, numero, origenFecha, toneladas } from './comun'

export type Vista = 'tablero' | 'agenda' | 'calidad'
const TITULOS: Record<Vista, string> = { tablero: 'Tablero', agenda: 'Agenda de descargas', calidad: 'Calidad de datos' }

interface Filtros { anio: number; mes: string; emp: string; texto: string }
const INICIAL: Filtros = { anio: 0, mes: 'actual', emp: '', texto: '' }

export function OperacionesPage({ vista }: { vista: Vista }) {
  useDocumentTitle(`Operaciones · ${TITULOS[vista]}`)
  const [f, setF] = usePersistente<Filtros>('operaciones.filtros', INICIAL)
  const q = useQuery({
    queryKey: [...api.CLAVE, f.anio || 'actual'],
    queryFn: ({ signal }) => api.tablero(f.anio || undefined, signal),
    refetchInterval: 60_000,
    placeholderData: (previo) => previo,
  })
  const datos = q.data
  const mesActual = datos?.hoy.slice(0, 7) ?? ''
  const mes = f.mes === 'actual' ? (datos && datos.anio === Number(mesActual.slice(0, 4)) ? mesActual : 'todos') : f.mes
  const texto = f.texto.trim().toLowerCase()
  const delAnio = useMemo(() => (datos?.packings ?? []).filter((p) =>
    (!f.emp || p.importaciones?.emp === f.emp)
    && (!texto || [p.packing_id, corto(p.packing_id), p.importaciones?.proveedor].some((v) => v?.toLowerCase().includes(texto)))),
  [datos, f.emp, texto])
  const delPeriodo = mes === 'todos' ? delAnio : delAnio.filter((p) => mesDe(p) === mes)
  const porDescargar = (datos?.packings ?? []).filter((p) => p.estado === 'PENDIENTE' || p.estado === 'EN_CURSO')
  const conErrores = delPeriodo.filter((p) => errores(p.alertas).length).length

  return (
    <div className="page-shell flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title">Operaciones</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            Descargas de contenedores: lo de importaciones se llena solo; lo de la descarga lo registras tú.
          </p>
        </div>
        <nav aria-label="Vistas de operaciones" className="flex gap-1 rounded-lg bg-[var(--color-neutral-bg)] p-1 text-sm max-sm:w-full">
          {([['tablero', '/operaciones', null], ['agenda', '/operaciones/agenda', porDescargar.length],
            ['calidad', '/operaciones/calidad', conErrores]] as const).map(([v, to, n]) => (
            <NavLink key={v} to={to} end className={({ isActive }) =>
              `flex min-h-9 flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 font-medium transition-colors ${isActive
                ? 'bg-[var(--color-surface)] text-[var(--color-text)] shadow-sm' : 'text-[var(--color-text-muted)] hover:text-[var(--color-text)]'}`}>
              {TITULOS[v].split(' ')[0]}
              {n ? <span className="rounded-full bg-[var(--color-info-bg)] px-1.5 text-xs text-[var(--color-info)]">{n}</span> : null}
            </NavLink>
          ))}
        </nav>
      </header>

      {vista !== 'agenda' && datos && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <select aria-label="Año" className="input-field py-1.5" value={datos.anio}
            onChange={(e) => setF({ ...f, anio: Number(e.target.value) === Number(mesActual.slice(0, 4)) ? 0 : Number(e.target.value), mes: 'actual' })}>
            {datos.anios.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
          <select aria-label="Mes" className="input-field py-1.5" value={mes} onChange={(e) => setF({ ...f, mes: e.target.value })}>
            <option value="todos">Todo el año</option>
            {MESES.map((m, i) => {
              const clave = `${datos.anio}-${String(i + 1).padStart(2, '0')}`
              return <option key={clave} value={clave}>{m[0].toUpperCase() + m.slice(1)}{clave === mesActual ? ' (este mes)' : ''}</option>
            })}
          </select>
          <div role="group" aria-label="Empresa" className="flex overflow-hidden rounded-md border border-[var(--color-border)]">
            {[['', 'Todas'], ['SF', 'SF'], ['IE', 'IE']].map(([v, l]) => (
              <button key={v} type="button" aria-pressed={f.emp === v} onClick={() => setF({ ...f, emp: v })}
                className={`min-h-9 px-3 ${f.emp === v ? 'bg-[var(--color-info)] text-white' : 'hover:bg-[var(--color-neutral-bg)]'}`}>{l}</button>
            ))}
          </div>
          <input type="search" aria-label="Buscar packing o proveedor" placeholder="Packing o proveedor…" value={f.texto}
            onChange={(e) => setF({ ...f, texto: e.target.value })} className="input-field min-w-0 flex-[1_1_180px] py-1.5" />
          {q.isFetching && <span className="text-xs text-[var(--color-text-muted)]" role="status">Actualizando…</span>}
        </div>
      )}

      {q.isPending ? <LoadingBlock label="Leyendo el Excel de importaciones…" />
        : q.isError && !datos ? <ErrorBanner error={q.error} onRetry={() => void q.refetch()} />
          : datos && (
            vista === 'tablero' ? <Tablero datos={datos} anio={delAnio} periodo={delPeriodo} mes={mes} onMes={(m) => setF({ ...f, mes: m })} />
              : vista === 'agenda' ? <Agenda datos={datos} />
                : <Calidad periodo={delPeriodo} pesadaKg={datos.caja_pesada_kg} />
          )}
    </div>
  )
}

// --- Tablero --------------------------------------------------------------------------------------------------

function Kpi({ titulo, children, detalle, tone }: { titulo: string; children: ReactNode; detalle?: ReactNode; tone?: 'danger' | 'success' }) {
  const color = tone === 'danger' ? 'text-[var(--color-danger)]' : tone === 'success' ? 'text-[var(--color-success)]' : ''
  return (
    <div className="card-surface flex min-w-0 flex-col gap-0.5 !p-3">
      <span className="text-xs text-[var(--color-text-muted)]">{titulo}</span>
      <span className={`text-2xl font-semibold tabular-nums ${color}`}>{children}</span>
      {detalle && <span className="truncate text-xs text-[var(--color-text-muted)]">{detalle}</span>}
    </div>
  )
}

function Tablero({ datos, anio, periodo, mes, onMes }: {
  datos: api.TableroOperaciones; anio: api.PackingOperaciones[]; periodo: api.PackingOperaciones[]; mes: string; onMes: (m: string) => void
}) {
  const contenedores = periodo.reduce((s, p) => s + (p.importaciones?.contenedores ?? 0), 0)
  const t = periodo.reduce((s, p) => s + toneladas(p), 0)
  const cajas = periodo.reduce((s, p) => s + cajasDe(p), 0)
  const conFecha = periodo.filter((p) => p.puntualidad)
  const cumplen = conFecha.filter((p) => p.puntualidad !== 'TARDE').length
  const medidos = periodo.filter((p) => p.productividad?.cajas_persona_hora && p.registro?.personas)
  const horasPersona = medidos.reduce((s, p) => s + p.productividad!.horas * p.registro!.personas!, 0)
  const cph = horasPersona ? medidos.reduce((s, p) => s + cajasDe(p), 0) / horasPersona : null
  const sobre = periodo.filter((p) => p.sobre_estadia)
  const sinRegistro = periodo.filter((p) => p.estado === 'SIN_REGISTRO').length

  const porMes = MESES.map((m, i) => {
    const clave = `${datos.anio}-${String(i + 1).padStart(2, '0')}`
    const del = anio.filter((p) => mesDe(p) === clave)
    return { clave, etiqueta: m, valor: del.reduce((s, p) => s + toneladas(p), 0), n: del.length }
  })
  const max = Math.max(1, ...porMes.map((m) => m.valor))

  return (
    <>
      <div className="stagger-in grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <Kpi titulo="Packings" detalle={`${numero(contenedores)} contenedores`}><Numero n={periodo.length} /></Kpi>
        <Kpi titulo="Toneladas" detalle={`${numero(cajas)} cajas`}><Numero n={Math.round(t)} /></Kpi>
        <Kpi titulo="Cumplimiento" tone={conFecha.length && cumplen / conFecha.length >= 0.9 ? 'success' : undefined}
          detalle={conFecha.length ? `${cumplen} de ${conFecha.length} en fecha` : 'Sin fechas programadas'}>
          {conFecha.length ? `${Math.round((cumplen / conFecha.length) * 100)} %` : '—'}
        </Kpi>
        <Kpi titulo="Cajas por persona·hora" detalle={medidos.length ? `${medidos.length} descargas medidas` : 'Falta registrar horas'}>
          {cph ? numero(cph, 1) : '—'}
        </Kpi>
        <Kpi titulo="Sobre estadía" tone={sobre.length ? 'danger' : 'success'}
          detalle={sobre.length ? sobre.slice(0, 4).map((p) => corto(p.packing_id)).join(', ') : 'Ninguno pasó el vencimiento'}>
          <Numero n={sobre.length} />
        </Kpi>
        <Kpi titulo="Sin registro" detalle="Falta confirmarlos"><Numero n={sinRegistro} /></Kpi>
      </div>

      <div className="grid gap-3 lg:grid-cols-[3fr_2fr]">
        <section className="card-surface section-enter !p-3" aria-labelledby="ops-meses">
          <div className="mb-2 flex items-baseline justify-between gap-2">
            <h2 id="ops-meses" className="text-sm font-semibold">Toneladas por mes · {datos.anio}</h2>
            <span className="text-xs text-[var(--color-text-muted)]">Toca un mes para verlo</span>
          </div>
          <div className="flex h-36 items-end gap-1" role="list">
            {porMes.map((m) => {
              const activo = m.clave === mes
              return (
                <button key={m.clave} type="button" role="listitem" onClick={() => onMes(activo ? 'todos' : m.clave)}
                  title={`${m.etiqueta}: ${numero(m.valor, 1)} t en ${m.n} packing${m.n === 1 ? '' : 's'}`}
                  aria-label={`${m.etiqueta}: ${numero(m.valor, 1)} toneladas`} aria-pressed={activo}
                  className="group flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1 rounded-md pt-4 hover:bg-[var(--color-neutral-bg)]">
                  <span className={`text-[10px] tabular-nums text-[var(--color-text-muted)] ${activo || m.valor === max ? '' : 'invisible group-hover:visible'}`}>
                    {m.valor ? numero(m.valor) : ''}
                  </span>
                  {/* 2.5rem: la cifra y el mes. Sin descontarlos, las barras altas se recortan todas al mismo alto. */}
                  <span className={`ops-sube w-full max-w-7 shrink-0 rounded-t ${activo ? 'bg-[var(--color-info)]' : 'bg-[var(--color-info)] opacity-45'}`}
                    style={{ height: `calc((100% - 2.5rem) * ${m.valor / max})`, minHeight: m.valor ? 2 : 0 }} />
                  <span className={`text-[11px] ${activo ? 'font-semibold' : 'text-[var(--color-text-muted)]'}`}>{m.etiqueta}</span>
                </button>
              )
            })}
          </div>
        </section>
        <Productividad periodo={periodo} promedio={cph} />
      </div>

      <TablaPackings filas={periodo} />
    </>
  )
}

function Productividad({ periodo, promedio }: { periodo: api.PackingOperaciones[]; promedio: number | null }) {
  const filas = periodo.filter((p) => p.productividad?.cajas_persona_hora)
    .sort((a, b) => b.productividad!.cajas_persona_hora! - a.productividad!.cajas_persona_hora!)
  const max = Math.max(1, ...filas.map((p) => p.productividad!.cajas_persona_hora!))
  return (
    <section className="card-surface section-enter !p-3" aria-labelledby="ops-prod">
      <h2 id="ops-prod" className="mb-2 text-sm font-semibold">Cajas por persona·hora</h2>
      {!filas.length ? (
        <p className="py-6 text-center text-sm text-[var(--color-text-muted)]">
          Aparece cuando registres la hora de inicio, la de fin y cuántas personas descargaron.
        </p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {filas.slice(0, 8).map((p) => (
            <li key={p.packing_id} className="grid grid-cols-[3rem_1fr_3rem] items-center gap-2 text-xs"
              title={`${p.packing_id}: ${numero(p.productividad!.horas, 1)} h, ${p.registro?.personas} personas`}>
              <Link to={`/operaciones/${p.packing_id}`} className="font-medium hover:underline">{corto(p.packing_id)}</Link>
              <span className="alm-barra relative !h-2.5">
                <span className="bg-[var(--color-info)]" style={{ width: `${(p.productividad!.cajas_persona_hora! / max) * 100}%` }} />
                {promedio && <i aria-hidden className="absolute inset-y-0 w-0.5 bg-[var(--color-text)]" style={{ left: `${(promedio / max) * 100}%` }} />}
              </span>
              <span className="text-right tabular-nums">{numero(p.productividad!.cajas_persona_hora, 1)}</span>
            </li>
          ))}
          {promedio && <li className="mt-1 text-[11px] text-[var(--color-text-muted)]">La raya es el promedio: {numero(promedio, 1)} cajas por persona·hora.</li>}
        </ul>
      )}
    </section>
  )
}

function TablaPackings({ filas }: { filas: api.PackingOperaciones[] }) {
  if (!filas.length) return <EmptyState title="Sin packings en este periodo" description="Prueba con otro mes o con todo el año." />
  return (
    // relative: el sr-only de «Acciones» (absoluto) se quedaba fuera de la caja y ensanchaba la página en el celular.
    <div className="table-shell section-enter relative overflow-x-auto">
      <table className="w-full min-w-[760px] whitespace-nowrap text-sm">
        <thead className="bg-[var(--color-neutral-bg)] text-left text-xs text-[var(--color-text-muted)]">
          <tr>
            <th className="px-3 py-2 font-medium">Packing</th><th className="px-2 font-medium">Proveedor</th>
            <th className="px-2 font-medium">Cont.</th><th className="px-2 font-medium">Callao</th>
            <th className="px-2 font-medium">Vence</th><th className="px-2 font-medium">Descarga</th>
            <th className="px-2 font-medium">Estado</th><th className="px-2 text-right font-medium">Cajas</th>
            <th className="px-2 text-right font-medium">t</th><th className="px-2 text-right font-medium" title="Cajas por persona·hora">C/p·h</th>
            <th className="px-3"><span className="sr-only">Acciones</span></th>
          </tr>
        </thead>
        <ListaViva como="tbody">
          {filas.map((p) => {
            const e = ESTADO[p.estado]
            const errs = errores(p.alertas)
            return (
              <tr key={p.packing_id} className="border-t border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]/60">
                <td className="px-3 py-1.5 font-medium">
                  {p.packing_id}
                  {p.importaciones?.emp && <span className="ml-1.5 text-xs text-[var(--color-text-muted)]">{p.importaciones.emp}</span>}
                </td>
                <td className="max-w-40 truncate px-2" title={p.importaciones?.proveedor ?? ''}>{p.importaciones?.proveedor ?? '—'}</td>
                <td className="px-2 tabular-nums">{p.importaciones?.contenedores ? `${p.importaciones.contenedores}×${p.importaciones.tipo_contenedor ?? ''}` : '—'}</td>
                <td className="px-2 tabular-nums">{fechaCorta(p.importaciones?.llegada_callao)}</td>
                <td className={`px-2 tabular-nums ${p.sobre_estadia ? 'font-medium text-[var(--color-danger)]' : ''}`}
                  title={p.sobre_estadia ? 'Se descargó después del vencimiento de la sobre estadía' : undefined}>
                  {fechaCorta(p.importaciones?.vencimiento)}{p.sobre_estadia ? ' ⚠' : ''}
                </td>
                <td className="px-2 tabular-nums">{fechaCorta(p.fecha_descarga ?? p.fecha_programada)}{!p.fecha_descarga && p.fecha_programada ? ' (prog.)' : ''}</td>
                <td className="px-2">
                  <span className="flex flex-wrap gap-1">
                    <StatusBadge label={e.label} tone={e.tone} />
                    {p.puntualidad && p.puntualidad !== 'A_TIEMPO' && <StatusBadge label={PUNTUALIDAD[p.puntualidad].label} tone={PUNTUALIDAD[p.puntualidad].tone} />}
                  </span>
                </td>
                <td className="px-2 text-right tabular-nums">{numero(cajasDe(p))}</td>
                <td className="px-2 text-right tabular-nums">{numero(toneladas(p), 1)}</td>
                <td className="px-2 text-right tabular-nums">{numero(p.productividad?.cajas_persona_hora, 1)}</td>
                <td className="whitespace-nowrap px-3 text-right">
                  {errs.length > 0 && (
                    <Link to="/operaciones/calidad" title={errs.map((a) => a.texto).join('\n')} className="mr-2 text-xs text-[var(--color-danger)]">
                      {errs.length} dato{errs.length === 1 ? '' : 's'} ✗
                    </Link>
                  )}
                  <Link to={`/operaciones/${p.packing_id}`} className="text-xs font-medium text-[var(--color-info)] hover:underline">
                    {p.estado === 'DESCARGADO' ? 'Ver' : 'Registrar'}
                  </Link>
                </td>
              </tr>
            )
          })}
        </ListaViva>
      </table>
    </div>
  )
}

// --- Agenda ---------------------------------------------------------------------------------------------------

function Agenda({ datos }: { datos: api.TableroOperaciones }) {
  const pendientes = datos.packings.filter((p) => p.estado === 'PENDIENTE' || p.estado === 'EN_CURSO')
    .sort((a, b) => (a.estado === 'EN_CURSO' ? -1 : 0) - (b.estado === 'EN_CURSO' ? -1 : 0)
      || (a.margen_vencimiento ?? 999) - (b.margen_vencimiento ?? 999))
  const hace30 = new Date(Date.parse(datos.hoy) - 30 * 86_400_000).toISOString().slice(0, 10)
  const sinRegistro = datos.packings.filter((p) => p.estado === 'SIN_REGISTRO' && (p.fecha_descarga ?? '') >= hace30)
  const [todos, setTodos] = useState(false)
  const { hoy } = datos
  // Lo que se cambió en cada fila y todavía no se guardó: «Confirmar todos» usa la fecha que se ve.
  const [fechas, setFechas] = useState<Record<string, string>>({})
  const fechaDe = (p: api.PackingOperaciones) => fechas[p.packing_id] ?? p.fecha_descarga ?? p.fecha_programada ?? ''
  const conFotos = sinRegistro.filter((p) => p.fecha_calidad && fechaDe(p) && fechaDe(p) <= hoy)
  const qc = useQueryClient()
  const toast = useToast()
  const confirmar = useConfirm()
  const guardar = useMutation({
    mutationFn: async (filas: api.PackingOperaciones[]) => {
      for (const p of filas) await api.ponerFecha(p, fechaDe(p) > hoy ? 'fecha_programada' : 'fecha_real', fechaDe(p))
    },
    onSuccess: (_, filas) => {
      const [p] = filas
      toast.show('success', filas.length > 1 ? `${filas.length} descargas confirmadas.`
        : `${p.packing_id}: ${fechaDe(p) > hoy ? 'reprogramado para el' : 'descargado el'} ${fechaCorta(fechaDe(p))}.`)
      setFechas((f) => Object.fromEntries(Object.entries(f).filter(([id]) => !filas.some((x) => x.packing_id === id))))
    },
    onError: (e) => toast.show('error', describeApiError(e)),
    onSettled: () => qc.invalidateQueries({ queryKey: api.CLAVE }),
  })
  const poner = (p: api.PackingOperaciones) => (
    <PonerFecha p={p} hoy={hoy} fecha={fechaDe(p)} onFecha={(v) => setFechas((f) => ({ ...f, [p.packing_id]: v }))}
      ocupado={guardar.isPending} onGuardar={() => guardar.mutate([p])} />
  )
  return (
    <>
      <section aria-labelledby="ops-por-descargar" className="flex flex-col gap-2">
        <h2 id="ops-por-descargar" className="text-sm font-semibold">Por descargar <span className="font-normal text-[var(--color-text-muted)]">· {pendientes.length}</span></h2>
        {!pendientes.length ? <EmptyState title="Nada por descargar" description="Cuando importaciones agregue un contenedor, aparece aquí." /> : (
          <ListaViva className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {pendientes.map((p) => <TarjetaAgenda key={p.packing_id} p={p} pesadaKg={datos.caja_pesada_kg} fecha={poner(p)} />)}
          </ListaViva>
        )}
      </section>
      <section aria-labelledby="ops-sin-registro" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="ops-sin-registro" className="text-sm font-semibold">
            Por confirmar <span className="font-normal text-[var(--color-text-muted)]">· últimos 30 días · {sinRegistro.length}</span>
          </h2>
          {conFotos.length > 1 && (
            <button type="button" className="btn-primary !min-h-9 !py-1.5 text-sm" disabled={guardar.isPending} aria-busy={guardar.isPending}
              onClick={async () => {
                const lista = conFotos.map((p) => `${corto(p.packing_id)} (${fechaCorta(fechaDe(p))})`).join(', ')
                if (await confirmar(`¿Confirmar ${conFotos.length} descargas con la fecha que se ve en cada una? ${lista}. Después puedes corregirlas una por una.`,
                  { textoConfirmar: 'Confirmar' })) guardar.mutate(conFotos)
              }}>
              Confirmar los {conFotos.length} que Calidad ya fotografió
            </button>
          )}
        </div>
        {sinRegistro.length > 0 && (
          <p className="text-xs text-[var(--color-text-muted)]">
            Ya pasó su fecha o Calidad ya los fotografió. Corrige la fecha si hace falta; si todavía no se descarga, pon una futura.
          </p>
        )}
        {!sinRegistro.length ? <p className="text-sm text-[var(--color-text-muted)]">Nada por confirmar de los últimos 30 días.</p> : (
          <ListaViva className="table-shell divide-y divide-[var(--color-border)]">
            {(todos ? sinRegistro : sinRegistro.slice(0, 6)).map((p) => (
              <li key={p.packing_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1.5 text-sm">
                <Link to={`/operaciones/${p.packing_id}`} title="Abrir para registrar horas, personas y cajas"
                  className="w-24 font-medium text-[var(--color-info)] hover:underline">{p.packing_id}</Link>
                <span className="min-w-0 flex-[1_1_12rem] text-[var(--color-text-muted)]">
                  {p.importaciones?.proveedor} · {fechaCorta(p.fecha_descarga)}, {origenFecha(p)}
                  {p.fecha_calidad === null && p.programada_de_importaciones && <span className="text-[var(--color-warning)]"> · sin fotos de Calidad</span>}
                </span>
                {p.sobre_estadia && <StatusBadge label="Sobre estadía" tone="danger" />}
                {poner(p)}
              </li>
            ))}
          </ListaViva>
        )}
        {sinRegistro.length > 6 && <VerTodos todos={todos} total={sinRegistro.length} onCambio={setTodos} />}
      </section>
    </>
  )
}

/** Una fecha y un botón: hasta hoy, «Se descargó»; si es futura, «Reprogramar». */
function PonerFecha({ p, hoy, fecha, onFecha, ocupado, onGuardar }: {
  p: api.PackingOperaciones; hoy: string; fecha: string; onFecha: (v: string) => void; ocupado: boolean; onGuardar: () => void
}) {
  const futura = fecha > hoy
  return (
    <form className="flex gap-1.5 max-sm:w-full" onSubmit={(e) => { e.preventDefault(); onGuardar() }}>
      <input type="date" required aria-label={`Fecha de descarga de ${p.packing_id}`} className="input-field min-w-0 flex-1 py-1 text-sm"
        value={fecha} onChange={(e) => onFecha(e.target.value)} />
      <button type="submit" disabled={ocupado || !fecha || (futura && fecha === p.fecha_programada)}
        className="btn-secondary w-28 !min-h-9 whitespace-nowrap !px-2 !py-1 text-sm">
        {futura ? 'Reprogramar' : '✓ Se descargó'}
      </button>
    </form>
  )
}

function TarjetaAgenda({ p, pesadaKg, fecha }: { p: api.PackingOperaciones; pesadaKg: number; fecha: ReactNode }) {
  const m = margen(p.margen_vencimiento)
  const imp = p.importaciones
  const enCurso = p.estado === 'EN_CURSO'
  return (
    <li className={`card-surface flex flex-col gap-2 !p-3 ${enCurso ? 'card-surface--selected' : ''}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-semibold">{p.packing_id} <span className="text-xs font-normal text-[var(--color-text-muted)]">{imp?.emp}</span></p>
          <p className="truncate text-xs text-[var(--color-text-muted)]">{imp?.proveedor ?? 'Sin proveedor'} · {imp?.contenedores ?? '?'}×{imp?.tipo_contenedor ?? '?'}&apos;</p>
        </div>
        {enCurso ? (
          <span className="flex items-center gap-1.5 text-xs font-medium text-[var(--color-info)]"><i aria-hidden className="alm-late size-2 rounded-full bg-[var(--color-info)]" />En curso</span>
        ) : m && <StatusBadge label={m.texto} tone={m.tone} />}
      </div>
      <dl className="grid grid-cols-3 gap-1 text-xs">
        <div><dt className="text-[var(--color-text-muted)]">Callao</dt><dd className="tabular-nums">{fechaCorta(imp?.llegada_callao)}</dd></div>
        <div><dt className="text-[var(--color-text-muted)]">Programada</dt><dd className="tabular-nums">{fechaCorta(p.fecha_programada)}</dd></div>
        <div><dt className="text-[var(--color-text-muted)]">Vence</dt><dd className="tabular-nums">{fechaCorta(imp?.vencimiento)}</dd></div>
      </dl>
      <p className="text-xs text-[var(--color-text-muted)]">
        {numero(imp?.cajas ?? p.gnrl?.cajas)} cajas · {numero(toneladas(p), 1)} t
        {p.gnrl?.pesadas ? <> · <span className="text-[var(--color-warning)]">{numero(p.gnrl.pesadas)} cajas de más de {pesadaKg} kg (la mayor, {numero(p.gnrl.caja_max, 1)} kg)</span></> : null}
      </p>
      {!enCurso && fecha}
      <Link to={`/operaciones/${p.packing_id}`} className={`${enCurso ? 'btn-primary' : 'btn-secondary'} mt-auto !min-h-9 text-center !py-1.5`}>
        {enCurso ? 'Seguir la descarga' : 'Registrar descarga'}
      </Link>
    </li>
  )
}

// --- Calidad de datos -----------------------------------------------------------------------------------------

function Calidad({ periodo, pesadaKg }: { periodo: api.PackingOperaciones[]; pesadaKg: number }) {
  const [abierto, setAbierto] = useState<string | null>(null)
  const [todas, setTodas] = useState(false)
  const grupos = new Map<string, { nivel: string; filas: { p: api.PackingOperaciones; texto: string }[] }>()
  for (const p of periodo) for (const a of p.alertas) {
    const g = grupos.get(a.codigo) ?? { nivel: a.nivel, filas: [] }
    g.filas.push({ p, texto: a.texto })
    grupos.set(a.codigo, g)
  }
  const orden = [...grupos.entries()].sort(([, a], [, b]) => (a.nivel === b.nivel ? b.filas.length - a.filas.length : a.nivel === 'error' ? -1 : 1))
  const pesadas = periodo.filter((p) => p.gnrl?.pesadas).sort((a, b) => b.gnrl!.caja_max - a.gnrl!.caja_max)
  const conError = periodo.filter((p) => errores(p.alertas).length).length
  return (
    <>
      <div className="stagger-in grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Kpi titulo="Packings revisados"><Numero n={periodo.length} /></Kpi>
        <Kpi titulo="Con datos que no cuadran" tone={conError ? 'danger' : 'success'}><Numero n={conError} /></Kpi>
        <Kpi titulo={`Con cajas de más de ${pesadaKg} kg`}><Numero n={pesadas.length} /></Kpi>
        <Kpi titulo="Sin registro de operaciones"><Numero n={periodo.filter((p) => p.estado === 'SIN_REGISTRO').length} /></Kpi>
      </div>
      <p className="text-xs text-[var(--color-text-muted)]">
        GTG solo señala: los datos de importaciones se corrigen en su Excel y se vuelven a importar. Nada se cambia desde aquí.
      </p>
      {!orden.length ? <EmptyState title="Todo cuadra en este periodo" /> : (
        <ListaViva className="flex flex-col gap-2">
          {orden.map(([codigo, g]) => {
            const open = abierto === codigo
            const n = new Set(g.filas.map((x) => x.p.packing_id)).size
            return (
              <li key={codigo} className="table-shell">
                <button type="button" aria-expanded={open} onClick={() => setAbierto(open ? null : codigo)}
                  className="flex min-h-11 w-full items-center gap-3 px-3 text-left text-sm">
                  <i aria-hidden className={`size-2 shrink-0 rounded-full ${g.nivel === 'error' ? 'bg-[var(--color-danger)]' : 'bg-[var(--color-warning)]'}`} />
                  <span className="flex-1 font-medium">{ALERTA[codigo] ?? codigo}</span>
                  <StatusBadge label={`${n} packing${n === 1 ? '' : 's'}`} tone={g.nivel === 'error' ? 'danger' : 'warning'} />
                  <span aria-hidden className="alm-chev text-[var(--color-text-muted)]">▾</span>
                </button>
                <div className="alm-acordeon" data-abierto={open}>
                  <div>
                    <ul className="divide-y divide-[var(--color-border)] border-t border-[var(--color-border)] text-sm">
                      {g.filas.map(({ p, texto }) => (
                        <li key={p.packing_id + texto} className="flex flex-wrap gap-x-3 px-3 py-1.5">
                          <Link to={`/operaciones/${p.packing_id}`} className="w-24 font-medium text-[var(--color-info)] hover:underline">{p.packing_id}</Link>
                          <span className="min-w-0 flex-1">{texto}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              </li>
            )
          })}
        </ListaViva>
      )}
      {pesadas.length > 0 && (
        <section className="table-shell section-enter overflow-x-auto" aria-labelledby="ops-pesadas">
          <h2 id="ops-pesadas" className="px-3 pt-3 text-sm font-semibold">Cajas pesadas, para planear personas y equipo</h2>
          <p className="px-3 text-xs text-[var(--color-text-muted)]">Referencia: {pesadaKg} kg por persona (RM 375-2008-TR). Sale del peso por caja de GNRL.</p>
          <table className="mt-2 w-full min-w-[520px] text-sm">
            <thead className="bg-[var(--color-neutral-bg)] text-left text-xs text-[var(--color-text-muted)]">
              <tr><th className="px-3 py-2 font-medium">Packing</th><th className="px-2 font-medium">Estado</th>
                <th className="px-2 text-right font-medium">Cajas de más de {pesadaKg} kg</th><th className="px-2 text-right font-medium">% del total</th>
                <th className="px-3 text-right font-medium">La más pesada</th></tr>
            </thead>
            <tbody>
              {(todas ? pesadas : pesadas.slice(0, 10)).map((p) => (
                <tr key={p.packing_id} className="border-t border-[var(--color-border)]">
                  <td className="px-3 py-1.5"><Link to={`/operaciones/${p.packing_id}`} className="font-medium hover:underline">{p.packing_id}</Link></td>
                  <td className="px-2"><StatusBadge label={ESTADO[p.estado].label} tone={ESTADO[p.estado].tone} /></td>
                  <td className="px-2 text-right tabular-nums">{numero(p.gnrl!.pesadas)}</td>
                  <td className="px-2 text-right tabular-nums">{p.gnrl!.cajas ? `${Math.round((p.gnrl!.pesadas / p.gnrl!.cajas) * 100)} %` : '—'}</td>
                  <td className={`px-3 text-right tabular-nums ${p.gnrl!.caja_max >= 100 ? 'font-semibold text-[var(--color-danger)]' : ''}`}>{numero(p.gnrl!.caja_max, 1)} kg</td>
                </tr>
              ))}
            </tbody>
          </table>
          {pesadas.length > 10 && <div className="border-t border-[var(--color-border)] px-3 py-1"><VerTodos todos={todas} total={pesadas.length} onCambio={setTodas} /></div>}
        </section>
      )}
    </>
  )
}

function VerTodos({ todos, total, onCambio }: { todos: boolean; total: number; onCambio: (v: boolean) => void }) {
  return (
    <button type="button" onClick={() => onCambio(!todos)} className="min-h-9 self-start text-xs font-medium text-[var(--color-info)] hover:underline">
      {todos ? 'Ver menos' : `Ver los ${total}`}
    </button>
  )
}
