import { StatusBadge } from '../../components/common/StatusBadge'
import type {
  CampoComparado,
  ClasificacionActualizarData,
  ProductoComparado,
  TipoCambio,
} from '../../api/actualizarData'

export const CLASIFICACION_LABEL: Record<ClasificacionActualizarData, string> = {
  COINCIDENTE_SIN_CAMBIOS: 'Sin cambios',
  COINCIDENTE_CON_CAMBIOS: 'Con cambios',
  SOLO_EN_BD_PRODUCTOS: 'Solo en BD_PRODUCTOS',
  SOLO_EN_ZK: 'Solo en ZK',
  DUPLICADO_EN_BD_PRODUCTOS: 'Duplicado en BD_PRODUCTOS',
  DUPLICADO_EN_ZK: 'Duplicado en ZK',
  CONFLICTO_DE_NORMALIZACION: 'Conflicto de normalización',
  DATOS_ZK_INCOMPLETOS: 'Datos de ZK incompletos',
  ERROR_DE_FUENTE: 'Error de fuente',
}

const CLASIFICACION_TONE: Record<
  ClasificacionActualizarData,
  'success' | 'danger' | 'warning' | 'neutral' | 'info'
> = {
  COINCIDENTE_SIN_CAMBIOS: 'neutral',
  COINCIDENTE_CON_CAMBIOS: 'info',
  SOLO_EN_BD_PRODUCTOS: 'warning',
  SOLO_EN_ZK: 'warning',
  DUPLICADO_EN_BD_PRODUCTOS: 'danger',
  DUPLICADO_EN_ZK: 'danger',
  CONFLICTO_DE_NORMALIZACION: 'danger',
  DATOS_ZK_INCOMPLETOS: 'warning',
  ERROR_DE_FUENTE: 'danger',
}

const TIPO_CAMBIO_LABEL: Record<TipoCambio, string> = {
  SIN_CAMBIO: 'Sin cambio',
  MODIFICADO: 'Modificado',
  NUEVO_VALOR: 'Nuevo valor',
}

/** Un espacio literal (el sentinel de ORDEN) o una cadena vacía son
 * invisibles en pantalla: se rotulan para que el usuario vea qué se escribirá
 * realmente en la celda. */
function Valor({ valor }: { valor: string | null }) {
  if (valor === null) return <span className="text-[var(--color-text-muted)] italic">(sin dato en ZK)</span>
  if (valor === ' ')
    return (
      <span className="text-[var(--color-text-muted)] italic" title="La fórmula de CONSULTA produce un espacio">
        (espacio)
      </span>
    )
  if (valor === '') return <span className="text-[var(--color-text-muted)] italic">(vacío)</span>
  return <span className="break-words">{valor}</span>
}

export interface SeleccionState {
  /** clave del producto -> campos seleccionados */
  readonly mapa: ReadonlyMap<string, ReadonlySet<string>>
  alternarCampo: (clave: string, campo: string) => void
  alternarProducto: (producto: ProductoComparado) => void
  estaSeleccionado: (clave: string, campo: string) => boolean
}

function FilaCampo({
  producto,
  campo,
  seleccion,
}: {
  producto: ProductoComparado
  campo: CampoComparado
  seleccion: SeleccionState
}) {
  const marcado = seleccion.estaSeleccionado(producto.clave, campo.campo)
  const idCasilla = `sel-${producto.clave}-${campo.campo}`
  return (
    <tr
      className={`border-t border-[var(--color-border)] ${marcado ? 'bg-[var(--color-info-bg)]' : ''}`}
      data-testid="fila-cambio"
    >
      <td className="px-2 py-1.5">
        {campo.seleccionable ? (
          <>
            <input
              type="checkbox"
              id={idCasilla}
              checked={marcado}
              onChange={() => seleccion.alternarCampo(producto.clave, campo.campo)}
              className="h-4 w-4 cursor-pointer accent-[var(--color-info)]"
            />
            <label htmlFor={idCasilla} className="sr-only">
              Seleccionar {campo.encabezado} de {producto.modelo}
            </label>
          </>
        ) : (
          <span className="sr-only">No seleccionable</span>
        )}
      </td>
      <td className="px-2 py-1.5 font-medium">{producto.modelo}</td>
      <td className="px-2 py-1.5 text-[var(--color-text-muted)]">{producto.sku}</td>
      <td className="max-w-[16rem] truncate px-2 py-1.5" title={producto.descripcion ?? ''}>
        {producto.descripcion}
      </td>
      <td className="px-2 py-1.5">{campo.encabezado}</td>
      <td className="max-w-[14rem] px-2 py-1.5">
        <Valor valor={campo.valor_antes} />
      </td>
      <td className="max-w-[14rem] px-2 py-1.5 font-medium text-[var(--color-info)]">
        <Valor valor={campo.valor_despues} />
      </td>
      <td className="px-2 py-1.5">
        <StatusBadge
          label={TIPO_CAMBIO_LABEL[campo.tipo_cambio]}
          tone={campo.tipo_cambio === 'MODIFICADO' ? 'warning' : campo.tipo_cambio === 'NUEVO_VALOR' ? 'success' : 'neutral'}
        />
      </td>
      <td className="px-2 py-1.5 text-right tabular-nums text-[var(--color-text-muted)]">{producto.excel_row}</td>
      <td className="px-2 py-1.5 text-[var(--color-text-muted)]">
        {campo.hoja_zk}
        {campo.fila_zk ? `:${campo.fila_zk}` : ''}
      </td>
      <td className="px-2 py-1.5 text-xs text-[var(--color-warning)]">{campo.advertencia ?? ''}</td>
    </tr>
  )
}

function FilaProductoSinCampos({ producto }: { producto: ProductoComparado }) {
  return (
    <tr className="border-t border-[var(--color-border)]" data-testid="fila-cambio">
      <td className="px-2 py-1.5" />
      <td className="px-2 py-1.5 font-medium">{producto.modelo}</td>
      <td className="px-2 py-1.5 text-[var(--color-text-muted)]">{producto.sku}</td>
      <td className="max-w-[16rem] truncate px-2 py-1.5">{producto.descripcion}</td>
      <td className="px-2 py-1.5 text-[var(--color-text-muted)]" colSpan={4}>
        {producto.errores[0] ?? producto.advertencias[0] ?? '—'}
      </td>
      <td className="px-2 py-1.5 text-right tabular-nums text-[var(--color-text-muted)]">{producto.excel_row}</td>
      <td className="px-2 py-1.5" colSpan={2} />
    </tr>
  )
}

/** Escritorio: tabla antes/después con columnas fijadas. Se muestra a partir
 * de 768 px; por debajo se usa la lista de tarjetas (ver `ComparacionTarjetas`),
 * igual que hace `ProductExcelGrid` desde la Etapa 8 -- una tabla de 11
 * columnas es inmanejable en una pantalla angosta. */
export function ComparacionTabla({
  productos,
  seleccion,
}: {
  productos: ProductoComparado[]
  seleccion: SeleccionState
}) {
  return (
    // Ventana con scroll propio (pedido 2026-11-05): con 100 filas por página la
    // tabla empujaba los botones de abajo muy lejos; la cabecera ya es sticky.
    <div className="table-shell hidden max-h-[65vh] overflow-auto md:block">
      <table className="w-full text-sm">
        <caption className="sr-only">
          Comparación entre BD_PRODUCTOS y ZK: valor actual, valor propuesto y origen de cada campo.
        </caption>
        <thead className="sticky top-0 z-10 bg-[var(--color-surface)] text-left text-[var(--color-text-muted)] shadow-sm">
          <tr>
            <th scope="col" className="px-2 py-2 font-medium">
              <span className="sr-only">Seleccionar</span>
            </th>
            <th scope="col" className="px-2 py-2 font-medium">Modelo</th>
            <th scope="col" className="px-2 py-2 font-medium">SKU</th>
            <th scope="col" className="px-2 py-2 font-medium">Descripción</th>
            <th scope="col" className="px-2 py-2 font-medium">Campo</th>
            <th scope="col" className="px-2 py-2 font-medium">Antes</th>
            <th scope="col" className="px-2 py-2 font-medium">Después (ZK)</th>
            <th scope="col" className="px-2 py-2 font-medium">Tipo</th>
            <th scope="col" className="px-2 py-2 text-right font-medium">Fila BD</th>
            <th scope="col" className="px-2 py-2 font-medium">Origen ZK</th>
            <th scope="col" className="px-2 py-2 font-medium">Aviso</th>
          </tr>
        </thead>
        <tbody>
          {productos.map((p) => {
            const visibles = p.campos.filter((c) => c.tipo_cambio !== 'SIN_CAMBIO' || c.advertencia)
            if (visibles.length === 0) return <FilaProductoSinCampos key={p.clave + p.excel_row} producto={p} />
            return visibles.map((c) => (
              <FilaCampo key={`${p.clave}-${c.campo}`} producto={p} campo={c} seleccion={seleccion} />
            ))
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Móvil (<768 px): una tarjeta por producto, con sus campos apilados.
 * Nunca una tabla horizontal de 11 columnas. */
export function ComparacionTarjetas({
  productos,
  seleccion,
}: {
  productos: ProductoComparado[]
  seleccion: SeleccionState
}) {
  return (
    <ul className="space-y-3 md:hidden" data-testid="comparacion-tarjetas">
      {productos.map((p) => {
        const visibles = p.campos.filter((c) => c.tipo_cambio !== 'SIN_CAMBIO' || c.advertencia)
        return (
          <li
            key={p.clave + p.excel_row}
            className="card-surface"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate font-semibold">{p.modelo}</p>
                <p className="truncate text-xs text-[var(--color-text-muted)]">
                  SKU {p.sku} · fila {p.excel_row}
                </p>
              </div>
              <StatusBadge
                label={CLASIFICACION_LABEL[p.clasificacion]}
                tone={CLASIFICACION_TONE[p.clasificacion]}
              />
            </div>
            <p className="mt-1 text-xs text-[var(--color-text-muted)]">{p.descripcion}</p>

            {p.errores.length > 0 && (
              <p className="mt-2 rounded-md bg-[var(--color-danger-bg)] p-2 text-xs text-[var(--color-danger)]">
                {p.errores[0]}
              </p>
            )}

            {visibles.length > 0 && (
              <ul className="mt-2 space-y-2">
                {visibles.map((c) => {
                  const marcado = seleccion.estaSeleccionado(p.clave, c.campo)
                  const id = `m-sel-${p.clave}-${c.campo}`
                  return (
                    <li
                      key={c.campo}
                      className={`rounded-md border border-[var(--color-border)] p-2 ${marcado ? 'bg-[var(--color-info-bg)]' : ''}`}
                    >
                      <div className="flex items-center gap-2">
                        {c.seleccionable && (
                          <input
                            type="checkbox"
                            id={id}
                            checked={marcado}
                            onChange={() => seleccion.alternarCampo(p.clave, c.campo)}
                            className="h-4 w-4 accent-[var(--color-info)]"
                          />
                        )}
                        <label htmlFor={id} className="text-sm font-medium">
                          {c.encabezado}
                        </label>
                      </div>
                      <dl className="mt-1 grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 gap-y-0.5 text-xs">
                        <dt className="text-[var(--color-text-muted)]">Antes</dt>
                        <dd className="break-words">
                          <Valor valor={c.valor_antes} />
                        </dd>
                        <dt className="text-[var(--color-text-muted)]">Después</dt>
                        <dd className="break-words font-medium text-[var(--color-info)]">
                          <Valor valor={c.valor_despues} />
                        </dd>
                      </dl>
                      {c.advertencia && (
                        <p className="mt-1 text-xs text-[var(--color-warning)]">{c.advertencia}</p>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
          </li>
        )
      })}
    </ul>
  )
}
