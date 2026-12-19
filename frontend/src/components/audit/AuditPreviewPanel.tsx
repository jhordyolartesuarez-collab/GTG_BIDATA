import { useState, type ReactNode } from 'react'
import { StatusBadge } from '../common/StatusBadge'
import type {
  AuditPreviewResponse,
  ClasificacionHibrida,
  ColumnChange,
  ProductAuditDetail,
  TipoCambio,
} from '../../types/api'

const CLASIFICACION_LABEL: Record<ClasificacionHibrida, string> = {
  EXISTENTE: 'Existente',
  NUEVO: 'Nuevo',
  CONFLICTIVO: 'Conflictivo',
  DUPLICADO_EN_CARGA: 'Duplicado en la carga',
  INVALIDO: 'Inválido',
  SIN_CAMBIOS: 'Sin cambios',
}

const CLASIFICACION_TONE: Record<
  ClasificacionHibrida,
  'success' | 'danger' | 'warning' | 'neutral' | 'info'
> = {
  EXISTENTE: 'info',
  NUEVO: 'success',
  CONFLICTIVO: 'danger',
  DUPLICADO_EN_CARGA: 'danger',
  INVALIDO: 'danger',
  SIN_CAMBIOS: 'neutral',
}

const TIPO_CAMBIO_LABEL: Record<TipoCambio, string> = {
  SIN_CAMBIO: 'Sin cambio',
  MODIFICADO: 'Modificado',
  BORRADO: 'Borrado',
  NUEVO_VALOR: 'Nuevo valor',
}

const TIPO_CAMBIO_TONE: Record<TipoCambio, 'success' | 'danger' | 'warning' | 'neutral'> = {
  SIN_CAMBIO: 'neutral',
  MODIFICADO: 'warning',
  BORRADO: 'danger',
  NUEVO_VALOR: 'success',
}

/** Casillas para elegir qué productos se guardan (ver `AuditSelectionPanel`). */
export interface SeleccionAuditoria {
  barra: ReactNode
  marcados: ReadonlySet<number>
  esElegible: (detail: ProductAuditDetail) => boolean
  alternar: (detail: ProductAuditDetail) => void
  /** Hay un guardado en curso o ya hecho: no se puede cambiar. */
  fija: boolean
}

function SummaryTile({
  label,
  value,
  tone,
}: {
  label: string
  value: number
  tone?: 'danger' | 'warning' | 'success'
}) {
  const cls =
    tone === 'danger'
      ? 'text-[var(--color-danger)]'
      : tone === 'warning'
        ? 'text-[var(--color-warning)]'
        : tone === 'success'
          ? 'text-[var(--color-success)]'
          : 'text-[var(--color-text)]'
  return (
    <div className="rounded-md border border-[var(--color-border)] p-3 text-center">
      <p className={`text-lg font-semibold ${cls}`}>{value}</p>
      <p className="text-xs text-[var(--color-text-muted)]">{label}</p>
    </div>
  )
}

function ProductDetailCard({
  detail,
  onFocusChange,
  onViewTechnicalSheet,
  seleccion,
}: {
  detail: ProductAuditDetail
  onFocusChange?: (detail: ProductAuditDetail, cambio?: ColumnChange) => void
  /** "Ver ficha propuesta" (sección 31 del encargo) -- solo se muestra
   * cuando hay información suficiente (Modelo o SKU presentes). Nunca
   * reemplaza este panel de auditoría, solo abre la vista previa aparte. */
  onViewTechnicalSheet?: (detail: ProductAuditDetail) => void
  seleccion?: SeleccionAuditoria
}) {
  const [open, setOpen] = useState(false)
  const elegible = seleccion?.esElegible(detail) ?? false
  const cambiosReales = detail.cambios.filter((c) => c.tipo_cambio !== 'SIN_CAMBIO')

  return (
    <li className="rounded-md border border-[var(--color-border)]">
      <div className="flex w-full items-center justify-between gap-2 px-3 py-2.5">
        {seleccion && (
          <label className="-my-2.5 -ml-3 flex min-h-11 min-w-11 shrink-0 items-center justify-center">
            <input
              type="checkbox"
              aria-label={`Guardar ${detail.modelo ?? '(sin Modelo)'}`}
              checked={seleccion.marcados.has(detail.indice_original)}
              disabled={!elegible || seleccion.fija}
              onChange={() => seleccion.alternar(detail)}
            />
          </label>
        )}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className="flex flex-1 flex-wrap items-center gap-2 text-left"
        >
          <span className="font-medium">{detail.modelo ?? '(sin Modelo)'}</span>
          <span className="text-sm text-[var(--color-text-muted)]">{detail.sku}</span>
          <StatusBadge
            label={CLASIFICACION_LABEL[detail.clasificacion]}
            tone={CLASIFICACION_TONE[detail.clasificacion]}
          />
          {!detail.puede_guardarse && <StatusBadge label="BLOQUEADO" tone="danger" />}
          {cambiosReales.length > 0 && (
            <span className="text-xs text-[var(--color-text-muted)]">{cambiosReales.length} cambio(s)</span>
          )}
        </button>
        {onFocusChange && (
          <button
            type="button"
            onClick={() => onFocusChange(detail)}
            className="shrink-0 text-xs font-medium text-[var(--color-info)] underline"
          >
            Ver en grilla
          </button>
        )}
        {onViewTechnicalSheet && (detail.modelo || detail.sku) && (
          <button
            type="button"
            onClick={() => onViewTechnicalSheet(detail)}
            className="shrink-0 text-xs font-medium text-[var(--color-info)] underline"
          >
            Ver ficha propuesta
          </button>
        )}
        <span aria-hidden="true">{open ? '▲' : '▼'}</span>
      </div>

      {seleccion && !open && detail.errores.length > 0 && (
        <p className="px-3 pb-2 text-xs text-[var(--color-danger)]">{detail.errores[0]}</p>
      )}

      {open && (
        <div className="border-t border-[var(--color-border)] p-3 text-sm">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <p>
              Fila Excel: <strong>{detail.excel_row ?? '(nueva)'}</strong>
            </p>
            <p>
              Nº ORDEN: {detail.n_orden_actual ?? '—'} → <strong>{detail.n_orden_propuesto ?? '—'}</strong>
            </p>
            <p>
              AVANCE: {detail.avance_actual ?? '(vacío)'} →{' '}
              <strong>{detail.avance_propuesto ?? '(vacío)'}</strong>
            </p>
            <p>
              VIGENTE: {detail.vigente_actual ?? '—'} → <strong>{detail.vigente_propuesto ?? '—'}</strong>
            </p>
            <p>
              FT.WEB: {detail.ft_web_actual ?? '—'} → <strong>{detail.ft_web_propuesto ?? '—'}</strong>
            </p>
          </div>

          {detail.errores.length > 0 && (
            <div className="mt-2 rounded-md bg-[var(--color-danger-bg)] p-2 text-[var(--color-danger)]">
              <p className="font-semibold">Errores bloqueantes</p>
              <ul className="list-inside list-disc">
                {detail.errores.map((e, i) => (
                  <li key={i}>{e}</li>
                ))}
              </ul>
            </div>
          )}
          {detail.advertencias.length > 0 && (
            <div className="mt-2 rounded-md bg-[var(--color-warning-bg)] p-2 text-[var(--color-warning)]">
              <p className="font-semibold">Advertencias</p>
              <ul className="list-inside list-disc">
                {detail.advertencias.map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
              </ul>
            </div>
          )}

          {cambiosReales.length > 0 && (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[420px] text-xs">
                <thead>
                  <tr className="text-left text-[var(--color-text-muted)]">
                    <th scope="col" className="pb-1">
                      Campo
                    </th>
                    <th scope="col" className="pb-1">
                      Anterior
                    </th>
                    <th scope="col" className="pb-1">
                      Propuesto
                    </th>
                    <th scope="col" className="pb-1">
                      Tipo
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {cambiosReales.map((c, i) => (
                    <tr
                      key={i}
                      className={`border-t border-[var(--color-border)] ${onFocusChange ? 'cursor-pointer hover:bg-[var(--color-neutral-bg)]' : ''}`}
                      onClick={onFocusChange ? () => onFocusChange(detail, c) : undefined}
                    >
                      <td className="py-1 pr-2">
                        {c.encabezado}{' '}
                        {c.calculado && <span className="text-[var(--color-calculated)]">(calculado)</span>}
                      </td>
                      <td className="py-1 pr-2 text-[var(--color-text-muted)]">
                        {c.valor_anterior || '(vacío)'}
                      </td>
                      <td className="py-1 pr-2">{c.valor_propuesto || '(vacío)'}</td>
                      <td className="py-1">
                        <StatusBadge
                          label={TIPO_CAMBIO_LABEL[c.tipo_cambio]}
                          tone={TIPO_CAMBIO_TONE[c.tipo_cambio]}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </li>
  )
}

export function AuditPreviewPanel({
  preview,
  onFocusChange,
  onViewTechnicalSheet,
  seleccion,
  titulo,
}: {
  preview: AuditPreviewResponse
  /** Cuando se provee, agrega "Ver en grilla" y hace clicables los cambios --
   * usado por las páginas con ProductExcelGrid para "ir a la celda con
   * error" (sección 23 del encargo). Las páginas de un solo producto
   * (ProductEditPage) no la pasan y el panel se comporta igual que antes. */
  onFocusChange?: (detail: ProductAuditDetail, cambio?: ColumnChange) => void
  /** "Ver ficha propuesta" (sección 31 del encargo, vista previa de ficha
   * técnica) -- opcional, no rompe a quien no lo pasa. */
  onViewTechnicalSheet?: (detail: ProductAuditDetail) => void
  /** Sin esto el panel es solo lectura, como siempre. */
  seleccion?: SeleccionAuditoria
  titulo?: string
}) {
  const r = preview.resumen
  return (
    <div className="space-y-4 card-surface">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">{titulo ?? `Auditoría previa (${preview.modo})`}</h2>
        <StatusBadge
          label={r.puede_guardarse ? 'Puede guardarse' : 'BLOQUEADO'}
          tone={r.puede_guardarse ? 'success' : 'danger'}
        />
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
        <SummaryTile label="Recibidos" value={r.total_recibidos} />
        <SummaryTile label="Nuevos" value={r.nuevos} tone="success" />
        <SummaryTile label="Existentes" value={r.existentes} />
        <SummaryTile label="Modificados" value={r.modificados} tone="warning" />
        <SummaryTile label="Sin cambios" value={r.sin_cambios} />
        <SummaryTile label="Conflictivos" value={r.conflictivos} tone="danger" />
        <SummaryTile label="Duplicados en carga" value={r.duplicados} tone="danger" />
        <SummaryTile label="Inválidos" value={r.invalidos} tone="danger" />
        <SummaryTile label="Bloqueantes" value={r.bloqueantes} tone="danger" />
        <SummaryTile label="Advertencias" value={r.advertencias} tone="warning" />
        <SummaryTile label="Celdas modificadas" value={r.celdas_modificadas} tone="warning" />
        <SummaryTile label="Celdas borradas" value={r.celdas_borradas} tone="danger" />
      </div>

      {seleccion?.barra}

      <ul className="space-y-2">
        {preview.detalle.map((d) => (
          <ProductDetailCard
            key={d.indice_original}
            detail={d}
            onFocusChange={onFocusChange}
            onViewTechnicalSheet={onViewTechnicalSheet}
            seleccion={seleccion}
          />
        ))}
      </ul>
    </div>
  )
}
