// I/O del almacén: el encargado registra ingresos, salidas de mostrador, ajustes
// y altas; todos ven el kardex general con filtros. Lo tipeado en cada
// formulario se recuerda hasta guardarlo.
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Catalogos, RefTipo, Repuesto, TipoMovimiento } from '../../api/almacen'
import { EmptyState, ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useToast } from '../../components/feedback/ToastProvider'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useDebouncedValue } from '../../utils/useDebouncedValue'
import { TablaMovimientos } from './TablaMovimientos'
import { TIPO_TEXTO, hoy, usePersistente } from './comun'

type Form = 'ingreso' | 'salida' | 'ajuste' | 'alta'
const FORMS: [Form, string][] = [['ingreso', 'Ingreso'], ['salida', 'Salida'], ['ajuste', 'Ajuste'], ['alta', 'Repuesto nuevo']]

export function IOPage() {
  useDocumentTitle('Kardex e I/O')
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal) })
  const repuestos = useQuery({ queryKey: ['almacen', 'repuestos'], queryFn: ({ signal }) => api.listarRepuestos(signal) })
  const [form, setForm] = usePersistente<Form>('almacen.io.form', 'ingreso')
  const esAlmacen = Boolean(catalogos.data?.es_almacen)

  return (
    <div className="page-shell flex flex-col gap-4">
      <h1 className="page-title">Kardex e I/O</h1>
      {esAlmacen && catalogos.data && (
        <section className="card-surface flex flex-col gap-3 p-3">
          <div role="tablist" aria-label="Qué registrar" className="flex flex-wrap gap-1">
            {FORMS.map(([v, t]) => (
              <button key={v} type="button" role="tab" aria-selected={form === v}
                className={form === v ? 'btn-primary text-sm' : 'btn-secondary text-sm'} onClick={() => setForm(v)}>{t}</button>
            ))}
          </div>
          {form === 'alta'
            ? <FormAlta cat={catalogos.data} />
            : <FormMovimiento key={form} tipo={form} cat={catalogos.data} repuestos={repuestos.data?.repuestos ?? []} />}
        </section>
      )}
      <Movimientos esAlmacen={esAlmacen} />
    </div>
  )
}

function Campo({ etiqueta, children, ancho = '' }: { etiqueta: string; children: React.ReactNode; ancho?: string }) {
  return <label className={`flex flex-col gap-1 text-xs ${ancho}`}>{etiqueta}{children}</label>
}

function useGuardar(fn: () => Promise<unknown>, alTerminar: () => void, texto: string) {
  const qc = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      toast.show('success', texto)
      alTerminar()
      void qc.invalidateQueries({ queryKey: ['almacen'] })
    },
  })
}

function FormMovimiento({ tipo, cat, repuestos }: { tipo: Exclude<Form, 'alta'>; cat: Catalogos; repuestos: Repuesto[] }) {
  const vacio = { codigo: '', cantidad: '', fecha: '', motivo: '', ref_tipo: '' as RefTipo | '', ref_numero: '', nota: '', solicitante: '', estante: '', fila: '' }
  const [f, setF] = usePersistente(`almacen.io.${tipo}`, vacio)
  const set = (campo: keyof typeof vacio) => (e: { target: { value: string } }) => setF((p) => ({ ...p, [campo]: e.target.value }))
  const elegido = repuestos.find((r) => r.codigo === f.codigo.split(' ')[0])
  const datos = {
    ...f, codigo: elegido?.codigo ?? f.codigo.trim(), cantidad: Number(f.cantidad), fecha: f.fecha || undefined,
    ref_tipo: f.ref_tipo || undefined, ref_numero: f.ref_numero || undefined, nota: f.nota || undefined,
  }
  const fn = { ingreso: api.registrarIngreso, salida: api.registrarSalida, ajuste: api.registrarAjuste }[tipo]
  const guardar = useGuardar(() => fn(datos), () => setF(vacio), `${TIPO_TEXTO[tipo.toUpperCase() as TipoMovimiento]} registrado en el kardex.`)

  return (
    <form className="grid grid-cols-2 gap-2 sm:grid-cols-4" onSubmit={(e) => { e.preventDefault(); guardar.mutate() }}>
      <Campo etiqueta="Repuesto (código o descripción)" ancho="col-span-2">
        <input className="input-field text-base" list="almacen-repuestos" value={f.codigo} onChange={set('codigo')} required />
        <datalist id="almacen-repuestos">
          {repuestos.filter((r) => r.activo).map((r) => <option key={r.codigo} value={`${r.codigo} · ${r.descripcion}`} />)}
        </datalist>
      </Campo>
      <Campo etiqueta={tipo === 'ajuste' ? 'Cantidad (+ suma, − resta)' : 'Cantidad'}>
        <input className="input-field text-base" type="number" inputMode="numeric" min={tipo === 'ajuste' ? undefined : 1}
          value={f.cantidad} onChange={set('cantidad')} required />
      </Campo>
      <Campo etiqueta="Fecha">
        <input className="input-field text-base" type="date" max={hoy()} value={f.fecha} onChange={set('fecha')} />
      </Campo>
      {elegido && (
        <p className="col-span-full text-xs text-[var(--color-text-muted)]">
          {elegido.descripcion} · saldo {elegido.saldo} · disponible {elegido.disponible} {elegido.unidad}
        </p>
      )}
      {tipo !== 'ajuste' && (
        <Campo etiqueta={tipo === 'ingreso' ? 'Procedencia' : 'Motivo'}>
          <select className="input-field text-base" value={f.motivo} onChange={set('motivo')} required>
            <option value="">Elige…</option>
            {(tipo === 'ingreso' ? cat.motivos_ingreso : cat.motivos_salida).map((m) => <option key={m} value={m}>{m.toLowerCase()}</option>)}
          </select>
        </Campo>
      )}
      {tipo === 'salida' && (
        <>
          <Campo etiqueta="Quién lo recibe">
            <input className="input-field text-base" value={f.solicitante} onChange={set('solicitante')} required />
          </Campo>
          <Campo etiqueta="Referencia">
            <select className="input-field text-base" value={f.ref_tipo} onChange={set('ref_tipo')} required>
              <option value="">Elige…</option>
              {(['TK', 'OT', 'PR', 'NOTA'] as const).map((t) => <option key={t} value={t}>{t === 'NOTA' ? 'Sin TK/OT: nota' : t}</option>)}
            </select>
          </Campo>
          {f.ref_tipo && f.ref_tipo !== 'NOTA' && (
            <Campo etiqueta={`Número de ${f.ref_tipo}`}>
              <input className="input-field text-base" inputMode="numeric" value={f.ref_numero} onChange={set('ref_numero')} required />
            </Campo>
          )}
        </>
      )}
      {tipo === 'ingreso' && (
        <>
          <Campo etiqueta="Estante (si cambia)"><input className="input-field text-base" value={f.estante} onChange={set('estante')} /></Campo>
          <Campo etiqueta="Fila (si cambia)"><input className="input-field text-base" value={f.fila} onChange={set('fila')} /></Campo>
        </>
      )}
      <Campo etiqueta={tipo === 'ajuste' ? 'Motivo del ajuste (obligatorio)' : tipo === 'ingreso' ? 'Guía / documento / nota' : 'Nota'} ancho="col-span-full">
        <input className="input-field text-base" value={f.nota} onChange={set('nota')} required={tipo === 'ajuste' || f.ref_tipo === 'NOTA'} />
      </Campo>
      <div className="col-span-full flex items-center gap-2">
        <button type="submit" className="btn-primary" disabled={guardar.isPending}>Registrar {TIPO_TEXTO[tipo.toUpperCase() as TipoMovimiento].toLowerCase()}</button>
        {guardar.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{describeApiError(guardar.error)}</p>}
      </div>
    </form>
  )
}

function FormAlta({ cat }: { cat: Catalogos }) {
  const vacio = { sku: '', descripcion: '', unidad: 'UND', estante: '', fila: '' }
  const [f, setF] = usePersistente('almacen.io.alta', vacio)
  const [creado, setCreado] = useState('')
  const set = (campo: keyof typeof vacio) => (e: { target: { value: string } }) => setF((p) => ({ ...p, [campo]: e.target.value }))
  const qc = useQueryClient()
  const guardar = useMutation({
    mutationFn: () => api.altaRepuesto({ ...f, sku: f.sku.trim() || undefined }),
    onSuccess: ({ codigo }) => {
      setCreado(codigo)
      setF(vacio)
      void qc.invalidateQueries({ queryKey: ['almacen'] })
    },
  })
  return (
    <form className="grid grid-cols-2 gap-2 sm:grid-cols-5" onSubmit={(e) => { e.preventDefault(); setCreado(''); guardar.mutate() }}>
      <Campo etiqueta="SKU (vacío si no tiene)">
        <input className="input-field text-base" inputMode="numeric" value={f.sku} onChange={set('sku')} />
      </Campo>
      <Campo etiqueta="Descripción (con SKU, sale del ZK si la dejas vacía)" ancho="col-span-2">
        <input className="input-field text-base" value={f.descripcion} onChange={set('descripcion')} required={!f.sku.trim()} />
      </Campo>
      <Campo etiqueta="Unidad">
        <select className="input-field text-base" value={f.unidad} onChange={set('unidad')}>
          {cat.unidades.map((u) => <option key={u}>{u}</option>)}
        </select>
      </Campo>
      <div className="grid grid-cols-2 gap-2">
        <Campo etiqueta="Estante"><input className="input-field text-base" value={f.estante} onChange={set('estante')} /></Campo>
        <Campo etiqueta="Fila"><input className="input-field text-base" value={f.fila} onChange={set('fila')} /></Campo>
      </div>
      <div className="col-span-full flex flex-wrap items-center gap-2">
        <button type="submit" className="btn-primary" disabled={guardar.isPending}>Crear repuesto</button>
        {creado && <p role="status" className="text-sm">Creado con código <b>{creado}</b> y stock 0: registra su ingreso en la pestaña Ingreso.</p>}
        {guardar.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{describeApiError(guardar.error)}</p>}
      </div>
    </form>
  )
}

function Movimientos({ esAlmacen }: { esAlmacen: boolean }) {
  const [filtros, setFiltros] = useState({ desde: '', hasta: '', tipo: '', buscar: '' })
  const consulta = useDebouncedValue(filtros, 300)
  const query = useQuery({
    queryKey: ['almacen', 'movimientos', consulta],
    queryFn: ({ signal }) => api.listarMovimientos(
      Object.fromEntries(Object.entries(consulta).filter(([, v]) => v)), signal),
  })
  const set = (campo: keyof typeof filtros) => (e: { target: { value: string } }) => setFiltros((p) => ({ ...p, [campo]: e.target.value }))
  return (
    <section className="flex flex-col gap-2">
      <h2 className="font-semibold">Movimientos</h2>
      <div className="flex flex-wrap items-end gap-2">
        <Campo etiqueta="Desde"><input type="date" className="input-field text-base" value={filtros.desde} onChange={set('desde')} /></Campo>
        <Campo etiqueta="Hasta"><input type="date" className="input-field text-base" value={filtros.hasta} onChange={set('hasta')} /></Campo>
        <Campo etiqueta="Tipo">
          <select className="input-field text-base" value={filtros.tipo} onChange={set('tipo')}>
            <option value="">Todos</option>
            {Object.entries(TIPO_TEXTO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Campo>
        <Campo etiqueta="Buscar (código, TK/OT, solicitante, nota)" ancho="min-w-0 flex-1">
          <input type="search" className="input-field text-base" value={filtros.buscar} onChange={set('buscar')} />
        </Campo>
      </div>
      {query.isPending ? <LoadingBlock /> : query.isError ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
        : query.data.movimientos.length === 0 ? <EmptyState title="Sin movimientos" description="No hay movimientos con estos filtros." />
          : <TablaMovimientos movimientos={query.data.movimientos} esAlmacen={esAlmacen} conRepuesto />}
    </section>
  )
}
