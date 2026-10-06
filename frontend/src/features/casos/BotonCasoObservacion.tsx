// Puente entre la hoja de revisión y los casos: un modelo con OBSERVACIÓN
// puede abrir un caso (o ir al que ya tiene abierto). El servidor exige que
// la observación exista y no duplica: si otra persona lo abrió un segundo
// antes, devuelve ese mismo caso.
import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/casos'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { mensajeErrorCaso } from './errores'

const CLAVE_CATALOGO = ['fotos-fuentes-catalogo-packing']
type CatalogoCache = { tarjetas: TarjetaCatalogo[] } | undefined

export function BotonCasoObservacion({ t, prefijo, numero }: { t: TarjetaCatalogo; prefijo: string; numero: number }) {
  const qc = useQueryClient()
  const crear = useMutation({
    mutationFn: (ventana: Window | null) => api.crearCaso(prefijo, numero, t.modelo).then((r) => ({ ...r, ventana })),
    onSuccess: ({ caso, ventana }) => {
      qc.setQueriesData<CatalogoCache>({ queryKey: CLAVE_CATALOGO }, (c) => c && {
        ...c,
        tarjetas: c.tarjetas.map((x) => (x.modelo === t.modelo
          ? { ...x, caso: { id: caso.id, estado: caso.estado, estado_texto: caso.estado_texto } } : x)),
      })
      void qc.invalidateQueries({ queryKey: ['casos'] })
      const ruta = api.rutaCaso(caso.id, true)
      if (ventana && !ventana.closed) ventana.location.href = ruta
      else api.abrirEnVentanaPropia(ruta)
    },
    onError: (_e, ventana) => { ventana?.close() },
  })

  if (t.observaciones.veredicto !== 'OBSERVACION' && !t.caso) return null

  if (t.caso) {
    const { id, estado_texto } = t.caso
    return (
      <button type="button" className="btn-secondary visor-no-imprimir self-start text-sm"
        onClick={() => api.abrirEnVentanaPropia(api.rutaCaso(id, true))}>
        📋 Caso #{id} · {estado_texto}
      </button>
    )
  }
  return (
    <div className="visor-no-imprimir flex flex-wrap items-center gap-2">
      <button type="button" className="btn-secondary text-sm" disabled={crear.isPending}
        // La ventana se abre en el mismo toque (si no, el navegador la bloquea) y se dirige al caso al crearse.
        onClick={() => crear.mutate(api.abrirEnVentanaPropia())}>
        {crear.isPending ? 'Abriendo caso…' : '📋 Abrir caso'}
      </button>
      {crear.isError && <span role="alert" className="text-sm text-[var(--color-danger)]">{mensajeErrorCaso(crear.error)}</span>}
    </div>
  )
}
