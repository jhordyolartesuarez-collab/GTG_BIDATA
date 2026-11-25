// Datos del caso. Cada persona ve todos; solo puede cambiar los que el
// servidor le habilita en este estado (`caso.campos_editables`). Se manda
// solo lo que cambió, con la versión que se vio al empezar a editar: si otra
// persona guardó entre tanto, el servidor responde 409 y no se pisa nada.
import { useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as api from '../../api/casos'
import type { CasoDetalle } from '../../api/casos'
import { ReferenciaGarantias } from '../almacen/ReferenciaGarantias'
import { esCambioEntreTanto, mensajeErrorCaso } from './errores'
import { fechaHora } from './formato'

type Valores = Record<string, string | boolean>

const GRUPOS: { titulo: string; campos: string[] }[] = [
  { titulo: 'Producto', campos: ['codigo', 'sku', 'descripcion', 'cantidad'] },
  { titulo: 'Sedes y motivo', campos: ['sede_actual', 'sede_destino', 'motivo'] },
  { titulo: 'Observación', campos: ['observacion'] },
  { titulo: 'Gestión', campos: ['prioridad', 'responsable'] },
  { titulo: 'Solución', campos: ['solucion_propuesta', 'solucion_aplicada', 'ot_numero', 'sin_ot'] },
]

const LARGOS = new Set(['descripcion', 'motivo', 'observacion', 'solucion_propuesta', 'solucion_aplicada'])

function valoresDe(caso: CasoDetalle, campos: string[]): Valores {
  const fila = caso as unknown as Record<string, unknown>
  return Object.fromEntries(campos.map((c) => {
    const v = fila[c]
    return [c, c === 'sin_ot' ? Boolean(v) : v === null || v === undefined ? '' : String(v)]
  }))
}

function mostrar(caso: CasoDetalle, campo: string): string {
  const v = (caso as unknown as Record<string, unknown>)[campo]
  if (campo === 'sin_ot') return v ? 'Sí (no lleva OT)' : 'No'
  if (v === null || v === undefined || v === '') return '—'
  return String(v)
}

function Control({ campo, valor, poner, caso }: {
  campo: string; valor: string | boolean; poner: (v: string | boolean) => void; caso: CasoDetalle
}) {
  const etiqueta = api.ETIQUETAS_CAMPO[campo] ?? campo
  if (campo === 'sin_ot') {
    return (
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={Boolean(valor)} onChange={(e) => poner(e.target.checked)} /> Este caso no lleva OT
      </label>
    )
  }
  if (campo === 'sede_actual' || campo === 'sede_destino' || campo === 'prioridad' || campo === 'responsable') {
    const opciones: string[] = campo === 'prioridad' ? [...api.PRIORIDADES]
      : campo === 'responsable' ? caso.participantes.map((p) => p.username) : [...api.SEDES]
    return (
      <select aria-label={etiqueta} className="input-field text-base" value={String(valor)} onChange={(e) => poner(e.target.value)}>
        {campo !== 'prioridad' && <option value="">—</option>}
        {opciones.map((o) => <option key={o}>{o}</option>)}
      </select>
    )
  }
  if (LARGOS.has(campo)) {
    return (
      <textarea aria-label={etiqueta} className="input-field text-base" rows={campo === 'observacion' ? 4 : 2}
        maxLength={campo === 'descripcion' || campo === 'motivo' ? 300 : 2000} value={String(valor)} onChange={(e) => poner(e.target.value)} />
    )
  }
  return (
    <input aria-label={etiqueta} className="input-field text-base" value={String(valor)}
      type={campo === 'cantidad' ? 'number' : 'text'} inputMode={campo === 'cantidad' ? 'numeric' : undefined}
      min={campo === 'cantidad' ? 1 : undefined} maxLength={40} onChange={(e) => poner(e.target.value)} />
  )
}

interface Base { version: number; valores: Valores }

const textoValor = (v: string | boolean | undefined) => (v === true ? 'sí' : v === false ? 'no' : v ? `«${v}»` : 'vacío')

export function DatosCaso({ caso, onCambio }: { caso: CasoDetalle; onCambio: () => void }) {
  const editables = caso.campos_editables
  const [editando, setEditando] = useState(false)
  const [valores, setValores] = useState<Valores>({})
  // Lo que había en el servidor al empezar a editar (o al volver a confirmar tras un 409).
  const [base, setBase] = useState<Base | null>(null)
  const clienteId = useRef(api.nuevoClienteId())

  const delServidor = valoresDe(caso, editables)
  const editados = base ? Object.keys(valores).filter((c) => valores[c] !== base.valores[c]) : []
  // Lo mismo que estoy editando, cambiado por otra persona a otro valor: se muestra antes de pisarlo.
  const pisados = base ? editados.filter((c) => delServidor[c] !== base.valores[c] && delServidor[c] !== valores[c]) : []
  const cambiadoEntreTanto = editando && base !== null && base.version !== caso.version

  const empezar = () => {
    setBase({ version: caso.version, valores: delServidor })
    clienteId.current = api.nuevoClienteId()
    setValores(delServidor)
    setEditando(true)
  }

  const guardar = useMutation({
    mutationFn: ({ desde, nuevos }: { desde: Base; nuevos: Valores }) => {
      const cambios: Record<string, unknown> = {}
      for (const [c, v] of Object.entries(nuevos)) {
        if (v === desde.valores[c]) continue
        cambios[c] = typeof v === 'string' && v.trim() === '' ? null : v
      }
      if (Object.keys(cambios).length === 0) return Promise.resolve(null)
      // Solo viajan los campos tocados, con la versión de `desde`: si otra
      // persona guardó después, el servidor responde 409 y no se pisa nada.
      return api.editarDatos(caso.id, desde.version, cambios, clienteId.current)
    },
    onSuccess: () => {
      setEditando(false)
      onCambio()
    },
    onError: (error) => {
      if (esCambioEntreTanto(error)) onCambio()
    },
  })

  const confirmar = () => {
    if (!base) return
    if (guardar.isError && esCambioEntreTanto(guardar.error)) {
      // Segundo clic tras ver el aviso: sobre lo último del servidor, solo con lo que tocó esta persona.
      const desde = { version: caso.version, valores: delServidor }
      const nuevos = { ...delServidor, ...Object.fromEntries(editados.map((c) => [c, valores[c]])) }
      setBase(desde)
      setValores(nuevos)
      guardar.mutate({ desde, nuevos })
      return
    }
    guardar.mutate({ desde: base, nuevos: valores })
  }

  return (
    <section className="card-surface flex flex-col gap-3 p-3" aria-label="Datos del caso">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold">Datos del caso</h2>
        {editables.length > 0 && !editando && (
          <button type="button" className="btn-secondary text-sm" onClick={empezar}>Editar datos</button>
        )}
      </div>

      {cambiadoEntreTanto && (
        <div role="status" className="rounded-md bg-[var(--color-warning-bg)] p-2 text-sm text-[var(--color-warning)]">
          {pisados.length === 0 ? (
            <p>Otra persona cambió este caso mientras editabas. Lo que tú cambiaste no toca lo suyo.</p>
          ) : (
            <>
              <p>Otra persona cambió lo mismo que estás editando:</p>
              <ul className="list-inside list-disc">
                {pisados.map((c) => (
                  <li key={c}>{api.ETIQUETAS_CAMPO[c] ?? c}: ahora es {textoValor(delServidor[c])}; tú pusiste {textoValor(valores[c])}</li>
                ))}
              </ul>
              <p>Si vuelves a guardar, queda lo tuyo.</p>
            </>
          )}
        </div>
      )}

      <dl className="grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-2">
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Packing / Modelo</dt>
          <dd className="text-sm font-medium">{caso.packing_id} · {caso.modelo}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--color-text-muted)]">Abierto por</dt>
          <dd className="text-sm">{caso.creado_por} · {fechaHora(caso.creado_at)}</dd>
        </div>
      </dl>

      {GRUPOS.map((g) => (
        <fieldset key={g.titulo} className="flex flex-col gap-2 border-t border-[var(--color-border)] pt-2">
          <legend className="text-xs font-semibold uppercase tracking-wide text-[var(--color-text-muted)]">{g.titulo}</legend>
          <dl className="grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-2">
            {g.campos.map((c) => {
              const editable = editando && editables.includes(c)
              return (
                <div key={c} className={LARGOS.has(c) ? 'sm:col-span-2' : ''}>
                  <dt className="text-xs text-[var(--color-text-muted)]">{api.ETIQUETAS_CAMPO[c] ?? c}</dt>
                  <dd className="whitespace-pre-wrap break-words text-sm">
                    {editable
                      ? <Control campo={c} caso={caso} valor={(editados.includes(c) ? valores[c] : delServidor[c]) ?? ''}
                          poner={(v) => setValores((x) => ({ ...x, [c]: v }))} />
                      : mostrar(caso, c)}
                  </dd>
                </div>
              )
            })}
          </dl>
        </fieldset>
      ))}

      <ReferenciaGarantias tipo="OT" numero={editando && editables.includes('ot_numero') ? String(valores.ot_numero ?? '') : caso.ot_numero} />

      {(caso.visto_bueno_por || caso.cerrado_por) && (
        <dl className="grid grid-cols-1 gap-2 border-t border-[var(--color-border)] pt-2 sm:grid-cols-2">
          {caso.visto_bueno_por && (
            <div>
              <dt className="text-xs text-[var(--color-text-muted)]">Visto bueno final</dt>
              <dd className="text-sm">{caso.visto_bueno_por} · {fechaHora(caso.visto_bueno_at)}</dd>
            </div>
          )}
          {caso.cerrado_por && (
            <div>
              <dt className="text-xs text-[var(--color-text-muted)]">Cerrado</dt>
              <dd className="text-sm">{caso.cerrado_por} · {fechaHora(caso.cerrado_at)}</dd>
            </div>
          )}
        </dl>
      )}

      {editando && (
        <div className="flex flex-col gap-2">
          {guardar.isError && <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeErrorCaso(guardar.error)}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" disabled={guardar.isPending}
              onClick={() => { setEditando(false); guardar.reset() }}>Cancelar</button>
            <button type="button" className="btn-primary" disabled={guardar.isPending} onClick={confirmar}>
              {guardar.isPending ? 'Guardando…' : 'Guardar datos'}
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
