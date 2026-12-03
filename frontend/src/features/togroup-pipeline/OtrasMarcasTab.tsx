import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ApiClientError } from '../../api/client'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { usePantallaAngosta } from '../../hooks/usePantallaAngosta'
import { OtrasMarcasModeloPanel } from './OtrasMarcasModeloPanel'
import { PlantillaPersonalizadaCard } from './PlantillaPersonalizadaCard'
import { TONOS } from './togroupPipelineShared'
import type { OtrasMarcasModelo } from '../../types/api'

export interface DestinoOtrasMarcas { packing_id: string; modelo: string | null }

const ESTADO: Record<OtrasMarcasModelo['estado'], { texto: string; tono: string }> = {
  FALTA: { texto: 'Falta', tono: 'warning' },
  LISTO_PARA_ENVIAR: { texto: 'Listo para enviar', tono: 'success' },
  EN_IA: { texto: 'En la IA', tono: 'info' },
  DECIDE: { texto: 'Decide tú', tono: 'warning' },
  LISTA: { texto: 'Ficha lista', tono: 'success' },
  ERROR: { texto: 'Error', tono: 'danger' },
}

const MOTIVO: Record<OtrasMarcasModelo['motivo'], string> = {
  NO_ESTA: 'No está en la base',
  SIN_ESPECIFICACIONES: 'Está en la base, sin especificaciones',
}

function PildoraEstado({ m }: { m: OtrasMarcasModelo }) {
  const e = ESTADO[m.estado]
  return (
    <span className={`inline-block rounded-2xl border px-2 py-0.5 text-xs font-medium ${TONOS[e.tono]}`}>
      {m.estado === 'FALTA' ? `Falta ${m.faltan.join(' y ')}` : e.texto}
    </span>
  )
}

/** Fichas de las marcas que no son TOTAL ni JADEVER (docs/FICHAS_OTRAS_MARCAS.md): se elige un
 * packing que CCA terminó de revisar y salen sus modelos sin ficha; por cada uno, una nota y las
 * fotos escogidas. Lo abierto no vive en la URL: `useVistaCompartida` la reescribe. */
export function OtrasMarcasTab({ destino, onDestino }: {
  destino: DestinoOtrasMarcas | null
  onDestino: (d: DestinoOtrasMarcas) => void
}) {
  const angosta = usePantallaAngosta(1024)
  const [verPlantilla, setVerPlantilla] = useState(false)
  const packings = useQuery({
    queryKey: ['otras-marcas', 'packings'],
    queryFn: ({ signal }) => api.otrasMarcasPackings(signal),
  })
  const packing = packings.data?.find((p) => p.packing_id === destino?.packing_id) ?? packings.data?.[0]
  const lista = useQuery({
    queryKey: ['otras-marcas', 'lista', packing?.packing_id],
    queryFn: ({ signal }) => api.otrasMarcasLista(packing!, signal),
    enabled: packing !== undefined,
    // La cola avanza sola: se mira cada 5 s mientras la IA tenga algo de este packing.
    refetchInterval: (q) => q.state.data?.modelos.some((m) => m.estado === 'EN_IA' || m.estado === 'DECIDE') ? 5000 : false,
    refetchIntervalInBackground: true,
  })
  const modelos = lista.data?.modelos ?? []
  // En el celular primero la lista; en la PC se abre de una vez el primero.
  const elegido = modelos.find((m) => m.modelo === destino?.modelo) ?? (angosta ? undefined : modelos[0])
  const abrir = (modelo: string | null) => packing && onDestino({ packing_id: packing.packing_id, modelo })

  // Al abrir o cerrar un modelo en el celular, la pantalla arranca arriba.
  useEffect(() => {
    if (angosta) window.scrollTo?.({ top: 0 })
  }, [angosta, destino?.modelo])

  if (packings.isLoading) return <LoadingBlock label="Buscando packings revisados…" />
  if (packings.isError) {
    return packings.error instanceof ApiClientError && packings.error.status === 404 ? (
      <EmptyState title="Esta pestaña todavía no está lista" description="Falta reiniciar el servidor para usarla." />
    ) : <ErrorBanner error={packings.error} onRetry={() => packings.refetch()} />
  }
  if (!packing) {
    return <EmptyState title="Ningún packing revisado" description="Aparecen aquí cuando CCA termina de revisarlos." />
  }

  return (
    <div className="space-y-4">
      <section className="card-surface flex flex-wrap items-center justify-between gap-3">
        <label className="flex flex-wrap items-center gap-2 text-sm">
          Packing revisado
          <select
            className="input-field w-auto max-w-full" value={packing.packing_id}
            onChange={(e) => onDestino({ packing_id: e.target.value, modelo: null })}
          >
            {packings.data!.map((p) => (
              <option key={p.packing_id} value={p.packing_id}>
                {[p.packing_id, p.emp, p.proveedor].filter(Boolean).join(' · ')}
              </option>
            ))}
          </select>
        </label>
        {lista.data && (
          <span className="text-sm text-[var(--color-text-muted)]">
            CCA terminó de revisar · {modelos.length} de otras marcas por hacer
          </span>
        )}
      </section>

      {lista.isLoading && <LoadingBlock label="Buscando los modelos sin ficha…" />}
      {lista.isError && <ErrorBanner error={lista.error} onRetry={() => lista.refetch()} />}
      {lista.data && (
        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[19rem_minmax(0,1fr)]">
          {!(angosta && elegido) && (
            <section className="card-surface" aria-label="Modelos sin ficha">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-semibold">Sin ficha</h2>
                <span className="text-sm text-[var(--color-text-muted)]">{modelos.length} modelos</span>
              </div>
              {modelos.length === 0 && (
                <p className="mt-2 text-sm text-[var(--color-text-muted)]">
                  Ningún modelo de otras marcas con fotos está sin ficha.
                </p>
              )}
              <ul className="mt-2 space-y-1">
                {modelos.map((m) => (
                  <li key={m.modelo}>
                    <button
                      type="button" aria-current={m.modelo === elegido?.modelo ? 'true' : undefined}
                      onClick={() => abrir(m.modelo)}
                      className={`w-full rounded-md border p-3 text-left text-sm ${m.modelo === elegido?.modelo
                        ? 'border-[var(--color-info)] bg-[var(--color-info-bg)]'
                        : 'border-transparent hover:bg-[var(--color-neutral-bg)]'}`}
                    >
                      <span className="block">
                        <strong>{m.modelo}</strong> <span className="text-[var(--color-text-muted)]">{m.marca}</span>
                      </span>
                      <span className="block">{m.descripcion}</span>
                      <span className="block text-[var(--color-text-muted)]">{MOTIVO[m.motivo]}</span>
                      <span className="mt-1 block"><PildoraEstado m={m} /></span>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="mt-3 space-y-1 text-sm text-[var(--color-text-muted)]">
                {lista.data.sin_fotos.length > 0 && (
                  <details>
                    <summary className="cursor-pointer">Sin fotos de CCA: {lista.data.sin_fotos.length}</summary>
                    <p className="mt-1 break-words">{lista.data.sin_fotos.join(', ')}</p>
                  </details>
                )}
                {lista.data.de_togroup > 0 && (
                  <p>{lista.data.de_togroup} de TOTAL y JADEVER están en la otra pestaña.</p>
                )}
              </div>
            </section>
          )}
          {elegido && (
            <OtrasMarcasModeloPanel
              key={`${packing.packing_id}:${elegido.modelo}`} packing={packing} info={elegido}
              onVolver={angosta ? () => abrir(null) : undefined}
            />
          )}
        </div>
      )}

      <button type="button" className="btn-secondary" aria-expanded={verPlantilla} onClick={() => setVerPlantilla((v) => !v)}>
        {verPlantilla ? 'Ocultar plantilla de prompt' : 'Ver plantilla de prompt'}
      </button>
      {verPlantilla && <PlantillaPersonalizadaCard batchId={null} items={[]} otrasMarcas />}
    </div>
  )
}
