// La OT o el TK de una solicitud del almacén o de un caso, tal como está en el sistema de Garantías (solo lectura,
// docs/ALMACEN_REPUESTOS.md). Apagado o caído: no se muestra nada y la solicitud sigue igual.
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import { StatusBadge } from '../../components/common/StatusBadge'
import { useDebouncedValue } from '../../utils/useDebouncedValue'
import { FotoRepuesto } from './Piezas'

export function ReferenciaGarantias({ tipo, numero }: { tipo: string | null; numero: string | null }) {
  const digitos = useDebouncedValue((numero ?? '').replace(/\D/g, ''), 500)
  const activo = (tipo === 'TK' || tipo === 'OT') && digitos.length >= 3
  const q = useQuery({
    queryKey: ['almacen', 'garantias', tipo, digitos],
    queryFn: ({ signal }) => api.consultarGarantias(tipo as 'TK' | 'OT', digitos, signal),
    enabled: activo,
    staleTime: 60_000,
    retry: false,
  })
  if (!activo || !q.data?.disponible) return null
  const r = q.data.referencia
  if (!r) {
    return <p role="status" className="text-xs text-[var(--color-warning)]">No encontramos el {tipo} {digitos} en Garantías. Revisa el número.</p>
  }
  const ligada = r.ticket || r.ot
  const solucion = [r.tipo_solucion, r.solucion].filter(Boolean).join(' · ')
  return (
    <section className="card-surface section-enter flex gap-3 p-3 text-sm" aria-label={`${r.numero} en Garantías`}>
      {r.sku && <FotoRepuesto foto_sku={r.sku} foto_modelo={null} tam={72} alt={`Producto ${r.sku} ${r.producto}`.trim()} />}
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--color-text-muted)]">
          <b className="text-[var(--color-text)]">{r.numero}</b>
          {r.estado && <StatusBadge label={r.estado} tone="info" />}
          {r.tecnico && <span>técnico {r.tecnico}</span>}
          {ligada && <span>· {ligada}</span>}
        </div>
        <p><b>{r.sku}</b> {r.producto}{r.marca && <span className="text-[var(--color-text-muted)]"> · {r.marca}</span>}</p>
        {r.problema && <p className="text-xs"><span className="text-[var(--color-text-muted)]">Problema:</span> {r.problema}</p>}
        {solucion && <p className="text-xs"><span className="text-[var(--color-text-muted)]">Solución:</span> {solucion}</p>}
        {!!r.repuestos?.length && (
          <ul className="text-xs">
            {r.repuestos.map((x) => <li key={x.codigo}>{x.cantidad} × {x.descripcion}</li>)}
          </ul>
        )}
      </div>
    </section>
  )
}
