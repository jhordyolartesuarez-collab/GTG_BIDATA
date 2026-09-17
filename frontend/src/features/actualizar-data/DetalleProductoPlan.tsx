import { StatusBadge } from '../../components/common/StatusBadge'
import type { CeldaCandidata } from '../../api/actualizarData'

/** Un espacio literal o una cadena vacía son invisibles en pantalla: se
 * rotulan para que se vea qué se escribirá realmente en la celda. Misma
 * convención que `ComparacionTabla`. */
function Valor({ valor }: { valor: string | null }) {
  if (valor === null) return <span className="italic text-[var(--color-text-muted)]">(sin dato en ZK)</span>
  if (valor === ' ')
    return (
      <span className="italic text-[var(--color-text-muted)]" title="La fórmula de CONSULTA produce un espacio">
        (espacio)
      </span>
    )
  if (valor === '') return <span className="italic text-[var(--color-text-muted)]">(vacío)</span>
  return <span className="break-words">{valor}</span>
}

export interface ProductoDelPlan {
  readonly clave: string
  readonly modelo: string
  readonly sku: string | null
  readonly celdas: readonly CeldaCandidata[]
}

/** Detalle de UN producto del plan, con navegación anterior/siguiente sobre la
 * página actual de candidatas.
 *
 * Deliberadamente NO es una tabla de 90 columnas: sólo muestra las celdas que
 * el modo actual propone tocar, apiladas, de modo que en 390 px se lee sin
 * desplazamiento horizontal. Las columnas que el plan no toca no aparecen
 * porque no hay nada que decidir sobre ellas.
 *
 * `valor_actual` es el valor PRODUCTIVO leído durante el análisis y
 * `valor_propuesto` el que propone ZK. La tercera vía (valor productivo AHORA)
 * la aporta la auditoría final del plan (`revalidar`), no esta vista: aquí
 * todavía no hay plan congelado contra el que revalidar. */
export function DetalleProductoPlan({
  productos,
  indice,
  onIndice,
  excluido,
  onAlternarExclusion,
  onCerrar,
}: {
  productos: readonly ProductoDelPlan[]
  indice: number
  onIndice: (i: number) => void
  excluido: boolean
  onAlternarExclusion: () => void
  onCerrar: () => void
}) {
  const producto = productos[indice]
  if (!producto) return null

  return (
    <section
      aria-labelledby="detalle-producto-titulo"
      data-testid="detalle-producto"
      className="space-y-3 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h4 id="detalle-producto-titulo" className="flex-1 font-medium">
          {producto.modelo}
          {producto.sku ? ` · SKU ${producto.sku}` : ''}
        </h4>
        {excluido && <StatusBadge label="Excluido" tone="warning" />}
        <button
          type="button"
          onClick={onCerrar}
          className="rounded-md border border-[var(--color-border)] px-2 py-1 text-xs"
        >
          Cerrar
        </button>
      </header>

      <div className="flex items-center gap-2 text-xs">
        <button
          type="button"
          data-testid="detalle-anterior"
          onClick={() => onIndice(indice - 1)}
          disabled={indice === 0}
          className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50"
        >
          ← Anterior
        </button>
        <span data-testid="detalle-posicion" className="tabular-nums text-[var(--color-text-muted)]">
          {indice + 1} de {productos.length}
        </span>
        <button
          type="button"
          data-testid="detalle-siguiente"
          onClick={() => onIndice(indice + 1)}
          disabled={indice >= productos.length - 1}
          className="rounded-md border border-[var(--color-border)] px-2 py-1 disabled:opacity-50"
        >
          Siguiente →
        </button>
      </div>

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={!excluido} onChange={onAlternarExclusion} />
        Incluir este producto en el plan
      </label>

      <ul className="space-y-2">
        {producto.celdas.map((celda) => (
          <li
            key={celda.campo}
            className="rounded-md border border-[var(--color-border)] p-2 text-sm"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{celda.campo}</span>
              <StatusBadge label={celda.clasificacion} tone="info" />
            </div>
            <dl className="mt-1 grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 gap-y-0.5 text-xs">
              <dt className="text-[var(--color-text-muted)]">Actual</dt>
              <dd>
                <Valor valor={celda.valor_actual} />
              </dd>
              <dt className="text-[var(--color-text-muted)]">Propuesto</dt>
              <dd>
                <Valor valor={celda.valor_propuesto} />
              </dd>
            </dl>
          </li>
        ))}
      </ul>
    </section>
  )
}
