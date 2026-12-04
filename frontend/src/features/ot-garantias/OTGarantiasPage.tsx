// Control de las OT pedidas desde GTG (2026-12-04; docs/OT_GARANTIAS.md): quién la pidió, de qué packing, a quién
// avisó y su estado REAL en Garantías (Abierto, En proceso, Terminado, Cerrado, Anulado), leído de su página cada
// 10 min o con «Leer ahora». Solo lectura: el estado se cambia en Garantías, nunca desde GTG.
// Movimiento (utils/movimiento.ts, también con las animaciones de Windows apagadas): las tarjetas entran en cascada
// al cambiar de pestaña, cada tramo de la barra crece, y una OT que cambia de estado destella y su insignia rebota.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/otPacking'
import { ListaViva } from '../../components/common/ListaViva'
import { StatusBadge } from '../../components/common/StatusBadge'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { animar } from '../../utils/movimiento'
import { usePersistente } from '../almacen/comun'
import { useAuth } from '../auth/AuthContext'
import { PasosOT } from './PasosOT'
import { COLOR, estadoDe, etiqueta, fechaCorta, numeroOT, vistoEn } from './estadoOT'

type Pestana = 'Todas' | api.EstadoGarantias
const PESTANAS: [Pestana, string][] = [
  ['Todas', 'Todas'], ['Abierto', 'Abiertas'], ['Proceso', 'En proceso'], ['Terminado', 'Terminadas'],
  ['Cerrado', 'Cerradas'], ['Anulado', 'Anuladas'],
]
const fecha = (iso: string) => new Date(iso).toLocaleString('es', { dateStyle: 'short', timeStyle: 'short' })

function hace(iso: string, ahora: number) {
  const min = Math.floor((ahora - new Date(iso).getTime()) / 60_000)
  if (min < 1) return 'hace un momento'
  if (min < 60) return `hace ${min} min`
  return min < 24 * 60 ? `hace ${Math.floor(min / 60)} h` : `el ${fecha(iso)}`
}

/** «2026-86» -> la hoja del modelo en el packing (carpeta P2026-86). */
function enlaceHoja(p: api.PedidoOT) {
  if (!p.packing || !p.modelo) return null
  const corte = p.packing.lastIndexOf('-')
  const q = new URLSearchParams({ prefijo: `P${p.packing.slice(0, corte)}`, numero: p.packing.slice(corte + 1), modelo: p.modelo })
  return `/fotos-fuentes/plantilla?${q}`
}

export function OTGarantiasPage() {
  useDocumentTitle('OT en Garantías')
  const { user } = useAuth()
  const qc = useQueryClient()
  const [pestana, setPestana] = usePersistente<Pestana>('ot-garantias.pestana', 'Todas')
  const [mias, setMias] = usePersistente('ot-garantias.mias', false)
  const [buscar, setBuscar] = useState('')
  const [ahora, setAhora] = useState(() => Date.now())
  useEffect(() => { const t = setInterval(() => setAhora(Date.now()), 30_000); return () => clearInterval(t) }, [])

  const q = useQuery({
    queryKey: api.CLAVE_PEDIDOS, queryFn: ({ signal }) => api.listarPedidos(false, signal),
    // Mientras Garantías se lee, cada 2 s; si no, cada 30 s (la lectura de fondo corre cada 10 min).
    refetchInterval: (query) => (query.state.data?.leyendo ? 2000 : 30_000),
  })
  const leer = useMutation({ mutationFn: () => api.listarPedidos(true), onSuccess: (d) => qc.setQueryData(api.CLAVE_PEDIDOS, d) })
  const leyendo = leer.isPending || Boolean(q.data?.leyendo)

  const texto = buscar.trim().toLowerCase()
  const visibles = (q.data?.pedidos ?? []).filter((p) =>
    (!mias || p.creado_por === user?.username || p.mencionados?.includes(user?.username ?? ''))
    && (!texto || [p.ot && numeroOT(p.ot), p.packing, p.modelo, p.codigo, p.creado_por, p.problema, ...(p.mencionados ?? [])]
      .some((v) => v?.toLowerCase().includes(texto))))
  const cuenta = (e: Pestana) => (e === 'Todas' ? visibles.length : visibles.filter((p) => estadoDe(p) === e).length)
  const filas = pestana === 'Todas' ? visibles : visibles.filter((p) => estadoDe(p) === pestana)
  const conLectura = q.data !== undefined && 'leido_at' in q.data // un servidor anterior no lee estados

  return (
    <div className="page-shell flex flex-col gap-4">
      <header className="flex flex-wrap items-end gap-3">
        <div className="flex min-w-0 flex-[1_1_420px] flex-col gap-1">
          <h1 className="page-title">OT en Garantías</h1>
          <p className="text-sm text-[var(--color-text-muted)]">
            Las OT pedidas desde GTG y su estado real, leído de Garantías. Nadie lo cambia desde GTG: se cambia en Garantías.
          </p>
        </div>
        {conLectura && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-[var(--color-text-muted)] max-sm:w-full">
            <span role="status" aria-live="polite" className={q.data?.error ? 'text-[var(--color-danger)]' : undefined}>
              {leyendo ? 'Leyendo en Garantías…'
                : q.data?.error ? `${q.data.error} Se muestra lo último leído${q.data.leido_at ? ` (${hace(q.data.leido_at, ahora)})` : ''}.`
                  : q.data?.leido_at ? `Estado leído de Garantías ${hace(q.data.leido_at, ahora)}`
                    : 'El estado se lee de Garantías cada 10 min.'}
            </span>
            <button type="button" className="btn-secondary min-h-11 text-sm max-sm:flex-1" aria-busy={leyendo} disabled={leyendo}
              onClick={() => leer.mutate()}>
              Leer ahora
            </button>
          </div>
        )}
      </header>

      {/* En el celular las pestañas se deslizan de costado en vez de apilarse. */}
      <div role="tablist" aria-label="Estado en Garantías"
        className="-mx-1 flex snap-x gap-1.5 overflow-x-auto px-1 pb-1 [scrollbar-width:none]">
        {PESTANAS.filter(([e]) => conLectura || e === 'Todas').map(([e, nombre]) => (
          <button key={e} type="button" role="tab" aria-selected={pestana === e} onClick={() => setPestana(e)}
            className={`${pestana === e ? 'btn-primary' : 'btn-secondary'} min-h-11 shrink-0 snap-start whitespace-nowrap text-sm`}>
            {nombre} <span className="tabular-nums opacity-75">{cuenta(e)}</span>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" className="size-4" checked={mias} onChange={(e) => setMias(e.target.checked)} />
          Mías y donde me mencionaron
        </label>
        <input type="search" className="input-field ml-auto w-full sm:max-w-xs" placeholder="Buscar OT, packing, modelo, persona…"
          aria-label="Buscar" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
      </div>

      {q.isPending ? <LoadingBlock label="Cargando las OT…" />
        : q.isError ? <ErrorBanner error={q.error} onRetry={() => void q.refetch()} />
          : filas.length === 0 ? <EmptyState title="No hay OT aquí" description={texto || mias || pestana !== 'Todas' ? 'Nada coincide con el filtro.' : 'Todavía no se pidió ninguna OT desde GTG.'} />
            : (
              // `key`: cambiar de pestaña vuelve a entrar en cascada; buscar solo acomoda lo que queda.
              <ListaViva key={`${pestana}-${mias}`} className="m-0 grid list-none grid-cols-1 gap-3 p-0 xl:grid-cols-2">
                {filas.map((p) => <Tarjeta key={p.id} p={p} />)}
              </ListaViva>
            )}
      {q.data && q.data.pedidos.length >= q.data.tope && (
        <p className="text-xs text-[var(--color-text-muted)]">Se muestran las últimas {q.data.tope}.</p>
      )}
    </div>
  )
}

function Tarjeta({ p }: { p: api.PedidoOT }) {
  const { texto, tono } = etiqueta(p)
  const ref = useRef<HTMLLIElement>(null)
  const insignia = useRef<HTMLSpanElement>(null)
  const antes = useRef(texto)
  // Cambió de estado mientras se miraba: la tarjeta destella con el color nuevo y la insignia rebota.
  useEffect(() => {
    if (antes.current === texto) return
    antes.current = texto
    if (ref.current) animar(ref.current, [{ boxShadow: `0 0 0 3px ${COLOR[tono]}` }, { boxShadow: '0 0 0 3px transparent' }], 1400, { easing: 'ease-out' })
    if (insignia.current) animar(insignia.current, [{ transform: 'scale(1.3)' }, {}], 600)
  }, [texto, tono])

  const e = estadoDe(p)
  const hoja = enlaceHoja(p)
  const terminada = vistoEn(p, 'Terminado')
  const anulada = vistoEn(p, 'Anulado')
  return (
    <li ref={ref} className="card-surface flex flex-col gap-2.5 p-4 max-sm:p-3">
      <div className="flex items-start gap-3">
        <div className="min-w-0">
          <p className={`font-serif text-xl font-semibold ${e === 'Anulado' ? 'text-[var(--color-text-muted)] line-through' : 'text-[var(--color-info)]'}`}>
            {p.ot ? numeroOT(p.ot) : 'Sin número'}
          </p>
          <p className="text-xs text-[var(--color-text-muted)]">
            Packing {p.packing ?? '—'} · {p.modelo ?? '—'} · código {p.codigo} × {p.cantidad}
          </p>
        </div>
        <span ref={insignia} className="ml-auto inline-block flex-none"><StatusBadge label={texto} tone={tono} /></span>
      </div>
      <p className="line-clamp-2 text-sm" title={p.problema}>{p.problema}</p>
      <PasosOT p={p} />
      {(e === 'Terminado' || e === 'Cerrado') && terminada && (
        <p className="section-enter rounded-md bg-[var(--color-success-bg)] px-3 py-2 text-[13px] text-[var(--color-success)]">
          {/* Si Terminado fue lo primero que GTG leyó (OT de antes del 2026-12-04), no se avisó a nadie. */}
          Terminada el {fechaCorta(terminada)}{p.historial?.[0]?.estado !== 'Terminado' ? ' · se avisó a Importaciones' : ''}.
        </p>
      )}
      {e === 'Anulado' && (
        <p className="section-enter rounded-md bg-[var(--color-neutral-bg)] px-3 py-2 text-[13px]">
          Anulada en Garantías{anulada ? ` el ${fechaCorta(anulada)}` : ''}. Ya se puede crear otra OT para este modelo.
        </p>
      )}
      {(p.estado === 'FALLIDA' || p.estado === 'INCIERTA') && p.detalle.error && (
        <p className="text-xs text-[var(--color-text-muted)]">{p.detalle.error}</p>
      )}
      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1 text-xs text-[var(--color-text-muted)]">
        <span>Pidió <b className="text-[var(--color-text)]">{p.creado_por}</b> ({p.usuario_garantias} en Garantías) · {fecha(p.creado_at)}</span>
        {p.mencionados && p.mencionados.length > 0 && <span>Avisó a {p.mencionados.map((n) => `@${n}`).join(', ')}</span>}
        {hoja && <Link to={hoja} className="btn-secondary ml-auto px-3 text-xs max-sm:min-h-11">Ver la hoja →</Link>}
      </div>
    </li>
  )
}
