// Características web (Carac/Valor) + Marca -- columna derecha, debajo de
// Observaciones (posición real confirmada por coordenadas del PDF durante
// esta etapa; corrige una descripción anterior en
// docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md que las ubicaba en la columna
// izquierda). Usa el contenido REAL de cada Carac como etiqueta -- nunca
// asume "Accesorio/Medida/Peso/Empaque" literalmente (sección 22 del
// encargo). Carac6 no tiene Valor asociado (confirmado en column_mapping.py);
// si tiene contenido se muestra solo, sin inventar una columna de valor.
import type { TechnicalSheetCaracItem } from '../../utils/technicalSheetMapping'
import { InlineEditableField } from './InlineEditableField'

export function TechnicalSheetFooterCharacteristics({
  caracteristicas,
  marca,
  editable = false,
  original,
  onEditField,
  onRestoreField,
  onRestoreSection,
}: {
  caracteristicas: TechnicalSheetCaracItem[]
  marca: string
  editable?: boolean
  original?: { caracteristicas: TechnicalSheetCaracItem[]; marca: string }
  onEditField?: (logical: string, value: string) => void
  onRestoreField?: (logical: string) => void
  onRestoreSection?: (logicals: string[]) => void
}) {
  if (editable) {
    const origByNumero = new Map((original?.caracteristicas ?? []).map((c) => [c.numero, c]))
    const marcaDirty = original !== undefined && original.marca !== marca
    const algunaModificada =
      marcaDirty ||
      caracteristicas.some((c) => {
        const orig = origByNumero.get(c.numero)
        return (orig?.carac ?? '') !== c.carac || (orig?.valor ?? '') !== c.valor
      })
    return (
      <div className="ts-caracteristicas">
        {algunaModificada && onRestoreSection && (
          <button
            type="button"
            className="ts-editable-section-restore"
            onClick={() =>
              onRestoreSection([
                ...caracteristicas.flatMap((c) => [`carac${c.numero}`, `valorpunto${c.numero}`]),
                'marca',
              ])
            }
          >
            Restaurar sección Características
          </button>
        )}
        {caracteristicas.map((item) => {
          const orig = origByNumero.get(item.numero)
          const caracDirty = orig !== undefined && orig.carac !== item.carac
          const valorDirty = orig !== undefined && orig.valor !== item.valor
          return (
            <div className="ts-carac-row" key={item.numero}>
              <InlineEditableField
                value={item.carac}
                ariaLabel={`Característica ${item.numero}`}
                placeholder={`Característica ${item.numero}`}
                dirty={caracDirty}
                onCommit={(v) => onEditField?.(`carac${item.numero}`, v)}
                onRestore={() => onRestoreField?.(`carac${item.numero}`)}
              />
              {item.numero !== 6 && (
                <InlineEditableField
                  value={item.valor}
                  ariaLabel={`Valor de característica ${item.numero}`}
                  placeholder="Valor"
                  dirty={valorDirty}
                  onCommit={(v) => onEditField?.(`valorpunto${item.numero}`, v)}
                  onRestore={() => onRestoreField?.(`valorpunto${item.numero}`)}
                />
              )}
            </div>
          )
        })}
        <div className="ts-marca-row">
          <span className="ts-label">Marca</span>
          <InlineEditableField
            value={marca}
            ariaLabel="Marca"
            dirty={marcaDirty}
            onCommit={(v) => onEditField?.('marca', v)}
            onRestore={() => onRestoreField?.('marca')}
          />
        </div>
      </div>
    )
  }

  const visibles = caracteristicas.filter((c) => {
    if (c.numero === 6) return c.carac.trim() !== ''
    return c.carac.trim() !== '' && c.valor.trim() !== ''
  })

  if (visibles.length === 0 && marca.trim() === '') return null

  return (
    <div className="ts-caracteristicas">
      {visibles.map((item) => (
        <div className="ts-carac-row" key={item.numero}>
          <span className="ts-label">{item.carac}:</span>
          {item.numero !== 6 && <span className="ts-value">{item.valor}</span>}
        </div>
      ))}
      {marca.trim() !== '' && (
        <div className="ts-marca-row">
          <span className="ts-label">Marca</span>
          <span className="ts-value">{marca}</span>
        </div>
      )}
    </div>
  )
}
