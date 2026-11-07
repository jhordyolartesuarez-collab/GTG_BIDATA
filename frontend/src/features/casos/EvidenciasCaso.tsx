// Fotos del caso: (1) la evidencia que ya se tomó al observar el modelo en
// la hoja de revisión (carpeta OBS del packing, solo lectura acá) y (2) las
// fotos que se agregan al caso mientras se trata (antes/después, movimiento,
// informe). Se suben de a una; un reintento tras perder la red usa el mismo
// id y el servidor no la duplica.
import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import * as api from '../../api/casos'
import * as fotos from '../../api/fotosFuentes'
import { ImagenCargando } from '../../components/feedback/StateViews'
import type { CasoDetalle } from '../../api/casos'
import { mensajeErrorCaso } from './errores'
import { fechaHora } from './formato'
import { problemaDeArchivo, TIPOS_FOTO } from './archivos'

function Miniatura({ src, original, alt }: { src: string; original: string; alt: string }) {
  return (
    <a href={original} target="_blank" rel="noopener" className="block overflow-hidden rounded-md border border-[var(--color-border)]">
      <ImagenCargando src={src} alt={alt} loading="lazy" decoding="async" className="h-24 w-24 object-cover sm:h-28 sm:w-28" />
    </a>
  )
}

interface Pendiente { id: string; file: File; error?: unknown }

export function EvidenciasCaso({ caso, onCambio }: { caso: CasoDetalle; onCambio: () => void }) {
  const archivo = useRef<HTMLInputElement>(null)
  const [cola, setColaEstado] = useState<Pendiente[]>([])
  const colaRef = useRef<Pendiente[]>([])
  const trabajando = useRef(false)
  const [aviso, setAviso] = useState<string | null>(null)
  const params = { modo: 'packing' as const, prefijo: caso.prefijo, numero: caso.numero }
  const onCambioRef = useRef(onCambio)
  useEffect(() => { onCambioRef.current = onCambio }, [onCambio])

  const setCola = (f: (c: Pendiente[]) => Pendiente[]) => {
    colaRef.current = f(colaRef.current)
    setColaEstado(colaRef.current)
  }

  const obs = useQuery({
    queryKey: ['fotos-fuentes-estado', 'packing', caso.modelo, caso.prefijo, caso.numero],
    queryFn: () => fotos.verEstado(params, caso.modelo),
    staleTime: 60_000,
  })
  const fotosObs = obs.data?.OBS?.fotos ?? 0

  // De a una, en orden; si una falla, la cola se PAUSA ahí hasta Reintentar o Descartar.
  const procesar = async () => {
    if (trabajando.current) return
    trabajando.current = true
    try {
      for (;;) {
        const p = colaRef.current[0]
        if (!p || p.error) break
        try {
          await api.subirEvidencia(caso.id, p.file, p.id)
          setCola((c) => c.filter((x) => x.id !== p.id))
          onCambioRef.current()
        } catch (error) {
          setCola((c) => c.map((x) => (x.id === p.id ? { ...x, error } : x)))
          break
        }
      }
    } finally {
      trabajando.current = false
    }
  }

  const elegidos = (files: File[]) => {
    const problemas = files.map(problemaDeArchivo).filter(Boolean) as string[]
    setAviso(problemas.length ? problemas.join(' ') : null)
    const nuevos = files.filter((f) => !problemaDeArchivo(f)).map((file) => ({ id: api.nuevoClienteId(), file }))
    if (!nuevos.length) return
    setCola((c) => [...c, ...nuevos])
    void procesar()
  }

  const fallida = cola.find((x) => x.error)
  const cerrado = caso.estado === 'CERRADO'

  return (
    <section className="card-surface flex flex-col gap-3 p-3" aria-label="Fotos del caso">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold">Fotos</h2>
        {!cerrado && (
          <button type="button" className="btn-secondary text-sm" onClick={() => archivo.current?.click()}>
            📷 Agregar foto
          </button>
        )}
      </div>

      <div>
        <p className="text-xs font-semibold text-[var(--color-text-muted)]">Evidencia de la observación (hoja de revisión)</p>
        {obs.isLoading ? (
          <p className="text-sm text-[var(--color-text-muted)]">Cargando…</p>
        ) : fotosObs === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">La observación no tiene fotos de evidencia.</p>
        ) : (
          <div className="mt-1 flex flex-wrap gap-2">
            {Array.from({ length: fotosObs }, (_, i) => {
              const v = obs.data?.OBS?.versiones[i]
              return (
                <Miniatura key={`obs-${i}-${v ?? ''}`} alt={`Evidencia ${i + 1} de la observación`}
                  src={fotos.miniaturaUrl(params, caso.modelo, 'OBS', i, v)}
                  original={fotos.fotoOriginalUrl(params, caso.modelo, 'OBS', i, v)} />
              )
            })}
          </div>
        )}
      </div>

      <div>
        <p className="text-xs font-semibold text-[var(--color-text-muted)]">Fotos agregadas al caso</p>
        {caso.evidencias.length === 0 && cola.length === 0 ? (
          <p className="text-sm text-[var(--color-text-muted)]">Todavía no hay fotos en el caso.</p>
        ) : (
          <ul className="mt-1 flex flex-wrap gap-2">
            {caso.evidencias.map((e) => (
              <li key={e.id} className="flex flex-col items-start gap-0.5">
                <Miniatura alt={`Foto de ${e.subido_por}`} src={api.evidenciaMiniaturaUrl(caso.id, e.id)}
                  original={api.evidenciaOriginalUrl(caso.id, e.id)} />
                <span className="text-[0.7rem] text-[var(--color-text-muted)]">{e.subido_por} · {fechaHora(e.subido_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {(cola.length > 0 || aviso) && (
        <div role="status" aria-label="Fotos en camino" className="flex flex-wrap items-center gap-2 text-sm">
          {fallida ? (
            <>
              <span className="text-[var(--color-danger)]">No se subió una foto: {mensajeErrorCaso(fallida.error)}</span>
              <button type="button" className="btn-secondary"
                onClick={() => {
                  // Reintento con el MISMO id: si en realidad llegó, el servidor no la repite.
                  setCola((c) => c.map((x) => (x.id === fallida.id ? { ...x, error: undefined } : x)))
                  void procesar()
                }}>Reintentar</button>
              <button type="button" className="btn-secondary"
                onClick={() => { setCola((c) => c.filter((x) => x.id !== fallida.id)); void procesar() }}>Descartar</button>
            </>
          ) : cola.length > 0 ? (
            <span className="text-[var(--color-text-muted)]">
              Subiendo {cola.length} foto{cola.length === 1 ? '' : 's'}…
            </span>
          ) : null}
          {aviso && <span className="text-[var(--color-warning)]">{aviso}</span>}
        </div>
      )}

      <input
        ref={archivo} type="file" accept={TIPOS_FOTO.join(',')} multiple hidden aria-label="Elegir fotos para el caso"
        onChange={(e) => { elegidos(Array.from(e.target.files ?? [])); e.target.value = '' }}
      />
    </section>
  )
}
