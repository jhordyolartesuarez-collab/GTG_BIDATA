// Quién puso, cambió o quitó la observación de este modelo en este packing (2026-12-12). Se pide recién al abrirlo.
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { CambioObservacion, CapturaParams } from '../../api/fotosFuentes'
import { ApiClientError } from '../../api/client'
import { describeApiError } from '../../components/feedback/StateViews'

const ACCION: Record<CambioObservacion['accion'], string> = {
  PUSO: 'puso', CAMBIO: 'cambió a', CONFIRMO: 'también puso', QUITO: 'quitó',
}

function texto({ datos }: CambioObservacion): string {
  if (datos.veredicto === 'CONFORME') return 'Sin observaciones'
  const motivos = (datos.chips ?? []).map((c) => (datos.detalles?.[c] ? `${c}: ${datos.detalles[c]}` : c))
  return [...motivos, datos.texto].filter(Boolean).join(' · ') || 'Observación'
}

function cuando(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('es', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

const CLAVE_HISTORIAL = 'fotos-fuentes-historial-observaciones' // la invalida HojaRevision al guardar

export function HistorialObservaciones({ params, modelo }: { params: CapturaParams; modelo: string }) {
  const [abierto, setAbierto] = useState(false)
  const query = useQuery({
    queryKey: [CLAVE_HISTORIAL, params, modelo],
    queryFn: ({ signal }) => api.historialObservaciones(params, modelo, signal),
    enabled: abierto, staleTime: 0, retry: false,
  })
  return (
    <details className="visor-no-imprimir text-sm" onToggle={(e) => setAbierto(e.currentTarget.open)}>
      <summary className="cursor-pointer py-1 text-xs text-[var(--color-text-muted)]">🕘 Historial de observaciones</summary>
      {query.isLoading && <p className="text-xs">Cargando…</p>}
      {query.isError && (
        <p className="text-xs text-[var(--color-danger)]">
          {query.error instanceof ApiClientError && [404, 405, 422].includes(query.error.status)
            ? 'Estará listo cuando el servidor se reinicie con la versión nueva.' : describeApiError(query.error)}
        </p>
      )}
      {query.data?.length === 0 && <p className="text-xs">Nadie ha puesto ni quitado nada todavía.</p>}
      {query.data && query.data.length > 0 && (
        <ul className="space-y-1">
          {query.data.map((c, i) => (
            <li key={`${c.fecha}-${i}`} className={c.accion === 'QUITO' ? 'text-[var(--color-danger)]' : undefined}>
              <span className="text-xs text-[var(--color-text-muted)]">{cuando(c.fecha)} </span>
              <strong>{c.usuario || 'Alguien'}</strong> {ACCION[c.accion]}: {texto(c)}
            </li>
          ))}
        </ul>
      )}
    </details>
  )
}
