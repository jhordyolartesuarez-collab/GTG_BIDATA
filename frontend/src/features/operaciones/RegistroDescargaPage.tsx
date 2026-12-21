// Registrar una descarga (2026-12-18; docs/OPERACIONES.md). Arriba, lo de importaciones (se llena solo);
// el reloj (empezar, pausar, terminar con la hora del servidor: pensado para el celular, a una mano); y el
// formulario. Lo escrito sin guardar se recuerda en este equipo aunque se recargue la página; si otra persona
// guardó antes, el servidor responde 409, se recarga lo último y lo escrito sigue ahí para revisarlo.
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/operaciones'
import { ApiClientError } from '../../api/client'
import { StatusBadge } from '../../components/common/StatusBadge'
import { describeApiError, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useToast } from '../../components/feedback/ToastProvider'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { usePersistente } from '../almacen/comun'
import { ALERTA, ESTADO, PUNTUALIDAD, cajasDe, fechaCorta, margen, numero, origenFecha, toneladas, useRetirarDescarga } from './comun'

type Campo = keyof api.CamposRegistro
const NUMEROS: Campo[] = ['pausa_min', 'personas', 'cajas_contadas', 'cajas_danadas']
const EQUIPOS = [['MONTACARGAS', 'Montacargas'], ['TRANSPALETA', 'Transpaleta'], ['MANUAL', 'A mano']] as const
interface Borrador { base: string; campos: Partial<Record<Campo, string>> }

export function RegistroDescargaPage() {
  const { packingId = '' } = useParams()
  useDocumentTitle(`Descarga ${packingId}`)
  return <Registro key={packingId} packingId={packingId} />
}

function Registro({ packingId }: { packingId: string }) {
  const qc = useQueryClient()
  const toast = useToast()
  const clave = [...api.CLAVE, 'packing', packingId]
  const q = useQuery({
    queryKey: clave, queryFn: ({ signal }) => api.detalle(packingId, signal),
    refetchInterval: (query) => (query.state.data?.estado === 'EN_CURSO' ? 15_000 : 60_000),
  })
  const [borrador, setBorrador] = usePersistente<Borrador | null>(`operaciones.borrador.${packingId}`, null)
  const d = q.data
  const reg = d?.registro
  const servidor = (k: Campo) => (reg?.[k] == null ? '' : String(reg[k]))
  const valor = (k: Campo) => borrador?.campos[k] ?? servidor(k)
  const poner = (k: Campo, v: string) => setBorrador((b) => {
    const campos = { ...b?.campos, [k]: v }
    if (v === servidor(k)) delete campos[k]
    return Object.keys(campos).length ? { base: b?.base ?? reg?.actualizado_at ?? '', campos } : null
  })

  const despues = (nuevo: api.Registro) => {
    void qc.invalidateQueries({ queryKey: api.CLAVE })
    return nuevo
  }
  const guardar = useMutation({
    mutationFn: () => {
      const campos = Object.fromEntries(
        (['fecha_programada', 'fecha_real', 'hora_inicio', 'hora_fin', 'pausa_min', 'personas', 'cuadrilla', 'cajas_contadas',
          'cajas_danadas', 'precinto', 'equipo', 'observaciones'] as Campo[]).map((k) => {
          const v = valor(k).trim()
          return [k, v === '' ? null : NUMEROS.includes(k) ? Number(v) : v]
        })) as unknown as api.CamposRegistro
      return api.guardar(packingId, campos, borrador?.base ?? reg?.actualizado_at ?? '')
    },
    onSuccess: (r) => { despues(r); setBorrador(null); toast.show('success', `Descarga ${packingId} guardada.`) },
    onError: async (e) => {
      if (e instanceof ApiClientError && e.status === 409) {
        const fresco = await q.refetch()
        setBorrador((b) => b && { ...b, base: fresco.data?.registro?.actualizado_at ?? '' })
      }
      toast.show('error', describeApiError(e))
    },
  })
  const reloj = useMutation({
    mutationFn: (accion: api.AccionReloj) => api.reloj(packingId, accion),
    // Lo cambió esta misma persona: lo escrito sin guardar sigue valiendo sobre lo nuevo.
    onSuccess: (r) => { despues(r); setBorrador((b) => b && { ...b, base: r.actualizado_at ?? '' }) },
    onError: (e) => toast.show('error', describeApiError(e)),
  })

  const { retirar, ocupado: retirando } = useRetirarDescarga()

  if (q.isPending) return <div className="page-shell"><LoadingBlock /></div>
  if (q.isError || !d) return <div className="page-shell flex flex-col gap-3"><Volver /><ErrorBanner error={q.error} onRetry={() => void q.refetch()} /></div>

  const imp = d.importaciones
  const e = ESTADO[d.estado]
  const m = margen(d.margen_vencimiento)
  const cajasImp = imp?.cajas ?? d.gnrl?.cajas
  const contadas = valor('cajas_contadas') === '' ? null : Number(valor('cajas_contadas'))
  const equipo = valor('equipo').split(',').filter(Boolean)
  const sinGuardar = Boolean(borrador)

  return (
    <div className={`page-shell flex flex-col gap-3 ${sinGuardar ? 'max-sm:pb-20' : ''}`}>
      <header className="flex items-center gap-2">
        <Volver />
        <div className="min-w-0 flex-1">
          <h1 className="page-title flex flex-wrap items-center gap-2">
            {packingId} <StatusBadge label={e.label} tone={e.tone} />
            {d.puntualidad && <StatusBadge label={PUNTUALIDAD[d.puntualidad].label} tone={PUNTUALIDAD[d.puntualidad].tone} />}
            {d.sobre_estadia && <StatusBadge label="Sobre estadía" tone="danger" />}
          </h1>
          <p className="truncate text-sm text-[var(--color-text-muted)]">
            {imp?.proveedor ?? 'Proveedor sin dato'}{imp?.emp ? ` · ${imp.emp}` : ''}
            {reg?.actualizado_por ? ` · última vez por ${reg.actualizado_por}` : ''}
          </p>
        </div>
      </header>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <div className="flex flex-col gap-3">
          {d.estado === 'SIN_REGISTRO' && valor('fecha_real') === '' && (
            <section className="card-surface section-enter flex flex-wrap items-center gap-2 !p-3" aria-label="Por confirmar">
              <p className="min-w-0 flex-[1_1_14rem] text-sm">
                Parece que se descargó el <b>{fechaCorta(d.fecha_descarga)}</b> ({origenFecha(d)}).
                <span className="block text-xs text-[var(--color-text-muted)]">Si todavía no se descarga, pon una fecha futura en «Programada».</span>
              </p>
              <button type="button" className="btn-secondary" onClick={() => poner('fecha_real', d.fecha_descarga!)}>Usar esa fecha</button>
            </section>
          )}
          <Reloj d={d} onAccion={(a) => reloj.mutate(a)} ocupado={reloj.isPending} />

          <section className="card-surface section-enter !p-3" style={{ background: 'var(--color-calculated-bg)', borderColor: 'transparent' }}
            aria-labelledby="ops-imp">
            <h2 id="ops-imp" className="mb-2 flex items-center justify-between text-sm font-semibold text-[var(--color-calculated)]">
              De importaciones <span className="text-xs font-normal">se llena solo</span>
            </h2>
            {!imp ? <p className="text-sm">Este packing no está en la hoja del año del Excel de importaciones.</p> : (
              <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-sm sm:grid-cols-3">
                <Dato t="Contenedores">{imp.contenedores ?? '—'} × {imp.tipo_contenedor ?? '—'}&apos;</Dato>
                <Dato t="Llegó al Callao">{fechaCorta(imp.llegada_callao)}</Dato>
                <Dato t="Disponible">{fechaCorta(imp.fecha_disponible)}</Dato>
                <Dato t="Vence sobre estadía">
                  {fechaCorta(imp.vencimiento)}{m && <span className="ml-1"><StatusBadge label={m.texto} tone={m.tone} /></span>}
                </Dato>
                <Dato t="Descarga prevista">{fechaCorta(imp.fecha_descarga)}</Dato>
                <Dato t="Almacén">{imp.almacen ?? '—'}</Dato>
                <Dato t="Cajas">{numero(imp.cajas)}</Dato>
                <Dato t="Kilos">{numero(imp.kilos)}</Dato>
                {d.gnrl && <Dato t="SKUs · nuevos">{numero(d.gnrl.lineas)} · {numero(d.gnrl.nuevos)}</Dato>}
                {d.gnrl && <Dato t="Unidades">{numero(d.gnrl.unidades)}</Dato>}
              </dl>
            )}
          </section>

          {d.alertas.length > 0 && (
            <section className="card-surface section-enter !p-3" aria-labelledby="ops-alertas">
              <h2 id="ops-alertas" className="mb-1 text-sm font-semibold">Datos que revisar</h2>
              <ul className="flex flex-col gap-1 text-sm">
                {d.alertas.map((a) => (
                  <li key={a.codigo + a.texto} className="flex gap-2">
                    <i aria-hidden className={`mt-1.5 size-2 shrink-0 rounded-full ${a.nivel === 'error' ? 'bg-[var(--color-danger)]' : 'bg-[var(--color-warning)]'}`} />
                    <span><span className="font-medium">{ALERTA[a.codigo] ?? a.codigo}:</span> {a.texto}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>

        <form className="card-surface section-enter flex flex-col gap-3 !p-3" onSubmit={(ev) => { ev.preventDefault(); guardar.mutate() }}
          aria-labelledby="ops-form">
          <div className="flex items-center justify-between gap-2">
            <h2 id="ops-form" className="text-sm font-semibold">Registro de la descarga</h2>
            {sinGuardar && <span className="text-xs text-[var(--color-warning)]" role="status">● Sin guardar</span>}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Campo t="Programada" pista={d.programada_de_importaciones ? `Importaciones: ${fechaCorta(d.fecha_programada)}` : undefined}>
              <input type="date" className="input-field w-full py-1.5" value={valor('fecha_programada')}
                onChange={(ev) => poner('fecha_programada', ev.target.value)} />
            </Campo>
            <Campo t="Fecha real" pista={d.fecha_calidad ? `Fotos de Calidad: ${fechaCorta(d.fecha_calidad)}` : undefined}><input type="date" className="input-field w-full py-1.5" value={valor('fecha_real')} max={d.ahora.slice(0, 10)}
              onChange={(ev) => poner('fecha_real', ev.target.value)} /></Campo>
            <Campo t="Hora inicio"><input type="time" className="input-field w-full py-1.5" value={valor('hora_inicio')}
              onChange={(ev) => poner('hora_inicio', ev.target.value)} /></Campo>
            <Campo t="Hora fin"><input type="time" className="input-field w-full py-1.5" value={valor('hora_fin')}
              onChange={(ev) => poner('hora_fin', ev.target.value)} /></Campo>
            <Campo t="Pausas (min)"><input type="number" inputMode="numeric" min={0} className="input-field w-full py-1.5" value={valor('pausa_min')}
              onChange={(ev) => poner('pausa_min', ev.target.value)} /></Campo>
            <Campo t="Personas"><input type="number" inputMode="numeric" min={1} className="input-field w-full py-1.5" value={valor('personas')}
              onChange={(ev) => poner('personas', ev.target.value)} /></Campo>
            <Campo t="Cuadrilla" ancho grupo>
              <Opciones valor={valor('cuadrilla')} opciones={[['PROPIA', 'Propia'], ['EXTERNA', 'Externa']]}
                onCambio={(v) => poner('cuadrilla', v === valor('cuadrilla') ? '' : v)} />
            </Campo>
            <Campo t="Cajas contadas" pista={cajasImp != null ? `Importaciones: ${numero(cajasImp)}` : undefined}>
              <input type="number" inputMode="numeric" min={0} className="input-field w-full py-1.5" value={valor('cajas_contadas')}
                onChange={(ev) => poner('cajas_contadas', ev.target.value)} />
              {contadas != null && cajasImp != null && contadas !== Math.round(cajasImp) && (
                <span className="text-xs text-[var(--color-danger)]">{contadas - Math.round(cajasImp) > 0 ? '+' : ''}{numero(contadas - Math.round(cajasImp))} frente a importaciones</span>
              )}
            </Campo>
            <Campo t="Cajas dañadas"><input type="number" inputMode="numeric" min={0} className="input-field w-full py-1.5" value={valor('cajas_danadas')}
              onChange={(ev) => poner('cajas_danadas', ev.target.value)} /></Campo>
            <Campo t="Precinto" ancho><input className="input-field w-full py-1.5" maxLength={60} value={valor('precinto')} autoComplete="off"
              onChange={(ev) => poner('precinto', ev.target.value)} /></Campo>
            <Campo t="Equipo" ancho completo grupo>
              <div className="flex flex-wrap gap-1">
                {EQUIPOS.map(([v, l]) => {
                  const activo = equipo.includes(v)
                  return (
                    <button key={v} type="button" aria-pressed={activo}
                      onClick={() => poner('equipo', (activo ? equipo.filter((x) => x !== v) : [...equipo, v]).join(','))}
                      className={`btn-secondary !min-h-9 !py-1 ${activo ? '!border-[var(--color-info)] !bg-[var(--color-info-bg)] text-[var(--color-info)]' : ''}`}>
                      {activo ? '✓ ' : ''}{l}
                    </button>
                  )
                })}
              </div>
            </Campo>
            <Campo t="Observaciones" completo>
              <textarea className="input-field w-full py-1.5" rows={2} maxLength={1500} value={valor('observaciones')}
                placeholder="Algo que deba saber importaciones o calidad…" onChange={(ev) => poner('observaciones', ev.target.value)} />
            </Campo>
          </div>

          <Calculado d={d} />

          <div className={`sticky bottom-0 -mx-3 -mb-3 flex items-center justify-end gap-2 rounded-b-lg border-t border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 ${sinGuardar ? 'max-sm:fixed max-sm:inset-x-0 max-sm:z-20 max-sm:mx-0 max-sm:mb-0 max-sm:rounded-none max-sm:shadow-lg' : ''}`}>
            {reg?.fecha_real && !sinGuardar && (
              <button type="button" className="btn-secondary mr-auto text-[var(--color-danger)]" disabled={retirando} aria-busy={retirando}
                onClick={() => void retirar(d)}>Retirar descarga</button>
            )}
            {sinGuardar && <button type="button" className="btn-secondary" onClick={() => setBorrador(null)}>Descartar cambios</button>}
            <button type="submit" className="btn-primary" disabled={!sinGuardar} aria-busy={guardar.isPending}>Guardar</button>
          </div>
        </form>
      </div>

      {d.pesadas.length > 0 && (
        <section className="table-shell section-enter overflow-x-auto" aria-labelledby="ops-pesadas-det">
          <h2 id="ops-pesadas-det" className="px-3 pt-3 text-sm font-semibold">
            Cajas de más de {d.caja_pesada_kg} kg · {d.total_pesadas} modelo{d.total_pesadas === 1 ? '' : 's'}
          </h2>
          <table className="mt-2 w-full min-w-[480px] text-sm">
            <thead className="bg-[var(--color-neutral-bg)] text-left text-xs text-[var(--color-text-muted)]">
              <tr><th className="px-3 py-2 font-medium">Código</th><th className="px-2 font-medium">Descripción</th>
                <th className="px-2 text-right font-medium">Cajas</th><th className="px-3 text-right font-medium">kg por caja</th></tr>
            </thead>
            <tbody>
              {d.pesadas.map((p) => (
                <tr key={p.codigo} className="border-t border-[var(--color-border)]">
                  <td className="px-3 py-1.5 font-medium">{p.codigo}</td>
                  <td className="max-w-72 truncate px-2" title={p.descripcion ?? ''}>{p.descripcion}</td>
                  <td className="px-2 text-right tabular-nums">{numero(p.cajas)}</td>
                  <td className={`px-3 text-right tabular-nums ${p.kg_caja >= 50 ? 'font-semibold text-[var(--color-danger)]' : ''}`}>{numero(p.kg_caja, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <Contenido lineas={d.contenido ?? []} />
    </div>
  )
}

/** Todo lo que trae el packing, de lo que más pesa a lo que menos. */
function Contenido({ lineas }: { lineas: api.DetalleOperaciones['contenido'] }) {
  const [todas, setTodas] = useState(false)
  if (!lineas.length) return null
  const total = lineas.reduce((s, l) => s + l.kilos, 0) || 1
  const max = lineas[0].kilos || 1
  return (
    <section className="table-shell section-enter relative overflow-x-auto" aria-labelledby="ops-contenido">
      <h2 id="ops-contenido" className="px-3 pt-3 text-sm font-semibold">
        Contenido <span className="font-normal text-[var(--color-text-muted)]">· {lineas.length} SKU{lineas.length === 1 ? '' : 's'}, de mayor a menor peso</span>
      </h2>
      <table className="mt-2 w-full min-w-[680px] text-sm">
        <thead className="bg-[var(--color-neutral-bg)] text-left text-xs text-[var(--color-text-muted)]">
          <tr><th className="px-3 py-2 font-medium">Código</th><th className="px-2 font-medium">Descripción</th><th className="px-2 font-medium">Marca</th>
            <th className="px-2 text-right font-medium">Unidades</th><th className="px-2 text-right font-medium">Cajas</th>
            <th className="px-2 text-right font-medium">kg/caja</th><th className="px-2 text-right font-medium">Kilos</th><th className="w-32 px-3 font-medium">% del peso</th></tr>
        </thead>
        <tbody>
          {(todas ? lineas : lineas.slice(0, 10)).map((l, i) => (
            <tr key={l.codigo + i} className="border-t border-[var(--color-border)]">
              <td className="whitespace-nowrap px-3 py-1.5 font-medium">{l.codigo}{l.nuevo && <span className="ml-1.5"><StatusBadge label="Nuevo" tone="info" /></span>}</td>
              <td className="max-w-72 truncate px-2" title={l.descripcion ?? ''}>{l.descripcion}</td>
              <td className="px-2">{l.marca ?? '—'}</td>
              <td className="px-2 text-right tabular-nums">{numero(l.unidades)}</td><td className="px-2 text-right tabular-nums">{numero(l.cajas)}</td>
              <td className="px-2 text-right tabular-nums">{numero(l.kg_caja, 1)}</td><td className="px-2 text-right tabular-nums">{numero(l.kilos)}</td>
              <td className="px-3"><span className="flex items-center gap-2 text-xs tabular-nums">
                <span className="alm-barra !h-2 flex-1"><span className="bg-[var(--color-info)]" style={{ width: `${(l.kilos / max) * 100}%` }} /></span>
                {numero((l.kilos / total) * 100, 1)}
              </span></td>
            </tr>
          ))}
        </tbody>
      </table>
      {lineas.length > 10 && (
        <button type="button" onClick={() => setTodas(!todas)} className="min-h-11 px-3 text-xs font-medium text-[var(--color-info)] hover:underline">
          {todas ? 'Ver menos' : `Ver los ${lineas.length}`}
        </button>
      )}
    </section>
  )
}

const Volver = () => (
  <Link to="/operaciones/agenda" aria-label="Volver a la agenda" className="btn-secondary flex !min-h-11 w-11 shrink-0 items-center justify-center !px-0">←</Link>
)

const Dato = ({ t, children }: { t: string; children: ReactNode }) => (
  <div className="min-w-0"><dt className="text-xs opacity-75">{t}</dt><dd className="font-medium tabular-nums">{children}</dd></div>
)

/** `grupo`: botones en vez de un campo -- un <label> haría que tocar el título apriete el primer botón. */
function Campo({ t, pista, ancho, completo, grupo, children }: {
  t: string; pista?: string; ancho?: boolean; completo?: boolean; grupo?: boolean; children: ReactNode
}) {
  const Etiqueta = grupo ? 'div' : 'label'
  return (
    <Etiqueta role={grupo ? 'group' : undefined} aria-label={grupo ? t : undefined}
      className={`flex min-w-0 flex-col gap-0.5 text-xs ${completo ? 'col-span-2 sm:col-span-4' : ancho ? 'col-span-2' : ''}`}>
      <span className="truncate text-[var(--color-text-muted)]">{t}</span>
      {children}
      {pista && <span className="truncate text-[11px] text-[var(--color-calculated)]">{pista}</span>}
    </Etiqueta>
  )
}

function Opciones({ valor, opciones, onCambio }: { valor: string; opciones: readonly (readonly [string, string])[]; onCambio: (v: string) => void }) {
  return (
    <div className="flex overflow-hidden rounded-md border border-[var(--color-border)] text-sm">
      {opciones.map(([v, l]) => (
        <button key={v} type="button" aria-pressed={valor === v} onClick={() => onCambio(v)}
          className={`min-h-9 flex-1 px-3 transition-colors ${valor === v ? 'bg-[var(--color-info)] text-white' : 'hover:bg-[var(--color-neutral-bg)]'}`}>{l}</button>
      ))}
    </div>
  )
}

function Calculado({ d }: { d: api.DetalleOperaciones }) {
  const p = d.productividad
  return (
    <div className="rounded-md bg-[var(--color-calculated-bg)] p-2.5 text-[var(--color-calculated)]">
      <p className="mb-1 text-xs font-semibold">{api.esSinPc() ? 'Se calcula en la PC' : 'Se calcula al guardar'}</p>
      {!p ? <p className="text-xs">{api.esSinPc() ? 'Las horas efectivas y la productividad se calculan cuando la PC vuelva a encender.' : <>Con la hora de inicio, la de fin y las personas, aquí salen las horas efectivas y la productividad.</>}</p> : (
        <dl className="grid grid-cols-2 gap-1 text-sm sm:grid-cols-4">
          <Dato t="Horas efectivas">{numero(p.horas, 1)} h</Dato>
          <Dato t="Cajas por hora">{numero(p.cajas_hora, 1)}</Dato>
          <Dato t="Unidades por hora">{numero(p.unidades_hora)}</Dato>
          <Dato t="Kilos por hora">{numero(p.kilos_hora)}</Dato>
          <Dato t="Cajas por persona·hora">{numero(p.cajas_persona_hora, 1)}</Dato>
          <Dato t="Unidades por persona·hora">{numero(p.unidades_persona_hora)}</Dato>
          <Dato t="Kilos por persona·hora">{numero(p.kilos_persona_hora)}</Dato>
        </dl>
      )}
      <p className="mt-1 text-[11px] opacity-80">{numero(cajasDe(d))} cajas · {numero(toneladas(d), 1)} t{d.registro?.cajas_contadas == null ? ' (de importaciones mientras no registres las contadas)' : ''}</p>
    </div>
  )
}

/** El reloj de la descarga: la hora la pone el servidor; aquí solo se cuenta lo que pasa entre lecturas. */
function Reloj({ d, onAccion, ocupado }: { d: api.DetalleOperaciones; onAccion: (a: api.AccionReloj) => void; ocupado: boolean }) {
  const r = d.registro
  const [desfase] = useState(() => Date.parse(d.ahora) - Date.now())
  const [reloj, setReloj] = useState(() => Date.now())
  const enCurso = d.estado === 'EN_CURSO'
  useEffect(() => {
    if (!enCurso) return
    const t = setInterval(() => setReloj(Date.now()), 1000)
    return () => clearInterval(t)
  }, [enCurso])

  if (d.estado === 'DESCARGADO' && r?.hora_inicio && r.hora_fin) {
    return (
      <section className="card-surface section-enter flex items-center gap-3 !p-3" aria-label="Descarga terminada">
        <span aria-hidden className="alm-icono bg-[var(--color-success-bg)] text-[var(--color-success)]">✓</span>
        <p className="text-sm">Descargado el <b>{fechaCorta(r.fecha_real)}</b>, de {r.hora_inicio} a {r.hora_fin}
          {r.pausa_min ? `, con ${r.pausa_min} min de pausa` : ''}.</p>
      </section>
    )
  }
  if (!enCurso) {
    if (d.estado !== 'PENDIENTE') return null // ya descargado: las horas se corrigen en el formulario
    return (
      <button type="button" disabled={ocupado} aria-busy={ocupado} onClick={() => onAccion('iniciar')}
        className="btn-primary section-enter flex min-h-16 items-center justify-center gap-2 text-base">
        <span aria-hidden>▶</span> Empezar la descarga ahora
      </button>
    )
  }
  const ahora = reloj + desfase
  const inicio = Date.parse(`${r!.fecha_real}T${r!.hora_inicio}:00`)
  const pausaAbierta = r!.pausa_desde ? ahora - Date.parse(r!.pausa_desde) : 0
  const ms = Math.max(0, ahora - inicio - (r!.pausa_min || 0) * 60_000 - pausaAbierta)
  const dos = (n: number) => String(Math.floor(n)).padStart(2, '0')
  const enPausa = Boolean(r!.pausa_desde)
  return (
    <section className="card-surface card-surface--selected section-enter flex flex-col items-center gap-2 !p-4" aria-label="Descarga en curso">
      <p className="flex items-center gap-1.5 text-xs font-medium text-[var(--color-info)]">
        <i aria-hidden className={`size-2 rounded-full ${enPausa ? 'bg-[var(--color-warning)]' : 'alm-late bg-[var(--color-info)]'}`} />
        {enPausa ? 'En pausa' : 'Descargando'} desde las {r!.hora_inicio}
      </p>
      <p className="ops-reloj text-5xl font-semibold" role="timer" aria-live="off">
        {dos(ms / 3_600_000)}:{dos((ms / 60_000) % 60)}:{dos((ms / 1000) % 60)}
      </p>
      <p className="text-xs text-[var(--color-text-muted)]">Tiempo efectivo{r!.pausa_min ? ` · ${r!.pausa_min} min de pausa` : ''}</p>
      <div className="grid w-full grid-cols-2 gap-2">
        <button type="button" className="btn-secondary min-h-14" disabled={ocupado} onClick={() => onAccion(enPausa ? 'reanudar' : 'pausar')}>
          {enPausa ? '▶ Seguir' : '⏸ Pausar'}
        </button>
        <button type="button" className="btn-primary min-h-14" disabled={ocupado} aria-busy={ocupado} onClick={() => onAccion('terminar')}>
          ■ Terminar
        </button>
      </div>
    </section>
  )
}
