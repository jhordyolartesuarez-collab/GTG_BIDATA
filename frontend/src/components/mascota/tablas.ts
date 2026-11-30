/** Fase 7B: lo que contesta Gemini puede traer tablas Markdown (| Modelo | Peso | + |---|---|). Se parten en trozos
 * para pintarlas como tabla; el resto queda como texto. Función pura, sin E/S. */
export type Trozo =
  | { tipo: 'texto'; texto: string }
  | { tipo: 'tabla'; columnas: string[]; filas: string[][] }

const esFila = (l: string) => l.trim().startsWith('|')
const esSeparador = (l: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l)
// ponytail: un «|» escapado dentro de una celda la parte en dos; Gemini casi nunca lo usa.
const celdas = (l: string) => l.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim().replace(/\*\*/g, ''))

export function trozosDeRespuesta(texto: string): Trozo[] {
  const lineas = texto.split('\n')
  const trozos: Trozo[] = []
  let suelto: string[] = []
  const soltar = () => {
    const t = suelto.join('\n').trim()
    if (t) trozos.push({ tipo: 'texto', texto: t })
    suelto = []
  }
  for (let i = 0; i < lineas.length; i++) {
    if (!(esFila(lineas[i]) && i + 1 < lineas.length && esSeparador(lineas[i + 1]))) {
      suelto.push(lineas[i])
      continue
    }
    soltar()
    const columnas = celdas(lineas[i])
    const filas: string[][] = []
    for (i += 2; i < lineas.length && esFila(lineas[i]); i++) {
      const fila = celdas(lineas[i])
      filas.push(columnas.map((_, k) => fila[k] ?? ''))
    }
    i-- // la línea que cortó la tabla vuelve a mirarse como texto
    trozos.push({ tipo: 'tabla', columnas, filas })
  }
  soltar()
  return trozos
}

/** Para pegar en Excel: columnas separadas por tabulador, una fila por línea. */
export const tablaComoTsv = (columnas: string[], filas: string[][]) =>
  [columnas, ...filas].map((f) => f.map((c) => c.replace(/[\t\n]/g, ' ')).join('\t')).join('\n')
