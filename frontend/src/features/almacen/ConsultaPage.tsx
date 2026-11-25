// Consulta del almacén de repuestos: buscar por código, SKU, modelo, familia (del ZK) o
// descripción, ver lo disponible y armar el pedido como un carrito: la cantidad se
// elige en la misma tarjeta. Todos los roles.
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Repuesto } from '../../api/almacen'
import { StatusBadge } from '../../components/common/StatusBadge'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { normalizar } from '../fotos-fuentes/busquedaCatalogo'
import { CLAVE_CARRITO, type ItemCarrito, ubicacion, usePersistente } from './comun'
import { BarraStock, Cantidad, FotoRepuesto } from './Piezas'

const POR_PAGINA = 60

// Sin tildes ni mayúsculas, y "zj5132s" encuentra "ZJ5132-S" (se compara también sin guiones ni espacios).
const compactar = (t: string) => t.replace(/[^a-z0-9]/g, '')

function textoBuscable(r: Repuesto): string {
  return normalizar([r.codigo, r.sku, r.modelo, r.descripcion, r.familia, r.subfamilia, r.marca].filter(Boolean).join(' '))
}

function coincide(texto: string, palabras: string[]): boolean {
  const compacto = compactar(texto)
  return palabras.every((p) => texto.includes(p) || (compactar(p) !== '' && compacto.includes(compactar(p))))
}

export function ConsultaPage() {
  useDocumentTitle('Almacén de repuestos')
  const [buscar, setBuscar] = useState('')
  const [soloConStock, setSoloConStock] = useState(true)
  const [limite, setLimite] = useState(POR_PAGINA)
  const [carrito, setCarrito] = usePersistente<ItemCarrito[]>(CLAVE_CARRITO, [])
  const query = useQuery({ queryKey: ['almacen', 'repuestos'], queryFn: ({ signal }) => api.listarRepuestos(signal) })

  const indice = useMemo(() => (query.data?.repuestos ?? []).map((r) => ({ r, texto: textoBuscable(r) })), [query.data])
  const filtrados = useMemo(() => {
    const palabras = normalizar(buscar).split(/\s+/).filter(Boolean)
    return indice
      .filter(({ r, texto }) => r.activo && (!soloConStock || r.disponible > 0) && coincide(texto, palabras))
      .map(({ r }) => r)
  }, [indice, buscar, soloConStock])

  const excel = useMutation({ mutationFn: () => api.descargarExcelRepuestos(filtrados.map((r) => r.codigo)) })
  const enCarrito = new Map(carrito.map((i) => [i.codigo, i.cantidad]))
  const unidades = carrito.reduce((n, i) => n + i.cantidad, 0)
  // 0 lo quita; nunca más de lo disponible (el servidor lo vuelve a comprobar al enviar).
  const cambiar = (r: Repuesto, cantidad: number) =>
    setCarrito((prev) => {
      const resto = prev.filter((i) => i.codigo !== r.codigo)
      if (cantidad <= 0) return resto
      const item = { codigo: r.codigo, descripcion: r.descripcion, cantidad: Math.min(cantidad, r.disponible) }
      return prev.some((i) => i.codigo === r.codigo) ? prev.map((i) => (i.codigo === r.codigo ? item : i)) : [...prev, item]
    })

  return (
    <div className="page-shell flex flex-col gap-3">
      <h1 className="page-title">Almacén de repuestos</h1>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-xs">Buscar
          <input type="search" autoFocus className="input-field text-base" placeholder="Código, SKU, modelo, familia o descripción…"
            value={buscar} onChange={(e) => { setBuscar(e.target.value); setLimite(POR_PAGINA) }} />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={soloConStock} onChange={(e) => setSoloConStock(e.target.checked)} />
          Solo con disponible
        </label>
      </div>

      {query.isPending ? (
        <LoadingBlock label="Cargando repuestos…" />
      ) : query.isError ? (
        <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
      ) : filtrados.length === 0 ? (
        <EmptyState title="Sin resultados" description="Prueba con otra palabra o quita «Solo con disponible»." />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs text-[var(--color-text-muted)]">{filtrados.length} repuesto(s)</p>
            <button type="button" className="btn-secondary ml-auto px-2 text-xs" disabled={excel.isPending} onClick={() => excel.mutate()}>
              {excel.isPending ? 'Preparando Excel…' : 'Exportar a Excel'}
            </button>
          </div>
          {excel.isError && <ErrorBanner error={excel.error} />}
          <ul className="grid grid-cols-1 gap-2 lg:grid-cols-2">
            {filtrados.slice(0, limite).map((r) => {
              const pedido = enCarrito.get(r.codigo)
              return (
                <li key={r.codigo} className={`card-surface interactive-card flex flex-col gap-2 p-3 ${pedido ? 'card-surface--selected' : ''}`}>
                  <div className="flex gap-3">
                    <FotoRepuesto foto_sku={r.foto_sku} foto_modelo={r.foto_modelo} />
                    <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link to={`/almacen/kardex/${encodeURIComponent(r.codigo)}`} className="font-semibold underline-offset-2 hover:underline">
                          {r.codigo}
                        </Link>
                        {!r.sku && <StatusBadge label="sin SKU" tone="neutral" />}
                        {r.estado_zk && r.estado_zk !== 'VIGENTE' && <StatusBadge label={r.estado_zk.toLowerCase()} tone="warning" />}
                        <span className="ml-auto">
                          <StatusBadge label={r.disponible > 0 ? `${r.disponible} ${r.unidad}` : 'Agotado'} tone={r.disponible > 0 ? 'success' : 'danger'} />
                        </span>
                      </div>
                      <p className="text-sm">{r.descripcion}</p>
                      {(r.subfamilia || r.familia) && (
                        <p className="text-xs text-[var(--color-text-muted)]">{[r.subfamilia || r.familia, r.marca].filter(Boolean).join(' · ')}</p>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-3 text-xs text-[var(--color-text-muted)]">
                    <span className="whitespace-nowrap">Ubic. {ubicacion(r)}{r.modelo && ` · ${r.modelo}`}</span>
                    <BarraStock saldo={r.saldo} reservado={r.reservado} />
                    {pedido ? (
                      <Cantidad valor={pedido} max={r.disponible} nombre={r.codigo} onCambio={(n) => cambiar(r, n)} />
                    ) : (
                      <button type="button" className="btn-secondary px-3 text-sm" disabled={r.disponible <= 0} onClick={() => cambiar(r, 1)}>
                        + Pedir
                      </button>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
          {filtrados.length > limite && (
            <button type="button" className="btn-secondary self-center text-sm" onClick={() => setLimite((n) => n + POR_PAGINA)}>
              Mostrar más ({filtrados.length - limite} restantes)
            </button>
          )}
        </>
      )}
      {carrito.length > 0 && (
        <div className="card-surface dropdown-enter sticky bottom-3 z-10 flex flex-wrap items-center gap-2 p-3">
          <span className="text-sm">
            Tu pedido: <b key={unidades} className="alm-rebote">{carrito.length} repuesto{carrito.length === 1 ? '' : 's'}</b>
            <span className="text-[var(--color-text-muted)]"> · {unidades} unidad{unidades === 1 ? '' : 'es'}</span>
          </span>
          <Link to="/almacen/solicitudes/nueva" className="btn-primary ml-auto text-sm">Revisar y enviar →</Link>
        </div>
      )}
    </div>
  )
}
