// El estado de una OT tal como lo tiene Garantías (2026-12-04; docs/OT_GARANTIAS.md): nombre y color. La barra de
// pasos está en PasosOT.tsx. Lo usan el control de OT y la hoja del modelo.
import type { BadgeTone } from '../../components/common/StatusBadge'
import type { EstadoGarantias, PedidoOT } from '../../api/otPacking'

export const PASOS: EstadoGarantias[] = ['Abierto', 'Proceso', 'Terminado', 'Cerrado']
export const NOMBRE: Record<EstadoGarantias, string> = {
  Abierto: 'Abierto', Proceso: 'En proceso', Terminado: 'Terminado', Cerrado: 'Cerrado', Anulado: 'Anulado',
}
const TONO: Record<EstadoGarantias, BadgeTone> = {
  Abierto: 'info', Proceso: 'warning', Terminado: 'success', Cerrado: 'neutral', Anulado: 'neutral',
}
export const COLOR: Record<BadgeTone, string> = {
  info: 'var(--color-info)', warning: 'var(--color-warning)', success: 'var(--color-success)',
  neutral: 'var(--color-neutral)', danger: 'var(--color-danger)', calculated: 'var(--color-calculated)',
}

export const numeroOT = (ot: string | null) => `OT${Number(ot)}`

/** Su estado en Garantías; null si todavía no existe allá o no se leyó (servidor anterior, OT recién creada). */
export const estadoDe = (p: PedidoOT): EstadoGarantias | null =>
  p.estado === 'ANULADA' ? 'Anulado' : p.estado === 'CREADA' ? p.estado_garantias ?? null : null

/** Lo que dice la insignia: el estado de Garantías si la OT existe allá; si no, cómo quedó el pedido en GTG. */
export function etiqueta(p: PedidoOT): { texto: string; tono: BadgeTone } {
  const e = estadoDe(p)
  if (e) return { texto: NOMBRE[e], tono: TONO[e] }
  if (p.estado === 'ENVIANDO') return { texto: 'Enviando', tono: 'info' }
  if (p.estado === 'FALLIDA') return { texto: 'No se creó', tono: 'neutral' }
  if (p.estado === 'INCIERTA') return { texto: 'Revisar en Garantías', tono: 'warning' }
  return { texto: 'Creada', tono: 'success' }
}

export const fechaCorta = (iso: string) => new Date(iso).toLocaleDateString('es', { day: '2-digit', month: '2-digit' })
/** Cuándo vio GTG cada estado por primera vez. */
export const vistoEn = (p: PedidoOT, e: EstadoGarantias) => p.historial?.find((h) => h.estado === e)?.visto_at
