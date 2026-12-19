// Control Packing UL (2026-10-19): el dashboard que reemplaza al Excel "Control
// Packing 2026". Lo arma el servidor (`control_packing_service.tablero`); acá solo
// se cuenta, se filtra y, para un administrador, se elige el estado a mano.
import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { PackingControl } from '../../api/fotosFuentes'
import { StatusBadge, type BadgeTone } from '../../components/common/StatusBadge'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useAuth } from '../auth/AuthContext'
import { ListaViva } from '../../components/common/ListaViva'
import { fechaCorta } from '../operaciones/comun'
import { FichasFaltantes } from './FichasFaltantes'
import { PERIODOS, rango, type Periodo } from './periodos'

const TONO: Record<string, BadgeTone> = {
  'Revisado CC': 'success', 'En revisión': 'info', 'Packing no revisado CC': 'danger', 'No llega': 'warning',
}

const SIN_FICHAS = 'fichas'
const faltan = (p: PackingControl) => p.fichas?.faltan.length ?? 0

/** El título de la columna: en el celular no hay encabezado. */
const EnCelular = ({ children }: { children: ReactNode }) => (
  <span className="block text-xs text-[var(--color-text-muted)] sm:hidden">{children}</span>
)

function coincide(p: PackingControl, texto: string) {
  const t = texto.trim().toLowerCase()
  return !t || [p.packing_id, p.emp, p.proveedor, p.supervisor].some((v) => v?.toLowerCase().includes(t))
}

export function ControlPackingTablero({ onAbrir }: { onAbrir: (prefijo: string, numero: string) => void }) {
  const { user } = useAuth()
  const esAdministrador = user?.role === 'ADMINISTRADOR'
  const queryClient = useQueryClient()
  const [filtro, setFiltro] = useState<string | null>(null)
  const [busqueda, setBusqueda] = useState('')
  const [periodo, setPeriodo] = useState<Periodo | null>(null)
  const [atras, setAtras] = useState(0)
  const [abierto, setAbierto] = useState<string | null>(null)
  const control = useQuery({ queryKey: ['control-packing'], queryFn: api.controlPackings })
  const importacion = useQuery({ queryKey: ['excel-importaciones'], queryFn: api.ultimaImportacionExcel })
  const descargarCorregido = useMutation({ mutationFn: () => api.descargarGnrlCorregido() })
  const elegir = useMutation({
    mutationFn: ({ id, estado }: { id: string; estado: string | null }) => api.elegirEstadoPacking(id, estado),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['control-packing'] }),
  })

  if (control.isLoading) return <LoadingBlock label="Armando el control de packings…" />
  if (control.error) return <ErrorBanner error={control.error} onRetry={() => void control.refetch()} />
  const todos = control.data?.packings ?? []
  const hoy = new Date()
  const descargados = (r: { desde: string; hasta: string }) =>
    todos.filter((p) => p.fecha_descarga && p.fecha_descarga >= r.desde && p.fecha_descarga <= r.hasta)
  const elegido = periodo && rango(periodo, atras, hoy)
  const packings = elegido ? descargados(elegido) : todos
  const sinConfirmar = packings.filter((p) => p.descarga_confirmada === false).length
  const conFaltantes = packings.filter((p) => faltan(p) > 0)
  // Un producto que viene en dos packings es una sola ficha.
  const sinFicha = new Set(conFaltantes.flatMap((p) => p.fichas!.faltan.map((m) => m.modelo))).size
  const elegirPeriodo = (p: Periodo | null) => { setPeriodo(p); setAtras(0); setFiltro(null) }
  const porEstado = new Map<string, number>()
  const porEmp = new Map<string, number>()
  for (const p of packings) {
    porEstado.set(p.estado, (porEstado.get(p.estado) ?? 0) + 1)
    if (p.emp) porEmp.set(p.emp, (porEmp.get(p.emp) ?? 0) + 1)
  }
  const visibles = packings.filter((p) => (!filtro || (filtro === SIN_FICHAS ? faltan(p) > 0 : p.estado === filtro)) && coincide(p, busqueda))

  return (
    <section className="card-surface flex flex-col gap-3" aria-label="Control de packings">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto text-base font-semibold">Control de packings</h2>
        <p className="text-sm text-[var(--color-text-muted)]">
          {[...porEmp].map(([emp, n]) => `${emp}: ${n}`).join(' · ')}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Packings descargados">
        <span className="text-sm text-[var(--color-text-muted)]">Descargados:</span>
        {PERIODOS.map(([p, nombre]) => (
          <button key={p} type="button" aria-pressed={periodo === p} onClick={() => elegirPeriodo(periodo === p ? null : p)}
            className={`btn-secondary ${periodo === p ? 'bg-[var(--color-info-bg)]' : ''}`}>
            {nombre} ({descargados(rango(p, 0, hoy)).filter((x) => x.descarga_confirmada !== false).length})
          </button>
        ))}
        {elegido && (
          <span className="flex items-center gap-1 text-sm">
            <button type="button" className="btn-secondary" aria-label="Periodo anterior" onClick={() => setAtras(atras + 1)}>‹</button>
            <span className="min-w-24 text-center font-medium tabular-nums" aria-live="polite">{elegido.texto}</span>
            <button type="button" className="btn-secondary" aria-label="Periodo siguiente" disabled={atras === 0} onClick={() => setAtras(atras - 1)}>›</button>
          </span>
        )}
        {elegido && (
          <span className="text-sm text-[var(--color-text-muted)]">
            {packings.length - sinConfirmar} descargados{sinConfirmar > 0 && ` · ${sinConfirmar} sin confirmar`}
          </span>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" aria-pressed={filtro === null} onClick={() => setFiltro(null)}
          className={`btn-secondary ${filtro === null ? 'bg-[var(--color-info-bg)]' : ''}`}>
          Todos ({packings.length})
        </button>
        {[...porEstado].map(([estado, n]) => (
          <button key={estado} type="button" aria-pressed={filtro === estado} onClick={() => setFiltro(filtro === estado ? null : estado)}
            className={`btn-secondary ${filtro === estado ? 'bg-[var(--color-info-bg)]' : ''}`}>
            {estado} ({n})
          </button>
        ))}
        {esAdministrador && conFaltantes.length > 0 && (
          <button type="button" aria-pressed={filtro === SIN_FICHAS} onClick={() => setFiltro(filtro === SIN_FICHAS ? null : SIN_FICHAS)}
            className={`btn-secondary ${filtro === SIN_FICHAS ? 'bg-[var(--color-info-bg)]' : ''}`}>
            Faltan fichas: {sinFicha} en {conFaltantes.length} packing{conFaltantes.length === 1 ? '' : 's'}
          </button>
        )}
      </div>
      <input
        type="search" value={busqueda} onChange={(e) => setBusqueda(e.target.value)}
        placeholder="Buscar packing, proveedor o supervisor…" aria-label="Buscar en el control de packings"
        className="input-field w-full text-base sm:max-w-xs"
      />
      <div className="flex flex-wrap items-center gap-2 text-sm text-[var(--color-text-muted)]" aria-label="Excel de importaciones">
        <span>
          Excel de importaciones:{' '}
          {importacion.data
            ? `importado por ${importacion.data.importado_por} el ${importacion.data.importado_at.replace('T', ' ')} · ${importacion.data.packings} packings`
            : 'todavía no se importó (se lee el archivo de esta PC)'}
        </span>
        <button type="button" className="btn-secondary py-1" disabled={descargarCorregido.isPending} onClick={() => descargarCorregido.mutate()}>
          {descargarCorregido.isPending ? 'Generando…' : 'Descargar GNRL corregido'}
        </button>
      </div>
      {descargarCorregido.error && <ErrorBanner error={descargarCorregido.error} />}
      {importacion.data && Object.keys(importacion.data.cambios).length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer">
            Cambios de la última importación en {Object.keys(importacion.data.cambios).length} packing(s)
          </summary>
          <ul className="mt-1 list-disc pl-5">
            {Object.entries(importacion.data.cambios).map(([id, c]) => <li key={id}>{id}: {api.textoCambios(c)}</li>)}
          </ul>
        </details>
      )}
      {elegir.error && <ErrorBanner error={elegir.error} />}
      {visibles.length === 0 && <p className="py-4 text-center text-sm text-[var(--color-text-muted)]">Ningún packing con ese filtro.</p>}
      {/* En el celular cada packing es una tarjeta de dos columnas; desde `sm`, una tabla. */}
      <div className={`table-shell sm:overflow-x-auto ${visibles.length === 0 ? 'hidden' : ''}`}>
        <table className="table-sticky-header w-full text-sm max-sm:block">
          <thead className="max-sm:hidden">
            <tr className="text-left text-[var(--color-text-muted)]">
              <th scope="col" className="px-3 py-2">Packing</th>
              <th scope="col" className="px-3 py-2">Estado CC</th>
              <th scope="col" className="px-3 py-2" title="Si nadie la registró, la del Excel de importaciones">Descarga</th>
              <th scope="col" className="px-3 py-2">Revisión</th>
              {esAdministrador && <th scope="col" className="px-3 py-2">Fichas</th>}
              <th scope="col" className="px-3 py-2">Supervisor</th>
            </tr>
          </thead>
          <ListaViva como="tbody" className="max-sm:block">
            {visibles.flatMap((p) => {
              const filas = [
                <tr key={p.packing_id} className="border-t border-[var(--color-border)] max-sm:grid max-sm:grid-cols-2 max-sm:gap-x-3 max-sm:gap-y-2 max-sm:p-3">
                  <td className="sm:px-3 sm:py-2">
                    {p.en_sistema ? (
                      <button type="button" className="font-medium text-[var(--color-info)] underline"
                        onClick={() => onAbrir(p.prefijo, String(p.numero))}>
                        {p.packing_id}
                      </button>
                    ) : <span className="font-medium">{p.packing_id}</span>}
                    <span className="block text-xs text-[var(--color-text-muted)]">
                      {[p.emp, p.proveedor].filter(Boolean).join(' · ')}
                    </span>
                    {p.origen === 'Revisión importada' && <span className="block text-xs text-[var(--color-text-muted)]">{p.origen}</span>}
                  </td>
                  <td className="sm:px-3 sm:py-2">
                    {esAdministrador ? (
                      <select
                        aria-label={`Estado de ${p.packing_id}`} className="input-field w-full py-1 text-sm"
                        value={p.estado_manual ?? ''} disabled={elegir.isPending}
                        onChange={(e) => elegir.mutate({ id: p.packing_id, estado: e.target.value || null })}
                      >
                        <option value="">{p.estado_manual ? 'Automático' : `${p.estado} (automático)`}</option>
                        {(control.data?.estados ?? []).map((e) => <option key={e} value={e}>{e}</option>)}
                      </select>
                    ) : (
                      <StatusBadge label={p.estado} tone={TONO[p.estado] ?? 'neutral'} />
                    )}
                  </td>
                  <td className="sm:px-3 sm:py-2">
                    <EnCelular>Descarga</EnCelular>
                    {p.fecha_descarga ? fechaCorta(p.fecha_descarga)
                      : p.descarga_prevista ? <>Se espera el {fechaCorta(p.descarga_prevista)}</> : '—'}
                    {p.fecha_descarga && p.descarga_confirmada === false && (
                      <span className="block text-xs text-[var(--color-warning)]" title="Ya pasó la fecha prevista, pero nadie la registró ni la revisó">
                        Sin confirmar
                      </span>
                    )}
                    {p.llegada_callao && <span className="block text-xs text-[var(--color-text-muted)]">Callao: {fechaCorta(p.llegada_callao)}</span>}
                  </td>
                  <td className="tabular-nums sm:px-3 sm:py-2">
                    <EnCelular>Revisión</EnCelular>
                    {p.total ? `${p.revisados}/${p.total}` : '—'}
                    {p.fin_revision ? <span className="block text-xs text-[var(--color-success)]">Terminó el {fechaCorta(p.fin_revision)}</span>
                      : p.inicio_revision && <span className="block text-xs text-[var(--color-text-muted)]">Empezó el {fechaCorta(p.inicio_revision)}</span>}
                  </td>
                  {esAdministrador && (
                    <td className="sm:px-3 sm:py-2">
                      <EnCelular>Fichas</EnCelular>
                      {!p.fichas ? '—' : p.fichas.faltan.length === 0 ? <span className="text-[var(--color-success)]">Completas</span> : (
                        <button type="button" className="text-left font-medium text-[var(--color-info)] underline"
                          aria-expanded={abierto === p.packing_id} onClick={() => setAbierto(abierto === p.packing_id ? null : p.packing_id)}>
                          Faltan {p.fichas.faltan.length} de {p.fichas.total}
                        </button>
                      )}
                    </td>
                  )}
                  <td className={`sm:px-3 sm:py-2 ${p.supervisor ? '' : 'max-sm:hidden'}`}>
                    <EnCelular>Supervisor</EnCelular>{p.supervisor ?? '—'}
                  </td>
                </tr>,
              ]
              if (esAdministrador && abierto === p.packing_id && p.fichas?.faltan.length) {
                filas.push(
                  <tr key={`${p.packing_id}-fichas`} className="max-sm:block">
                    <td colSpan={6} className="bg-[var(--color-bg)] px-3 py-3 max-sm:block"><FichasFaltantes packing={p} /></td>
                  </tr>,
                )
              }
              return filas
            })}
          </ListaViva>
        </table>
      </div>
    </section>
  )
}
