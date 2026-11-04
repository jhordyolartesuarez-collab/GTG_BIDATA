// Aplicación / Recomendaciones / Observaciones -- mismo orden y posición
// relativa observada en el PDF (decisión confirmada, sección 9). Cada caja
// usa altura automática, sin truncar, sin ellipsis, sin scroll interno
// (sección 23 del encargo) -- el texto crece verticalmente con el contenido,
// igual que en el documento original (ver docs/TECHNICAL_SHEET_VISUAL_AUDIT.md
// sección 9: las 3 cajas ya crecen según su contenido en el PDF real).
import { InlineEditableField } from './InlineEditableField'

export interface DescEditProps {
  editable?: boolean
  original?: string
  onEditField?: (value: string) => void
  onRestoreField?: () => void
}

export function TechnicalSheetDescriptionSections({
  aplicacion,
  recomendaciones,
  observaciones,
  editable,
  originalValues,
  onEditField,
  onRestoreField,
}: {
  aplicacion: string
  recomendaciones: string
  observaciones: string
  editable?: boolean
  originalValues?: { aplicacion: string; recomendaciones: string; observaciones: string }
  onEditField?: (logical: 'aplicacion' | 'recomendaciones' | 'observaciones', value: string) => void
  onRestoreField?: (logical: 'aplicacion' | 'recomendaciones' | 'observaciones') => void
}) {
  return (
    <div className="ts-desc-sections">
      <DescBox
        titulo="Aplicación:"
        texto={aplicacion}
        editable={editable}
        original={originalValues?.aplicacion}
        onEditField={(v) => onEditField?.('aplicacion', v)}
        onRestoreField={() => onRestoreField?.('aplicacion')}
      />
      <DescBox
        titulo="Recomendaciones:"
        texto={recomendaciones}
        editable={editable}
        original={originalValues?.recomendaciones}
        onEditField={(v) => onEditField?.('recomendaciones', v)}
        onRestoreField={() => onRestoreField?.('recomendaciones')}
      />
      <DescBox
        titulo="Observaciones:"
        texto={observaciones}
        editable={editable}
        original={originalValues?.observaciones}
        onEditField={(v) => onEditField?.('observaciones', v)}
        onRestoreField={() => onRestoreField?.('observaciones')}
      />
    </div>
  )
}

function DescBox({
  titulo,
  texto,
  editable,
  original,
  onEditField,
  onRestoreField,
}: {
  titulo: string
  texto: string
} & DescEditProps) {
  const contenido = texto.trim()
  if (editable) {
    const dirty = original !== undefined && original !== texto
    return (
      <div className="ts-desc-box">
        <p className="ts-desc-title">{titulo}</p>
        <InlineEditableField
          value={texto}
          ariaLabel={titulo.replace(':', '')}
          multiline
          className="ts-desc-body"
          dirty={dirty}
          original={original}
          onCommit={(v) => onEditField?.(v)}
          onRestore={onRestoreField}
        />
      </div>
    )
  }
  // Contenido vacío: se deja el espacio en blanco dentro del documento
  // reproducido (nunca un texto tipo "[FALTA]" -- sección 23 del encargo).
  // El faltante se señala aparte, en la capa de revisión.
  return (
    <div className="ts-desc-box">
      <p className="ts-desc-title">{titulo}</p>
      {contenido !== '' && <p className="ts-desc-body">{contenido}</p>}
    </div>
  )
}
