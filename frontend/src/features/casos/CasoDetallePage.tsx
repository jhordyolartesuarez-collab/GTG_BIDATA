// Detalle de UN caso (Fase 4, docs/CASOS_FOTOS_FUENTES.md). Dos variantes con
// el mismo contenido: dentro del menú (`/fotos-fuentes/casos/:id`) y en
// ventana propia sin menú (`/fotos-fuentes/casos/:id/ventana`), que sigue
// exigiendo sesión. Lo que cambia otra persona llega por el stream (SSE) y se
// recarga el detalle -- sin sondeo; si la conexión se cae, se avisa y el hook
// reconecta solo, retomando desde el último evento recibido.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/casos'
import { useAuth } from '../auth/AuthContext'
import { StatusBadge } from '../../components/common/StatusBadge'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { ActividadCaso } from './ActividadCaso'
import { AccionesCaso } from './AccionesCaso'
import { DatosCaso } from './DatosCaso'
import { EvidenciasCaso } from './EvidenciasCaso'
import { ESTADO_TEXTO, tonoEstado, tonoPrioridad } from './formato'
import { useCasosEnVivo, useRecargarAlReconectar } from './useCasosEnVivo'
import { AvisoConexion } from './AvisoConexion'

const claveCaso = (id: number) => ['caso', id] as const

/** Agrupa varios eventos seguidos (p. ej. decisión + aviso) en UNA recarga. */
function useRecargaAgrupada(recargar: () => void, ms = 250): () => void {
  const t = useRef<number | null>(null)
  useEffect(() => () => { if (t.current !== null) window.clearTimeout(t.current) }, [])
  return useCallback(() => {
    if (t.current !== null) window.clearTimeout(t.current)
    t.current = window.setTimeout(() => { t.current = null; recargar() }, ms)
  }, [recargar, ms])
}

function Escribiendo({ usuarios }: { usuarios: string[] }) {
  if (!usuarios.length) return null
  const texto = usuarios.length === 1 ? `${usuarios[0]} está escribiendo…` : `${usuarios.join(', ')} están escribiendo…`
  return <p className="text-xs italic text-[var(--color-text-muted)]" aria-live="polite">{texto}</p>
}

function Detalle({ id, enVentana }: { id: number; enVentana: boolean }) {
  const { user } = useAuth()
  const yo = user?.username ?? ''
  const qc = useQueryClient()
  const [escribiendo, setEscribiendo] = useState<string[]>([])

  const query = useQuery({
    queryKey: claveCaso(id),
    queryFn: ({ signal }) => api.obtenerCaso(id, signal),
  })
  const caso = query.data
  useDocumentTitle(caso ? `Caso #${caso.id} · ${caso.modelo}` : `Caso #${id}`)

  const recargar = useCallback(() => {
    void qc.invalidateQueries({ queryKey: claveCaso(id) })
    void qc.invalidateQueries({ queryKey: ['casos'] })
  }, [qc, id])
  const recargaAgrupada = useRecargaAgrupada(recargar)

  const estado = useCasosEnVivo({
    casoId: id,
    desde: caso?.ultimo_evento_id,
    enabled: caso !== undefined,
    onEvento: recargaAgrupada,
    onPresencia: (usuarios) => setEscribiendo(usuarios.filter((u) => u !== yo)),
  })

  // Al reconectar se pide el detalle completo: cubre cualquier cosa perdida
  // aunque el stream ya retome desde el último id.
  useRecargarAlReconectar(estado, recargar)

  if (query.isPending) {
    return query.fetchStatus === 'paused'
      ? <p role="status" className="text-sm text-[var(--color-text-muted)]">Sin conexión a internet: el caso se cargará al volver la red.</p>
      : <LoadingBlock label="Cargando caso…" />
  }
  if (query.isError || !caso) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />

  return (
    <div className="flex flex-col gap-3">
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {!enVentana && <Link to="/fotos-fuentes/casos" className="text-sm underline">← Casos</Link>}
          <h1 className="page-title">Caso #{caso.id} · {caso.modelo}</h1>
          <StatusBadge label={ESTADO_TEXTO[caso.estado] ?? caso.estado_texto} tone={tonoEstado(caso.estado)} />
          <StatusBadge label={`Prioridad ${caso.prioridad.toLowerCase()}`} tone={tonoPrioridad(caso.prioridad)} />
          {caso.te_toca && <StatusBadge label="Te toca" tone="warning" />}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-[var(--color-text-muted)]">
          <span>Packing {caso.packing_id}</span>
          {caso.descripcion && <span className="min-w-0 truncate">{caso.descripcion}</span>}
          <span>Responsable: <strong className="text-[var(--color-text)]">{caso.responsable ?? 'sin asignar'}</strong></span>
          {!enVentana && (
            <button type="button" className="btn-secondary ml-auto text-sm" onClick={() => api.abrirEnVentanaPropia(api.rutaCaso(caso.id, true))}>
              ↗ Abrir en ventana propia
            </button>
          )}
        </div>
        <AvisoConexion estado={estado} />
      </header>

      <AccionesCaso caso={caso} onCambio={recargar} />

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-3">
          <DatosCaso caso={caso} onCambio={recargar} />
          <EvidenciasCaso caso={caso} onCambio={recargar} />
        </div>
        <div className="flex flex-col gap-1">
          <ActividadCaso caso={caso} yo={yo} onComentado={recargar} />
          <Escribiendo usuarios={escribiendo} />
        </div>
      </div>
    </div>
  )
}

function useIdDeRuta(): number | null {
  const { id } = useParams()
  const n = Number(id)
  return Number.isInteger(n) && n > 0 ? n : null
}

export function CasoDetallePage() {
  const id = useIdDeRuta()
  return (
    <div className="page-shell">
      {id === null ? <p>Caso no válido.</p> : <Detalle key={id} id={id} enVentana={false} />}
    </div>
  )
}

/** El caso encima de la hoja de revisión, en la MISMA ventana (2026-12-01; antes abría otra ventana
 * emergente sobre el visor, que en el celular es otra pestaña). Cerrar vuelve a la hoja donde estaba. */
export function CasoEnPantalla({ id, onCerrar }: { id: number; onCerrar: () => void }) {
  // `useDocumentTitle` del caso no restaura el título: se devuelve el del visor al cerrar. Layout: corre
  // antes que el efecto del caso que lo cambia.
  useLayoutEffect(() => {
    const titulo = document.title
    return () => { document.title = titulo }
  }, [])
  return (
    <dialog
      ref={(el) => { if (el && !el.open) el.showModal() }} onClose={onCerrar} aria-label={`Caso #${id}`}
      className="m-0 h-full max-h-none w-full max-w-none bg-[var(--color-bg)] px-4 py-3 text-[var(--color-text)]"
    >
      <button type="button" className="btn-secondary mb-3" onClick={onCerrar}>← Volver a la hoja</button>
      <Detalle key={id} id={id} enVentana />
    </dialog>
  )
}

/** Ventana propia: sin menú, todo el ancho para el caso. */
export function CasoVentanaPage() {
  const id = useIdDeRuta()
  return (
    <div className="min-h-screen bg-[var(--color-bg)] px-4 py-3 text-[var(--color-text)]">
      {id === null ? <p>Caso no válido.</p> : <Detalle key={id} id={id} enVentana />}
    </div>
  )
}
