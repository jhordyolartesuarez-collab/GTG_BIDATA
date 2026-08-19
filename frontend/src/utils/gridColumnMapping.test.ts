import { describe, expect, it } from 'vitest'
import { buildColumnMeta, groupForLogical, logicalNameForHeader } from './gridColumnMapping'

describe('logicalNameForHeader', () => {
  it('reconoce las parejas Campo/Valor por número', () => {
    expect(logicalNameForHeader('Campo7')).toBe('campo7')
    expect(logicalNameForHeader('Valor7')).toBe('valor7')
  })

  it('distingue Valor.N (Carac) de ValorN (Campo/Valor)', () => {
    expect(logicalNameForHeader('Valor.3')).toBe('valorpunto3')
    expect(logicalNameForHeader('Valor3')).toBe('valor3')
  })

  it('reconoce encabezados críticos por candidatos alternativos', () => {
    expect(logicalNameForHeader('Sku')).toBe('sku')
    expect(logicalNameForHeader('SKU')).toBe('sku')
    expect(logicalNameForHeader('FT. WEB')).toBe('ftweb')
    expect(logicalNameForHeader('FT.WEB')).toBe('ftweb')
    expect(logicalNameForHeader('Nº ORDEN')).toBe('norden')
  })
})

describe('groupForLogical', () => {
  it('agrupa columnas calculadas como Calculadas', () => {
    expect(groupForLogical('avance')).toBe('Calculadas')
    expect(groupForLogical('vigente')).toBe('Calculadas')
  })

  it('agrupa Campo/Valor como Especificaciones técnicas', () => {
    expect(groupForLogical('campo12')).toBe('Especificaciones técnicas')
    expect(groupForLogical('valor12')).toBe('Especificaciones técnicas')
  })

  it('agrupa Carac/Valor.N como Características web', () => {
    expect(groupForLogical('carac2')).toBe('Características web')
    expect(groupForLogical('valorpunto2')).toBe('Características web')
  })
})

describe('buildColumnMeta', () => {
  it('conserva el orden real de los encabezados (nunca lo reordena)', () => {
    const headers = ['Modelo', 'Sku', 'Campo1', 'Valor1', 'AVANCE']
    const meta = buildColumnMeta(headers)
    expect(meta.map((m) => m.header)).toEqual(headers)
  })

  it('marca las columnas calculadas como no editables/calculadas', () => {
    const meta = buildColumnMeta(['Modelo', 'AVANCE', 'VIGENTE', 'FT. WEB', 'Nº ORDEN'])
    expect(meta.filter((m) => m.calculated).map((m) => m.logical).sort()).toEqual(
      ['avance', 'ftweb', 'norden', 'vigente'].sort(),
    )
  })

  it('marca Modelo y Sku como requeridos', () => {
    const meta = buildColumnMeta(['Modelo', 'Sku', 'Marca'])
    expect(meta.find((m) => m.logical === 'modelo')?.requerido).toBe(true)
    expect(meta.find((m) => m.logical === 'sku')?.requerido).toBe(true)
    expect(meta.find((m) => m.logical === 'marca')?.requerido).toBe(false)
  })

  it('descarta encabezados vacíos (columnas CM:CO fuera de tabla)', () => {
    const meta = buildColumnMeta(['Modelo', '', '  '])
    expect(meta).toHaveLength(1)
  })
})
