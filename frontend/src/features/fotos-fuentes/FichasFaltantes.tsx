// Control Packing UL: los productos de un packing sin ficha técnica y en qué quedó cada uno (2026-12-19).
import { Link } from 'react-router-dom'
import type { FichaFaltante, PackingControl } from '../../api/fotosFuentes'
import { StatusBadge, type BadgeTone } from '../../components/common/StatusBadge'

const ESTADO: Record<FichaFaltante['estado'], { label: string; tone: BadgeTone }> = {
  FALTA: { label: 'Sin empezar', tone: 'neutral' },
  LISTO_PARA_ENVIAR: { label: 'Falta enviarla a la IA', tone: 'warning' },
  EN_IA: { label: 'En la IA', tone: 'info' },
  DECIDE: { label: 'Espera tu decisión', tone: 'warning' },
  LISTA: { label: 'Generada, falta guardarla', tone: 'success' },
  ERROR: { label: 'Con error', tone: 'danger' },
}
const FICHAS = '/administracion/fichas-togroup'

function Grupo({ titulo, modelos, enlace, nota }: { titulo: string; modelos: FichaFaltante[]; enlace?: string; nota?: string }) {
  if (modelos.length === 0) return null
  return (
    <div className="min-w-0 flex-1 basis-72">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-sm font-semibold">{titulo} · {modelos.length}</h3>
        {enlace ? <Link to={enlace} className="btn-secondary inline-flex items-center py-1">Generar</Link>
          : <span className="text-xs text-[var(--color-text-muted)]">{nota}</span>}
      </div>
      <ul className="mt-1 divide-y divide-[var(--color-border)]">
        {modelos.map((m) => (
          <li key={m.modelo} className="flex flex-wrap items-center gap-x-2 py-1">
            <span className="mr-auto font-medium">
              {m.modelo}
              {m.otra_marca && m.marca && <span className="ml-1 text-xs font-normal text-[var(--color-text-muted)]">{m.marca}</span>}
              {m.motivo === 'SIN_ESPECIFICACIONES' && <span className="ml-1 text-xs font-normal text-[var(--color-text-muted)]">sin especificaciones</span>}
            </span>
            {m.batch_id && !m.otra_marca
              ? <Link to={`${FICHAS}?batch=${m.batch_id}`} title="Abrir su lote"><StatusBadge {...ESTADO[m.estado]} /></Link>
              : <StatusBadge {...ESTADO[m.estado]} />}
          </li>
        ))}
      </ul>
    </div>
  )
}

export function FichasFaltantes({ packing: p }: { packing: PackingControl }) {
  const faltan = p.fichas?.faltan ?? []
  // «Otras marcas» solo muestra los packings que Calidad terminó: sus fichas salen de esas fotos.
  const revisado = p.estado === 'Revisado CC'
  return (
    <div className="flex flex-wrap gap-x-8 gap-y-3">
      <Grupo titulo="TOTAL y JADEVER" modelos={faltan.filter((m) => !m.otra_marca)} enlace={`${FICHAS}?packing=${p.packing_id}`} />
      <Grupo titulo="Otras marcas" modelos={faltan.filter((m) => m.otra_marca)}
        enlace={revisado ? `${FICHAS}?otras=${p.packing_id}` : undefined} nota="Cuando Calidad termine de revisarlo" />
    </div>
  )
}
