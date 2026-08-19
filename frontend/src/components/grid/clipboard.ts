// Utilidades de portapapeles para la grilla: nunca se interpreta el texto
// pegado como fórmula ni se ejecuta -- siempre se trata como texto literal
// (sección 13/28 del encargo). No hay `eval`, ni `new Function`, ni ningún
// intento de reconocer `=`/`+`/`-`/`@` como instrucción; esos caracteres se
// guardan tal cual, igual que cualquier otro carácter.

/** Parsea texto TSV del portapapeles en una matriz de filas x columnas.
 * Acepta \r\n y \n. Una línea final vacía (típica al copiar de Excel) se
 * descarta. */
export function parseTsvBlock(text: string): string[][] {
  const normalized = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
  const lines = normalized.split('\n')
  while (lines.length > 0 && lines[lines.length - 1] === '') lines.pop()
  return lines.map((line) => line.split('\t'))
}

/** Serializa una matriz de valores a TSV para copiar al portapapeles del SO
 * (compatible con pegar directamente en Excel). */
export function serializeTsvBlock(matrix: (string | null | undefined)[][]): string {
  return matrix.map((row) => row.map((v) => v ?? '').join('\t')).join('\n')
}
