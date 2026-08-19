import { describe, expect, it } from 'vitest'
import {
  applyColumnChanges,
  buildTechnicalSheetData,
  evaluateEspecificacionesIssues,
  productToLogicalRecord,
  technicalSheetDataEquals,
} from './technicalSheetMapping'
import type { ColumnChange, Product } from '../types/api'

// Producto de referencia usado en la auditoría visual (SKU 24928, Modelo
// 8100B-S/24, TILER) -- ver docs/TECHNICAL_SHEET_TEMPLATE_SPEC.md.
function referenceLogicalRecord(overrides: Record<string, string> = {}): Record<string, string> {
  const base: Record<string, string> = {
    modelo: '8100B-S/24',
    sku: '24928',
    descripcion: 'CORTA MAYOLICA SEMI PROF 60CM BASE-AL+ABS MAX:12MM',
    marca: 'TILER',
    lnegocio: 'MAQUINARIA',
    aplicacion: 'El cortamayólica se utiliza para cortar mayólicas, azulejos y baldosas.',
    recomendaciones: 'Elige un cortamayólica adecuado para el tipo y grosor de las mayólicas.',
    observaciones: 'Mantén el cortamayólica limpio y libre de residuos.',
    campo1: 'Longitud máx. de corte',
    valor1: '600 mm',
    campo2: 'Grosor máx. corte',
    valor2: '12 mm',
    carac1: 'Accesorio',
    valorpunto1: 'Rueda de corte',
    carac2: 'Medida',
    valorpunto2: '80x16x10 cm',
  }
  return { ...base, ...overrides }
}

describe('buildTechnicalSheetData', () => {
  it('extrae los campos simples por nombre lógico', () => {
    const data = buildTechnicalSheetData((l) => referenceLogicalRecord()[l])
    expect(data.modelo).toBe('8100B-S/24')
    expect(data.sku).toBe('24928')
    expect(data.marca).toBe('TILER')
    expect(data.descripcion).toContain('CORTA MAYOLICA')
  })

  it('siempre produce exactamente 31 especificaciones y 6 características, en orden', () => {
    const data = buildTechnicalSheetData((l) => referenceLogicalRecord()[l])
    expect(data.especificaciones).toHaveLength(31)
    expect(data.especificaciones.map((e) => e.numero)).toEqual(Array.from({ length: 31 }, (_, i) => i + 1))
    expect(data.caracteristicas).toHaveLength(6)
    expect(data.caracteristicas.map((c) => c.numero)).toEqual([1, 2, 3, 4, 5, 6])
  })

  it('Carac6 nunca tiene Valor asociado (no existe Valor.6 en BD_PRODUCTOS)', () => {
    const data = buildTechnicalSheetData((l) => referenceLogicalRecord({ carac6: 'Garantía' })[l])
    const carac6 = data.caracteristicas.find((c) => c.numero === 6)
    expect(carac6?.carac).toBe('Garantía')
    expect(carac6?.valor).toBe('')
  })

  it('valores ausentes en el getter se tratan como cadena vacía, nunca "undefined"/"null"', () => {
    const data = buildTechnicalSheetData(() => undefined)
    expect(data.modelo).toBe('')
    expect(data.especificaciones[0].campo).toBe('')
  })
})

describe('productToLogicalRecord', () => {
  it('convierte un Product completo al mismo vocabulario que buildTechnicalSheetData', () => {
    const product: Product = {
      excel_row: 100,
      modelo: '8100B-S/24',
      sku: 24928,
      descripcion: 'CORTA MAYOLICA SEMI PROF 60CM BASE-AL+ABS MAX:12MM',
      marca: 'TILER',
      codigo_familia: null,
      familia: null,
      codigo_subfamilia: null,
      subfamilia: null,
      l_negocio: 'MAQUINARIA',
      orden: null,
      aplicacion: 'Aplicación de prueba',
      recomendaciones: 'Recomendación de prueba',
      observaciones: 'Observación de prueba',
      especificaciones: [
        { numero: 1, campo_header: 'Campo1', valor_header: 'Valor1', campo: 'Longitud', valor: '600 mm' },
        { numero: 2, campo_header: 'Campo2', valor_header: 'Valor2', campo: null, valor: null },
      ],
      caracteristicas: [
        { numero: 1, carac_header: 'Carac1', valor_header: 'Valor.1', carac: 'Accesorio', valor: 'Rueda de corte' },
        { numero: 6, carac_header: 'Carac6', valor_header: null, carac: null, valor: null },
      ],
      n_orden: 1,
      avance_actual: null,
      vigente_actual: 'VIGENTE',
      ft_web_actual: 'SI',
      columnas_originales: {},
    }
    const record = productToLogicalRecord(product)
    expect(record.modelo).toBe('8100B-S/24')
    expect(record.sku).toBe('24928') // numérico convertido a texto sin perder el valor
    expect(record.campo1).toBe('Longitud')
    expect(record.valor1).toBe('600 mm')
    expect(record.carac1).toBe('Accesorio')
    expect(record.valorpunto1).toBe('Rueda de corte')
    expect('valorpunto6' in record).toBe(false) // Carac6 no tiene valor_header -- nunca se inventa uno

    const data = buildTechnicalSheetData((l) => record[l])
    expect(data.modelo).toBe('8100B-S/24')
    expect(data.especificaciones[0].campo).toBe('Longitud')
  })
})

describe('applyColumnChanges', () => {
  it('sobreescribe solo las columnas presentes en cambios, conserva el resto', () => {
    const base = referenceLogicalRecord()
    const cambios: ColumnChange[] = [
      { columna: 'descripcion', encabezado: 'Descripción Corta', valor_anterior: base.descripcion, valor_propuesto: 'NUEVA DESCRIPCION', tipo_cambio: 'MODIFICADO', calculado: false, editable: true },
      { columna: 'campo3', encabezado: 'Campo3', valor_anterior: null, valor_propuesto: 'Diámetro', tipo_cambio: 'NUEVO_VALOR', calculado: false, editable: true },
    ]
    const result = applyColumnChanges(base, cambios)
    expect(result.descripcion).toBe('NUEVA DESCRIPCION')
    expect(result.campo3).toBe('Diámetro')
    expect(result.modelo).toBe(base.modelo) // sin cambios, se conserva
  })

  it('un valor_propuesto null se convierte en cadena vacía (borrado)', () => {
    const base = referenceLogicalRecord()
    const cambios: ColumnChange[] = [
      { columna: 'observaciones', encabezado: 'Observaciones', valor_anterior: base.observaciones, valor_propuesto: null, tipo_cambio: 'BORRADO', calculado: false, editable: true },
    ]
    const result = applyColumnChanges(base, cambios)
    expect(result.observaciones).toBe('')
  })
})

describe('technicalSheetDataEquals', () => {
  it('true cuando ambos view-models son idénticos', () => {
    const a = buildTechnicalSheetData((l) => referenceLogicalRecord()[l])
    const b = buildTechnicalSheetData((l) => referenceLogicalRecord()[l])
    expect(technicalSheetDataEquals(a, b)).toBe(true)
  })

  it('false cuando difiere un campo simple', () => {
    const a = buildTechnicalSheetData((l) => referenceLogicalRecord()[l])
    const b = buildTechnicalSheetData((l) => referenceLogicalRecord({ marca: 'OTRA MARCA' })[l])
    expect(technicalSheetDataEquals(a, b)).toBe(false)
  })

  it('false cuando difiere una especificación', () => {
    const a = buildTechnicalSheetData((l) => referenceLogicalRecord()[l])
    const b = buildTechnicalSheetData((l) => referenceLogicalRecord({ valor1: '650 mm' })[l])
    expect(technicalSheetDataEquals(a, b)).toBe(false)
  })
})

describe('evaluateEspecificacionesIssues', () => {
  it('sin parejas -- ningún issue', () => {
    const data = buildTechnicalSheetData(() => '')
    expect(evaluateEspecificacionesIssues(data.especificaciones)).toEqual([])
  })

  it('Campo con contenido y Valor vacío -- error bloqueante', () => {
    const data = buildTechnicalSheetData((l) => (l === 'campo1' ? 'Material' : ''))
    const issues = evaluateEspecificacionesIssues(data.especificaciones)
    // Vocabulario unificado con el backend (fase 2026-08-13).
    expect(issues).toEqual([
      { numero: 1, bloqueante: true, codigo: 'FIELD_WITHOUT_VALUE', campoActual: 'Material', valorActual: '' },
    ])
  })

  it('Valor con contenido y Campo vacío -- error bloqueante', () => {
    const data = buildTechnicalSheetData((l) => (l === 'valor1' ? 'Acero' : ''))
    const issues = evaluateEspecificacionesIssues(data.especificaciones)
    expect(issues).toEqual([
      { numero: 1, bloqueante: true, codigo: 'VALUE_WITHOUT_FIELD', campoActual: '', valorActual: 'Acero' },
    ])
  })

  it('ambos vacíos -- válido, sin issue', () => {
    const data = buildTechnicalSheetData(() => '')
    expect(evaluateEspecificacionesIssues(data.especificaciones)).toHaveLength(0)
  })

  it('hueco intermedio (completo -> vacío -> completo) -- ERROR bloqueante en la pareja vacía', () => {
    // CAMBIO DE REGLA (2026-08-13): el hueco pasó de advertencia a error, y se
    // señala la pareja VACÍA (la 2), que es donde está el problema, no la
    // completa que venía detrás (la 3).
    const record: Record<string, string> = { campo1: 'A', valor1: '1', campo3: 'C', valor3: '3' }
    const data = buildTechnicalSheetData((l) => record[l] ?? '')
    const issues = evaluateEspecificacionesIssues(data.especificaciones)
    expect(issues).toEqual([
      { numero: 2, bloqueante: true, codigo: 'INTERMEDIATE_PAIR_GAP', campoActual: '', valorActual: '' },
    ])
  })

  it('las 31 parejas completas -- sin issues', () => {
    const record: Record<string, string> = {}
    for (let n = 1; n <= 31; n++) {
      record[`campo${n}`] = `Campo real ${n}`
      record[`valor${n}`] = `Valor real ${n}`
    }
    const data = buildTechnicalSheetData((l) => record[l] ?? '')
    expect(evaluateEspecificacionesIssues(data.especificaciones)).toHaveLength(0)
    expect(data.especificaciones.filter((e) => e.campo && e.valor)).toHaveLength(31)
  })
})
