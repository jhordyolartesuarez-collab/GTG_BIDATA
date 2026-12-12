// Historial de llegadas (2026-11-07): "¿cómo llegó este modelo?". Por modelo, SKU o descripción,
// cada packing en que se fotografió -- lo más reciente primero -- con la MISMA tarjeta del visor
// (Referencia / Llegó / veredicto) y debajo su detalle: quién revisó, observaciones, cajas,
// medidas, evidencias y caso. Solo lee.
import { useEffect, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { LlegadaHistorial } from '../../api/fotosFuentes'
import { ListaViva } from '../../components/common/ListaViva'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { VisorImagen, type ItemVisor } from '../../components/images/VisorImagen'
import { TarjetaComparacion } from './CatalogoPackingGrid'
import { fechaHora } from '../../utils/textos'
import { useDebouncedValue } from '../../utils/useDebouncedValue'

export function HistorialLlegadas({ q, onBuscar, onAbrir }: {
  /** Lo buscado (vive en la URL: "Volver" deja los resultados como estaban). */
  q: string
  onBuscar: (q: string) => void
  /** Abre la captura de ese modelo en ese packing. */
  onAbrir: (prefijo: string, numero: number, modelo: string) => void
}) {
  const [texto, setTexto] = useState(q)
  // Busca sola al dejar de escribir (2026-12-12); Enter no espera.
  const escrito = useDebouncedValue(texto.trim(), 400)
  useEffect(() => {
    if (escrito.length >= 2 && escrito !== q) onBuscar(escrito)
    // Solo lo escrito dispara: si `q` cambia por la URL no se vuelve a buscar lo anterior.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [escrito])
  const [visor, setVisor] = useState<{ items: ItemVisor[]; inicio: number } | null>(null)
  const historial = useQuery({
    queryKey: ['fotos-fuentes-historial', q],
    queryFn: () => api.historialLlegadas(q),
    enabled: q.trim().length >= 2,
    staleTime: 30_000,
    placeholderData: keepPreviousData, // lo anterior queda a la vista mientras llega lo nuevo
  })
  const resultados = historial.data?.resultados ?? []
  // Agrupado por modelo, en el orden que da el servidor (lo más reciente primero dentro de cada uno).
  const grupos = resultados.reduce<{ modelo: string; llegadas: LlegadaHistorial[] }[]>((acc, r) => {
    const ultimo = acc[acc.length - 1]
    if (ultimo?.modelo === r.tarjeta.modelo) ultimo.llegadas.push(r)
    else acc.push({ modelo: r.tarjeta.modelo, llegadas: [r] })
    return acc
  }, [])

  return (
    <div className="flex flex-col gap-3">
      <form
        className="card-surface flex flex-col gap-2 p-3"
        onSubmit={(e) => { e.preventDefault(); if (texto.trim().length >= 2) onBuscar(texto.trim()) }}
      >
        <label htmlFor="historial-q" className="text-sm text-[var(--color-text-muted)]">
          Modelo, SKU o descripción: muestra cada packing en que llegó, con sus fotos y su revisión.
        </label>
        <input
          id="historial-q" type="search" value={texto} onChange={(e) => setTexto(e.target.value)} autoFocus
          placeholder="Ej.: TSLI18513, 26100 o sierra circular" className="input-field w-full text-base"
        />
      </form>

      {historial.isFetching && (!historial.data || historial.isPlaceholderData) && <LoadingBlock label="Buscando en los packings…" />}
      {historial.error && <ErrorBanner error={historial.error} onRetry={() => historial.refetch()} />}
      {historial.data && resultados.length === 0 && (
        <EmptyState
          title={`Sin llegadas para "${historial.data.q}"`}
          description="Ningún packing tiene fotos de un modelo con ese modelo, SKU o descripción."
        />
      )}
      {historial.data?.recortado && (
        <p className="text-sm text-[var(--color-warning)]">
          Muchos modelos coinciden ({historial.data.modelos}); se muestran los primeros. Escribe algo más preciso.
        </p>
      )}

      {grupos.map(({ modelo, llegadas }) => (
        <section key={modelo} className="flex flex-col gap-2" aria-label={`Llegadas de ${modelo}`}>
          <h2 className="text-base font-semibold">
            {modelo}
            <span className="ml-2 text-sm font-normal text-[var(--color-text-muted)]">
              {llegadas.length} llegada{llegadas.length === 1 ? '' : 's'}
              {llegadas[0].tarjeta.sku && ` · SKU ${llegadas[0].tarjeta.sku}`}
            </span>
          </h2>
          <ListaViva como="div" className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {llegadas.map((r) => (
              <div key={r.packing_id} className="flex flex-col gap-1">
                <p className="text-sm font-semibold">
                  Packing {r.packing_id}
                  {r.creada_at && <span className="ml-2 font-normal text-[var(--color-text-muted)]">{fechaHora(r.creada_at)}</span>}
                </p>
                <TarjetaComparacion
                  t={r.tarjeta} prefijo={r.prefijo} numero={String(r.numero)} mostrarBadgeNew={false}
                  onAbrir={(m) => onAbrir(r.prefijo, r.numero, m)}
                  onVerGrande={(items, inicio) => setVisor({ items, inicio })}
                />
                <DetalleLlegada r={r} />
              </div>
            ))}
          </ListaViva>
        </section>
      ))}

      {visor && <VisorImagen items={visor.items} inicio={visor.inicio} onCerrar={() => setVisor(null)} />}
    </div>
  )
}

/** Lo que la tarjeta no alcanza a mostrar: revisión, detalle de la observación, cajas, medidas,
 * evidencias y caso. */
function DetalleLlegada({ r }: { r: LlegadaHistorial }) {
  const o = r.tarjeta.observaciones
  const m = r.tarjeta.medidas
  const detalles = Object.entries(o.detalles ?? {}).filter(([, v]) => v)
  const cajas = api.textoCajas(o)
  const filas: [string, string][] = [
    ...(o.revisado_por ? [['Revisó', `${o.revisado_por}${o.revisado_at ? ` · ${fechaHora(o.revisado_at)}` : ''}`] as [string, string]] : []),
    ...detalles.map(([chip, v]) => [chip, v as string] as [string, string]),
    ...(o.texto ? [['Nota', o.texto] as [string, string]] : []),
    ...(cajas ? [['Cajas', cajas] as [string, string]] : []),
    ...(m?.peso_kg || m?.medidas
      ? [['Peso y medidas', [m.peso_kg ? `${m.peso_kg} kg` : '', m.medidas ? `${m.medidas} cm` : ''].filter(Boolean).join(' · ')] as [string, string]]
      : []),
    ...(r.evidencia.fotos || r.evidencia.videos
      ? [['Evidencia', [r.evidencia.fotos ? `${r.evidencia.fotos} foto(s)` : '', r.evidencia.videos ? `${r.evidencia.videos} video(s)` : ''].filter(Boolean).join(' · ')] as [string, string]]
      : []),
  ]
  if (filas.length === 0) return null
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 rounded bg-[var(--color-neutral-bg)] p-2 text-xs">
      {filas.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="font-medium">{k}</dt>
          <dd className="break-words text-[var(--color-text-muted)]">{v}</dd>
        </div>
      ))}
    </dl>
  )
}
