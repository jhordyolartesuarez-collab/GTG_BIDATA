import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { GROUP_ORDER, type GridColumnMeta } from '../../utils/gridColumnMapping'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { dentroDePantalla } from '../../hooks/dentroDePantalla'

interface ColumnSelectorPanelProps {
  columns: GridColumnMeta[]
  visible: Record<string, boolean>
  pinned?: Record<string, boolean>
  onToggle: (logical: string) => void
  onTogglePin?: (logical: string) => void
  onReset: () => void
  onClose: () => void
}

/** Panel de selección de columnas (sección 18 del encargo): buscar, mostrar
 * grupos, mostrar/ocultar, restablecer. Solo afecta preferencias visuales --
 * nunca el orden real de escritura en Excel (ese sigue viniendo de
 * `columns`, que ya llega ordenado A:CL desde el backend). */
export function ColumnSelectorPanel({
  columns,
  visible,
  pinned,
  onToggle,
  onTogglePin,
  onReset,
  onClose,
}: ColumnSelectorPanelProps) {
  const [q, setQ] = useState('')
  const panelRef = useRef<HTMLDivElement>(null)
  useFocusTrap(panelRef, onClose)
  useLayoutEffect(() => dentroDePantalla(panelRef.current), [])

  const grouped = useMemo(() => {
    const byGroup = new Map<string, GridColumnMeta[]>()
    const query = q.trim().toLowerCase()
    for (const col of columns) {
      if (query && !col.header.toLowerCase().includes(query)) continue
      const list = byGroup.get(col.group) ?? []
      list.push(col)
      byGroup.set(col.group, list)
    }
    return GROUP_ORDER.map((g) => ({ group: g, cols: byGroup.get(g) ?? [] })).filter((g) => g.cols.length > 0)
  }, [columns, q])

  const visibleCount = columns.filter((c) => visible[c.logical] !== false).length

  return (
    <div
      role="dialog"
      aria-label="Selector de columnas"
      ref={panelRef}
      className="dropdown-enter absolute right-0 top-full z-30 mt-1 w-80 max-h-[28rem] overflow-y-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3 shadow-xl"
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold">Columnas ({visibleCount}/{columns.length})</h3>
        <button type="button" onClick={onClose} aria-label="Cerrar selector de columnas" className="text-lg">
          ×
        </button>
      </div>
      <input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Buscar columna…"
        aria-label="Buscar columna por nombre"
        className="mt-2 w-full rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1.5 text-sm"
      />
      <button
        type="button"
        onClick={onReset}
        className="mt-2 w-full rounded-md border border-[var(--color-border)] px-2 py-1.5 text-xs font-medium hover:bg-[var(--color-neutral-bg)]"
      >
        Restablecer vista
      </button>
      <div className="mt-2 space-y-3">
        {grouped.map(({ group, cols }) => (
          <fieldset key={group}>
            <legend className="text-xs font-semibold text-[var(--color-text-muted)]">{group}</legend>
            <ul className="mt-1 space-y-1">
              {cols.map((col) => (
                <li key={col.logical} className="flex items-center gap-2">
                  <label className="flex flex-1 items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={visible[col.logical] !== false}
                      onChange={() => onToggle(col.logical)}
                    />
                    <span className="truncate">{col.header}</span>
                    {col.calculated && (
                      <span className="text-xs text-[var(--color-calculated)]">(calculado)</span>
                    )}
                  </label>
                  {onTogglePin && (
                    <button
                      type="button"
                      onClick={() => onTogglePin(col.logical)}
                      aria-pressed={!!pinned?.[col.logical]}
                      title={pinned?.[col.logical] ? 'Quitar fijación' : 'Fijar a la izquierda'}
                      className={`text-xs ${pinned?.[col.logical] ? 'text-[var(--color-info)]' : 'text-[var(--color-text-muted)]'}`}
                    >
                      📌
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </fieldset>
        ))}
      </div>
    </div>
  )
}
