// Aplicación / Recomendaciones / Observaciones -- mismo orden y posición
// relativa observada en el PDF (decisión confirmada, sección 9). Cada caja
// usa altura automática, sin truncar, sin ellipsis, sin scroll interno
// (sección 23 del encargo) -- el texto crece verticalmente con el contenido,
// igual que en el documento original (ver docs/TECHNICAL_SHEET_VISUAL_AUDIT.md
// sección 9: las 3 cajas ya crecen según su contenido en el PDF real).
export function TechnicalSheetDescriptionSections({
  aplicacion,
  recomendaciones,
  observaciones,
}: {
  aplicacion: string
  recomendaciones: string
  observaciones: string
}) {
  return (
    <div className="ts-desc-sections">
      <DescBox titulo="Aplicación:" texto={aplicacion} />
      <DescBox titulo="Recomendaciones:" texto={recomendaciones} />
      <DescBox titulo="Observaciones:" texto={observaciones} />
    </div>
  )
}

function DescBox({ titulo, texto }: { titulo: string; texto: string }) {
  const contenido = texto.trim()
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
