import { describe, expect, it } from 'vitest'
import { tablaComoTsv, trozosDeRespuesta } from './tablas'

describe('tablas de las respuestas (fase 7B)', () => {
  it('separa la tabla Markdown del texto y completa celdas que faltan', () => {
    const texto = 'Son **3 de 41**:\n\n| Modelo | Peso |\n|---|:---:|\n| ZJ5132-S | 2.5 |\n| MD-200A |\nRevisa y guarda.'
    expect(trozosDeRespuesta(texto)).toEqual([
      { tipo: 'texto', texto: 'Son **3 de 41**:' },
      { tipo: 'tabla', columnas: ['Modelo', 'Peso'], filas: [['ZJ5132-S', '2.5'], ['MD-200A', '']] },
      { tipo: 'texto', texto: 'Revisa y guarda.' },
    ])
  })

  it('una línea con | sin separador sigue siendo texto', () => {
    expect(trozosDeRespuesta('A | B')).toEqual([{ tipo: 'texto', texto: 'A | B' }])
  })

  it('copia para Excel con tabuladores', () => {
    expect(tablaComoTsv(['Modelo', 'Nota'], [['ZJ1', 'a\tb']])).toBe('Modelo\tNota\nZJ1\ta b')
  })
})
