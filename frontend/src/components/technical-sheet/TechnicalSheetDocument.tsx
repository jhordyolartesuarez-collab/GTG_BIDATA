// Reproducción visual de la ficha técnica (A4, fiel al PDF 24928.pdf --
// docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md). Componente de PRESENTACIÓN puro:
// no consulta la API salvo la imagen (vía ProductImage), no recalcula reglas
// de negocio, no incluye ningún botón ni elemento de BD_MEJORADA -- eso vive
// en TechnicalSheetPreview/PreviewToolbar/PreviewReviewOverlay, fuera de este
// documento. Desde 2026-11-04 (pedido de Jhordy) lleva el diseño de la ficha
// original SAFARI: cabecera amarilla/azul con la marca en TEXTO (no hay logo
// en imagen), renglones de especificaciones, recuadro Medida/Peso/Empaque +
// Marca y recuadro de Accesorio. Nunca "Cogito, ergo sum".
import { forwardRef, type ReactNode } from 'react'
import type { CampoValorIssueDePareja, TechnicalSheetData } from '../../utils/technicalSheetMapping'
import { ProductImage } from './ProductImage'
import { TechnicalSpecificationList } from './TechnicalSpecificationList'
import { TechnicalSheetDescriptionSections } from './TechnicalSheetDescriptionSections'
import { TechnicalSheetFooterCharacteristics } from './TechnicalSheetFooterCharacteristics'
import { InlineEditableField } from './InlineEditableField'
import './TechnicalSheetDocument.css'

// Pie textual observado en el PDF de referencia (24928.pdf) -- fijo, igual
// para todas las marcas (decisión confirmada: "la plantilla es la misma para
// todas las marcas"). No se inventan enlaces ni redes adicionales.
const FOOTER_CONTACTS = ['@safari.group', '@safarigroupperu', '@SafariGroupPeru', 'www.safari.com.pe']

export interface TechnicalSheetDocumentProps {
  data: TechnicalSheetData
  /** Capa de revisión (opcional, apagada por defecto) -- ver
   * TechnicalSpecificationList y docs/TECHNICAL_SHEET_ERROR_REVIEW.md. */
  especificacionesIssues?: CampoValorIssueDePareja[]
  revisionActiva?: boolean
  highlightNumero?: number | null
  /** Modo "Editar en ficha" (sección 3 del encargo). `original` es siempre
   * la vista ACTUAL -- nunca se edita, solo sirve para marcar qué campo está
   * modificado y para "restaurar campo/sección". Ausente/false = ficha de
   * solo lectura, pixel-idéntica a como era antes de esta fase. */
  editable?: boolean
  original?: TechnicalSheetData
  onEditField?: (logical: string, value: string) => void
  onRestoreField?: (logical: string) => void
  onRestoreFields?: (logicals: string[]) => void
  /** Slot opcional al final de la columna izquierda, debajo de
   * ESPECIFICACIONES (donde suele quedar espacio libre porque la columna
   * derecha -- Aplicación/Recomendaciones/Observaciones -- es más alta). El
   * documento no sabe qué contiene ni por qué existe: quien lo compone es
   * TechnicalSheetPreview, así que la fidelidad al PDF de referencia no se
   * toca -- ausente (como en la ficha pública de solo lectura) no cambia nada. */
  leftColumnExtra?: ReactNode
}

export const TechnicalSheetDocument = forwardRef<HTMLDivElement, TechnicalSheetDocumentProps>(
  function TechnicalSheetDocument(
    {
      data,
      especificacionesIssues,
      revisionActiva,
      highlightNumero,
      editable,
      original,
      onEditField,
      onRestoreField,
      onRestoreFields,
      leftColumnExtra,
    },
    ref,
  ) {
    const modeloDirty = editable && original !== undefined && original.modelo !== data.modelo
    const skuDirty = editable && original !== undefined && original.sku !== data.sku
    return (
      <div className="ts-sheet" ref={ref} data-testid="technical-sheet-document">
        {/* Cabecera de la ficha original: franja amarilla con el título y
            franja azul con la marca de la empresa (texto, sin imagen). */}
        <header className="ts-header">
          <div className="ts-header-band">
            <h1 className="ts-title">FICHA TÉCNICA</h1>
          </div>
          <span className="ts-header-brand" aria-hidden="true">
            SAFARI
          </span>
        </header>

        <div className="ts-body">
          <div className="ts-col-left">
            {/* Bloque de identidad: título comercial -> SKU -> MODELO ->
                ESPECIFICACIONES, en ese orden (composición de referencia).
                Vive DENTRO de la columna izquierda a propósito: cuando la
                descripción ocupaba el ancho completo del documento, una
                descripción larga empujaba hacia abajo TODA la fila de dos
                columnas y con ella la imagen. Aquí solo puede crecer dentro
                de su propia columna. */}
            <div className="ts-identity" data-testid="ts-identity">
              {editable ? (
                <InlineEditableField
                  value={data.descripcion}
                  ariaLabel="Descripción"
                  className="ts-description"
                  multiline
                  dirty={!!original && original.descripcion !== data.descripcion}
                  original={original?.descripcion}
                  onCommit={(v) => onEditField?.('descripcion', v)}
                  onRestore={() => onRestoreField?.('descripcion')}
                />
              ) : (
                data.descripcion.trim() !== '' && <p className="ts-description">{data.descripcion}</p>
              )}
              <div className="ts-sku-row">
                <span className="ts-label">SKU:</span>
                {editable ? (
                  <InlineEditableField
                    value={data.sku}
                    ariaLabel="SKU"
                    dirty={skuDirty}
                    original={original?.sku}
                    onCommit={(v) => onEditField?.('sku', v)}
                    onRestore={() => onRestoreField?.('sku')}
                  />
                ) : (
                  <span className="ts-value">{data.sku || '—'}</span>
                )}
              </div>
              <div className="ts-modelo-row">
                <span className="ts-label">MODELO:</span>
                {editable ? (
                  <InlineEditableField
                    value={data.modelo}
                    ariaLabel="Modelo"
                    dirty={modeloDirty}
                    original={original?.modelo}
                    onCommit={(v) => onEditField?.('modelo', v)}
                    onRestore={() => onRestoreField?.('modelo')}
                  />
                ) : (
                  <span className="ts-value">{data.modelo || '—'}</span>
                )}
              </div>
            </div>

            <h2 className="ts-espec-header">ESPECIFICACIONES</h2>
            <TechnicalSpecificationList
              especificaciones={data.especificaciones}
              issues={especificacionesIssues}
              revisionActiva={revisionActiva}
              highlightNumero={highlightNumero}
              editable={editable}
              original={original?.especificaciones}
              onEditField={onEditField}
              onRestoreField={onRestoreField}
              onRestoreSection={onRestoreFields}
            />
            {leftColumnExtra}
            {/* Renglones vacíos hasta el pie, como en la ficha original. */}
            {!editable && <div className="ts-espec-relleno" aria-hidden="true" />}
          </div>

          <div className="ts-col-right">
            <div className="ts-image-frame" data-testid="ts-image-frame">
              <ProductImage sku={data.sku} lNegocio={data.lNegocio} />
            </div>
            <TechnicalSheetDescriptionSections
              aplicacion={data.aplicacion}
              recomendaciones={data.recomendaciones}
              observaciones={data.observaciones}
              editable={editable}
              originalValues={original}
              onEditField={onEditField}
              onRestoreField={onRestoreField}
            />
            <TechnicalSheetFooterCharacteristics
              caracteristicas={data.caracteristicas}
              marca={data.marca}
              editable={editable}
              original={original}
              onEditField={onEditField}
              onRestoreField={onRestoreField}
              onRestoreSection={onRestoreFields}
            />
          </div>
        </div>

        <footer className="ts-footer">
          {FOOTER_CONTACTS.map((c) => (
            <span key={c}>{c}</span>
          ))}
        </footer>
      </div>
    )
  },
)
