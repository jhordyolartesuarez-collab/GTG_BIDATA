// I/O del almacén, pensado para quien viene del Excel: primero qué pasó (entra, sale,
// corregir el conteo o repuesto nuevo), luego los repuestos como filas de una hoja
// (Enter salta a la siguiente; se puede pegar código y cantidad copiados del Excel) y
// al final los datos del documento. Cada fila se registra sola: las que fallan quedan
// a la vista con su motivo. Todos ven los movimientos con filtros. Lo tipeado se
// recuerda hasta guardarlo.
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Catalogos, RefTipo, Repuesto } from '../../api/almacen'
import { EmptyState, ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useToast } from '../../components/feedback/ToastProvider'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { useDebouncedValue } from '../../utils/useDebouncedValue'
import { TablaMovimientos } from './TablaMovimientos'
import { TIPO_TEXTO, hoy, usePersistente } from './comun'
import { FotoRepuesto } from './Piezas'
import { ListaViva } from '../../components/common/ListaViva'

type Form = 'ingreso' | 'salida' | 'ajuste' | 'alta'
type Tono = 'success' | 'danger' | 'warning' | 'info'
const OPCIONES: [Form, string, string, string, Tono][] = [
  ['ingreso', '↓', 'Ingreso', 'Entra al almacén', 'success'],
  ['salida', '↑', 'Salida', 'Sale del almacén', 'danger'],
  ['ajuste', '±', 'Ajuste', 'Corregir el conteo', 'warning'],
  ['alta', '+', 'Repuesto nuevo', 'Crear su código', 'info'],
]

export function IOPage() {
  useDocumentTitle('Kardex e I/O')
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal) })
  const repuestos = useQuery({ queryKey: ['almacen', 'repuestos'], queryFn: ({ signal }) => api.listarRepuestos(signal) })
  const [form, setForm] = usePersistente<Form>('almacen.io.form', 'ingreso')
  const [recienCreado, setRecienCreado] = useState<string | null>(null)
  const esAlmacen = Boolean(catalogos.data?.es_almacen)

  return (
    <div className="page-shell flex flex-col gap-4">
      <h1 className="page-title">Kardex e I/O</h1>
      {esAlmacen && catalogos.data && (
        <section className="flex flex-col gap-3">
          <div role="tablist" aria-label="Qué registrar" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {OPCIONES.map(([v, signo, titulo, ayuda, tono]) => (
              <button key={v} type="button" role="tab" aria-selected={form === v} onClick={() => setForm(v)}
                className={`card-surface interactive-card flex items-center gap-3 p-3 text-left ${form === v ? 'card-surface--selected' : ''}`}>
                <span className="alm-icono text-lg" aria-hidden="true" style={{ background: `var(--color-${tono}-bg)`, color: `var(--color-${tono})` }}>{signo}</span>
                <span className="min-w-0">
                  <span className="block font-semibold">{titulo}</span>
                  <span className="block text-xs text-[var(--color-text-muted)]">{ayuda}</span>
                </span>
              </button>
            ))}
          </div>
          <div key={form} className="card-surface section-enter p-3">
            {form === 'alta'
              ? <FormAlta cat={catalogos.data} onIngresar={(codigo) => { setRecienCreado(codigo); setForm('ingreso') }} />
              : <FormMovimiento tipo={form} cat={catalogos.data} repuestos={repuestos.data?.repuestos ?? []}
                  recienCreado={form === 'ingreso' ? recienCreado : null} />}
          </div>
        </section>
      )}
      <Movimientos esAlmacen={esAlmacen} />
    </div>
  )
}

function Campo({ etiqueta, children, ancho = '' }: { etiqueta: string; children: React.ReactNode; ancho?: string }) {
  return <label className={`flex flex-col gap-1 text-xs ${ancho}`}>{etiqueta}{children}</label>
}

interface Fila { codigo: string; cantidad: string; estante: string; fila: string }
const FILA: Fila = { codigo: '', cantidad: '', estante: '', fila: '' }
const COMUN = { fecha: '', motivo: '', ref_tipo: '' as RefTipo | '', ref_numero: '', nota: '', solicitante: '' }
const NOMBRE = { ingreso: ['ingreso', 'ingresos'], salida: ['salida', 'salidas'], ajuste: ['ajuste', 'ajustes'] } as const
const REGISTRAR = { ingreso: api.registrarIngreso, salida: api.registrarSalida, ajuste: api.registrarAjuste }

/** "22749\t5" por línea, como sale al copiar dos columnas del Excel. */
function filasPegadas(texto: string): Fila[] {
  return texto.trim().split(/\r?\n/).map((linea) => {
    const [codigo = '', cantidad = ''] = linea.split('\t').map((c) => c.trim())
    return { ...FILA, codigo, cantidad }
  }).filter((x) => x.codigo)
}

function FormMovimiento({ tipo, cat, repuestos, recienCreado }: {
  tipo: Exclude<Form, 'alta'>; cat: Catalogos; repuestos: Repuesto[]; recienCreado: string | null
}) {
  const [f, setF] = usePersistente(`almacen.io2.${tipo}`, { filas: [FILA], comun: COMUN })
  const [errores, setErrores] = useState<Record<number, string>>({})
  const [usado, setUsado] = useState<string | null>(null)
  if (recienCreado && recienCreado !== usado) {
    // El repuesto recién creado llega con su fila lista para poner la cantidad.
    setUsado(recienCreado)
    setF((p) => ({ ...p, filas: [...p.filas.filter((x) => x.codigo || x.cantidad), { ...FILA, codigo: recienCreado }] }))
  }
  const porCodigo = useMemo(() => new Map(repuestos.map((r) => [r.codigo, r])), [repuestos])
  const elegido = (x: Fila) => porCodigo.get(x.codigo.split(' ')[0].trim())
  const signo = tipo === 'salida' ? -1 : 1
  const llenas = f.filas.filter((x) => x.codigo.trim())
  const c = f.comun

  const setFila = (i: number, campo: keyof Fila, valor: string) =>
    setF((p) => ({ ...p, filas: p.filas.map((x, j) => (j === i ? { ...x, [campo]: valor } : x)) }))
  const setComun = (campo: keyof typeof COMUN) => (e: { target: { value: string } }) =>
    setF((p) => ({ ...p, comun: { ...p.comun, [campo]: e.target.value } }))
  const enfocar = (i: number, campo: keyof Fila) =>
    setTimeout(() => document.querySelector<HTMLInputElement>(`[data-io="${tipo}-${i}-${campo}"]`)?.focus())
  // Enter como en el Excel: del repuesto a la cantidad, y de ahí a la fila de abajo.
  const alEnter = (i: number, campo: keyof Fila) => (e: React.KeyboardEvent) => {
    if (e.key !== 'Enter') return
    e.preventDefault()
    if (campo === 'codigo') return enfocar(i, 'cantidad')
    if (i === f.filas.length - 1) setF((p) => ({ ...p, filas: [...p.filas, FILA] }))
    enfocar(i + 1, 'codigo')
  }
  const pegar = (i: number) => (e: React.ClipboardEvent<HTMLInputElement>) => {
    const texto = e.clipboardData.getData('text')
    if (!/[\t\n]/.test(texto.trim())) return
    e.preventDefault()
    setF((p) => ({ ...p, filas: [...p.filas.slice(0, i), ...filasPegadas(texto), ...p.filas.slice(i + 1)] }))
  }

  const qc = useQueryClient()
  const toast = useToast()
  const guardar = useMutation({
    meta: { visto: (r: { buenas: number; malas: object }) => r.buenas > 0 && Object.keys(r.malas).length === 0 },
    mutationFn: async () => {
      const malas: Record<number, string> = {}
      let buenas = 0
      for (const [i, x] of f.filas.entries()) {
        if (!x.codigo.trim()) continue
        try {
          await REGISTRAR[tipo]({
            ...c, codigo: elegido(x)?.codigo ?? x.codigo.trim(), cantidad: Number(x.cantidad), fecha: c.fecha || undefined,
            ref_tipo: c.ref_tipo || undefined, ref_numero: c.ref_numero || undefined, nota: c.nota || undefined,
            estante: x.estante, fila: x.fila,
          })
          buenas++
        } catch (e) {
          malas[i] = describeApiError(e)
        }
      }
      return { buenas, malas }
    },
    onSuccess: ({ buenas, malas }) => {
      const quedan = f.filas.filter((_, i) => i in malas)
      setErrores(Object.fromEntries(Object.values(malas).map((m, j) => [j, m])))
      setF((p) => ({ filas: quedan.length ? quedan : [FILA], comun: quedan.length ? p.comun : COMUN }))
      if (buenas) {
        toast.show('success', `${buenas} ${NOMBRE[tipo][buenas === 1 ? 0 : 1]} en el kardex.`)
        void qc.invalidateQueries({ queryKey: ['almacen'] })
      }
    },
  })

  return (
    <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); setErrores({}); guardar.mutate() }}>
      <datalist id="almacen-repuestos">
        {repuestos.filter((r) => r.activo).map((r) => <option key={r.codigo} value={`${r.codigo} · ${r.descripcion}`} />)}
      </datalist>
      <ListaViva como="ol" className="flex flex-col gap-2">
        {f.filas.map((x, i) => {
          const r = elegido(x)
          const n = Number(x.cantidad)
          const queda = r && x.cantidad && Number.isFinite(n) ? r.saldo + signo * n : null
          return (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <span className="w-5 text-right text-xs tabular-nums text-[var(--color-text-muted)]">{i + 1}</span>
              {r ? <FotoRepuesto foto_sku={r.foto_sku} foto_modelo={r.foto_modelo} tam={40} /> : <span className="w-10" />}
              <input className="input-field min-w-48 flex-1 text-base" list="almacen-repuestos" placeholder="Código o descripción"
                aria-label={`Repuesto, fila ${i + 1}`} data-io={`${tipo}-${i}-codigo`} value={x.codigo}
                onChange={(e) => setFila(i, 'codigo', e.target.value)} onKeyDown={alEnter(i, 'codigo')} onPaste={pegar(i)} />
              <input className="input-field w-24 text-base" type="number" inputMode="numeric" min={tipo === 'ajuste' ? undefined : 1}
                placeholder={tipo === 'ajuste' ? '+2 / −2' : 'Cantidad'} aria-label={`Cantidad, fila ${i + 1}`} data-io={`${tipo}-${i}-cantidad`}
                value={x.cantidad} required={Boolean(x.codigo.trim())}
                onChange={(e) => setFila(i, 'cantidad', e.target.value)} onKeyDown={alEnter(i, 'cantidad')} />
              {tipo === 'ingreso' && (
                <>
                  <input className="input-field w-20 text-base" placeholder="Estante" aria-label={`Estante (si cambia), fila ${i + 1}`}
                    value={x.estante} onChange={(e) => setFila(i, 'estante', e.target.value)} onKeyDown={alEnter(i, 'estante')} />
                  <input className="input-field w-16 text-base" placeholder="Fila" aria-label={`Fila del estante (si cambia), fila ${i + 1}`}
                    value={x.fila} onChange={(e) => setFila(i, 'fila', e.target.value)} onKeyDown={alEnter(i, 'fila')} />
                </>
              )}
              <span className="w-24 text-right text-sm tabular-nums" title="Saldo ahora → saldo después">
                {queda !== null && r && (
                  <>
                    <span className="text-[var(--color-text-muted)]">{r.saldo} → </span>
                    <b style={{ color: queda < 0 ? 'var(--color-danger)' : signo * n >= 0 ? 'var(--color-success)' : 'var(--color-text)' }}>{queda}</b>
                  </>
                )}
              </span>
              {f.filas.length > 1 && (
                <button type="button" className="btn-secondary w-11 px-0" aria-label={`Quitar fila ${i + 1}`}
                  onClick={() => setF((p) => ({ ...p, filas: p.filas.filter((_, j) => j !== i) }))}>×</button>
              )}
              {r && <p className="basis-full pl-[4.5rem] text-xs text-[var(--color-text-muted)]">{r.descripcion} · {r.disponible} disponible(s) {r.unidad}</p>}
              {errores[i] && <p role="alert" className="basis-full pl-[4.5rem] text-xs text-[var(--color-danger)]">{errores[i]}</p>}
            </li>
          )
        })}
      </ListaViva>
      <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--color-text-muted)]">
        <button type="button" className="btn-secondary px-3 text-sm" onClick={() => { setF((p) => ({ ...p, filas: [...p.filas, FILA] })); enfocar(f.filas.length, 'codigo') }}>
          + Otra fila
        </button>
        <span>Enter pasa a la siguiente · puedes pegar código y cantidad desde el Excel</span>
      </div>

      <div className="grid grid-cols-2 gap-2 border-t border-[var(--color-border)] pt-3 sm:grid-cols-4">
        {tipo !== 'ajuste' && (
          <Campo etiqueta={tipo === 'ingreso' ? 'Procedencia' : 'Motivo'}>
            <select className="input-field text-base" value={c.motivo} onChange={setComun('motivo')} required>
              <option value="">Elige…</option>
              {(tipo === 'ingreso' ? cat.motivos_ingreso : cat.motivos_salida).map((m) => <option key={m} value={m}>{m.toLowerCase()}</option>)}
            </select>
          </Campo>
        )}
        {tipo === 'salida' && (
          <>
            <Campo etiqueta="Quién lo recibe">
              <input className="input-field text-base" value={c.solicitante} onChange={setComun('solicitante')} required />
            </Campo>
            <Campo etiqueta="Referencia">
              <select className="input-field text-base" value={c.ref_tipo} onChange={setComun('ref_tipo')} required>
                <option value="">Elige…</option>
                {(['TK', 'OT', 'PR', 'NOTA'] as const).map((t) => <option key={t} value={t}>{t === 'NOTA' ? 'Sin TK/OT: nota' : t}</option>)}
              </select>
            </Campo>
            {c.ref_tipo && c.ref_tipo !== 'NOTA' && (
              <Campo etiqueta={`Número de ${c.ref_tipo}`}>
                <input className="input-field text-base" inputMode="numeric" value={c.ref_numero} onChange={setComun('ref_numero')} required />
              </Campo>
            )}
          </>
        )}
        <Campo etiqueta="Fecha (vacía = hoy)">
          <input className="input-field text-base" type="date" max={hoy()} value={c.fecha} onChange={setComun('fecha')} />
        </Campo>
        <Campo etiqueta={tipo === 'ajuste' ? 'Motivo del ajuste (obligatorio)' : tipo === 'ingreso' ? 'Guía / documento / nota' : 'Nota'} ancho="col-span-full">
          <input className="input-field text-base" value={c.nota} onChange={setComun('nota')} required={tipo === 'ajuste' || c.ref_tipo === 'NOTA'} />
        </Campo>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className="btn-primary" disabled={guardar.isPending || llenas.length === 0}>
          {guardar.isPending ? 'Registrando…' : `Registrar ${llenas.length || ''} ${NOMBRE[tipo][llenas.length === 1 ? 0 : 1]}`}
        </button>
        {guardar.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{describeApiError(guardar.error)}</p>}
      </div>
    </form>
  )
}

function FormAlta({ cat, onIngresar }: { cat: Catalogos; onIngresar: (codigo: string) => void }) {
  const vacio = { sku: '', descripcion: '', unidad: 'UND', estante: '', fila: '' }
  const [f, setF] = usePersistente('almacen.io.alta', vacio)
  const [creado, setCreado] = useState('')
  const set = (campo: keyof typeof vacio) => (e: { target: { value: string } }) => setF((p) => ({ ...p, [campo]: e.target.value }))
  const qc = useQueryClient()
  const guardar = useMutation({
    meta: { visto: true },
    mutationFn: () => api.altaRepuesto({ ...f, sku: f.sku.trim() || undefined }),
    onSuccess: ({ codigo }) => {
      setCreado(codigo)
      setF(vacio)
      void qc.invalidateQueries({ queryKey: ['almacen'] })
    },
  })
  return (
    <form className="grid grid-cols-2 gap-2 sm:grid-cols-5" onSubmit={(e) => { e.preventDefault(); setCreado(''); guardar.mutate() }}>
      <Campo etiqueta="SKU (si tiene)">
        <input className="input-field text-base" inputMode="numeric" value={f.sku} onChange={set('sku')} />
      </Campo>
      <Campo etiqueta="Descripción" ancho="col-span-2">
        <input className="input-field text-base" value={f.descripcion} onChange={set('descripcion')} required={!f.sku.trim()}
          placeholder={f.sku.trim() ? 'Vacía: sale del ZK' : 'Ej.: CARBONES P/ TG1061356'} />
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
        {guardar.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{describeApiError(guardar.error)}</p>}
      </div>
      {creado && (
        <div role="status" className="dropdown-enter col-span-full flex flex-wrap items-center gap-2 rounded-[var(--radius-md)] bg-[var(--color-success-bg)] p-2 text-sm text-[var(--color-success)]">
          Creado con código <b>{creado}</b> y stock 0.
          <button type="button" className="btn-primary ml-auto text-sm" onClick={() => onIngresar(creado)}>Registrar su ingreso →</button>
        </div>
      )}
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
