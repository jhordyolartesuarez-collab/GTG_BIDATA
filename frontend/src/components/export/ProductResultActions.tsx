// Acciones comunes para cualquier listado de productos (sección 10 del
// encargo): exportar seleccionados/todos (ya lo hacía ExportPanel, no se
// reconstruye) + "Editar resultados en grilla". Un solo componente para no
// duplicar esta lógica en cada grilla/listado (ProductsListPage, SearchPage,
// y cualquier otro que aparezca).
import { ExportPanel, type ExportPanelProps } from './ExportPanel'

const LIMITE_GRILLA = 500

export interface ProductResultActionsProps extends ExportPanelProps {
  /** Cuántos productos entrarían a la grilla si se pulsa "Editar en grilla"
   * (el conjunto buscado/filtrado, NUNCA una página parcial). Ausente =
   * el botón no se muestra (listados que no representan productos editables). */
  totalParaGrilla?: number
  onEditarEnGrilla?: () => void
  editarEnGrillaEnCurso?: boolean
}

export function ProductResultActions({
  onEditarEnGrilla,
  totalParaGrilla,
  editarEnGrillaEnCurso,
  ...exportPanelProps
}: ProductResultActionsProps) {
  const excedeLimite = (totalParaGrilla ?? 0) > LIMITE_GRILLA

  return (
    <div className="space-y-2">
      <ExportPanel {...exportPanelProps} />
      {onEditarEnGrilla && (
        <button
          type="button"
          disabled={!totalParaGrilla || excedeLimite || editarEnGrillaEnCurso}
          onClick={onEditarEnGrilla}
          title={
            excedeLimite
              ? `Son ${totalParaGrilla!.toLocaleString('es')}; el límite para editar en grilla es ${LIMITE_GRILLA}. Acota los filtros.`
              : !totalParaGrilla
                ? 'No hay productos para editar'
                : undefined
          }
          className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm font-medium disabled:opacity-40"
        >
          {editarEnGrillaEnCurso
            ? 'Preparando grilla…'
            : `Editar resultados en grilla (${(totalParaGrilla ?? 0).toLocaleString('es')})`}
        </button>
      )}
      {excedeLimite && (
        <p className="text-sm text-[var(--color-warning)]">
          El conjunto actual tiene {totalParaGrilla!.toLocaleString('es')} productos y el límite para editar
          en grilla es {LIMITE_GRILLA}. Acota los filtros o marca solo los que necesites.
        </p>
      )}
    </div>
  )
}
