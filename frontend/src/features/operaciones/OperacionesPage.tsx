// Operaciones (2026-12-18; docs/OPERACIONES.md): tablero, agenda y calidad de datos de las descargas de
// contenedores. Una sola consulta para las tres vistas; el periodo y los filtros se recuerdan en este equipo.
// Movimiento: las cifras suben (Numero), las tarjetas entran en cascada (stagger-in / ListaViva), las barras
// crecen (ops-sube, alm-crece) y cada acordeón se abre deslizando (alm-acordeon). Con «Animaciones: apagadas»
// todo queda en su estado final de una vez (bloque data-movimiento de index.css).
import { useMemo, useState, type ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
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
import { ALERTA, ESTADO, MESES, PUNTUALIDAD, agregadoAMano, cajasDe, corto, errores, fechaCorta, margen, mesDe, numero, origenFecha, porConfirmar, toneladas, useRetirarDescarga, yaDescargado } from './comun'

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
  const porDescargar = [...(datos?.packings ?? []), ...(datos?.otros ?? [])].filter((p) => p.estado === 'PENDIENTE' || p.estado === 'EN_CURSO')
  const conErrores = delPeriodo.filter((p) => errores(p.alertas).length).length

  return (
    <div className="page-shell flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title">Operaciones</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            Lo de importaciones se llena solo{datos?.excel_de ? ` (Excel del ${fechaCorta(datos.excel_de)})` : ''}; lo de la descarga lo registras tú.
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

function Kpi({ titulo, children, detalle, tone, className = '' }: {
  titulo: string; children: ReactNode; detalle?: ReactNode; tone?: 'danger' | 'success'; className?: string
}) {
  const color = tone === 'danger' ? 'text-[var(--color-danger)]' : tone === 'success' ? 'text-[var(--color-success)]' : ''
  return (
    <div className={`card-surface flex min-w-0 flex-col gap-0.5 !p-3 ${className}`}>
      <span className="text-xs text-[var(--color-text-muted)]">{titulo}</span>
      <span className={`text-2xl font-semibold tabular-nums ${color}`}>{children}</span>
      {detalle && <span className="truncate text-xs text-[var(--color-text-muted)]">{detalle}</span>}
    </div>
  )
}

/** «dic 2026» o, con todo el año, «2026». */
const tituloPeriodo = (mes: string, anio: number) => (mes === 'todos' ? String(anio) : `${MESES[Number(mes.slice(5, 7)) - 1]} ${anio}`)

/** Lo primero que mira operaciones: cuánto se descargó, en el periodo y en todo el año. `de`: cuánto suma cada packing. */
function Descargados({ titulo, de, nota, datos, anio, periodo, mes }: {
  titulo: string; de: (p: api.PackingOperaciones) => number; nota?: boolean
  datos: api.TableroOperaciones; anio: api.PackingOperaciones[]; periodo: api.PackingOperaciones[]; mes: string
}) {
  const suma = (filas: api.PackingOperaciones[]) => filas.reduce((s, p) => s + de(p), 0)
  const hechos = periodo.filter((p) => yaDescargado(p, datos.hoy))
  const total = suma(periodo), descargados = suma(hechos)
  const faltaConfirmar = suma(periodo.filter((p) => porConfirmar(p, datos.hoy)))
  const porDescargar = total - descargados - faltaConfirmar
  const sinOperaciones = nota ? hechos.filter((p) => p.estado !== 'DESCARGADO').length : 0
  const unMes = mes !== 'todos'
  const id = `ops-${titulo.toLowerCase()}`
  const partes = [
    { n: descargados, texto: `descargado${descargados === 1 ? '' : 's'}`, color: 'bg-[var(--color-success)]' },
    { n: faltaConfirmar, texto: 'por confirmar', color: 'bg-[var(--color-warning)]' },
    { n: porDescargar, texto: 'por descargar', color: 'bg-[var(--color-text-muted)]' },
  ].filter((x) => x.n)
  return (
    <section aria-labelledby={id} className="card-surface col-span-2 flex sm:col-span-3 min-w-0 flex-col gap-2 !p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id={id} className="text-sm font-semibold">
            {titulo} descargados · {tituloPeriodo(mes, datos.anio)}
          </h2>
          <p className="tabular-nums">
            <span className="text-4xl font-semibold text-[var(--color-success)]"><Numero n={descargados} /></span>
            <span className="ml-1.5 text-sm text-[var(--color-text-muted)]">de {numero(total)}</span>
          </p>
        </div>
        {unMes && (
          <p className="shrink-0 text-right text-xs text-[var(--color-text-muted)]">
            Todo {datos.anio}
            <span className="block text-2xl font-semibold tabular-nums text-[var(--color-text)]"><Numero n={suma(anio.filter((p) => yaDescargado(p, datos.hoy)))} /></span>
            de {numero(suma(anio))}
          </p>
        )}
      </div>
      <div aria-hidden className="alm-barra !h-2 gap-0.5">
        {partes.map((x) => <span key={x.texto} className={x.color} style={{ flexGrow: x.n }} />)}
      </div>
      <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
        {partes.map((x) => (
          <li key={x.texto} className="flex items-center gap-1.5">
            <i aria-hidden className={`size-2 shrink-0 rounded-full ${x.color}`} />
            {x.texto === 'por confirmar'
              ? <Link to="/operaciones/agenda" className="text-[var(--color-info)] hover:underline">{numero(x.n)} {x.texto}</Link> : <span>{numero(x.n)} {x.texto}</span>}
          </li>
        ))}
      </ul>
      {sinOperaciones > 0 && (
        <p className="text-xs text-[var(--color-text-muted)]">
          {numero(sinOperaciones)} de hace más de 30 días, según importaciones o las fotos de Calidad: operaciones no los registró.
        </p>
      )}
    </section>
  )
}

function Tablero({ datos, anio, periodo, mes, onMes }: {
  datos: api.TableroOperaciones; anio: api.PackingOperaciones[]; periodo: api.PackingOperaciones[]; mes: string; onMes: (m: string) => void
}) {
  const t = periodo.reduce((s, p) => s + toneladas(p), 0)
  const cajas = periodo.reduce((s, p) => s + cajasDe(p), 0)
  const conFecha = periodo.filter((p) => p.puntualidad)
  const cumplen = conFecha.filter((p) => p.puntualidad !== 'TARDE').length
  const medidos = periodo.filter((p) => horasPersona(p))
  const hp = medidos.reduce((s, p) => s + horasPersona(p), 0)
  const cph = hp ? medidos.reduce((s, p) => s + cajasDe(p), 0) / hp : null
  const conHoras = periodo.filter((p) => horas(p))
  const h = conHoras.reduce((s, p) => s + horas(p), 0)
  const conNuevos = periodo.some((p) => p.gnrl?.nuevos != null)
  const de = (k: 'unidades' | 'lineas' | 'nuevos') => periodo.reduce((s, p) => s + (p.gnrl?.[k] ?? 0), 0)
  const sobre = periodo.filter((p) => p.sobre_estadia)

  const porMes = MESES.map((m, i) => {
    const clave = `${datos.anio}-${String(i + 1).padStart(2, '0')}`
    const del = anio.filter((p) => mesDe(p) === clave)
    return { clave, etiqueta: m, valor: del.reduce((s, p) => s + toneladas(p), 0), n: del.length }
  })
  const max = Math.max(1, ...porMes.map((m) => m.valor))

  return (
    <>
      <div className="stagger-in grid grid-cols-2 gap-2 sm:grid-cols-6">
        <Descargados titulo="Packings" de={() => 1} nota datos={datos} anio={anio} periodo={periodo} mes={mes} />
        <Descargados titulo="Contenedores" de={(p) => p.importaciones?.contenedores ?? 0} datos={datos} anio={anio} periodo={periodo} mes={mes} />
        <Kpi className="sm:col-span-2" titulo="Toneladas" detalle={`${numero(cajas)} cajas`}><Numero n={Math.round(t)} /></Kpi>
        <Kpi className="sm:col-span-2" titulo="Unidades" detalle={`${numero(de('lineas'))} SKUs${conNuevos ? `, ${numero(de('nuevos'))} nuevos` : ''}`}><Numero n={de('unidades')} /></Kpi>
        <Kpi className="sm:col-span-2" titulo="Cumplimiento" tone={conFecha.length && cumplen / conFecha.length >= 0.9 ? 'success' : undefined}
          detalle={conFecha.length ? `${cumplen} de ${conFecha.length} en fecha` : 'Sin fechas programadas'}>
          {conFecha.length ? `${Math.round((cumplen / conFecha.length) * 100)} %` : '—'}
        </Kpi>
        <Kpi className="sm:col-span-2" titulo="Cajas por hora" detalle={h ? `En ${numero(h, 1)} h de descarga` : 'Falta registrar horas'}>
          {h ? numero(conHoras.reduce((s, p) => s + cajasDe(p), 0) / h, 1) : '—'}
        </Kpi>
        <Kpi className="sm:col-span-2" titulo="Cajas por persona·hora" detalle={medidos.length ? `${medidos.length} descargas medidas` : 'Falta registrar horas'}>
          {cph ? numero(cph, 1) : '—'}
        </Kpi>
        <Kpi className="sm:col-span-2" titulo="Sobre estadía" tone={sobre.length ? 'danger' : 'success'}
          detalle={sobre.length ? sobre.slice(0, 4).map((p) => corto(p.packing_id)).join(', ') : 'Ninguno pasó el vencimiento'}>
          <Numero n={sobre.length} />
        </Kpi>
      </div>

      <Marcas periodo={periodo} hoy={datos.hoy} mes={mes} anio={datos.anio} />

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
        <Comparar periodo={periodo} />
      </div>
      <Tablas filas={periodo} />
    </>
  )
}

type Medida = { etiqueta: string; valor: (p: api.PackingOperaciones) => number | null | undefined; decimales: number
  /** Cuánto pesa cada packing en el promedio (horas, u horas por persona): el promedio es total entre total. */
  peso: (p: api.PackingOperaciones) => number }
const horas = (p: api.PackingOperaciones) => p.productividad?.horas ?? 0
const horasPersona = (p: api.PackingOperaciones) => horas(p) * (p.registro?.personas ?? 0)
const MEDIDAS: Record<string, Medida> = {
  cajas_persona: { etiqueta: 'Cajas por persona·hora', valor: (p) => p.productividad?.cajas_persona_hora, decimales: 1, peso: horasPersona },
  cajas: { etiqueta: 'Cajas por hora', valor: (p) => p.productividad?.cajas_hora, decimales: 1, peso: horas },
  unidades_persona: { etiqueta: 'Unidades por persona·hora', valor: (p) => p.productividad?.unidades_persona_hora, decimales: 0, peso: horasPersona },
  kilos_persona: { etiqueta: 'Kilos por persona·hora', valor: (p) => p.productividad?.kilos_persona_hora, decimales: 0, peso: horasPersona },
  toneladas: { etiqueta: 'Toneladas', valor: toneladas, decimales: 1, peso: () => 1 },
  nuevos: { etiqueta: 'SKUs nuevos', valor: (p) => p.gnrl?.nuevos, decimales: 0, peso: () => 1 },
}

function Comparar({ periodo }: { periodo: api.PackingOperaciones[] }) {
  const [clave, setClave] = usePersistente('operaciones.comparar', 'cajas_persona')
  const m = MEDIDAS[clave] ?? MEDIDAS.cajas_persona
  const filas = periodo.filter((p) => m.valor(p)).sort((a, b) => m.valor(b)! - m.valor(a)!)
  const max = Math.max(1, ...filas.map((p) => m.valor(p)!))
  const peso = filas.reduce((s, p) => s + m.peso(p), 0)
  const promedio = peso ? filas.reduce((s, p) => s + m.valor(p)! * m.peso(p), 0) / peso : null
  return (
    <section className="card-surface section-enter !p-3" aria-label="Comparar packings">
      <select aria-label="Qué comparar" value={clave} onChange={(e) => setClave(e.target.value)} className="input-field mb-2 w-full py-1 text-sm font-semibold">
        {Object.entries(MEDIDAS).map(([k, v]) => <option key={k} value={k}>{v.etiqueta}</option>)}
      </select>
      {!filas.length ? (
        <p className="py-6 text-center text-sm text-[var(--color-text-muted)]">
          {clave === 'nuevos' ? 'El Excel de importaciones no trae la columna NEW.' : clave === 'toneladas' ? 'Nada que comparar en este periodo.'
            : 'Aparece cuando registres la hora de inicio, la de fin y cuántas personas descargaron.'}
        </p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {filas.slice(0, 8).map((p) => (
            <li key={p.packing_id} className="grid grid-cols-[3rem_1fr_3.5rem] items-center gap-2 text-xs"
              title={p.productividad ? `${p.packing_id}: ${numero(p.productividad.horas, 1)} h, ${p.registro?.personas ?? '?'} personas` : p.packing_id}>
              <Link to={`/operaciones/${p.packing_id}`} className="font-medium hover:underline">{corto(p.packing_id)}</Link>
              <span className="alm-barra relative !h-2.5">
                <span className="bg-[var(--color-info)]" style={{ width: `${(m.valor(p)! / max) * 100}%` }} />
                {promedio && <i aria-hidden className="absolute inset-y-0 w-0.5 bg-[var(--color-text)]" style={{ left: `${(promedio / max) * 100}%` }} />}
              </span>
              <span className="text-right tabular-nums">{numero(m.valor(p), m.decimales)}</span>
            </li>
          ))}
          <li className="mt-1 text-[11px] text-[var(--color-text-muted)]">
            La raya es el promedio: {numero(promedio, m.decimales)}.{filas.length > 8 ? ` Los 8 mayores de ${filas.length}.` : ''}
          </li>
        </ul>
      )}
    </section>
  )
}

/** Top de marcas por el peso que trajeron los packings ya descargados del periodo. */
function Marcas({ periodo, hoy, mes, anio }: { periodo: api.PackingOperaciones[]; hoy: string; mes: string; anio: number }) {
  const [todas, setTodas] = useState(false)
  const hechos = periodo.filter((p) => yaDescargado(p, hoy))
  const imposibles = hechos.filter((p) => p.alertas.some((a) => a.codigo === 'KILOS_IMPOSIBLES'))
  const marcas = new Map<string, { kilos: number; packings: number }>()
  for (const p of hechos) if (!imposibles.includes(p)) for (const [m, k] of Object.entries(p.gnrl?.marcas ?? {})) {
    const x = marcas.get(m) ?? { kilos: 0, packings: 0 }
    marcas.set(m, { kilos: x.kilos + k, packings: x.packings + 1 })
  }
  const orden = [...marcas].sort((a, b) => b[1].kilos - a[1].kilos)
  const total = orden.reduce((s, [, x]) => s + x.kilos, 0)
  return (
    <section className="card-surface section-enter !p-3" aria-labelledby="ops-marcas">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h2 id="ops-marcas" className="text-sm font-semibold">Top de marcas descargadas · {tituloPeriodo(mes, anio)}</h2>
        <span className="shrink-0 text-xs text-[var(--color-text-muted)]">Por peso</span>
      </div>
      {!total ? <p className="text-sm text-[var(--color-text-muted)]">Sin descargas en este periodo.</p> : (
        <ol className="flex flex-col gap-2">
          {(todas ? orden : orden.slice(0, 5)).map(([m, x], i) => (
            <li key={m} className="grid grid-cols-[1.5rem_minmax(0,1fr)_auto] items-center gap-x-2 gap-y-1 text-sm sm:grid-cols-[1.5rem_9rem_minmax(0,1fr)_13rem]">
              <span className={`text-center font-semibold tabular-nums ${i ? 'text-[var(--color-text-muted)]' : 'text-[var(--color-success)]'}`}>{i + 1}</span>
              <span className="truncate font-medium" title={m}>{m === 'S/M' ? 'Sin marca' : m}</span>
              <span className="alm-barra !h-2.5 max-sm:col-span-2 max-sm:col-start-2 max-sm:row-start-2">
                <span className="bg-[var(--color-info)]" style={{ width: `${(x.kilos / orden[0][1].kilos) * 100}%` }} />
              </span>
              <span className="text-right text-xs tabular-nums">
                <b className="text-sm">{numero(x.kilos / 1000, 1)} t</b> · {numero((x.kilos / total) * 100)} % · {x.packings} packing{x.packings === 1 ? '' : 's'}
              </span>
            </li>
          ))}
        </ol>
      )}
      {orden.length > 5 && <VerTodos todos={todas} total={orden.length} onCambio={setTodas} los="las" />}
      {imposibles.length > 0 && (
        <p className="mt-2 text-[11px] text-[var(--color-text-muted)]">
          Sin contar {imposibles.map((p) => p.packing_id).join(', ')}: sus kilos no entran en los contenedores. <Link to="/operaciones/calidad" className="text-[var(--color-info)] hover:underline">Ver</Link>
        </p>
      )}
    </section>
  )
}

/** Las dos tablas del periodo: la de importaciones y la de las descargas registradas (el detalle del Excel de operaciones). */
function Tablas({ filas }: { filas: api.PackingOperaciones[] }) {
  const [vista, setVista] = usePersistente<'packings' | 'descargas'>('operaciones.tabla', 'packings')
  const registradas = filas.filter((p) => p.estado === 'DESCARGADO')
  return (
    <>
      <div role="group" aria-label="Qué tabla ver" className="flex gap-1 self-start rounded-lg bg-[var(--color-neutral-bg)] p-1 text-sm max-sm:w-full">
        {([['packings', 'Packings', filas.length], ['descargas', 'Descargas registradas', registradas.length]] as const).map(([v, l, n]) => (
          <button key={v} type="button" aria-pressed={vista === v} onClick={() => setVista(v)}
            className={`min-h-9 flex-1 whitespace-nowrap rounded-md px-3 font-medium transition-colors ${vista === v
              ? 'bg-[var(--color-surface)] shadow-sm' : 'text-[var(--color-text-muted)] hover:text-[var(--color-text)]'}`}>{l} · {n}</button>
        ))}
      </div>
      {vista === 'packings' ? <TablaPackings filas={filas} /> : <TablaDescargas filas={registradas} />}
    </>
  )
}

function TablaDescargas({ filas }: { filas: api.PackingOperaciones[] }) {
  if (!filas.length) return <EmptyState title="Sin descargas registradas en este periodo" description="Regístralas o confírmalas en Agenda." />
  const suma = (v: (p: api.PackingOperaciones) => number | null | undefined, de = filas) => de.reduce((s, p) => s + (v(p) ?? 0), 0)
  const kilos = (p: api.PackingOperaciones) => p.kilos ?? p.importaciones?.kilos ?? 0
  const unidades = (p: api.PackingOperaciones) => p.gnrl?.unidades
  const h = suma(horas), hp = suma(horasPersona)
  const conHoras = filas.filter((p) => horas(p)), conPersonas = filas.filter((p) => horasPersona(p))
  const entre = (v: (p: api.PackingOperaciones) => number | null | undefined, divisor: number, de: api.PackingOperaciones[]) => (divisor ? suma(v, de) / divisor : null)
  const n = 'px-2 text-right tabular-nums'
  return (
    <div className="table-shell section-enter relative overflow-x-auto">
      <table className="w-full min-w-[1180px] whitespace-nowrap text-sm">
        <thead className="bg-[var(--color-neutral-bg)] text-left text-xs text-[var(--color-text-muted)]">
          <tr>
            {['Packing', 'Programada', 'Real', 'Estado'].map((t, i) => <th key={t} className={`${i ? 'px-2' : 'px-3 py-2'} font-medium`}>{t}</th>)}
            {[['Desvío', 'Días entre la fecha programada y la real'], ['SKUs'], ['Nuevos'], ['Unidades'], ['Cajas'], ['Kilos'], ['Inicio'], ['Fin'],
              ['Horas', 'Horas efectivas, sin las pausas'], ['Pers.', 'Personas en la descarga'], ['Cajas/h'], ['Und/h'], ['Kg/h'],
              ['Cajas/p·h', 'Cajas por persona y hora'], ['Und/p·h', 'Unidades por persona y hora'], ['Kg/p·h', 'Kilos por persona y hora']].map(([t, ayuda]) => (
              <th key={t} title={ayuda} className="px-2 text-right font-medium">{t}</th>
            ))}
          </tr>
        </thead>
        <ListaViva como="tbody">
          {filas.map((p) => {
            const q = p.productividad
            const r = p.registro
            return (
              <tr key={p.packing_id} className="border-t border-[var(--color-border)] hover:bg-[var(--color-neutral-bg)]/60">
                <td className="px-3 py-1.5"><Link to={`/operaciones/${p.packing_id}`} className="font-medium text-[var(--color-info)] hover:underline">{p.packing_id}</Link></td>
                <td className="px-2 tabular-nums">{fechaCorta(r?.fecha_programada)}</td>
                <td className="px-2 tabular-nums">{fechaCorta(r?.fecha_real)}</td>
                <td className="px-2">{p.puntualidad ? <StatusBadge {...PUNTUALIDAD[p.puntualidad]} /> : <StatusBadge {...ESTADO[p.estado]} />}</td>
                <td className={n}>{p.dias_vs_programada == null ? '—' : `${p.dias_vs_programada > 0 ? '+' : ''}${p.dias_vs_programada} d`}</td>
                <td className={n}>{numero(p.gnrl?.lineas)}</td><td className={n}>{numero(p.gnrl?.nuevos)}</td>
                <td className={n}>{numero(unidades(p))}</td><td className={n}>{numero(cajasDe(p))}</td><td className={n}>{numero(kilos(p))}</td>
                <td className={n}>{r?.hora_inicio ?? '—'}</td><td className={n}>{r?.hora_fin ?? '—'}</td>
                <td className={n}>{numero(q?.horas, 1)}</td><td className={n}>{numero(r?.personas)}</td>
                <td className={n}>{numero(q?.cajas_hora, 1)}</td><td className={n}>{numero(q?.unidades_hora)}</td><td className={n}>{numero(q?.kilos_hora)}</td>
                <td className={n}>{numero(q?.cajas_persona_hora, 1)}</td><td className={n}>{numero(q?.unidades_persona_hora)}</td><td className={n}>{numero(q?.kilos_persona_hora)}</td>
              </tr>
            )
          })}
        </ListaViva>
        <tfoot className="border-t-2 border-[var(--color-border)] bg-[var(--color-neutral-bg)] font-semibold">
          <tr title="Las productividades son total entre total, solo con las descargas que tienen horas y personas">
            <td className="px-3 py-2" colSpan={5}>Total · {filas.length} descarga{filas.length === 1 ? '' : 's'}</td>
            <td className={n}>{numero(suma((p) => p.gnrl?.lineas))}</td><td className={n}>{filas.some((p) => p.gnrl?.nuevos != null) ? numero(suma((p) => p.gnrl?.nuevos)) : '—'}</td>
            <td className={n}>{numero(suma(unidades))}</td><td className={n}>{numero(suma(cajasDe))}</td><td className={n}>{numero(suma(kilos))}</td>
            <td colSpan={2} /><td className={n}>{numero(h || null, 1)}</td><td />
            <td className={n}>{numero(entre(cajasDe, h, conHoras), 1)}</td><td className={n}>{numero(entre(unidades, h, conHoras))}</td><td className={n}>{numero(entre(kilos, h, conHoras))}</td>
            <td className={n}>{numero(entre(cajasDe, hp, conPersonas), 1)}</td><td className={n}>{numero(entre(unidades, hp, conPersonas))}</td><td className={n}>{numero(entre(kilos, hp, conPersonas))}</td>
          </tr>
        </tfoot>
      </table>
    </div>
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
  const packings = [...datos.packings, ...(datos.otros ?? [])]
  const pendientes = packings.filter((p) => p.estado === 'PENDIENTE' || p.estado === 'EN_CURSO')
    .sort((a, b) => (a.estado === 'EN_CURSO' ? -1 : 0) - (b.estado === 'EN_CURSO' ? -1 : 0)
      || (a.margen_vencimiento ?? 999) - (b.margen_vencimiento ?? 999))
  const sinRegistro = packings.filter((p) => porConfirmar(p, datos.hoy))
  const [todos, setTodos] = useState(false)
  const { hoy } = datos
  // Lo recién registrado sigue a la vista: si fue un toque sin querer, se retira desde aquí mismo.
  const deHoy = packings.filter((p) => p.estado === 'DESCARGADO' && p.registro?.actualizado_at?.startsWith(hoy))
    .sort((a, b) => b.registro!.actualizado_at!.localeCompare(a.registro!.actualizado_at!))
  const [todosHoy, setTodosHoy] = useState(false)
  const [agregando, setAgregando] = useState(false)
  const { retirar, ocupado: retirando } = useRetirarDescarga()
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
  const quitar = (p: api.PackingOperaciones) => agregadoAMano(p) && (
    <button type="button" disabled={retirando} onClick={() => void retirar(p)} aria-label={`Quitar ${p.packing_id} de la agenda`}
      className="btn-secondary !min-h-9 !px-2 !py-1 text-sm text-[var(--color-danger)]">Quitar</button>
  )
  return (
    <>
      <section aria-labelledby="ops-por-descargar" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="ops-por-descargar" className="text-sm font-semibold">Por descargar <span className="font-normal text-[var(--color-text-muted)]">· {pendientes.length}</span></h2>
          <button type="button" aria-expanded={agregando} onClick={() => setAgregando(!agregando)} className="btn-secondary !min-h-9 !py-1.5 text-sm">
            {agregando ? 'Cerrar' : '+ Agregar packing'}
          </button>
        </div>
        {agregando && <AgregarPacking hoy={hoy} packings={packings} onListo={() => setAgregando(false)} />}
        {!pendientes.length ? <EmptyState title="Nada por descargar" description="Cuando importaciones agregue un contenedor, aparece aquí. Si todavía no está en su Excel, agrégalo tú." /> : (
          <ListaViva className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {pendientes.map((p) => <TarjetaAgenda key={p.packing_id} p={p} pesadaKg={datos.caja_pesada_kg} fecha={poner(p)} quitar={quitar(p)} />)}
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
                {quitar(p)}
                {poner(p)}
              </li>
            ))}
          </ListaViva>
        )}
        {sinRegistro.length > 6 && <VerTodos todos={todos} total={sinRegistro.length} onCambio={setTodos} />}
      </section>
      {deHoy.length > 0 && (
        <section aria-labelledby="ops-de-hoy" className="flex flex-col gap-2">
          <h2 id="ops-de-hoy" className="text-sm font-semibold">Registradas hoy <span className="font-normal text-[var(--color-text-muted)]">· {deHoy.length}</span></h2>
          <ListaViva className="table-shell divide-y divide-[var(--color-border)]">
            {(todosHoy ? deHoy : deHoy.slice(0, 6)).map((p) => (
              <li key={p.packing_id} className="flex items-center gap-x-3 px-3 py-1.5 text-sm">
                <Link to={`/operaciones/${p.packing_id}`} className="w-24 shrink-0 font-medium text-[var(--color-info)] hover:underline">{p.packing_id}</Link>
                <span className="min-w-0 flex-1 text-[var(--color-text-muted)]">
                  Descargado el {fechaCorta(p.fecha_descarga)} · {p.registro!.actualizado_por}, {p.registro!.actualizado_at!.slice(11, 16)}
                </span>
                <button type="button" disabled={retirando} onClick={() => void retirar(p)} aria-label={`Retirar la descarga de ${p.packing_id}`}
                  className="btn-secondary !min-h-9 !px-2 !py-1 text-sm text-[var(--color-danger)]">Retirar</button>
              </li>
            ))}
          </ListaViva>
          {deHoy.length > 6 && <VerTodos todos={todosHoy} total={deHoy.length} onCambio={setTodosHoy} />}
        </section>
      )}
    </>
  )
}

/** Un packing que falta descargar y que importaciones todavía no puso en su Excel: número y para cuándo. */
function AgregarPacking({ hoy, packings, onListo }: { hoy: string; packings: api.PackingOperaciones[]; onListo: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const navigate = useNavigate()
  const este = Number(hoy.slice(0, 4))
  const [anio, setAnio] = useState(este)
  const [numeroPacking, setNumeroPacking] = useState('')
  const [fecha, setFecha] = useState('')
  const id = `P${anio}-${Number(numeroPacking)}`
  const agregar = useMutation({
    mutationFn: () => api.agregar(id, fecha),
    onSuccess: () => { toast.show('success', `${id} agregado para el ${fechaCorta(fecha)}.`); onListo() },
    onError: (e) => toast.show('error', describeApiError(e)),
    onSettled: () => qc.invalidateQueries({ queryKey: api.CLAVE }),
  })
  return (
    <form className="card-surface section-enter flex flex-wrap items-end gap-2 !p-3" aria-label="Agregar un packing por descargar"
      onSubmit={(e) => {
        e.preventDefault()
        if (!packings.some((p) => p.packing_id === id)) return agregar.mutate()
        toast.show('info', `${id} ya está en el sistema: aquí lo tienes.`)
        navigate(`/operaciones/${id}`)
      }}>
      <label className="flex flex-col gap-0.5 text-xs text-[var(--color-text-muted)]">Año
        <select className="input-field py-1.5 text-sm" value={anio} onChange={(e) => setAnio(Number(e.target.value))}>
          {[este, este + 1].map((a) => <option key={a} value={a}>{a}</option>)}
        </select>
      </label>
      <label className="flex min-w-0 flex-1 flex-col gap-0.5 text-xs text-[var(--color-text-muted)] sm:max-w-40">N.º de packing
        <input type="number" inputMode="numeric" required min={1} max={9999} step={1} placeholder="131" className="input-field w-full py-1.5 text-sm"
          value={numeroPacking} onChange={(e) => setNumeroPacking(e.target.value)} />
      </label>
      <label className="flex min-w-0 flex-col gap-0.5 text-xs text-[var(--color-text-muted)] max-sm:w-full">Se descargará el
        <input type="date" required min={hoy} className="input-field w-full py-1.5 text-sm" value={fecha} onChange={(e) => setFecha(e.target.value)} />
      </label>
      <button type="submit" className="btn-primary !min-h-9 !py-1.5 text-sm max-sm:w-full" disabled={agregar.isPending} aria-busy={agregar.isPending}>Agregar</button>
      <p className="w-full text-xs text-[var(--color-text-muted)]">
        Solo si todavía no está en el Excel de importaciones. Cuando llegue ese Excel, el proveedor, las cajas y los kilos se llenan solos.
      </p>
    </form>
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

function TarjetaAgenda({ p, pesadaKg, fecha, quitar }: { p: api.PackingOperaciones; pesadaKg: number; fecha: ReactNode; quitar: ReactNode }) {
  const m = margen(p.margen_vencimiento)
  const imp = p.importaciones
  const enCurso = p.estado === 'EN_CURSO'
  return (
    <li className={`card-surface flex flex-col gap-2 !p-3 ${enCurso ? 'card-surface--selected' : ''}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-semibold">{p.packing_id} <span className="text-xs font-normal text-[var(--color-text-muted)]">{imp?.emp}</span></p>
          <p className="truncate text-xs text-[var(--color-text-muted)]">
            {agregadoAMano(p) ? <>Agregado a mano · {p.registro?.actualizado_por}</>
              : <>{imp?.proveedor ?? 'Sin proveedor'} · {imp?.contenedores ?? '?'}×{imp?.tipo_contenedor ?? '?'}&apos;</>}
          </p>
        </div>
        {enCurso ? (
          <span className="flex items-center gap-1.5 text-xs font-medium text-[var(--color-info)]"><i aria-hidden className="alm-late size-2 rounded-full bg-[var(--color-info)]" />En curso</span>
        ) : quitar || (m && <StatusBadge label={m.texto} tone={m.tone} />)}
      </div>
      <dl className="grid grid-cols-3 gap-1 text-xs">
        <div><dt className="text-[var(--color-text-muted)]">Callao</dt><dd className="tabular-nums">{fechaCorta(imp?.llegada_callao)}</dd></div>
        <div><dt className="text-[var(--color-text-muted)]">Programada</dt><dd className="tabular-nums">{fechaCorta(p.fecha_programada)}</dd></div>
        <div><dt className="text-[var(--color-text-muted)]">Vence</dt><dd className="tabular-nums">{fechaCorta(imp?.vencimiento)}</dd></div>
      </dl>
      <p className="text-xs text-[var(--color-text-muted)]">
        {agregadoAMano(p) ? 'Aún no está en el Excel de importaciones.' : <>{numero(imp?.cajas ?? p.gnrl?.cajas)} cajas · {numero(toneladas(p), 1)} t</>}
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

function VerTodos({ todos, total, onCambio, los = 'los' }: { todos: boolean; total: number; onCambio: (v: boolean) => void; los?: 'los' | 'las' }) {
  return (
    <button type="button" onClick={() => onCambio(!todos)} className="min-h-9 self-start text-xs font-medium text-[var(--color-info)] hover:underline">
      {todos ? 'Ver menos' : `Ver ${los} ${total}`}
    </button>
  )
}
