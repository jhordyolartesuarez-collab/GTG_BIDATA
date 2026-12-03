// Control Packing UL (2026-10-19): el dashboard que reemplaza al Excel "Control
// Packing 2026". Lo arma el servidor (`control_packing_service.tablero`); acá solo
// se cuenta, se filtra y, para un administrador, se elige el estado a mano.
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../../api/fotosFuentes'
import type { PackingControl } from '../../api/fotosFuentes'
import { StatusBadge, type BadgeTone } from '../../components/common/StatusBadge'
import { ErrorBanner, LoadingBlock } from '../../components/feedback/StateViews'
import { useAuth } from '../auth/AuthContext'
import { ListaViva } from '../../components/common/ListaViva'


const TONO: Record<string, BadgeTone> = {
  'Revisado CC': 'success', 'En revisión': 'info', 'Packing no revisado CC': 'danger', 'No llega': 'warning',
}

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
  const control = useQuery({ queryKey: ['control-packing'], queryFn: api.controlPackings })
  const importacion = useQuery({ queryKey: ['excel-importaciones'], queryFn: api.ultimaImportacionExcel })
  const importar = useMutation({
    mutationFn: (archivo: File) => api.importarExcelImportaciones(archivo),
    onSuccess: (ultima) => {
      queryClient.setQueryData(['excel-importaciones'], ultima)
      void queryClient.invalidateQueries({ queryKey: ['control-packing'] })
      void queryClient.invalidateQueries({ queryKey: ['importacion-packing'] })
    },
  })
  const descargarCorregido = useMutation({ mutationFn: () => api.descargarGnrlCorregido() })
  const elegir = useMutation({
    mutationFn: ({ id, estado }: { id: string; estado: string | null }) => api.elegirEstadoPacking(id, estado),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['control-packing'] }),
  })

  if (control.isLoading) return <LoadingBlock label="Armando el control de packings…" />
  if (control.error) return <ErrorBanner error={control.error} onRetry={() => void control.refetch()} />
  const packings = control.data?.packings ?? []
  const porEstado = new Map<string, number>()
  const porEmp = new Map<string, number>()
  for (const p of packings) {
    porEstado.set(p.estado, (porEstado.get(p.estado) ?? 0) + 1)
    if (p.emp) porEmp.set(p.emp, (porEmp.get(p.emp) ?? 0) + 1)
  }
  const visibles = packings.filter((p) => (!filtro || p.estado === filtro) && coincide(p, busqueda))

  return (
    <section className="card-surface flex flex-col gap-3" aria-label="Control de packings">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto text-base font-semibold">Control de packings</h2>
        <p className="text-sm text-[var(--color-text-muted)]">
          {[...porEmp].map(([emp, n]) => `${emp}: ${n}`).join(' · ')}
        </p>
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
        {esAdministrador && (
          <label className="btn-secondary cursor-pointer py-1">
            {importar.isPending ? 'Importando…' : 'Importar Excel'}
            <input
              type="file" accept=".xlsx" className="sr-only" disabled={importar.isPending}
              onChange={(e) => {
                const archivo = e.target.files?.[0]
                e.target.value = ''
                if (archivo) importar.mutate(archivo)
              }}
            />
          </label>
        )}
        <button type="button" className="btn-secondary py-1" disabled={descargarCorregido.isPending} onClick={() => descargarCorregido.mutate()}>
          {descargarCorregido.isPending ? 'Generando…' : 'Descargar GNRL corregido'}
        </button>
      </div>
      {importar.error && <ErrorBanner error={importar.error} />}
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
      <div className="table-shell overflow-x-auto">
        <table className="table-sticky-header w-full min-w-[1000px] text-sm">
          <thead>
            <tr className="text-left text-[var(--color-text-muted)]">
              <th scope="col" className="px-3 py-2">Packing</th>
              <th scope="col" className="px-3 py-2">EMP</th>
              <th scope="col" className="px-3 py-2">Proveedor</th>
              <th scope="col" className="px-3 py-2">Estado CC</th>
              <th scope="col" className="px-3 py-2">Avance</th>
              <th scope="col" className="px-3 py-2">Fecha descarga</th>
              <th scope="col" className="px-3 py-2" title="Según importaciones (fechas referenciales)">Llegada Callao</th>
              <th scope="col" className="px-3 py-2" title="Según importaciones (fechas referenciales)">Descarga imp.</th>
              <th scope="col" className="px-3 py-2">Supervisor</th>
              <th scope="col" className="px-3 py-2">Origen</th>
            </tr>
          </thead>
          <ListaViva como="tbody">
            {visibles.map((p) => (
              <tr key={p.packing_id} className="border-t border-[var(--color-border)]">
                <td className="px-3 py-2">
                  {p.en_sistema ? (
                    <button type="button" className="font-medium text-[var(--color-info)] underline"
                      onClick={() => onAbrir(p.prefijo, String(p.numero))}>
                      {p.packing_id}
                    </button>
                  ) : p.packing_id}
                </td>
                <td className="px-3 py-2">{p.emp ?? '—'}</td>
                <td className="px-3 py-2">{p.proveedor ?? '—'}</td>
                <td className="px-3 py-2">
                  {esAdministrador ? (
                    <select
                      aria-label={`Estado de ${p.packing_id}`} className="input-field py-1 text-sm"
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
                <td className="px-3 py-2 tabular-nums">{p.total ? `${p.revisados}/${p.total}` : '—'}</td>
                <td className="px-3 py-2 tabular-nums">{p.fecha_descarga ?? '—'}</td>
                <td className="px-3 py-2 tabular-nums">{p.llegada_callao ?? '—'}</td>
                <td className="px-3 py-2 tabular-nums">{p.descarga_importaciones ?? '—'}</td>
                <td className="px-3 py-2">{p.supervisor ?? '—'}</td>
                <td className="px-3 py-2 text-[var(--color-text-muted)]">{p.origen ?? '—'}</td>
              </tr>
            ))}
          </ListaViva>
        </table>
      </div>
    </section>
  )
}
