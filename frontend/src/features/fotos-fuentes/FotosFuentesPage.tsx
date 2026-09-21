// Fotos del equipo como fuentes TOGroup (productos sin portal). Pensada para
// celular: el <input capture> abre la cámara nativa, sin escribir nada salvo
// el modelo. El servidor arma MODELO_MAN / MODELO_ESPEC / MODELO_ALLI.
import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { TipoFuente } from '../../api/fotosFuentes'
import { ErrorBanner } from '../../components/feedback/StateViews'

const BLOQUES: { tipo: TipoFuente; titulo: string; ayuda: string }[] = [
  { tipo: 'MAN', titulo: 'Manual', ayuda: 'Una foto por página, en orden.' },
  { tipo: 'ESPEC', titulo: 'Especificaciones', ayuda: 'Placa, sticker o etiqueta del producto.' },
  { tipo: 'ALLI', titulo: 'Producto', ayuda: 'Una o varias fotos del producto (la primera es la principal).' },
]

function Bloque({ modelo, tipo, titulo, ayuda }: { modelo: string; tipo: TipoFuente; titulo: string; ayuda: string }) {
  const qc = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const { data } = useQuery({ queryKey: ['fotos-fuentes', modelo], queryFn: () => api.verFotos(modelo) })
  const cambiar = (estado: api.EstadoFotos) => qc.setQueryData(['fotos-fuentes', modelo], estado)
  const subir = useMutation({ mutationFn: (f: File) => api.agregarFoto(modelo, tipo, f), onSuccess: cambiar })
  const borrar = useMutation({ mutationFn: (i: number) => api.eliminarFoto(modelo, tipo, i), onSuccess: cambiar })
  const { fotos = 0, portal = false } = data?.[tipo] ?? {}
  const error = subir.error ?? borrar.error

  return (
    <section className="card-surface">
      <h2 className="text-base font-semibold">{titulo}</h2>
      <p className="text-sm text-[var(--color-text-muted)]">{ayuda}</p>
      {portal ? (
        <p className="mt-2 text-sm">Ya viene de un portal: no se sobreescribe.</p>
      ) : (
        <>
          <input
            ref={input}
            type="file"
            accept="image/*"
            capture="environment"
            multiple
            hidden
            onChange={async (e) => {
              // Secuencial: cada foto reconstruye el PDF, en paralelo se pisarían.
              for (const f of Array.from(e.target.files ?? [])) await subir.mutateAsync(f).catch(() => undefined)
              e.target.value = ''
            }}
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button type="button" className="btn-secondary" disabled={subir.isPending} onClick={() => input.current?.click()}>
              {subir.isPending ? 'Subiendo…' : '📷 Tomar foto'}
            </button>
            <span className="text-sm">{fotos} foto(s)</span>
            {fotos > 0 && (
              <button
                type="button"
                className="btn-secondary"
                disabled={borrar.isPending}
                onClick={() => borrar.mutate(fotos - 1)}
              >
                Deshacer última
              </button>
            )}
          </div>
        </>
      )}
      {error && <ErrorBanner error={error} />}
    </section>
  )
}

export function FotosFuentesPage() {
  const [texto, setTexto] = useState('')
  const [modelo, setModelo] = useState('')
  return (
    <div className="mx-auto flex max-w-xl flex-col gap-3">
      <h1 className="text-xl font-semibold">Fotos de fuentes</h1>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          setModelo(texto.trim().toUpperCase())
        }}
      >
        <input
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Modelo"
          autoCapitalize="characters"
          className="min-h-11 flex-1 rounded-md border border-[var(--color-border)] bg-transparent px-3 text-base"
        />
        <button type="submit" className="btn-secondary">Abrir</button>
      </form>
      {modelo && BLOQUES.map((b) => <Bloque key={`${modelo}-${b.tipo}`} modelo={modelo} {...b} />)}
    </div>
  )
}
