// Decisiones del caso: solo los botones que el servidor dice que ESTA persona
// puede usar ahora (`caso.acciones`). Cada decisión abre un panel acá mismo
// (no un modal: en el celular se ve completo) con el comentario y, si la
// decisión los necesita, los datos (movimiento entre sedes, informe con OT).
// El servidor vuelve a validar todo: permiso, estado, datos y versión.
import { useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import * as api from '../../api/casos'
import type { AccionDisponible, CasoDetalle } from '../../api/casos'
import { ReferenciaGarantias } from '../almacen/ReferenciaGarantias'
import { esCambioEntreTanto, mensajeErrorCaso } from './errores'
import { ESTADO_TEXTO } from './formato'

/** Datos que se piden junto con la decisión (los mismos campos del caso). */
const DATOS_DE_ACCION: Record<string, string[]> = {
  solicitar_movimiento: ['codigo', 'cantidad', 'sede_actual', 'sede_destino', 'motivo'],
  enviar_informe: ['solucion_aplicada', 'ot_numero', 'sin_ot'],
}

const PELIGROSAS = new Set(['rechazar_movimiento', 'cerrar_sin_tratamiento', 'devolver_informe'])

function inicial(caso: CasoDetalle, campos: string[]): Record<string, string | boolean> {
  const valores: Record<string, string | boolean> = {}
  for (const c of campos) {
    const v = (caso as unknown as Record<string, unknown>)[c]
    valores[c] = c === 'sin_ot' ? Boolean(v) : v === null || v === undefined ? '' : String(v)
  }
  if (campos.includes('codigo') && !valores.codigo && caso.sku) valores.codigo = caso.sku
  if (campos.includes('sede_destino') && !valores.sede_destino && valores.sede_actual) {
    valores.sede_destino = api.SEDES.find((s) => s !== valores.sede_actual) ?? ''
  }
  return valores
}

function PanelAccion({ caso, accion, onCerrar, onExito, onDesactualizado }: {
  caso: CasoDetalle; accion: AccionDisponible; onCerrar: () => void
  onExito: () => void
  /** 409: otra persona cambió el caso -- se recarga y el panel sigue abierto. */
  onDesactualizado: () => void
}) {
  const campos = DATOS_DE_ACCION[accion.accion] ?? []
  const [comentario, setComentario] = useState('')
  const [datos, setDatos] = useState(() => inicial(caso, campos))
  // La versión que la persona VIO al decidir; tras un 409 se usa la última.
  const version = useRef<number | null>(caso.version)
  // Mismo id en un reintento tras perder la red: el servidor no la repite.
  const clienteId = useRef(api.nuevoClienteId())
  const textoRef = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { textoRef.current?.focus() }, [])

  const enviar = useMutation({
    mutationFn: () => {
      const cuerpo: Record<string, unknown> = {}
      for (const c of campos) {
        const v = datos[c]
        cuerpo[c] = c === 'sin_ot' ? Boolean(v) : typeof v === 'string' && v.trim() === '' ? null : v
      }
      if (cuerpo.sin_ot) cuerpo.ot_numero = null
      return api.ejecutarAccion(caso.id, accion.accion, {
        version: version.current ?? caso.version,
        comentario: comentario.trim() || undefined,
        datos: campos.length ? cuerpo : undefined,
        cliente_id: clienteId.current,
      })
    },
    onSuccess: () => onExito(),
    onError: (error) => {
      if (esCambioEntreTanto(error)) {
        version.current = null
        clienteId.current = api.nuevoClienteId()
        onDesactualizado()
      }
    },
  })

  const falta = accion.comentario_obligatorio && !comentario.trim()
  const valor = (c: string) => (datos[c] as string) ?? ''
  const poner = (c: string, v: string | boolean) => setDatos((d) => ({ ...d, [c]: v }))

  return (
    <form
      className="section-enter flex flex-col gap-2 rounded-md border border-[var(--color-border)] p-3"
      aria-label={accion.etiqueta}
      onSubmit={(e) => { e.preventDefault(); if (!falta && !enviar.isPending) enviar.mutate() }}
    >
      <p className="text-sm font-semibold">
        {accion.etiqueta} <span className="font-normal text-[var(--color-text-muted)]">→ {ESTADO_TEXTO[accion.estado_nuevo] ?? accion.estado_nuevo}</span>
      </p>

      {accion.accion === 'solicitar_movimiento' && (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-xs">Código o SKU
            <input className="input-field text-base" maxLength={40} value={valor('codigo')} onChange={(e) => poner('codigo', e.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-xs">Cantidad
            <input className="input-field text-base" type="number" inputMode="numeric" min={1} max={100000}
              value={valor('cantidad')} onChange={(e) => poner('cantidad', e.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-xs">Sede actual
            <select className="input-field text-base" value={valor('sede_actual')} onChange={(e) => poner('sede_actual', e.target.value)}>
              <option value="">Elegir…</option>
              {api.SEDES.map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs">Sede de destino
            <select className="input-field text-base" value={valor('sede_destino')} onChange={(e) => poner('sede_destino', e.target.value)}>
              <option value="">Elegir…</option>
              {api.SEDES.map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs sm:col-span-2">Motivo del movimiento
            <input className="input-field text-base" maxLength={300} value={valor('motivo')} onChange={(e) => poner('motivo', e.target.value)} />
          </label>
        </div>
      )}

      {accion.accion === 'enviar_informe' && (
        <div className="flex flex-col gap-2">
          <label className="flex flex-col gap-1 text-xs">Solución aplicada
            <textarea className="input-field text-base" rows={3} maxLength={2000} value={valor('solucion_aplicada')}
              onChange={(e) => poner('solucion_aplicada', e.target.value)} />
          </label>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-xs">N° de Orden de Trabajo
              <input className="input-field text-base" maxLength={40} disabled={Boolean(datos.sin_ot)}
                value={valor('ot_numero')} onChange={(e) => poner('ot_numero', e.target.value)} />
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={Boolean(datos.sin_ot)} onChange={(e) => poner('sin_ot', e.target.checked)} />
              Este caso no lleva OT
            </label>
          </div>
          {!datos.sin_ot && <ReferenciaGarantias tipo="OT" numero={valor('ot_numero')} />}
        </div>
      )}

      <label className="flex flex-col gap-1 text-xs">
        {accion.comentario_obligatorio ? 'Comentario o motivo (obligatorio)' : 'Comentario (opcional)'}
        <textarea ref={textoRef} className="input-field text-base" rows={2} maxLength={2000} value={comentario}
          placeholder="Puedes mencionar con @USUARIO" onChange={(e) => setComentario(e.target.value)} />
      </label>

      {enviar.isError && (
        <p role="alert" className="text-sm text-[var(--color-danger)]">{mensajeErrorCaso(enviar.error)}</p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onCerrar} disabled={enviar.isPending}>Cancelar</button>
        <button type="submit" className={PELIGROSAS.has(accion.accion) ? 'btn-danger' : 'btn-primary'} disabled={falta || enviar.isPending}>
          {enviar.isPending ? 'Guardando…' : `Confirmar: ${accion.etiqueta}`}
        </button>
      </div>
    </form>
  )
}

export function AccionesCaso({ caso, onCambio }: { caso: CasoDetalle; onCambio: () => void }) {
  const [abierta, setAbierta] = useState<string | null>(null)
  // Si otra persona movió el caso, la decisión abierta puede ya no existir.
  const accion = caso.acciones.find((a) => a.accion === abierta)
  const yaNoDisponible = abierta !== null && !accion

  if (caso.acciones.length === 0 && !yaNoDisponible) {
    return caso.estado === 'CERRADO' ? null : (
      <p className="text-sm text-[var(--color-text-muted)]">
        Ahora no hay decisiones a tu cargo en este caso. Puedes comentar, mencionar y agregar fotos.
      </p>
    )
  }
  return (
    <section className="flex flex-col gap-2" aria-label="Decisiones del caso">
      <div className="flex flex-wrap gap-2">
        {caso.acciones.map((a) => (
          <button key={a.accion} type="button" aria-expanded={abierta === a.accion}
            className={abierta === a.accion ? 'btn-primary' : PELIGROSAS.has(a.accion) ? 'btn-secondary text-[var(--color-danger)]' : 'btn-secondary'}
            onClick={() => setAbierta((v) => (v === a.accion ? null : a.accion))}>
            {a.etiqueta}
          </button>
        ))}
      </div>
      {yaNoDisponible && (
        <p role="status" className="text-sm text-[var(--color-warning)]">
          Otra persona cambió el estado del caso: esa decisión ya no corresponde.{' '}
          <button type="button" className="underline" onClick={() => setAbierta(null)}>Entendido</button>
        </p>
      )}
      {accion && (
        <PanelAccion key={accion.accion} caso={caso} accion={accion} onCerrar={() => setAbierta(null)}
          onExito={() => { setAbierta(null); onCambio() }} onDesactualizado={onCambio} />
      )}
    </section>
  )
}
