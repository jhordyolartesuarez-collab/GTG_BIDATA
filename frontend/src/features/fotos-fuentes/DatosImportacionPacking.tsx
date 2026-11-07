// Excel DESCARGA CONTENEDORES (2026-11-03): los contenedores del packing según importaciones
// (hoja del año) y los modelos con fotos que ya no figuran en su hoja GNRL. Solo lectura.
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import { Skeleton } from '../../components/feedback/StateViews'

const n = (v: number | null) => (v == null ? '—' : v.toLocaleString('es', { maximumFractionDigits: 1 }))

export function DatosImportacionPacking({ prefijo, numero }: { prefijo: string; numero: number }) {
  const datos = useQuery({
    queryKey: ['importacion-packing', prefijo, numero],
    queryFn: () => api.importacionPacking(prefijo, numero),
    staleTime: 5 * 60_000,
  })
  if (datos.isLoading) return <div role="status"><span className="sr-only">Cargando datos de importaciones…</span><Skeleton className="h-10 w-full" /></div>
  if (!datos.data) return null
  const { contenedores, fuera_del_excel: fuera, cambios } = datos.data
  if (contenedores.length === 0 && fuera.length === 0 && !cambios) return null
  return (
    <details className="card-surface p-3">
      <summary className="cursor-pointer text-sm font-semibold">
        Datos de importaciones{contenedores.length ? ` · ${contenedores.length} factura(s)` : ''}
        {fuera.length > 0 && <span className="ml-2 text-[var(--color-warning)]">· {fuera.length} modelo(s) fuera del Excel</span>}
        {cambios && <span className="ml-2 text-[var(--color-info)]">· cambió en la última importación</span>}
      </summary>
      {cambios && <p className="mt-2 text-sm">Última importación: {api.textoCambios(cambios)}</p>}
      {contenedores.length > 0 && (
        <div className="table-shell mt-2 overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead>
              <tr className="text-left text-[var(--color-text-muted)]">
                {['Proveedor', 'Cont.', 'Llegada Callao', 'Disponible', 'Vence', 'Descarga', 'DUA', 'Factura', 'Cajas', 'Kilos'].map((h) => (
                  <th key={h} scope="col" className="px-2 py-1">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {contenedores.map((c, i) => (
                <tr key={i} className="border-t border-[var(--color-border)] tabular-nums">
                  <td className="px-2 py-1">{[c.emp, c.proveedor].filter(Boolean).join(' · ') || '—'}</td>
                  <td className="px-2 py-1">{c.contenedores != null ? `${n(c.contenedores)} × ${n(c.tipo_contenedor)}'` : '—'}</td>
                  <td className="px-2 py-1">{c.llegada_callao ?? '—'}</td>
                  <td className="px-2 py-1">{c.fecha_disponible ?? '—'}</td>
                  <td className="px-2 py-1">{c.vencimiento ?? '—'}</td>
                  <td className="px-2 py-1">{c.fecha_descarga ?? '—'}</td>
                  <td className="px-2 py-1">{c.dua ?? '—'}</td>
                  <td className="px-2 py-1">{c.factura ?? '—'}</td>
                  <td className="px-2 py-1">{n(c.cajas)}</td>
                  <td className="px-2 py-1">{n(c.kilos)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-[var(--color-text-muted)]">
        Fechas referenciales: las lleva importaciones.
        <button type="button" className="btn-secondary py-1" onClick={() => void api.descargarGnrlCorregido(`${prefijo.toUpperCase().startsWith('P') ? prefijo.toUpperCase() : `P${prefijo}`}-${numero}`)}>
          GNRL corregido de este packing
        </button>
      </p>
      {fuera.length > 0 && (
        <p className="mt-2 text-sm text-[var(--color-warning)]">
          Con fotos pero ya no están en el Excel de importaciones: {fuera.join(', ')}
        </p>
      )}
    </details>
  )
}
