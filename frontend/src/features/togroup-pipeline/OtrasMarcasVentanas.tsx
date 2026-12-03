import { useRef, useState, type ReactNode } from 'react'
import { miniaturaUrl } from '../../api/fotosFuentes'
import { ErrorBanner, ImagenCargando } from '../../components/feedback/StateViews'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { capturaDe, CLASE_FOTOS, escogidas, GRUPOS, PDF, type Textos } from './otrasMarcas'
import { TONOS } from './togroupPipelineShared'
import type { OtrasMarcasDetalle, OtrasMarcasFoto, OtrasMarcasGrupo, OtrasMarcasTraer } from '../../types/api'

function Ventana({ titulo, onCerrar, children }: { titulo: string; onCerrar: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref, onCerrar)
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onCerrar}>
      <div
        ref={ref} role="dialog" aria-modal="true" aria-label={titulo} onClick={(e) => e.stopPropagation()}
        className="card-surface modal-enter max-h-[88vh] w-full max-w-3xl space-y-4 overflow-y-auto break-words"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">{titulo}</h2>
          <button type="button" className="btn-secondary" onClick={onCerrar}>Cerrar</button>
        </div>
        {children}
      </div>
    </div>
  )
}

/** Una foto de CCA; si es de otro packing (prestada) lo dice. */
export function Miniatura({ modelo, tipo, f, propio }: {
  modelo: string
  tipo: OtrasMarcasGrupo
  f: OtrasMarcasFoto
  propio: string
}) {
  return (
    <>
      {f.v === PDF ? (
        <span className="grid h-full w-full place-items-center text-sm font-semibold">PDF</span>
      ) : (
        <ImagenCargando
          className="h-full w-full object-cover" alt="" loading="lazy"
          src={miniaturaUrl(capturaDe(f.packing_id), modelo, tipo, f.indice, f.v, true)}
        />
      )}
      {f.packing_id !== propio && (
        <span className="absolute bottom-1 left-1 rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] px-1.5 text-[0.6875rem]">
          {f.packing_id}
        </span>
      )}
    </>
  )
}

/** Exactamente lo que se le manda a la IA: se revisa antes de enviar. */
export function VistaPrevia({ d, textos, faltan, ia, enviando, error, onCerrar, onEnviar }: {
  d: OtrasMarcasDetalle
  textos: Required<Textos>
  faltan: string[]
  ia: string
  enviando: boolean
  error: unknown
  onCerrar: () => void
  onEnviar: () => void
}) {
  const sin = [!textos.peso.trim() && 'peso', !textos.medida.trim() && 'medida'].filter(Boolean)
  return (
    <Ventana titulo={`Esto recibe ${ia} · ${d.modelo}`} onCerrar={onCerrar}>
      <div className="space-y-1">
        <h3 className="font-semibold">Nota</h3>
        <p className="whitespace-pre-wrap rounded-md border border-[var(--color-border)] p-3 text-sm">
          {textos.nota.trim() || 'Sin nota'}
        </p>
      </div>
      {GRUPOS.map(({ tipo, nombre }) => {
        const fotos = escogidas(d, tipo)
        return (
          <div key={tipo} className="space-y-2">
            <h3 className="font-semibold">
              {nombre} <span className="text-sm font-normal text-[var(--color-text-muted)]">{fotos.length}</span>
            </h3>
            {fotos.length === 0 && <p className="text-sm text-[var(--color-text-muted)]">Ninguna</p>}
            <div className={CLASE_FOTOS}>
              {fotos.map((f) => (
                <div
                  key={`${f.packing_id}:${f.v}`}
                  className="relative aspect-square overflow-hidden rounded-md border-2 border-[var(--color-info)] bg-[var(--color-neutral-bg)]"
                >
                  <Miniatura modelo={d.modelo} tipo={tipo} f={f} propio={d.packing_id} />
                </div>
              ))}
            </div>
          </div>
        )
      })}
      <div className="space-y-1">
        <h3 className="font-semibold">Peso y medida</h3>
        <p className="text-sm">
          {textos.peso.trim() ? `${textos.peso.trim()} kg` : 'Sin peso'} ·{' '}
          {textos.medida.trim() ? `${textos.medida.trim()} cm` : 'Sin medida'}
        </p>
      </div>
      {faltan.length > 0 ? (
        <p className={`rounded-md border p-3 text-sm ${TONOS.warning}`}>No se puede enviar: falta {faltan.join(' y ')}.</p>
      ) : sin.length > 0 && (
        <p className={`rounded-md border p-3 text-sm ${TONOS.warning}`}>
          Sin {sin.join(' ni ')} aparte. Si está en la nota, la IA lo toma de ahí; si no, queda vacío.
        </p>
      )}
      {error !== null && <ErrorBanner error={error} />}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onCerrar}>Volver a editar</button>
        {faltan.length === 0 && (
          <button type="button" className="btn-primary" aria-busy={enviando} disabled={enviando} onClick={onEnviar}>
            Enviar a la IA
          </button>
        )}
      </div>
    </Ventana>
  )
}

/** «Usar un packing anterior»: él elige qué traer. */
export function PackingAnterior({ d, tengoNota, ocupado, error, onCerrar, onUsar }: {
  d: OtrasMarcasDetalle
  tengoNota: boolean
  ocupado: boolean
  error: unknown
  onCerrar: () => void
  onUsar: (body: OtrasMarcasTraer) => void
}) {
  const [desde, setDesde] = useState(d.anteriores[0].packing_id)
  const [conNota, setConNota] = useState(true)
  const [grupos, setGrupos] = useState<OtrasMarcasGrupo[]>([])
  const [reemplazar, setReemplazar] = useState(false)
  const a = d.anteriores.find((x) => x.packing_id === desde) ?? d.anteriores[0]
  const hayNota = a.nota.trim() !== ''
  const elegidos = grupos.filter((g) => a.fotos[g] > 0)
  const traeNota = conNota && hayNota
  return (
    <Ventana titulo="Usar un packing anterior" onCerrar={onCerrar}>
      <label className="flex flex-wrap items-center gap-2 text-sm">
        {d.modelo} también llegó en
        <select className="input-field w-auto" value={a.packing_id} onChange={(e) => setDesde(e.target.value)}>
          {d.anteriores.map((x) => <option key={x.packing_id}>{x.packing_id}</option>)}
        </select>
      </label>
      <div className="space-y-1 text-sm">
        <label className="flex min-h-11 items-center gap-2">
          <input type="checkbox" checked={traeNota} disabled={!hayNota} onChange={(e) => setConNota(e.target.checked)} />
          Nota{!hayNota && ' (no tiene)'}
        </label>
        {hayNota && <p className="whitespace-pre-wrap rounded-md border border-[var(--color-border)] p-3">{a.nota}</p>}
        {GRUPOS.map(({ tipo, nombre }) => (
          <label key={tipo} className="flex min-h-11 items-center gap-2">
            <input
              type="checkbox" checked={elegidos.includes(tipo)} disabled={a.fotos[tipo] === 0}
              onChange={(e) => setGrupos((g) => (e.target.checked ? [...g, tipo] : g.filter((x) => x !== tipo)))}
            />
            {nombre} ({a.fotos[tipo]} {a.fotos[tipo] === 1 ? 'foto' : 'fotos'})
          </label>
        ))}
      </div>
      {traeNota && tengoNota && (
        <fieldset className={`space-y-1 rounded-md border p-3 text-sm ${TONOS.warning}`}>
          <legend className="sr-only">Qué hacer con la nota que ya tienes</legend>
          <p>Ya tienes una nota.</p>
          <label className="flex min-h-11 items-center gap-2">
            <input type="radio" name="modo-nota" checked={!reemplazar} onChange={() => setReemplazar(false)} />
            Agregar la anterior debajo
          </label>
          <label className="flex min-h-11 items-center gap-2">
            <input type="radio" name="modo-nota" checked={reemplazar} onChange={() => setReemplazar(true)} />
            Reemplazar la mía por la anterior
          </label>
        </fieldset>
      )}
      <p className="text-sm text-[var(--color-text-muted)]">
        Las fotos se usan solo para esta ficha. No pasan al packing nuevo.
      </p>
      {error !== null && <ErrorBanner error={error} />}
      <div className="flex justify-end">
        <button
          type="button" className="btn-primary" aria-busy={ocupado}
          disabled={ocupado || (!traeNota && elegidos.length === 0)}
          onClick={() => onUsar({ desde: a.packing_id, grupos: elegidos, con_nota: traeNota, reemplazar_nota: reemplazar })}
        >
          Usar lo elegido
        </button>
      </div>
    </Ventana>
  )
}
