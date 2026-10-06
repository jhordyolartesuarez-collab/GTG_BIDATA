// Actividad del caso: TODO en un solo hilo (comentarios, decisiones, datos
// cambiados, fotos) en vez de conversaciones sueltas, y el cuadro para
// comentar con @menciones.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as api from '../../api/casos'
import type { CasoDetalle, EventoCaso } from '../../api/casos'
import { describirCambios, describirEvento, ESTADO_TEXTO, fechaHora, trozosConMenciones } from './formato'
import { mensajeErrorCaso } from './errores'

function Evento({ e, casoId }: { e: EventoCaso; casoId: number }) {
  const esComentario = e.tipo === 'COMENTARIO'
  const cambios = describirCambios(e.cambios)
  return (
    <li className={`rounded-md p-2 text-sm ${esComentario ? 'bg-[var(--color-surface)]' : 'bg-[var(--color-neutral-bg)]'}`}
      data-evento-id={e.id}>
      <p className="text-xs text-[var(--color-text-muted)]">
        <strong className="text-[var(--color-text)]">{e.usuario}</strong> {describirEvento(e)} · {fechaHora(e.creado_at)}
      </p>
      {e.estado_anterior && e.estado_nuevo && e.estado_anterior !== e.estado_nuevo && (
        <p className="text-xs">{ESTADO_TEXTO[e.estado_anterior] ?? e.estado_anterior} → <strong>{ESTADO_TEXTO[e.estado_nuevo] ?? e.estado_nuevo}</strong></p>
      )}
      {e.comentario && (
        <p className="mt-1 whitespace-pre-wrap break-words">
          {trozosConMenciones(e.comentario, e.menciones).map((t, i) => t.mencion
            ? <mark key={i} className="rounded bg-[var(--color-info-bg)] px-0.5 font-medium text-[var(--color-text)]">{t.texto}</mark>
            : <span key={i}>{t.texto}</span>)}
        </p>
      )}
      {cambios.length > 0 && (
        <ul className="mt-1 list-inside list-disc text-xs">{cambios.map((c) => <li key={c}>{c}</li>)}</ul>
      )}
      {e.tipo === 'EVIDENCIA' && <span className="sr-only">Foto en el caso {casoId}</span>}
    </li>
  )
}

/** "@ml" al final de lo escrito -> sugerencias de participantes. */
function mencionEnCurso(texto: string, cursor: number): { inicio: number; prefijo: string } | null {
  const m = /(^|\s)@([A-Za-z0-9_.-]{0,40})$/.exec(texto.slice(0, cursor))
  return m ? { inicio: cursor - m[2].length - 1, prefijo: m[2].toLowerCase() } : null
}

export function ActividadCaso({ caso, yo, onComentado }: { caso: CasoDetalle; yo: string; onComentado: () => void }) {
  const [texto, setTexto] = useState('')
  const [cursor, setCursor] = useState(0)
  // Un envío que falló por la red se reintenta con el MISMO id: el servidor no lo duplica.
  const clienteId = useRef<string>(api.nuevoClienteId())
  const ultimaPresencia = useRef(0)
  const lista = useRef<HTMLOListElement>(null)
  const cerrado = caso.estado === 'CERRADO'

  const enviar = useMutation({
    mutationFn: (t: string) => api.comentar(caso.id, t, clienteId.current),
    onSuccess: () => {
      setTexto('')
      clienteId.current = api.nuevoClienteId()
      void api.marcarPresencia(caso.id, false).catch(() => undefined)
      onComentado()
    },
  })

  const sugerencias = useMemo(() => {
    const m = mencionEnCurso(texto, cursor)
    if (!m) return []
    return caso.participantes.filter((p) => p.username !== yo && p.username.toLowerCase().startsWith(m.prefijo)).slice(0, 6)
  }, [texto, cursor, caso.participantes, yo])

  useEffect(() => {
    lista.current?.lastElementChild?.scrollIntoView?.({ block: 'nearest' })
  }, [caso.eventos.length])

  function escribir(valor: string, pos: number) {
    setTexto(valor)
    setCursor(pos)
    const ahora = Date.now()
    if (valor.trim() && ahora - ultimaPresencia.current > 3000) {
      ultimaPresencia.current = ahora
      void api.marcarPresencia(caso.id, true).catch(() => undefined)
    }
  }

  function elegir(nombre: string) {
    const m = mencionEnCurso(texto, cursor)
    if (!m) return
    const nuevo = `${texto.slice(0, m.inicio)}@${nombre} ${texto.slice(cursor)}`
    setTexto(nuevo)
    setCursor(m.inicio + nombre.length + 2)
  }

  function teclas(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      if (sugerencias.length === 1) return elegir(sugerencias[0].username)
      if (texto.trim() && !enviar.isPending) enviar.mutate(texto.trim())
    }
  }

  return (
    <section className="card-surface flex flex-col gap-2 p-3" aria-label="Actividad del caso">
      <h2 className="text-base font-semibold">Actividad</h2>
      <ol ref={lista} className="flex max-h-[60vh] flex-col gap-1.5 overflow-y-auto" aria-live="polite">
        {caso.eventos.map((e) => <Evento key={e.id} e={e} casoId={caso.id} />)}
      </ol>
      {cerrado ? (
        <p className="text-sm text-[var(--color-text-muted)]">El caso está cerrado: ya no recibe comentarios.</p>
      ) : (
        <form className="relative flex flex-col gap-1" onSubmit={(e) => { e.preventDefault(); if (texto.trim()) enviar.mutate(texto.trim()) }}>
          <label htmlFor={`comentario-${caso.id}`} className="sr-only">Comentario</label>
          <textarea
            id={`comentario-${caso.id}`} className="input-field min-h-[4.5rem] w-full" maxLength={2000}
            placeholder="Escribe un comentario. Usa @ para mencionar (ej. @JSERNA)."
            value={texto} onKeyDown={teclas}
            onChange={(e) => escribir(e.target.value, e.target.selectionStart ?? e.target.value.length)}
            onClick={(e) => setCursor(e.currentTarget.selectionStart ?? 0)}
            onBlur={() => void api.marcarPresencia(caso.id, false).catch(() => undefined)}
          />
          {sugerencias.length > 0 && (
            <ul role="listbox" aria-label="Mencionar a" className="absolute bottom-full left-0 z-10 mb-1 w-56 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-1 shadow-lg">
              {sugerencias.map((p) => (
                <li key={p.username}>
                  <button type="button" role="option" aria-selected="false" className="w-full rounded px-2 py-1 text-left text-sm hover:bg-[var(--color-neutral-bg)]"
                    onMouseDown={(e) => e.preventDefault()} onClick={() => elegir(p.username)}>
                    @{p.username} <span className="text-xs text-[var(--color-text-muted)]">{p.permisos.includes('AUTORIDAD_CASOS') ? 'autoridad del caso' : p.permisos.includes('INFORMES_OT') ? 'informes y OT' : p.role === 'ADMINISTRADOR' ? 'administración' : 'calidad'}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {enviar.isError && (
            <p role="alert" className="text-sm text-[var(--color-danger)]">
              No se envió: {mensajeErrorCaso(enviar.error)} Tu texto sigue acá; vuelve a tocar Enviar (no se duplicará).
            </p>
          )}
          <div className="flex justify-end">
            <button type="submit" className="btn-primary" disabled={!texto.trim() || enviar.isPending}>
              {enviar.isPending ? 'Enviando…' : 'Enviar'}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
