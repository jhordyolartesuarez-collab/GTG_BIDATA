import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import * as api from '../../api/togroupPipeline'
import { ApiClientError } from '../../api/client'
import { EmptyState, ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { usePantallaAngosta } from '../../hooks/usePantallaAngosta'
import { OtrasMarcasModeloPanel } from './OtrasMarcasModeloPanel'
import { PlantillaPersonalizadaCard } from './PlantillaPersonalizadaCard'
import { CLAVE_GUARDAR, claveBorrador, leerBorrador, vacio } from './otrasMarcas'
import { TONOS, useNombreIa } from './togroupPipelineShared'
import { useEnviarAGrilla } from './useEnviarAGrilla'
import { buildCreateFromZkUrl, buildPackingRevisionCompletaUrl } from '../../utils/productRoutes'
import type { OtrasMarcasEnvio, OtrasMarcasModelo } from '../../types/api'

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

/** De a pocos por pedido: preparar las fotos de uno toma 1-2 s y el proxy corta a los 26. */
const POR_PEDIDO = 4

const sePuedeEnviar = (m: OtrasMarcasModelo) =>
  m.faltan.length === 0 && (m.estado === 'LISTO_PARA_ENVIAR' || m.estado === 'ERROR')

/** Ficha ya hecha por la IA: va a la grilla o al alta. */
const conFicha = (m: OtrasMarcasModelo) => m.estado === 'LISTA' && m.batch_id !== null

function PildoraEstado({ m }: { m: OtrasMarcasModelo }) {
  const e = m.estado === 'EN_IA' && m.en_cola ? { texto: 'En cola', tono: 'warning' } : ESTADO[m.estado]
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
  const ia = useNombreIa()
  const qc = useQueryClient()
  const panel = useRef<HTMLDivElement>(null)
  const [verPlantilla, setVerPlantilla] = useState(false)
  const [marcados, setMarcados] = useState<string[]>([])
  const [avance, setAvance] = useState('')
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
  // La misma consulta de CopilotCard (misma clave): no agrega pedidos.
  const estadoIa = useQuery({
    queryKey: ['copilot-status'], queryFn: ({ signal }) => api.copilotEstado(signal), refetchInterval: 5000,
  }).data
  const modelos = lista.data?.modelos ?? []
  // En el celular primero la lista; en la PC se abre de una vez el primero.
  const elegido = modelos.find((m) => m.modelo === destino?.modelo) ?? (angosta ? undefined : modelos[0])
  const abrir = (modelo: string | null) => packing && onDestino({ packing_id: packing.packing_id, modelo })
  const enviables = modelos.filter(sePuedeEnviar)
  const elegidos = enviables.filter((m) => marcados.includes(m.modelo))
  const todos = enviables.length > 0 && elegidos.length === enviables.length
  const fichas = modelos.filter(conFicha)
  const fichasElegidas = fichas.filter((m) => marcados.includes(m.modelo))
  const todasLasFichas = fichas.length > 0 && fichasElegidas.length === fichas.length
  /** Marca o desmarca todo un grupo sin tocar lo marcado del otro. */
  const marcarGrupo = (grupo: OtrasMarcasModelo[], marcar: boolean) => setMarcados((xs) => {
    const otros = xs.filter((x) => !grupo.some((m) => m.modelo === x))
    return marcar ? [...otros, ...grupo.map((m) => m.modelo)] : otros
  })

  const encolar = useMutation({
    mutationFn: async ({ destinoPacking, pedidos }: { destinoPacking: NonNullable<typeof packing>; pedidos: string[] }) => {
      // Nunca sale con la nota o las fotos de antes: espera a lo que se esté guardando.
      for (let i = 0; i < 100 && qc.isMutating({ mutationKey: CLAVE_GUARDAR }) > 0; i += 1) {
        await new Promise((listo) => setTimeout(listo, 100))
      }
      const total: Pick<OtrasMarcasEnvio, 'enviados' | 'omitidos'> = { enviados: 0, omitidos: [] }
      const sinGuardar = (modelo: string) => !vacio(leerBorrador(claveBorrador(destinoPacking.packing_id, modelo)))
      total.omitidos.push(...pedidos.filter(sinGuardar).map((modelo) => ({
        modelo, motivo: 'Tiene cambios sin guardar: ábrelo y espera «Guardado ✓».',
      })))
      const listos = pedidos.filter((m) => !sinGuardar(m))
      for (let i = 0; i < listos.length; i += POR_PEDIDO) {
        const tanda = listos.slice(i, i + POR_PEDIDO)
        setAvance(`Preparando ${Math.min(i + POR_PEDIDO, listos.length)} de ${listos.length}…`)
        try {
          const r = await api.otrasMarcasEnviar(destinoPacking, tanda)
          total.enviados += r.enviados
          total.omitidos.push(...r.omitidos)
        } catch (e) {
          const motivo = e instanceof Error ? e.message : 'No se pudo enviar.'
          // 422: ninguno de esta tanda se pudo; el mensaje ya dice cuál y por qué.
          if (e instanceof ApiClientError && e.status === 422) {
            total.omitidos.push({ modelo: '', motivo })
            continue
          }
          total.omitidos.push({ modelo: listos.slice(i).join(', '), motivo: `${motivo} Mira en la lista cuáles quedaron en cola.` })
          break
        }
      }
      return total
    },
    onSettled: async () => {
      setAvance('')
      setMarcados([])
      await qc.invalidateQueries({ queryKey: ['otras-marcas', 'lista'] })
    },
  })

  // Varias fichas a la vez (2026-12-12), por el mismo camino que Fichas técnicas. No guarda nada: los que ya están
  // en la base van a la grilla, los que no a «Alta desde ZK», y si hay de los dos, a la pantalla que los junta.
  const navigate = useNavigate()
  const enviarAGrilla = useEnviarAGrilla()
  const aGrilla = useMutation({
    mutationFn: async (elegidas: OtrasMarcasModelo[]) => {
      const ids = [...new Set(elegidas.map((m) => m.batch_id!))]
      const lotes = new Map(await Promise.all(ids.map(async (id) => [id, (await api.estado(id)).items] as const)))
      const deEstos = elegidas.flatMap((m) => lotes.get(m.batch_id!)?.find((it) =>
        it.codigo_ingresado === m.modelo.replaceAll('∕', '/') && it.estado === 'LISTO') ?? [])
      if (deEstos.length < elegidas.length) throw new Error('Alguna ficha cambió mientras tanto. Actualiza la lista y vuelve a elegir.')
      return enviarAGrilla.mutateAsync(deEstos)
    },
    onSuccess: (r) => {
      if (r.sinCargar.length === 0) return // `useEnviarAGrilla` ya abrió la grilla
      navigate(r.sinCargar.length === r.total ? buildCreateFromZkUrl(r.sinCargar) : buildPackingRevisionCompletaUrl(r.sinCargar))
    },
  })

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
            disabled={encolar.isPending}
            onChange={(e) => {
              setMarcados([])
              encolar.reset()
              aGrilla.reset()
              onDestino({ packing_id: e.target.value, modelo: null })
            }}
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
            <section
              aria-label="Modelos sin ficha"
              className="card-surface lg:sticky lg:top-[calc(4.5rem+env(safe-area-inset-top,0px))] lg:flex lg:max-h-[calc(100dvh-5.5rem-env(safe-area-inset-top,0px))] lg:flex-col"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-semibold">Sin ficha</h2>
                <span className="text-sm text-[var(--color-text-muted)]">{modelos.length} modelos</span>
              </div>
              {modelos.length === 0 && (
                <p className="mt-2 text-sm text-[var(--color-text-muted)]">
                  Ningún modelo de otras marcas con fotos está sin ficha.
                </p>
              )}
              {(enviables.length > 0 || encolar.isPending) && (
                <div className="mt-2 space-y-2">
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox" className="h-5 w-5" checked={todos} disabled={encolar.isPending}
                      onChange={() => marcarGrupo(enviables, !todos)}
                    />
                    Elegir todos los listos ({enviables.length})
                  </label>
                  <button
                    type="button" className="btn-primary w-full" aria-busy={encolar.isPending}
                    disabled={encolar.isPending || elegidos.length === 0}
                    onClick={() => encolar.mutate({ destinoPacking: packing, pedidos: elegidos.map((m) => m.modelo) })}
                  >
                    {encolar.isPending ? avance || 'Guardando…' : `Enviar ${elegidos.length || ''} a la cola de ${ia}`.replace('  ', ' ')}
                  </button>
                </div>
              )}
              {fichas.length > 0 && (
                <div className="mt-2 space-y-2">
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox" className="h-5 w-5" checked={todasLasFichas} disabled={aGrilla.isPending}
                      onChange={() => marcarGrupo(fichas, !todasLasFichas)}
                    />
                    Elegir todas las fichas listas ({fichas.length})
                  </label>
                  <button
                    type="button" className="btn-primary w-full" aria-busy={aGrilla.isPending}
                    disabled={aGrilla.isPending || fichasElegidas.length === 0}
                    title="Pone en la grilla o en el alta lo que completó la IA. No guarda nada: lo revisas y guardas tú."
                    onClick={() => aGrilla.mutate(fichasElegidas)}
                  >
                    {aGrilla.isPending ? 'Preparando…' : `Enviar ${fichasElegidas.length || ''} a grilla o alta`.replace('  ', ' ')}
                  </button>
                  {aGrilla.isError && <ErrorBanner error={aGrilla.error} />}
                </div>
              )}
              <div role="status" className="text-sm">
                {encolar.data && encolar.data.enviados > 0 && (
                  <p className="mt-2 text-[var(--color-success)]">{encolar.data.enviados} en la cola de {ia}.</p>
                )}
                {encolar.data && encolar.data.omitidos.length > 0 && (
                  <ul className={`mt-2 max-h-32 overflow-y-auto rounded-md border p-2 ${TONOS.warning}`}>
                    {encolar.data.omitidos.map((o, i) => <li key={i}>{[o.modelo, o.motivo].filter(Boolean).join(': ')}</li>)}
                  </ul>
                )}
              </div>
              <ul className="mt-2 space-y-1 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:overscroll-contain" aria-label="Modelos">
                {modelos.map((m) => (
                  <li key={m.modelo} className="flex items-start gap-2">
                    <input
                      type="checkbox" aria-label={`Elegir ${m.modelo}`}
                      disabled={encolar.isPending || aGrilla.isPending || !(sePuedeEnviar(m) || conFicha(m))}
                      className={`mt-3.5 h-5 w-5 shrink-0 ${sePuedeEnviar(m) || conFicha(m) ? '' : 'invisible'}`}
                      checked={(sePuedeEnviar(m) || conFicha(m)) && marcados.includes(m.modelo)}
                      onChange={() => setMarcados((xs) => xs.includes(m.modelo) ? xs.filter((x) => x !== m.modelo) : [...xs, m.modelo])}
                    />
                    <button
                      type="button" aria-current={m.modelo === elegido?.modelo ? 'true' : undefined}
                      onClick={() => {
                        abrir(m.modelo)
                        // En la PC la nota del elegido queda siempre a la vista.
                        if (!angosta) panel.current?.scrollIntoView?.({ block: 'start' })
                      }}
                      className={`min-w-0 flex-1 rounded-md border p-3 text-left text-sm ${m.modelo === elegido?.modelo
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
            <div ref={panel} className="scroll-mt-[calc(4.5rem+env(safe-area-inset-top,0px))] lg:min-h-[calc(100dvh-5.5rem)]">
              <OtrasMarcasModeloPanel
                key={`${packing.packing_id}:${elegido.modelo}`} packing={packing} info={elegido} estadoIa={estadoIa}
                onVolver={angosta ? () => abrir(null) : undefined}
              />
            </div>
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
