// Características web (Carac/Valor) + Marca -- columna derecha, debajo de
// Observaciones (posición real confirmada por coordenadas del PDF durante
// esta etapa; corrige una descripción anterior en
// docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md que las ubicaba en la columna
// izquierda). Usa el contenido REAL de cada Carac como etiqueta -- nunca
// asume "Accesorio/Medida/Peso/Empaque" literalmente (sección 22 del
// encargo). Carac6 no tiene Valor asociado (confirmado en column_mapping.py);
// si tiene contenido se muestra solo, sin inventar una columna de valor.
import type { TechnicalSheetCaracItem } from '../../utils/technicalSheetMapping'

export function TechnicalSheetFooterCharacteristics({
  caracteristicas,
  marca,
}: {
  caracteristicas: TechnicalSheetCaracItem[]
  marca: string
}) {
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
