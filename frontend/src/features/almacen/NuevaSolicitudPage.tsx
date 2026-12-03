// Nueva solicitud de repuestos: lo agregado en Consulta + área, motivo y
// referencia (TK / OT / PR o nota). Todo lo tipeado se recuerda hasta enviarlo.
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { RefTipo } from '../../api/almacen'
import { EmptyState, ErrorBanner, LoadingBlock, describeApiError } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ReferenciaGarantias } from './ReferenciaGarantias'
import { CLAVE_CARRITO, type ItemCarrito, usePersistente } from './comun'
import { ListaViva } from '../../components/common/ListaViva'

interface Borrador {
  area: string
  motivo: string
  ref_tipo: RefTipo | ''
  ref_numero: string
  nota: string
  mensaje: string
}

const VACIO: Borrador = { area: '', motivo: '', ref_tipo: '', ref_numero: '', nota: '', mensaje: '' }
const REF_TEXTO: Record<RefTipo, string> = { TK: 'Ticket (TK)', OT: 'Orden de Trabajo (OT)', PR: 'Proforma (PR)', NOTA: 'No tengo TK ni OT: nota' }

export function NuevaSolicitudPage() {
  useDocumentTitle('Nueva solicitud de repuestos')
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [carrito, setCarrito] = usePersistente<ItemCarrito[]>(CLAVE_CARRITO, [])
  const [b, setB] = usePersistente<Borrador>('almacen.borrador-solicitud', VACIO)
  const [error, setError] = useState('')
  const catalogos = useQuery({ queryKey: ['almacen', 'catalogos'], queryFn: ({ signal }) => api.obtenerCatalogos(signal) })

  const enviar = useMutation({
    meta: { visto: true },
    mutationFn: () => api.crearSolicitud({
      area: b.area, motivo: b.motivo, ref_tipo: b.ref_tipo as RefTipo, ref_numero: b.ref_numero || undefined,
      nota: b.nota || undefined, mensaje: b.mensaje || undefined,
      lineas: carrito.map((i) => ({ codigo: i.codigo, cantidad: i.cantidad })),
    }),
    onSuccess: ({ solicitud }) => {
      setCarrito([])
      setB(VACIO)
      void qc.invalidateQueries({ queryKey: ['almacen'] })
      navigate(`/almacen/solicitudes/${solicitud.id}`)
    },
    onError: (e) => setError(describeApiError(e)),
  })

  if (catalogos.isPending) return <div className="page-shell"><LoadingBlock /></div>
  if (catalogos.isError) return <div className="page-shell"><ErrorBanner error={catalogos.error} onRetry={() => void catalogos.refetch()} /></div>
  const cat = catalogos.data
  const tipos = b.area ? cat.referencias_por_area[b.area] ?? [] : []
  const cambiar = (campo: keyof Borrador, valor: string) =>
    setB((prev) => ({ ...prev, [campo]: valor, ...(campo === 'area' ? { ref_tipo: '' } : {}) }))
  const listo = carrito.length > 0 && b.area && b.motivo && b.ref_tipo && (b.ref_tipo === 'NOTA' ? b.nota.trim().length >= 5 : b.ref_numero.trim())

  return (
    <div className="page-shell flex max-w-3xl flex-col gap-4">
      <h1 className="page-title">Nueva solicitud de repuestos</h1>
      {carrito.length === 0 ? (
        <EmptyState title="Tu pedido está vacío" description="Agrega repuestos desde Consulta con el botón «+ Pedir»." />
      ) : (
        <ListaViva className="flex flex-col gap-2">
          {carrito.map((i) => (
            <li key={i.codigo} className="card-surface flex flex-wrap items-center gap-2 p-3">
              <span className="min-w-0 flex-1 text-sm"><b>{i.codigo}</b> · {i.descripcion}</span>
              <label className="flex items-center gap-1 text-xs">Cantidad
                <input type="number" min={1} inputMode="numeric" className="input-field w-20 text-base" value={i.cantidad}
                  onChange={(e) => setCarrito((prev) => prev.map((x) => x.codigo === i.codigo ? { ...x, cantidad: Math.max(1, Number(e.target.value) || 1) } : x))} />
              </label>
              <button type="button" className="btn-secondary px-2 text-xs" aria-label={`Quitar ${i.codigo}`}
                onClick={() => setCarrito((prev) => prev.filter((x) => x.codigo !== i.codigo))}>Quitar</button>
            </li>
          ))}
        </ListaViva>
      )}
      <Link to="/almacen" className="text-sm underline">+ Agregar más repuestos</Link>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm">Tu área
          <select className="input-field text-base" value={b.area} onChange={(e) => cambiar('area', e.target.value)}>
            <option value="">Elige…</option>
            {Object.keys(cat.referencias_por_area).map((a) => <option key={a} value={a}>{a.toLowerCase()}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">Para qué (motivo)
          <select className="input-field text-base" value={b.motivo} onChange={(e) => cambiar('motivo', e.target.value)}>
            <option value="">Elige…</option>
            {cat.motivos_salida.map((m) => <option key={m} value={m}>{m.toLowerCase()}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">Referencia
          <select className="input-field text-base" value={b.ref_tipo} disabled={!b.area} onChange={(e) => cambiar('ref_tipo', e.target.value)}>
            <option value="">{b.area ? 'Elige…' : 'Primero elige tu área'}</option>
            {tipos.map((t) => <option key={t} value={t}>{REF_TEXTO[t]}</option>)}
          </select>
        </label>
        {b.ref_tipo && b.ref_tipo !== 'NOTA' && (
          <label className="flex flex-col gap-1 text-sm">Número de {b.ref_tipo}
            <input className="input-field text-base" inputMode="numeric" placeholder="6123" value={b.ref_numero}
              onChange={(e) => cambiar('ref_numero', e.target.value)} />
          </label>
        )}
      </div>
      <ReferenciaGarantias tipo={b.ref_tipo} numero={b.ref_numero} />
      {b.ref_tipo && (
        <label className="flex flex-col gap-1 text-sm">{b.ref_tipo === 'NOTA' ? 'Nota: para qué es el repuesto (obligatoria)' : 'Nota (opcional)'}
          <textarea className="input-field text-base" rows={2} value={b.nota} onChange={(e) => cambiar('nota', e.target.value)} />
        </label>
      )}
      <label className="flex flex-col gap-1 text-sm">Mensaje para el almacén (opcional)
        <textarea className="input-field text-base" rows={2} placeholder="Ej.: paso a recogerlo a las 3 pm" value={b.mensaje}
          onChange={(e) => cambiar('mensaje', e.target.value)} />
      </label>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
      <button type="button" className="btn-primary self-start" disabled={!listo || enviar.isPending}
        onClick={() => { setError(''); enviar.mutate() }}>
        {enviar.isPending ? 'Enviando…' : 'Enviar al almacén'}
      </button>
    </div>
  )
}
