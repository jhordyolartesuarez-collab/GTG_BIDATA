import { useState } from 'react'
import * as exportsApi from '../../api/exports'
import type { ProductFilters } from '../../utils/productFilters'
import { ErrorBanner } from '../feedback/StateViews'

const LIMITE = 500

export interface ExportPanelProps {
  /** Modelos marcados. Vive en el workspace, así que sobrevive a abrir un
   * producto y volver. */
  seleccionados: string[]
  /** Cuántos encuentra el filtro ACTUAL en total -- no cuántos hay en la
   * página visible. Es el número que decide si "todos los encontrados" cabe. */
  totalEncontrado: number
  filtros: ProductFilters
  workspaceId: string
  onExportado?: (exportId: string, filas: number) => void
}

/**
 * Las dos acciones de la sección 21: exportar los seleccionados y exportar
 * todos los encontrados.
 *
 * El límite de 500 se comprueba también aquí, pero **la barrera real es del
 * servidor**: esto solo evita un viaje inútil y explica el motivo antes de
 * pulsar. El backend rechaza igual, y nunca recorta en silencio.
 */
export function ExportPanel({
  seleccionados, totalEncontrado, filtros, workspaceId, onExportado,
}: ExportPanelProps) {
  const [enCurso, setEnCurso] = useState<exportsApi.SelectionMode | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [aviso, setAviso] = useState<string | null>(null)

  const seleccionExcede = seleccionados.length > LIMITE
  const todosExcede = totalEncontrado > LIMITE

  async function exportar(modo: exportsApi.SelectionMode) {
    // Guarda contra el doble clic: una segunda petición generaría una segunda
    // exportación registrada, con su propio export_id, por nada.
    if (enCurso) return
    setEnCurso(modo)
    setError(null)
    setAviso(null)
    try {
      const resultado = await exportsApi.exportarProductos({
        selection_mode: modo,
        identificadores: modo === 'SELECCIONADOS' ? seleccionados : undefined,
        filtros: modo === 'TODOS_LOS_ENCONTRADOS' ? filtros : undefined,
        workspace_id: workspaceId,
      })
      exportsApi.descargar(resultado)
      setAviso(`Se exportaron ${resultado.totalRows.toLocaleString('es')} producto(s): ${resultado.fileName}`)
      onExportado?.(resultado.exportId, resultado.totalRows)
    } catch (e) {
      setError(e)
    } finally {
      setEnCurso(null)
    }
  }

  return (
    <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">Exportar a Excel</span>

        <button
          type="button"
          disabled={seleccionados.length === 0 || seleccionExcede || enCurso !== null}
          onClick={() => void exportar('SELECCIONADOS')}
          title={
            seleccionados.length === 0
              ? 'Marca al menos un producto'
              : seleccionExcede
                ? `Has marcado ${seleccionados.length}; el límite por archivo es ${LIMITE}`
                : undefined
          }
          className="min-h-11 rounded-md border border-[var(--color-info)] px-3 text-sm font-medium text-[var(--color-info)] disabled:opacity-40"
        >
          {enCurso === 'SELECCIONADOS' ? 'Generando…' : `Exportar seleccionados (${seleccionados.length})`}
        </button>

        <button
          type="button"
          disabled={totalEncontrado === 0 || todosExcede || enCurso !== null}
          onClick={() => void exportar('TODOS_LOS_ENCONTRADOS')}
          title={
            todosExcede
              ? `El filtro encuentra ${totalEncontrado}; el límite por archivo es ${LIMITE}`
              : undefined
          }
          className="min-h-11 rounded-md border border-[var(--color-border)] px-3 text-sm font-medium disabled:opacity-40"
        >
          {enCurso === 'TODOS_LOS_ENCONTRADOS'
            ? 'Generando…'
            : `Exportar todos los encontrados (${totalEncontrado.toLocaleString('es')})`}
        </button>
      </div>

      {todosExcede && (
        <p className="mt-2 text-sm text-[var(--color-warning)]">
          El filtro actual encuentra {totalEncontrado.toLocaleString('es')} productos y el límite por
          archivo es {LIMITE}. <strong>No se exporta un subconjunto recortado:</strong> acota los
          filtros (por marca, familia o línea) hasta bajar de {LIMITE}, o marca los que necesites.
        </p>
      )}

      <p className="mt-2 text-xs text-[var(--color-text-muted)]">
        El archivo lleva las 90 columnas A:CL. Nº ORDEN, AVANCE, VIGENTE y FT. WEB van
        protegidas: son referencia y sus cambios se ignoran al reimportar. Editarlo no cambia
        nada por sí solo — se vuelve a subir en Modo Híbrido.
      </p>

      {aviso && (
        <p className="mt-2 text-sm text-[var(--color-success)]" role="status">
          {aviso}
        </p>
      )}
      {error != null && <ErrorBanner error={error} />}
    </div>
  )
}
