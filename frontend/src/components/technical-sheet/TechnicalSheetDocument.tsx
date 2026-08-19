// Reproducción visual de la ficha técnica (A4, fiel al PDF 24928.pdf --
// docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md). Componente de PRESENTACIÓN puro:
// no consulta la API salvo la imagen (vía ProductImage), no recalcula reglas
// de negocio, no incluye ningún botón ni elemento de BD_MEJORADA -- eso vive
// en TechnicalSheetPreview/PreviewToolbar/PreviewReviewOverlay, fuera de este
// documento. Nunca se le agrega el logotipo SAFARI (decisión confirmada: el
// PDF de referencia no lo tiene) ni "Cogito, ergo sum".
import { forwardRef } from 'react'
import type { CampoValorIssueDePareja, TechnicalSheetData } from '../../utils/technicalSheetMapping'
import { ProductImage } from './ProductImage'
import { TechnicalSpecificationList } from './TechnicalSpecificationList'
import { TechnicalSheetDescriptionSections } from './TechnicalSheetDescriptionSections'
import { TechnicalSheetFooterCharacteristics } from './TechnicalSheetFooterCharacteristics'
import './TechnicalSheetDocument.css'

// Pie textual observado en el PDF de referencia (24928.pdf) -- fijo, igual
// para todas las marcas (decisión confirmada: "la plantilla es la misma para
// todas las marcas"). No se inventan enlaces ni redes adicionales.
const FOOTER_CONTACTS = ['@SafariGroupPeru', 'www.safari.com.pe', '@safarigroupperu', '@safari.group']

export interface TechnicalSheetDocumentProps {
  data: TechnicalSheetData
  /** Capa de revisión (opcional, apagada por defecto) -- ver
   * TechnicalSpecificationList y docs/TECHNICAL_SHEET_ERROR_REVIEW.md. */
  especificacionesIssues?: CampoValorIssueDePareja[]
  revisionActiva?: boolean
  highlightNumero?: number | null
}

export const TechnicalSheetDocument = forwardRef<HTMLDivElement, TechnicalSheetDocumentProps>(
  function TechnicalSheetDocument({ data, especificacionesIssues, revisionActiva, highlightNumero }, ref) {
    return (
      <div className="ts-sheet" ref={ref} data-testid="technical-sheet-document">
        <header className="ts-header">
          <h1 className="ts-title">FICHA TÉCNICA</h1>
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
              {data.descripcion.trim() !== '' && <p className="ts-description">{data.descripcion}</p>}
              <div className="ts-sku-row">
                <span className="ts-label">SKU:</span>
                <span className="ts-value">{data.sku || '—'}</span>
              </div>
              <div className="ts-modelo-row">
                <span className="ts-label">MODELO:</span>
                <span className="ts-value">{data.modelo || '—'}</span>
              </div>
            </div>

            <h2 className="ts-espec-header">ESPECIFICACIONES</h2>
            <TechnicalSpecificationList
              especificaciones={data.especificaciones}
              issues={especificacionesIssues}
              revisionActiva={revisionActiva}
              highlightNumero={highlightNumero}
            />
          </div>

          <div className="ts-col-right">
            <div className="ts-image-frame" data-testid="ts-image-frame">
              <ProductImage sku={data.sku} lNegocio={data.lNegocio} />
            </div>
            <TechnicalSheetDescriptionSections
              aplicacion={data.aplicacion}
              recomendaciones={data.recomendaciones}
              observaciones={data.observaciones}
            />
            <TechnicalSheetFooterCharacteristics caracteristicas={data.caracteristicas} marca={data.marca} />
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
