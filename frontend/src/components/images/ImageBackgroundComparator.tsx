// Comparador de imagen (sección 7 del encargo): revisión visual del
// procesamiento de fondo antes de que una variante derivada pueda llegar a
// usarse en la ficha. Nunca convierte automáticamente un derivado en
// oficial -- solo "Aprobar" (vía decidirFondo) lo hace, y eso vive en el
// backend (GET .../image?variant=derived exige estado APROBADA).
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as imagesApi from '../../api/images'
import { ErrorBanner } from '../feedback/StateViews'
import './ImageBackgroundComparator.css'

const CLASIFICACION_LABEL: Record<imagesApi.ImageBackgroundClassification, string> = {
  ALPHA_TRANSPARENCY_OK: 'Transparencia real (sin procesar)',
  CHECKERBOARD_EMBEDDED: 'Cuadrícula de transparencia incrustada',
  UNIFORM_BACKGROUND: 'Fondo de color uniforme',
  COMPLEX_BACKGROUND: 'Fondo complejo (requiere revisión manual)',
  ALREADY_PROCESSED: 'Ya procesada',
  INDETERMINATE: 'No se pudo determinar (requiere revisión manual)',
}

const ESTADO_LABEL: Record<imagesApi.ImageBackgroundReviewState, string> = {
  PENDIENTE_REVISION: 'Pendiente de revisión',
  APROBADA: 'Aprobada -- en uso en la ficha',
  RECHAZADA: 'Rechazada',
  USAR_ORIGINAL: 'Se usa el original',
}

type FondoComparador = 'claro' | 'oscuro'

export function ImageBackgroundComparator({ sku, lNegocio }: { sku: string; lNegocio?: string }) {
  const trimmedSku = sku.trim()
  const queryClient = useQueryClient()
  const [fondo, setFondo] = useState<FondoComparador>('oscuro')

  const estadoQuery = useQuery({
    queryKey: ['image-background', trimmedSku],
    queryFn: ({ signal }) => imagesApi.obtenerEstadoFondo(trimmedSku, signal),
    enabled: trimmedSku !== '',
  })

  function invalidar() {
    void queryClient.invalidateQueries({ queryKey: ['image-background', trimmedSku] })
    void queryClient.invalidateQueries({ queryKey: ['product-image-status', trimmedSku] })
  }

  const analizarMutation = useMutation({
    mutationFn: (force: boolean) => imagesApi.analizarFondo(trimmedSku, { lNegocio, force }),
    onSuccess: invalidar,
  })
  const decidirMutation = useMutation({
    mutationFn: (decision: 'APROBADA' | 'RECHAZADA' | 'USAR_ORIGINAL') =>
      imagesApi.decidirFondo(trimmedSku, decision),
    onSuccess: invalidar,
  })

  if (trimmedSku === '') return null

  const estado = estadoQuery.data
  const analizado = !!estado && estado.creado_at !== null
  const enCurso = analizarMutation.isPending || decidirMutation.isPending

  return (
    <div className="card-surface space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Fondo de la imagen (SKU {trimmedSku})</h3>
        <button
          type="button"
          disabled={enCurso}
          onClick={() => analizarMutation.mutate(analizado)}
          className="min-h-11 rounded-md border border-[var(--color-info)] px-3 text-sm font-medium text-[var(--color-info)] disabled:opacity-50"
        >
          {analizarMutation.isPending ? 'Analizando…' : analizado ? 'Regenerar' : 'Analizar fondo'}
        </button>
      </div>

      {estadoQuery.isLoading && <p className="text-sm text-[var(--color-text-muted)]">Cargando…</p>}
      {analizarMutation.isError && <ErrorBanner error={analizarMutation.error} />}
      {decidirMutation.isError && <ErrorBanner error={decidirMutation.error} />}

      {estado && !analizado && (
        <p className="text-sm text-[var(--color-text-muted)]">
          Todavía no se analizó el fondo de esta imagen. "Analizar fondo" clasifica el original y, si hay un
          método local confiable, genera una variante candidata -- nunca modifica el original.
        </p>
      )}

      {estado && analizado && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="rounded-full border border-[var(--color-border)] px-2 py-0.5">
              {CLASIFICACION_LABEL[estado.clasificacion]}
            </span>
            {estado.estado_revision && (
              <span
                className={`rounded-full px-2 py-0.5 ${
                  estado.estado_revision === 'APROBADA'
                    ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]'
                    : estado.estado_revision === 'RECHAZADA'
                      ? 'bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
                      : 'bg-[var(--color-warning-bg)] text-[var(--color-warning)]'
                }`}
              >
                {ESTADO_LABEL[estado.estado_revision]}
              </span>
            )}
          </div>

          {!estado.tiene_derivado ? (
            <p className="rounded-md bg-[var(--color-warning-bg)] px-3 py-2 text-sm text-[var(--color-warning)]">
              Sin variante candidata: esta clasificación no tiene un método local suficientemente confiable
              (ver docs/PRODUCT_IMAGE_BACKGROUND_PROCESSING.md). Puedes dejar el original marcado como decisión
              explícita con "Usar original", o "Regenerar" si el archivo de origen cambió.
            </p>
          ) : (
            <>
              <div role="radiogroup" aria-label="Fondo del comparador" className="flex overflow-hidden rounded-md border border-[var(--color-border)] w-fit text-xs">
                <button
                  type="button"
                  role="radio"
                  aria-checked={fondo === 'claro'}
                  onClick={() => setFondo('claro')}
                  className={`px-2 py-1 ${fondo === 'claro' ? 'bg-[var(--color-info)] text-white' : ''}`}
                >
                  Fondo claro
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={fondo === 'oscuro'}
                  onClick={() => setFondo('oscuro')}
                  className={`px-2 py-1 ${fondo === 'oscuro' ? 'bg-[var(--color-info)] text-white' : ''}`}
                >
                  Cuadriculado (comprobar transparencia)
                </button>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <figure className="space-y-1">
                  <figcaption className="text-xs font-medium text-[var(--color-text-muted)]">Original</figcaption>
                  <div className={`img-comparator-frame img-comparator-frame--${fondo}`}>
                    <img src={imagesApi.urlImagenProducto(trimmedSku, lNegocio, 'original')} alt={`Original SKU ${trimmedSku}`} />
                  </div>
                </figure>
                <figure className="space-y-1">
                  <figcaption className="text-xs font-medium text-[var(--color-text-muted)]">Procesada (candidata)</figcaption>
                  <div className={`img-comparator-frame img-comparator-frame--${fondo}`}>
                    <img
                      src={imagesApi.urlImagenProducto(trimmedSku, lNegocio, 'derived_preview')}
                      alt={`Procesada SKU ${trimmedSku}`}
                    />
                  </div>
                </figure>
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={enCurso || estado.estado_revision === 'APROBADA'}
                  onClick={() => decidirMutation.mutate('APROBADA')}
                  className="min-h-11 rounded-md bg-[var(--color-success)] px-3 text-sm font-medium text-white disabled:opacity-50"
                >
                  Aprobar
                </button>
                <button
                  type="button"
                  disabled={enCurso || estado.estado_revision === 'RECHAZADA'}
                  onClick={() => decidirMutation.mutate('RECHAZADA')}
                  className="min-h-11 rounded-md border border-[var(--color-danger)] px-3 text-sm font-medium text-[var(--color-danger)] disabled:opacity-50"
                >
                  Rechazar
                </button>
                <button
                  type="button"
                  disabled={enCurso || estado.estado_revision === 'USAR_ORIGINAL'}
                  onClick={() => decidirMutation.mutate('USAR_ORIGINAL')}
                  className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm font-medium disabled:opacity-50"
                >
                  Usar original
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
