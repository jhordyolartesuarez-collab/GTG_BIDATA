// Movimientos del kardex en tabla (escritorio) que se lee también en celular
// (scroll horizontal). El encargado puede anular un movimiento: queda a la vista
// como otro movimiento, nunca se borra.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import type { Movimiento } from '../../api/almacen'
import { describeApiError } from '../../components/feedback/StateViews'
import { TIPO_TEXTO, cantidadConSigno, referenciaTexto } from './comun'
import { ListaViva } from '../../components/common/ListaViva'

export function TablaMovimientos({ movimientos, esAlmacen, conRepuesto = false }: {
  movimientos: Movimiento[]
  esAlmacen: boolean
  conRepuesto?: boolean
}) {
  const [anulando, setAnulando] = useState<number | null>(null)
  return (
    <div className="table-shell overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-[var(--color-text-muted)]">
            <th className="p-2">Fecha</th>
            {conRepuesto && <th className="p-2">Repuesto</th>}
            <th className="p-2">Tipo</th>
            <th className="p-2 text-right">Cant.</th>
            {!conRepuesto && <th className="p-2 text-right">Saldo</th>}
            <th className="p-2">Motivo</th>
            <th className="p-2">Referencia</th>
            <th className="p-2">Solicitante</th>
            <th className="p-2">Registró</th>
            {esAlmacen && <th className="p-2" />}
          </tr>
        </thead>
        <ListaViva como="tbody">
          {movimientos.map((m) => (
            <tr key={m.id} className={`border-t border-[var(--color-border)] align-top ${m.anulado_por ? 'opacity-50' : ''}`}>
              <td className="whitespace-nowrap p-2">{m.fecha}</td>
              {conRepuesto && (
                <td className="p-2">
                  <Link to={`/almacen/kardex/${encodeURIComponent(m.codigo)}`} className="underline">{m.codigo}</Link>{' '}
                  <span className="text-xs text-[var(--color-text-muted)]">{m.descripcion}</span>
                </td>
              )}
              <td className="whitespace-nowrap p-2">
                {TIPO_TEXTO[m.tipo]}
                {m.anula_id && <span className="text-xs"> de #{m.anula_id}</span>}
                {m.anulado_por && <span className="text-xs"> (anulado)</span>}
                {m.solicitud_id && <Link to={`/almacen/solicitudes/${m.solicitud_id}`} className="block text-xs underline">solicitud #{m.solicitud_id}</Link>}
              </td>
              <td className={`p-2 text-right font-semibold ${m.cantidad < 0 ? 'text-[var(--color-danger)]' : 'text-[var(--color-success)]'}`}>{cantidadConSigno(m)}</td>
              {!conRepuesto && <td className="p-2 text-right">{m.saldo_despues}</td>}
              <td className="p-2 text-xs">{m.motivo?.toLowerCase() ?? '-'}</td>
              <td className="max-w-56 p-2 text-xs">{referenciaTexto(m)}</td>
              <td className="p-2 text-xs">{m.solicitante ?? '-'}</td>
              <td className="whitespace-nowrap p-2 text-xs">{m.registrado_por}<span className="block text-[var(--color-text-muted)]">#{m.id}</span></td>
              {esAlmacen && (
                <td className="p-2">
                  {m.tipo !== 'ANULACION' && !m.anulado_por && (
                    anulando === m.id
                      ? <FormAnular id={m.id} onListo={() => setAnulando(null)} />
                      : <button type="button" className="btn-secondary px-2 text-xs" onClick={() => setAnulando(m.id)}>Anular</button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </ListaViva>
      </table>
    </div>
  )
}

export function FormAnular({ id, onListo }: { id: number; onListo: () => void }) {
  const qc = useQueryClient()
  const [nota, setNota] = useState('')
  const anular = useMutation({
    meta: { visto: true },
    mutationFn: () => api.anularMovimiento(id, nota.trim()),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['almacen'] })
      onListo()
    },
  })
  return (
    <form className="flex min-w-48 flex-col gap-1" onSubmit={(e) => { e.preventDefault(); anular.mutate() }}>
      <input autoFocus className="input-field text-sm" placeholder="Motivo de la anulación" value={nota} onChange={(e) => setNota(e.target.value)} />
      <div className="flex gap-1">
        <button type="submit" className="btn-danger px-2 text-xs" disabled={!nota.trim() || anular.isPending}>Anular #{id}</button>
        <button type="button" className="btn-secondary px-2 text-xs" onClick={onListo}>Volver</button>
      </div>
      {anular.isError && <p role="alert" className="text-xs text-[var(--color-danger)]">{describeApiError(anular.error)}</p>}
    </form>
  )
}
