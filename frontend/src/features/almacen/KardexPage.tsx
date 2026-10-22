// Kardex de un repuesto: su ficha, saldo y todos sus movimientos con el saldo
// después de cada uno. El encargado edita ubicación, descripción, unidad o lo
// da de baja (queda auditado).
import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Repuesto } from '../../api/almacen'
import { StatusBadge } from '../../components/common/StatusBadge'
import { ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { TablaMovimientos } from './TablaMovimientos'
import { ubicacion } from './comun'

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
      <header className="flex flex-wrap items-center gap-2">
        <h1 className="page-title">Kardex {r.codigo}</h1>
        {!r.activo && <StatusBadge label="dado de baja" tone="danger" />}
        {esAlmacen && !editando && <button type="button" className="btn-secondary ml-auto text-sm" onClick={() => setEditando(true)}>Editar ficha</button>}
      </header>
      <p className="text-sm">{r.descripcion}</p>
      <div className="flex flex-wrap gap-2 text-sm">
        <StatusBadge label={`Saldo ${r.saldo} ${r.unidad}`} tone="info" />
        <StatusBadge label={`Disponible ${r.disponible}`} tone={r.disponible > 0 ? 'success' : 'danger'} />
        {r.reservado > 0 && <StatusBadge label={`Reservado ${r.reservado}`} tone="warning" />}
        <span className="text-[var(--color-text-muted)]">
          {r.sku ? `SKU ${r.sku}` : 'sin SKU'}{r.modelo && ` · modelo ${r.modelo}`}{r.estado_zk && ` · ${r.estado_zk.toLowerCase()} en ZK`} · ubicación {ubicacion(r)}
        </span>
      </div>
      {editando && catalogos.data && <EditarFicha r={r} unidades={catalogos.data.unidades} onListo={() => setEditando(false)} />}
      <TablaMovimientos movimientos={movimientos} esAlmacen={esAlmacen} />
    </div>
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
