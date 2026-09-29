import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { CreateFromZkPage } from './CreateFromZkPage'
import { EditGridPage } from './EditGridPage'

/** Packing con modelos mezclados: algunos de "Enviar a grilla" ya existen en
 * BD_PRODUCTOS (piden EDICIÓN) y otros son nuevos (piden ALTA). Son dos
 * escrituras reales distintas sobre el mismo Excel -- unirlas en una sola
 * transacción tocaría la parte más protegida del proyecto (calc_chain,
 * respaldo, CI/CL), así que esta pantalla no lo intenta: junta las DOS
 * pantallas ya existentes y ya seguras (`CreateFromZkPage`/`EditGridPage`,
 * ninguna tocada) para revisarlas y guardarlas una atrás de la otra sin
 * cambiar de URL. Pedido explícito de Jhordy (2026-09-28): "tiene que ser
 * los 27" -- una sola pantalla, dos guardados reales.
 *
 * Los altas leen `?modelo=` (repetido, `CreateFromZkPage`); la edición lee
 * `?origen=workspace` (`EditGridPage`, ya con `workspace.resultados` puesto
 * por "Enviar a grilla") -- ningún parámetro choca con el otro, así que
 * ambas páginas conviven en la misma URL sin que ninguna sepa de la otra. */
export function PackingRevisionCompletaPage() {
  useDocumentTitle('Packing -- revisión completa')
  return (
    <div className="space-y-8">
      <p className="text-sm text-[var(--color-text-muted)]">
        Primero las altas nuevas, después la edición de los que ya existen. Son dos guardados reales
        distintos -- revisá y confirmá cada uno por separado, acá mismo.
      </p>
      <section aria-label="Altas nuevas">
        <CreateFromZkPage />
      </section>
      <hr className="border-[var(--color-border)]" />
      <section aria-label="Edición de productos existentes">
        <EditGridPage />
      </section>
    </div>
  )
}
