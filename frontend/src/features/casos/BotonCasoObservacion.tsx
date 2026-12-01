// Puente entre la hoja de revisión y los casos: un modelo con OBSERVACIÓN
// puede abrir un caso (o ir al que ya tiene abierto). El servidor exige que
// la observación exista y no duplica: si otra persona lo abrió un segundo
// antes, devuelve ese mismo caso.
import { lazy, Suspense, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/casos'
import type { TarjetaCatalogo } from '../../api/fotosFuentes'
import { mensajeErrorCaso } from './errores'

const CLAVE_CATALOGO = ['fotos-fuentes-catalogo-packing']
// Diferido como en el router: el código de casos solo baja cuando alguien abre uno.
const CasoEnPantalla = lazy(() => import('./CasoDetallePage').then((m) => ({ default: m.CasoEnPantalla })))
type CatalogoCache = { tarjetas: TarjetaCatalogo[] } | undefined

export function BotonCasoObservacion({ t, prefijo, numero }: { t: TarjetaCatalogo; prefijo: string; numero: number }) {
  const qc = useQueryClient()
  // El caso se abre encima de la hoja, en esta misma ventana (2026-12-01).
  const [abierto, setAbierto] = useState<number | null>(null)
  const crear = useMutation({
    mutationFn: () => api.crearCaso(prefijo, numero, t.modelo),
    onSuccess: ({ caso }) => {
      qc.setQueriesData<CatalogoCache>({ queryKey: CLAVE_CATALOGO }, (c) => c && {
        ...c,
        tarjetas: c.tarjetas.map((x) => (x.modelo === t.modelo
          ? { ...x, caso: { id: caso.id, estado: caso.estado, estado_texto: caso.estado_texto } } : x)),
      })
      void qc.invalidateQueries({ queryKey: ['casos'] })
      setAbierto(caso.id)
    },
  })

  if (t.observaciones.veredicto !== 'OBSERVACION' && !t.caso) return null

  // Un solo lugar para el caso encima: al crearse, la tarjeta pasa a mostrar "Caso #N" y el caso sigue abierto.
  const caso = t.caso
  const boton = caso ? (
    <button type="button" className="btn-secondary visor-no-imprimir self-start text-sm" onClick={() => setAbierto(caso.id)}>
      📋 Caso #{caso.id} · {caso.estado_texto}
    </button>
  ) : (
    <div className="visor-no-imprimir flex flex-wrap items-center gap-2">
      <button type="button" className="btn-secondary text-sm" disabled={crear.isPending} onClick={() => crear.mutate()}>
        {crear.isPending ? 'Abriendo caso…' : '📋 Abrir caso'}
      </button>
      {crear.isError && <span role="alert" className="text-sm text-[var(--color-danger)]">{mensajeErrorCaso(crear.error)}</span>}
    </div>
  )
  return (
    <>
      {boton}
      {abierto !== null && (
        <Suspense fallback={null}><CasoEnPantalla id={abierto} onCerrar={() => setAbierto(null)} /></Suspense>
      )}
    </>
  )
}
