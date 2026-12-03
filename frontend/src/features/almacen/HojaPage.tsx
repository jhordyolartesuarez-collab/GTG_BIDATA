// Hoja del almacén (2026-11-28, docs/ALMACEN_REPUESTOS.md): todo el inventario como el Excel que
// se exportaba, pero editable aquí. Arriba el buscador (filtra la hoja) y la ficha de la fila
// elegida; abajo la hoja. Descripción, estante y fila se guardan al salir de la celda (el mismo
// `editarRepuesto` de la ficha, con su auditoría). Cantidades y productos nuevos quedan pendientes
// hasta «Confirmar»: van al kardex y al catálogo, que no se borran. La cantidad escrita es lo
// contado: al confirmar se registra la diferencia con el saldo de ESE momento, nunca el saldo.
import { useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { AgGridReact } from 'ag-grid-react'
import type { CellFocusedEvent, CellStyle, CellValueChangedEvent, ColDef, GridApi } from 'ag-grid-community'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Repuesto } from '../../api/almacen'
import { useConfirm } from '../../components/feedback/ConfirmDialog'
import { ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useToast } from '../../components/feedback/ToastProvider'
import { temaGrid } from '../../components/grid/temaGrid'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { normalizar } from '../fotos-fuentes/busquedaCatalogo'
import { coincide, textoBuscable, usePersistente } from './comun'
import { FotoRepuesto } from './Piezas'

type Campo = 'codigo' | 'descripcion' | 'estante' | 'fila' | 'cantidad'
type Tono = '' | 'ok' | 'pendiente' | 'nuevo' | 'error'
interface Nuevo { id: string; sinSku: boolean; codigo: string; descripcion: string; estante: string; fila: string; cantidad: string }
/** `cantidades`: lo contado por código. `como`: 'AJUSTE' o un motivo de ingreso. */
interface Pendiente { cantidades: Record<string, string>; nuevos: Nuevo[]; como: string; motivo: string }
interface Fila {
  id: string
  codigo: string
  descripcion: string
  estante: string
  fila: string
  cantidad: string
  rep: Repuesto | null
  nuevo: Nuevo | null
  cambio: string
  tono: Tono
}

const VACIO: Pendiente = { cantidades: {}, nuevos: [], como: 'AJUSTE', motivo: '' }
// Siempre todas las claves: AG Grid no borra una propiedad que un estilo anterior dejó puesta.
const ESTILO: Record<Tono, CellStyle> = {
  '': { background: 'transparent', color: 'inherit' },
  ok: { background: 'transparent', color: 'var(--color-success)' },
  pendiente: { background: 'var(--color-warning-bg)', color: 'var(--color-text)' },
  nuevo: { background: 'var(--color-info-bg)', color: 'var(--color-info)' },
  error: { background: 'var(--color-danger-bg)', color: 'var(--color-danger)' },
}
// Fuera del componente: si cambian en cada render, AG Grid se reconfigura y la celda pierde el foco.
const SELECCION = { mode: 'singleRow', checkboxes: false, enableClickSelection: true } as const
const TEXTOS_GRILLA = { noRowsToShow: 'Nada coincide con la búsqueda.' }
const idDeFila = (p: { data: Fila }) => p.data.id
const soloDigitos = (v: unknown) => String(v ?? '').replace(/\D/g, '')
const vacioMudo = (valor: unknown): CellStyle =>
  valor ? { color: 'inherit', fontStyle: 'normal' } : { color: 'var(--color-text-muted)', fontStyle: 'italic' }

export function HojaPage() {
  useDocumentTitle('Hoja del almacén')
  const qc = useQueryClient()
  const toast = useToast()
  const confirm = useConfirm()
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal) })
  const query = useQuery({ queryKey: ['almacen', 'repuestos'], queryFn: ({ signal }) => api.listarRepuestos(signal) })
  const [pend, setPend] = usePersistente<Pendiente>('almacen.hoja', VACIO)
  const [buscar, setBuscar] = useState('')
  const [sel, setSel] = useState<string | null>(null)
  const [estados, setEstados] = useState<Record<string, { texto: string; error?: boolean }>>({})
  const gridApi = useRef<GridApi<Fila> | null>(null)
  const puede = Boolean(catalogos.data?.es_almacen)

  const marcar = (id: string, texto: string, error = false) => setEstados((p) => ({ ...p, [id]: { texto, error } }))
  /** Cambia el repuesto en lo ya cargado: la hoja y la ficha lo muestran al instante. */
  const parchar = (codigo: string, cambios: Partial<Repuesto>) =>
    qc.setQueryData<{ repuestos: Repuesto[] }>(['almacen', 'repuestos'], (d) =>
      d && { repuestos: d.repuestos.map((r) => (r.codigo === codigo ? { ...r, ...cambios } : r)) })

  const ficha = useMutation({
    mutationFn: ({ codigo, cambios }: { codigo: string; cambios: Record<string, string> }) => api.editarRepuesto(codigo, cambios),
    onMutate: ({ codigo, cambios }) => {
      parchar(codigo, cambios)
      marcar(codigo, 'guardando…')
    },
    onSuccess: (_r, { codigo }) => marcar(codigo, '✓ guardado'),
    onError: (e, { codigo }) => marcar(codigo, describeApiError(e), true),
    onSettled: () => qc.invalidateQueries({ queryKey: ['almacen'] }),
  })

  const todas = useMemo<Fila[]>(() => {
    const nuevas = pend.nuevos.map((n): Fila => {
      const e = estados[n.id]
      return {
        id: n.id, codigo: n.sinSku ? '' : n.codigo, descripcion: n.descripcion, estante: n.estante, fila: n.fila,
        cantidad: n.cantidad, rep: null, nuevo: n,
        cambio: e?.error ? e.texto : n.sinSku ? 'nuevo sin SKU · por confirmar' : 'nuevo · por confirmar',
        tono: e?.error ? 'error' : 'nuevo',
      }
    })
    const existentes = (query.data?.repuestos ?? []).filter((r) => r.activo).map((r): Fila => {
      const contado = pend.cantidades[r.codigo]
      const delta = contado === undefined ? 0 : Number(contado) - r.saldo
      const e = estados[r.codigo]
      const [cambio, tono]: [string, Tono] = e?.error ? [e.texto, 'error']
        : delta ? [`${delta > 0 ? '+' : ''}${delta} · por confirmar`, 'pendiente']
          : e ? [e.texto, 'ok'] : ['', '']
      return {
        id: r.codigo, codigo: r.codigo, descripcion: r.descripcion, estante: r.estante ?? '', fila: r.fila ?? '',
        cantidad: contado ?? String(r.saldo), rep: r, nuevo: null, cambio, tono,
      }
    })
    return [...nuevas, ...existentes]
  }, [query.data, pend, estados])

  const palabras = useMemo(() => normalizar(buscar).split(/\s+/).filter(Boolean), [buscar])
  // Los nuevos siempre arriba y a la vista, busques lo que busques.
  const visibles = useMemo(() => (palabras.length === 0 ? todas : todas.filter((f) => f.nuevo || coincide(
    `${textoBuscable(f.rep!)} ${normalizar(`${f.estante} ${f.estante}-${f.fila}`)}`, palabras))), [todas, palabras])
  const elegida = todas.find((f) => f.id === sel) ?? visibles[0] ?? null

  const setNuevo = (id: string, campo: Campo, valor: string) => setPend((p) => ({
    ...p, nuevos: p.nuevos.map((n) => (n.id === id ? { ...n, [campo]: campo === 'codigo' || campo === 'cantidad' ? soloDigitos(valor) : valor } : n)),
  }))
  const setCantidad = (f: Fila, valor: string) => {
    if (f.nuevo) return setNuevo(f.nuevo.id, 'cantidad', valor)
    const v = soloDigitos(valor)
    setPend((p) => {
      const cantidades = { ...p.cantidades }
      if (v === '' || Number(v) === f.rep!.saldo) delete cantidades[f.codigo]
      else cantidades[f.codigo] = v
      return { ...p, cantidades }
    })
  }
  /** Mientras se escribe: solo se ve. */
  const previsualizar = (f: Fila, campo: Campo, valor: string) => {
    if (campo === 'cantidad') setCantidad(f, valor)
    else if (f.nuevo) setNuevo(f.nuevo.id, campo, valor)
    else parchar(f.codigo, { [campo]: valor })
  }
  /** Al salir de la celda o del campo: descripción, estante y fila de lo que existe se guardan. */
  const guardar = (f: Fila, campo: Campo, valor: string) => {
    if (f.nuevo || campo === 'cantidad' || campo === 'codigo') return previsualizar(f, campo, valor)
    ficha.mutate({ codigo: f.codigo, cambios: { [campo]: valor.trim() } })
  }

  const agregar = (sinSku: boolean) => {
    const n: Nuevo = { id: `nuevo-${Date.now()}`, sinSku, codigo: '', descripcion: '', estante: '', fila: '', cantidad: '' }
    setPend((p) => ({ ...p, nuevos: [n, ...p.nuevos] }))
    setBuscar('')
    setSel(n.id)
    const col = sinSku ? 'descripcion' : 'codigo'
    setTimeout(() => {
      gridApi.current?.ensureIndexVisible(0)
      gridApi.current?.setFocusedCell(0, col)
      gridApi.current?.startEditingCell({ rowIndex: 0, colKey: col })
    }, 50)
  }
  const quitarNuevo = (id: string) => setPend((p) => ({ ...p, nuevos: p.nuevos.filter((n) => n.id !== id) }))

  const nCantidades = Object.keys(pend.cantidades).length
  const conCantidad = nCantidades + pend.nuevos.filter((n) => Number(n.cantidad) > 0).length
  const falta = pend.nuevos.some((n) => (n.sinSku ? !n.descripcion.trim() : !n.codigo))
    ? 'A un producto nuevo le falta el SKU (o, sin SKU, la descripción).'
    : conCantidad > 0 && pend.como === 'AJUSTE' && !pend.motivo.trim() ? 'Escribe el motivo del ajuste.' : null

  const confirmar = useMutation({
    meta: { visto: (r: { errores: object; creados: number; movidos: number }) => r.creados + r.movidos > 0 && Object.keys(r.errores).length === 0 },
    mutationFn: async () => {
      const errores: Record<string, string> = {}
      const quedan: Pendiente = { ...pend, cantidades: { ...pend.cantidades }, nuevos: [] }
      let creados = 0
      let movidos = 0
      for (const n of pend.nuevos) {
        try {
          const { codigo } = await api.altaRepuesto({
            sku: n.sinSku ? undefined : n.codigo, descripcion: n.descripcion.trim() || undefined, estante: n.estante, fila: n.fila,
          })
          creados++
          if (Number(n.cantidad) > 0) quedan.cantidades[codigo] = n.cantidad // entra abajo, contra su saldo 0
        } catch (e) {
          quedan.nuevos.push(n)
          errores[n.id] = describeApiError(e)
        }
      }
      // Saldo de ESTE momento: si alguien movió stock mientras tanto, igual queda lo contado.
      const saldo = new Map((await api.listarRepuestos()).repuestos.map((r) => [r.codigo, r.saldo]))
      for (const [codigo, contado] of Object.entries(quedan.cantidades)) {
        const delta = Number(contado) - (saldo.get(codigo) ?? 0)
        try {
          if (delta !== 0 && pend.como === 'AJUSTE') await api.registrarAjuste({ codigo, cantidad: delta, nota: pend.motivo.trim() })
          else if (delta < 0) throw new Error('Un ingreso no resta: para bajar la cantidad elige «Ajuste por conteo».')
          else if (delta > 0) await api.registrarIngreso({ codigo, cantidad: delta, motivo: pend.como, nota: pend.motivo.trim() || undefined })
          if (delta !== 0) movidos++
          delete quedan.cantidades[codigo]
        } catch (e) {
          errores[codigo] = describeApiError(e)
        }
      }
      return { quedan, errores, creados, movidos }
    },
    onSuccess: ({ quedan, errores, creados, movidos }) => {
      setPend(quedan)
      setEstados((p) => ({ ...p, ...Object.fromEntries(Object.entries(errores).map(([k, texto]) => [k, { texto, error: true }])) }))
      if (creados || movidos) {
        toast.show('success', `Listo: ${creados} producto(s) nuevo(s) y ${movidos} cantidad(es) en el kardex. Ya se ven en la Consulta.`)
      }
      if (Object.keys(errores).length) toast.show('error', `${Object.keys(errores).length} cambio(s) no se guardaron: quedan en la hoja con su motivo.`)
      void qc.invalidateQueries({ queryKey: ['almacen'] })
    },
    onError: (e) => toast.show('error', describeApiError(e)),
  })

  const descartar = async () => {
    if (await confirm('¿Descartar las cantidades y los productos nuevos sin confirmar?', { tono: 'danger', textoConfirmar: 'Descartar' })) {
      setPend((p) => ({ ...p, cantidades: {}, nuevos: [] }))
    }
  }

  const columnas = useMemo<ColDef<Fila>[]>(() => {
    const editable = (campo: Campo) => (p: { data?: Fila }) =>
      puede && Boolean(p.data) && (campo !== 'codigo' || Boolean(p.data?.nuevo && !p.data.nuevo.sinSku))
    return [
      { headerName: '#', valueGetter: (p) => (p.node?.rowIndex ?? 0) + 1, width: 64, sortable: false, cellStyle: { color: 'var(--color-text-muted)' } },
      {
        field: 'codigo', headerName: 'Código', width: 120, editable: editable('codigo'), valueParser: (p) => soloDigitos(p.newValue),
        valueFormatter: (p) => p.value || (p.data?.nuevo ? (p.data.nuevo.sinSku ? 'se asigna' : 'escribe el SKU') : ''),
        cellStyle: (p) => vacioMudo(p.value),
      },
      {
        field: 'descripcion', headerName: 'Descripción', flex: 1, minWidth: 260, editable: editable('descripcion'),
        valueFormatter: (p) => p.value || (p.data?.nuevo && !p.data.nuevo.sinSku ? 'sale del ZK al confirmar' : ''),
        cellStyle: (p) => vacioMudo(p.value), tooltipField: 'descripcion',
      },
      { field: 'estante', headerName: 'Estante', width: 110, editable: editable('estante') },
      { field: 'fila', headerName: 'Fila', width: 90, editable: editable('fila') },
      {
        field: 'cantidad', headerName: 'Cantidad', width: 120, type: 'rightAligned', editable: editable('cantidad'),
        valueParser: (p) => soloDigitos(p.newValue),
        cellStyle: (p) => ({ ...ESTILO[p.data?.nuevo || p.data?.tono === 'pendiente' ? 'pendiente' : ''], fontWeight: 600 }),
      },
      { field: 'cambio', headerName: 'Cambio', width: 240, tooltipField: 'cambio', cellStyle: (p) => ESTILO[p.data?.tono ?? ''] },
    ]
  }, [puede])

  if (query.isPending) return <div className="page-shell"><LoadingBlock label="Cargando la hoja…" /></div>
  if (query.isError) return <div className="page-shell"><ErrorBanner error={query.error} onRetry={() => void query.refetch()} /></div>

  return (
    <div className="page-shell flex flex-col gap-3">
      <h1 className="page-title">Hoja del almacén</h1>

      <section className="card-surface flex flex-wrap gap-4 p-3">
        <div className="flex min-w-0 flex-[1_1_18rem] flex-col gap-2">
          <label className="flex flex-col gap-1 text-xs">Buscar
            <input type="search" className="input-field text-base" placeholder="Código, descripción, modelo o ubicación…"
              value={buscar} onChange={(e) => setBuscar(e.target.value)} />
          </label>
          <p className="text-xs text-[var(--color-text-muted)]">
            {palabras.length ? `${visibles.length} de ${todas.length}` : todas.length} repuestos en la hoja
          </p>
          {puede ? (
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary px-3 text-sm" onClick={() => agregar(false)}>+ Producto con SKU</button>
              <button type="button" className="btn-secondary px-3 text-sm" onClick={() => agregar(true)}>+ Producto sin SKU</button>
            </div>
          ) : (
            <p className="text-xs text-[var(--color-text-muted)]">Solo el encargado del almacén edita esta hoja; tú puedes buscar y ver.</p>
          )}
        </div>
        {elegida ? (
          <Ficha key={elegida.id} f={elegida} puede={puede} onPrevisualizar={(c, v) => previsualizar(elegida, c, v)}
            onGuardar={(c, v) => guardar(elegida, c, v)} onQuitar={() => elegida.nuevo && quitarNuevo(elegida.nuevo.id)} />
        ) : (
          <p className="flex-[2_1_30rem] text-sm text-[var(--color-text-muted)]">Nada coincide con la búsqueda.</p>
        )}
      </section>

      <div style={{ height: 'min(62vh, 640px)', minHeight: 360 }}>
        <AgGridReact<Fila>
          theme={temaGrid}
          rowData={visibles}
          columnDefs={columnas}
          getRowId={idDeFila}
          localeText={TEXTOS_GRILLA}
          onGridReady={(e) => { gridApi.current = e.api }}
          onCellValueChanged={(e: CellValueChangedEvent<Fila>) => {
            const valor = String(e.newValue ?? '')
            if (e.data && String(e.oldValue ?? '') !== valor) guardar(e.data, e.colDef.field as Campo, valor)
          }}
          onCellFocused={(e: CellFocusedEvent<Fila>) => {
            if (e.rowIndex == null) return
            const nodo = e.api.getDisplayedRowAtIndex(e.rowIndex)
            nodo?.setSelected(true, true)
            if (nodo?.data) setSel(nodo.data.id)
          }}
          rowSelection={SELECCION}
          stopEditingWhenCellsLoseFocus
          enterNavigatesVertically
          enterNavigatesVerticallyAfterEdit
          suppressExcelExport
          suppressCsvExport
          animateRows={false}
          rowHeight={34}
          headerHeight={34}
          tooltipShowDelay={300}
        />
      </div>
      <p className="text-xs text-[var(--color-text-muted)]">
        Escribe sobre una celda para cambiarla · Enter baja a la siguiente fila · Esc cancela. Descripción, estante y fila se
        guardan al salir de la celda; cantidad y productos nuevos quedan en amarillo hasta confirmar.
      </p>

      {(nCantidades > 0 || pend.nuevos.length > 0) && puede && (
        <div className="card-surface dropdown-enter sticky bottom-3 z-10 flex flex-wrap items-end gap-3 p-3" style={{ background: 'var(--color-warning-bg)' }}>
          <div className="flex min-w-0 flex-[1_1_14rem] flex-col">
            <b>{[nCantidades && `${nCantidades} cantidad(es)`, pend.nuevos.length && `${pend.nuevos.length} producto(s) nuevo(s)`].filter(Boolean).join(' y ')} por confirmar</b>
            <span className="text-xs">Van al kardex y al catálogo, que no se borran: revisa antes de confirmar.</span>
          </div>
          <label className="flex flex-col gap-1 text-xs">Registrar las cantidades como
            <select className="input-field text-base" value={pend.como} onChange={(e) => setPend((p) => ({ ...p, como: e.target.value }))}>
              <option value="AJUSTE">Ajuste por conteo</option>
              {(catalogos.data?.motivos_ingreso ?? []).map((m) => <option key={m} value={m}>Ingreso · {m.toLowerCase()}</option>)}
            </select>
          </label>
          <label className="flex flex-[1_1_14rem] flex-col gap-1 text-xs">{pend.como === 'AJUSTE' ? 'Motivo del ajuste' : 'Guía / nota'}
            <input className="input-field text-base" value={pend.motivo} onChange={(e) => setPend((p) => ({ ...p, motivo: e.target.value }))}
              placeholder={pend.como === 'AJUSTE' ? 'Ej.: reordenamiento del almacén' : ''} />
          </label>
          <button type="button" className="btn-secondary" onClick={() => void descartar()}>Descartar</button>
          <button type="button" className="btn-primary" disabled={Boolean(falta) || confirmar.isPending} onClick={() => confirmar.mutate()}>
            {confirmar.isPending ? 'Confirmando…' : 'Confirmar'}
          </button>
          {falta && <p role="alert" className="basis-full text-xs text-[var(--color-danger)]">{falta}</p>}
        </div>
      )}
    </div>
  )
}

/** Ficha de la fila elegida. Lo que se escribe se ve en la hoja al instante; descripción, estante y
 * fila de lo que ya existe se guardan al salir del campo (o con Enter). */
function Ficha({ f, puede, onPrevisualizar, onGuardar, onQuitar }: {
  f: Fila; puede: boolean; onPrevisualizar: (c: Campo, v: string) => void; onGuardar: (c: Campo, v: string) => void; onQuitar: () => void
}) {
  const [borrador, setBorrador] = useState<{ campo: Campo; valor: string; original: string } | null>(null)
  const campo = (c: Campo) => ({
    value: borrador?.campo === c ? borrador.valor : f[c],
    disabled: !puede,
    onFocus: () => setBorrador({ campo: c, valor: f[c], original: f[c] }),
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
      setBorrador((b) => b && { ...b, valor: e.target.value })
      onPrevisualizar(c, e.target.value)
    },
    onBlur: () => {
      if (borrador?.campo === c && borrador.valor !== borrador.original) onGuardar(c, borrador.valor)
      setBorrador(null)
    },
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => { if (e.key === 'Enter') e.currentTarget.blur() },
  })
  const r = f.rep
  const nota = f.nuevo
    ? f.nuevo.sinSku ? 'Producto nuevo sin SKU: el código se asigna al confirmar.' : 'Producto nuevo: si dejas la descripción vacía, sale del ZK al confirmar.'
    : r && f.cantidad !== String(r.saldo) ? `En el kardex hay ${r.saldo}; al confirmar quedan ${f.cantidad}.`
      : r ? `En el kardex: ${r.saldo} ${r.unidad}${r.reservado ? ` (${r.reservado} reservado)` : ''}.` : ''
  return (
    <div className="flex min-w-0 flex-[2_1_30rem] flex-wrap items-start gap-3">
      <FotoRepuesto foto_sku={r?.foto_sku ?? null} foto_modelo={r?.foto_modelo ?? null} tam={96} />
      <div className="grid min-w-0 flex-[1_1_18rem] grid-cols-4 gap-2">
        <div className="col-span-4 flex flex-wrap items-center gap-2">
          {f.nuevo && !f.nuevo.sinSku ? (
            <label className="flex items-center gap-2 text-xs">SKU
              <input className="input-field w-32 text-base" inputMode="numeric" {...campo('codigo')} />
            </label>
          ) : (
            <b className="text-lg">{f.nuevo ? 'Código por asignar' : f.codigo}</b>
          )}
          <span className="text-xs text-[var(--color-text-muted)]">{f.nuevo ? 'nuevo' : r?.sku ? 'con SKU' : 'sin SKU'}</span>
          {r && <Link to={`/almacen/kardex/${encodeURIComponent(r.codigo)}`} className="ml-auto text-xs underline-offset-2 hover:underline">Ver kardex →</Link>}
          {f.nuevo && puede && <button type="button" className="btn-secondary ml-auto px-2 text-xs" onClick={onQuitar}>Quitar este nuevo</button>}
        </div>
        <label className="col-span-4 flex flex-col gap-1 text-xs">Descripción
          <input className="input-field text-base uppercase" {...campo('descripcion')} />
        </label>
        <label className="flex flex-col gap-1 text-xs">Estante
          <input className="input-field text-base uppercase" {...campo('estante')} />
        </label>
        <label className="flex flex-col gap-1 text-xs">Fila
          <input className="input-field text-base" {...campo('fila')} />
        </label>
        <label className="col-span-2 flex flex-col gap-1 text-xs">Cantidad (lo contado)
          <input className="input-field text-right text-base font-semibold" inputMode="numeric" {...campo('cantidad')} />
        </label>
        <p className="col-span-4 text-xs text-[var(--color-text-muted)]">{nota}</p>
      </div>
    </div>
  )
}
