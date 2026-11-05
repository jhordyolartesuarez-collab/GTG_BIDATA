import { useEffect, useRef, type RefObject } from 'react'
import type { ProductExcelGridHandle } from './ProductExcelGrid'
import type { GridRow } from './types'

/** Aplica UNA sola vez los `cambiosLocales` (Modelo -> campos) del workspace
 * sobre las filas ya cargadas en la grilla, vía `gridRef.current.setCells` --
 * mismo mecanismo que "Editar en ficha" (`onEditField`), nunca escribe el
 * Excel. Cualquier borrador guardado antes bajo el Modelo de una fila (ficha
 * individual, "Enviar a grilla" o "Alta desde ZK" del pipeline TOGroup) se
 * ve reflejado apenas la grilla está lista. Un `ref` interno evita
 * reaplicar en cada render -- correr esto dos veces reescribiría una
 * edición manual del usuario hecha después de la primera pasada.
 *
 * Incidente 2026-09-14: `setCell` (una llamada por campo) tumbaba la grilla
 * con "Maximum update depth exceeded" (React #185) al precargar 7 filas
 * nuevas de una vez desde "Alta desde ZK" -- cada llamada suelta es un
 * commit propio del overlay, y esa cantidad de re-renders encadenados
 * termina en el recálculo de columnas de AG Grid entrando en bucle. Un solo
 * `setCells` con TODAS las celdas junta todo en un único commit. */
export function usePrecargarCambiosLocales({
  activo,
  rows,
  cambiosLocales,
  gridRef,
  listo,
}: {
  /** Deja la precarga condicionada al llamador (p. ej. EditGridPage solo la
   * aplica si viene `?origen=workspace`); pasar `true` si no aplica ningún gate. */
  activo: boolean
  rows: GridRow[]
  cambiosLocales: Record<string, Record<string, string>>
  gridRef: RefObject<ProductExcelGridHandle | null>
  /** La grilla ya montó (p. ej. la metadata de columnas ya llegó) -- sin
   * esto `gridRef.current` todavía puede ser null. */
  listo: boolean
}) {
  const precargadoRef = useRef(false)
  useEffect(() => {
    if (!activo || precargadoRef.current) return
    // Sin grilla montada no se marca como hecho: en "Alta desde ZK" con varios
    // modelos, `rows` y `listo` llegan antes que la grilla (la página sigue en
    // "Consultando ZK" hasta que responden TODAS las consultas) y la precarga
    // se perdía la primera vez -- solo aparecía al volver, ya con todo en caché.
    if (rows.length === 0 || !listo || !gridRef.current) return
    precargadoRef.current = true
    const edits: { rowId: string; logical: string; value: string }[] = []
    for (const row of rows) {
      const cambios = row.modelo ? cambiosLocales[row.modelo] : undefined
      if (!cambios) continue
      for (const [logical, value] of Object.entries(cambios)) {
        edits.push({ rowId: row.rowId, logical, value })
      }
    }
    if (edits.length > 0) gridRef.current?.setCells(edits)
  }, [activo, rows, listo, cambiosLocales, gridRef])
}
