import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/togroupPipeline'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { TarjetaPlegable } from './togroupPipelineShared'
import type { TogroupBatchItem } from '../../types/api'

const QUERY_KEY_PLANTILLA_PERSONALIZADA = ['togroup-plantilla-personalizada']

/** Fase 2026-09-03: edición de la plantilla de prompt desde la interfaz
 * (version="custom"). GENERAL -- una sola fila en la base auxiliar, no una
 * copia por item: se edita acá UNA vez y "Preparar" (por item, o en bloque
 * para todo un lote) la reusa. Nunca sobrescribe TEMPLATE_V1/V2/V3. */
export function PlantillaPersonalizadaCard({
  batchId, items, repuestos = false, otrasMarcas = false,
}: {
  batchId: string | null
  items: TogroupBatchItem[]
  /** La plantilla de los repuestos -SP- (2026-11-03): un -SP- preparado con
   * "custom" usa esta en vez de la general. */
  repuestos?: boolean
  /** La plantilla de las fichas de otras marcas, con su propia dirección. */
  otrasMarcas?: boolean
}) {
  const queryClient = useQueryClient()
  const queryKey = [...QUERY_KEY_PLANTILLA_PERSONALIZADA, otrasMarcas ? 'otras' : repuestos]
  const plantillaQuery = useQuery({
    queryKey,
    queryFn: ({ signal }) => otrasMarcas ? api.otrasMarcasPlantilla(signal) : api.plantillaPersonalizada(signal, repuestos),
  })
  const [texto, setTexto] = useState<string | null>(null)
  const valor = texto ?? plantillaQuery.data?.texto ?? ''
  const hayCambiosSinGuardar = texto !== null && texto !== (plantillaQuery.data?.texto ?? '')

  const guardar = useMutation({
    mutationFn: () => otrasMarcas
      ? api.guardarOtrasMarcasPlantilla(valor) : api.guardarPlantillaPersonalizada(valor, repuestos),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKey, data)
      setTexto(null)
    },
  })

  //: Mismo criterio que habilita "Enviar a Copilot" por item, sin exigir la
  //: versión autorizada -- acá el objetivo es PREPARAR (recalcular fuentes y
  //: fijar la plantilla), nunca enviar nada.
  const elegibles = items.filter(
    (it) => it.estado === 'ESPERANDO_COPILOT' && it.prompt_preparado && !it.copilot_envio_registrado
      && (it.modelo_resuelto ?? '').toUpperCase().includes('-SP-') === repuestos,
  )
  const prepararLote = useMutation({
    mutationFn: async () => {
      await api.guardarPlantillaPersonalizada(valor, repuestos)
      // Un solo request, igual que "Preparar todos": uno por item chocaba con el
      // rate limit (20/min) y los sobrantes quedaban sin preparar (102 -> 82, 2026-11-04).
      return api.prepararLoteConVersion(batchId as string, elegibles.map((it) => it.codigo_ingresado), 'custom')
    },
    onSuccess: () => {
      setTexto(null)
      queryClient.invalidateQueries({ queryKey })
      if (batchId) queryClient.invalidateQueries({ queryKey: ['togroup-pipeline-batch', batchId] })
    },
  })

  return (
    <TarjetaPlegable
      abierta={otrasMarcas}
      titulo={otrasMarcas
        ? 'Plantilla de prompt de otras marcas'
        : repuestos ? 'Plantilla de prompt de repuestos (-SP-)' : 'Plantilla de prompt personalizada'}
    >
      {repuestos && (
        <p className="text-[var(--color-text-muted)]">
          Solo para los repuestos -SP- del lote: Copilot recibe los datos de AMS y togroup (pieza, equipo,
          compatibles, número de parte, unidad, peso, fácil de dañar) y redacta la ficha con este texto.
        </p>
      )}
      {otrasMarcas ? (
        <p className="text-[var(--color-text-muted)]">
          Lo que se le pide a la IA en estas fichas. Cambiarla no toca las de TOTAL y JADEVER.
        </p>
      ) : (
      <p className="text-[var(--color-text-muted)]">
        Plantilla general (version=&quot;custom&quot;), aparte de v1/v2/v3 -- editarla acá la cambia para
        TODOS los items, no solo el que estés viendo. Aplicala preparando un item puntual (&quot;Ver
        prompt&quot;) o en bloque con el botón de abajo. Nunca envía nada a Copilot -- eso sigue
        exigiendo la plantilla que autorice la cola.
      </p>
      )}
      {plantillaQuery.isLoading && <LoadingBlock label="Cargando plantilla…" />}
      {plantillaQuery.isError && <ErrorBanner error={plantillaQuery.error} />}
      {plantillaQuery.data && (
        <>
          <p className="text-xs text-[var(--color-text-muted)]">
            {plantillaQuery.data.personalizada
              ? `Editada por ${plantillaQuery.data.actualizado_por} · ${plantillaQuery.data.actualizado_at}`
              : otrasMarcas
                ? 'Todavía sin editar.'
                : repuestos
                ? 'Todavía sin editar -- arranca del borrador de repuestos.'
                : 'Todavía sin editar -- arranca de la plantilla v3.'}
            {' '}Debe conservar los marcadores <code>&quot;modelo&quot;</code>, <code>&quot;descripcion&quot;</code>,{' '}
            <code>&quot;especificaciones&quot;</code>, <code>&quot;manual_estado&quot;</code> e{' '}
            <code>&quot;imagen_estado&quot;</code>.
          </p>
          <textarea
            aria-label={otrasMarcas
              ? 'Plantilla de prompt de otras marcas'
              : repuestos ? 'Plantilla de prompt de repuestos' : 'Plantilla de prompt personalizada'}
            className="h-64 w-full rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-2 font-mono text-xs"
            value={valor}
            maxLength={100000}
            onChange={(e) => setTexto(e.target.value)}
          />
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="rounded-md border border-[var(--color-border)] px-3 py-1 disabled:opacity-50"
              disabled={guardar.isPending || !hayCambiosSinGuardar || valor.trim().length === 0}
              onClick={() => guardar.mutate()}
            >
              {guardar.isPending ? 'Guardando…' : 'Guardar plantilla'}
            </button>
            {plantillaQuery.data.personalizada && hayCambiosSinGuardar && (
              <button
                type="button"
                className="rounded-md border border-[var(--color-border)] px-3 py-1 disabled:opacity-50"
                onClick={() => setTexto(null)}
              >
                Restaurar cambios no guardados
              </button>
            )}
            <span className="text-xs text-[var(--color-text-muted)]">
              {guardar.isError
                ? 'Error al guardar'
                : hayCambiosSinGuardar
                  ? 'Cambios sin guardar'
                  : 'Guardado'}
            </span>
            <span className={`text-xs ${valor.length >= 100000 ? 'text-[var(--color-danger)]' : 'text-[var(--color-text-muted)]'}`}>
              {valor.length} / 100000 caracteres
            </span>
            {batchId && (
              <button
                type="button"
                className="rounded-md border border-[var(--color-border)] px-3 py-1 disabled:opacity-50"
                disabled={elegibles.length === 0 || prepararLote.isPending}
                title="Guarda la plantilla y recalcula las fuentes de cada item elegible del lote cargado. No envía nada a Copilot; solo toca items que todavía no salieron a Copilot."
                onClick={() => prepararLote.mutate()}
              >
                {prepararLote.isPending
                  ? 'Preparando…'
                  : `Guardar y preparar los ${elegibles.length} item(s) elegibles de este lote`}
              </button>
            )}
          </div>
          {guardar.isError && <ErrorBanner error={guardar.error} />}
          {prepararLote.isError && <ErrorBanner error={prepararLote.error} />}
          {prepararLote.isSuccess && prepararLote.data && (
            <p className="text-xs text-[var(--color-success)]">
              {prepararLote.data.total - prepararLote.data.fallidos} de {prepararLote.data.total} item(s)
              preparados ✓{prepararLote.data.fallidos > 0 && ` (${prepararLote.data.fallidos} fallaron)`}
            </p>
          )}
        </>
      )}
    </TarjetaPlegable>
  )
}
