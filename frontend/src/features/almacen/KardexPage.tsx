// Kardex de un repuesto: su foto, saldo, cómo fue cambiando y todos sus movimientos
// como línea de tiempo (entradas / salidas). El encargado edita la ficha (ubicación,
// descripción, unidad o la baja, auditado) y anula movimientos: nunca se borran.
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Movimiento, Repuesto } from '../../api/almacen'
import { StatusBadge } from '../../components/common/StatusBadge'
import { ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { FormAnular } from './TablaMovimientos'
import { TIPO_TEXTO, cantidadConSigno, referenciaTexto, ubicacion } from './comun'
import { FotoRepuesto } from './Piezas'

export function KardexPage() {
  const codigo = useParams().codigo ?? ''
  useDocumentTitle(`Kardex ${codigo}`)
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal) })
  const query = useQuery({ queryKey: ['almacen', 'kardex', codigo], queryFn: ({ signal }) => api.obtenerKardex(codigo, signal) })
  const [editando, setEditando] = useState(false)

  if (query.isPending) return <div className="page-shell"><LoadingBlock /></div>
  if (query.isError) return <div className="page-shell"><ErrorBanner error={query.error} onRetry={() => void query.refetch()} /></div>
  const { repuesto: r, movimientos } = query.data
  const esAlmacen = Boolean(catalogos.data?.es_almacen)

  return (
    <div className="page-shell flex flex-col gap-3">
      <header className="card-surface flex flex-col gap-3 p-4">
        <div className="flex items-start gap-3">
          <FotoRepuesto foto_sku={r.foto_sku} foto_modelo={r.foto_modelo} tam={72} />
          <div className="min-w-0 flex-1">
            <h1 className="page-title flex flex-wrap items-center gap-2">
              Kardex {r.codigo} {!r.activo && <StatusBadge label="dado de baja" tone="danger" />}
            </h1>
            <p className="text-sm">{r.descripcion}</p>
            <p className="text-xs text-[var(--color-text-muted)]">
              {r.sku ? `SKU ${r.sku}` : 'sin SKU'}{r.modelo && ` · ${r.modelo}`}{r.estado_zk && ` · ${r.estado_zk.toLowerCase()} en ZK`} · ubic. {ubicacion(r)}
            </p>
          </div>
          {esAlmacen && !editando && <button type="button" className="btn-secondary text-sm" onClick={() => setEditando(true)}>Editar ficha</button>}
        </div>
        <div className="grid grid-cols-3 gap-2">
          <Cifra etiqueta="Saldo" n={r.saldo} unidad={r.unidad} tono="info" />
          <Cifra etiqueta="Disponible" n={r.disponible} tono={r.disponible > 0 ? 'success' : 'danger'} />
          <Cifra etiqueta="Reservado" n={r.reservado} tono="warning" />
        </div>
        <Trazo movimientos={movimientos} />
      </header>
      {editando && catalogos.data && <EditarFicha r={r} unidades={catalogos.data.unidades} onListo={() => setEditando(false)} />}
      <LineaTiempo movimientos={movimientos} esAlmacen={esAlmacen} />
    </div>
  )
}

/** Cuenta hasta `n` desde lo último que mostró (con «reducir movimiento», de golpe). */
function useContador(n: number): number {
  const [valor, setValor] = useState(0)
  const desde = useRef(0)
  useEffect(() => {
    const duracion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 0 : 700
    const inicio = desde.current
    let t0 = 0
    let raf = 0
    const paso = (t: number) => {
      t0 ||= t
      const p = duracion ? Math.min(1, (t - t0) / duracion) : 1
      const v = Math.round(inicio + (n - inicio) * (1 - (1 - p) ** 3))
      setValor(v)
      desde.current = v
      if (p < 1) raf = requestAnimationFrame(paso)
    }
    raf = requestAnimationFrame(paso)
    return () => cancelAnimationFrame(raf)
  }, [n])
  return valor
}

function Cifra({ etiqueta, n, unidad, tono }: { etiqueta: string; n: number; unidad?: string; tono: 'info' | 'success' | 'danger' | 'warning' }) {
  const valor = useContador(n)
  return (
    <div className="rounded-[var(--radius-md)] p-2.5" style={{ background: `var(--color-${tono}-bg)`, color: `var(--color-${tono})` }}>
      <p className="text-xs">{etiqueta}</p>
      <p className="text-2xl font-semibold tabular-nums" aria-label={`${etiqueta} ${n}`}>
        {valor}{unidad && <span className="ml-1 text-xs font-normal">{unidad}</span>}
      </p>
    </div>
  )
}

/** Cómo fue cambiando el saldo, de izquierda (primer movimiento) a derecha (hoy). */
function Trazo({ movimientos }: { movimientos: Movimiento[] }) {
  const saldos = movimientos.map((m) => m.saldo_despues ?? 0).reverse()
  if (saldos.length < 2) return null
  const max = Math.max(...saldos, 1)
  const ancho = saldos.length - 1
  const puntos = saldos.map((s, i) => `${i},${(56 - (s / max) * 50).toFixed(2)}`).join(' ')
  return (
    <svg className="alm-trazo block h-14 w-full" viewBox={`0 0 ${ancho} 60`} preserveAspectRatio="none" role="img"
      aria-label={`Saldo en el tiempo: de ${saldos[0]} a ${saldos[ancho]}`}>
      <polygon points={`0,60 ${puntos} ${ancho},60`} fill="var(--color-info-bg)" />
      <polyline points={puntos} fill="none" stroke="var(--color-info)" strokeWidth="2" vectorEffect="non-scaling-stroke"
        strokeLinejoin="round" />
    </svg>
  )
}

const FILTROS = [['', 'Todo'], ['entra', '↓ Entradas'], ['sale', '↑ Salidas']] as const
type Filtro = (typeof FILTROS)[number][0]

function icono(m: Movimiento): [string, string] {
  if (m.tipo === 'ANULACION') return ['↺', 'neutral']
  return m.cantidad > 0 ? ['↓', 'success'] : ['↑', 'danger']
}

function LineaTiempo({ movimientos, esAlmacen }: { movimientos: Movimiento[]; esAlmacen: boolean }) {
  const [filtro, setFiltro] = useState<Filtro>('')
  const [anulando, setAnulando] = useState<number | null>(null)
  const vistos = movimientos.filter((m) => !filtro || (filtro === 'entra') === m.cantidad > 0)
  return (
    <section className="flex flex-col gap-2">
      <div role="group" aria-label="Qué movimientos ver" className="flex flex-wrap gap-1">
        {FILTROS.map(([v, t]) => (
          <button key={v} type="button" aria-pressed={filtro === v} className={filtro === v ? 'btn-primary text-sm' : 'btn-secondary text-sm'}
            onClick={() => setFiltro(v)}>{t}</button>
        ))}
      </div>
      <ol key={filtro} className="card-surface section-enter flex flex-col p-0">
        {vistos.length === 0 && <li className="p-3 text-sm text-[var(--color-text-muted)]">Sin movimientos.</li>}
        {vistos.map((m) => {
          const [signo, tono] = icono(m)
          const anulado = Boolean(m.anulado_por)
          return (
            <li key={m.id} className={`flex flex-wrap items-center gap-3 border-t border-[var(--color-border)] px-3 py-2.5 first:border-t-0 ${anulado ? 'opacity-60' : ''}`}>
              <span className="alm-icono" aria-hidden="true" style={{ background: `var(--color-${tono}-bg)`, color: `var(--color-${tono})` }}>{signo}</span>
              <div className="min-w-0 flex-1">
                <p className={`text-sm ${anulado ? 'line-through' : ''}`}>
                  {TIPO_TEXTO[m.tipo]}{m.anula_id && ` de #${m.anula_id}`}
                  {m.solicitud_id && <> · <Link to={`/almacen/solicitudes/${m.solicitud_id}`} className="underline">solicitud #{m.solicitud_id}</Link></>}
                  {anulado && <span className="ml-1 no-underline"><StatusBadge label="anulado" tone="neutral" /></span>}
                </p>
                <p className="text-xs text-[var(--color-text-muted)]">
                  {m.fecha.split('-').reverse().join('/')} · {referenciaTexto(m)}{m.motivo && ` · ${m.motivo.toLowerCase()}`}
                  {m.solicitante && ` · pidió ${m.solicitante}`} · {m.registrado_por} #{m.id}
                </p>
              </div>
              <div className="text-right">
                <p className={`font-semibold tabular-nums ${anulado ? 'line-through' : ''}`} style={{ color: `var(--color-${tono})` }}>{cantidadConSigno(m)}</p>
                <p className="text-xs text-[var(--color-text-muted)]">queda {m.saldo_despues}</p>
              </div>
              {esAlmacen && m.tipo !== 'ANULACION' && !anulado && anulando !== m.id && (
                <button type="button" className="btn-secondary px-2 text-xs" onClick={() => setAnulando(m.id)}>Anular</button>
              )}
              {anulando === m.id && <div className="dropdown-enter basis-full"><FormAnular id={m.id} onListo={() => setAnulando(null)} /></div>}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function EditarFicha({ r, unidades, onListo }: { r: Repuesto; unidades: string[]; onListo: () => void }) {
  const qc = useQueryClient()
  const [f, setF] = useState({ descripcion: r.descripcion, unidad: r.unidad, estante: r.estante ?? '', fila: r.fila ?? '', activo: r.activo })
  const guardar = useMutation({
    mutationFn: () => api.editarRepuesto(r.codigo, f),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['almacen'] })
      onListo()
    },
  })
  return (
    <form className="card-surface grid grid-cols-2 gap-2 p-3 sm:grid-cols-5" onSubmit={(e) => { e.preventDefault(); guardar.mutate() }}>
      <label className="col-span-2 flex flex-col gap-1 text-xs">Descripción
        <input className="input-field text-base" value={f.descripcion} onChange={(e) => setF({ ...f, descripcion: e.target.value })} />
      </label>
      <label className="flex flex-col gap-1 text-xs">Unidad
        <select className="input-field text-base" value={f.unidad} onChange={(e) => setF({ ...f, unidad: e.target.value })}>
          {unidades.map((u) => <option key={u}>{u}</option>)}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-xs">Estante
        <input className="input-field text-base" value={f.estante} onChange={(e) => setF({ ...f, estante: e.target.value })} />
      </label>
      <label className="flex flex-col gap-1 text-xs">Fila
        <input className="input-field text-base" value={f.fila} onChange={(e) => setF({ ...f, fila: e.target.value })} />
      </label>
      <label className="col-span-2 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={f.activo} onChange={(e) => setF({ ...f, activo: e.target.checked })} /> Activo (desmarca para dar de baja)
      </label>
      <div className="col-span-2 flex gap-2 sm:col-span-3 sm:justify-end">
        <button type="submit" className="btn-primary" disabled={guardar.isPending}>Guardar</button>
        <button type="button" className="btn-secondary" onClick={onListo}>Cancelar</button>
      </div>
      {guardar.isError && <p role="alert" className="col-span-full text-sm text-[var(--color-danger)]">{describeApiError(guardar.error)}</p>}
    </form>
  )
}
