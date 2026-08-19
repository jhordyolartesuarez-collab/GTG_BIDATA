// Selector anterior/siguiente entre varios productos de un lote (Editar en
// grilla, Agregar, Híbrido -- sección 27/32/33 del encargo). No aparece
// cuando hay un solo producto (ProductEditPage de un solo producto).
export interface PreviewProductOption {
  id: string
  etiqueta: string
}

export function PreviewProductSelector({
  opciones,
  indiceActual,
  onSelect,
}: {
  opciones: PreviewProductOption[]
  indiceActual: number
  onSelect: (indice: number) => void
}) {
  if (opciones.length <= 1) return null

  return (
    <div className="flex items-center gap-2 border-b border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm">
      <button
        type="button"
        aria-label="Producto anterior"
        disabled={indiceActual <= 0}
        onClick={() => onSelect(indiceActual - 1)}
        className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50"
      >
        ← Anterior
      </button>
      <select
        aria-label="Seleccionar producto"
        value={indiceActual}
        onChange={(e) => onSelect(Number(e.target.value))}
        className="min-w-0 flex-1 rounded-md border border-[var(--color-border)] bg-transparent px-2 py-1"
      >
        {opciones.map((o, i) => (
          <option key={o.id} value={i}>
            {i + 1}/{opciones.length} — {o.etiqueta}
          </option>
        ))}
      </select>
      <button
        type="button"
        aria-label="Producto siguiente"
        disabled={indiceActual >= opciones.length - 1}
        onClick={() => onSelect(indiceActual + 1)}
        className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50"
      >
        Siguiente →
      </button>
    </div>
  )
}
