import { describe, expect, it } from 'vitest'
import { deriveCellState, evaluateCampoValorPairs } from './cellState'

describe('deriveCellState', () => {
  it('SIN_CAMBIO cuando la celda no fue tocada', () => {
    expect(deriveCellState('Acero', undefined)).toBe('SIN_CAMBIO')
  })

  it('SIN_CAMBIO cuando el valor editado es igual al original (tras trim)', () => {
    expect(deriveCellState('Acero', 'Acero')).toBe('SIN_CAMBIO')
    expect(deriveCellState('Acero', ' Acero ')).toBe('SIN_CAMBIO')
  })

  it('NUEVO_VALOR cuando estaba vacío y ahora tiene contenido', () => {
    expect(deriveCellState(null, 'Acero')).toBe('NUEVO_VALOR')
    expect(deriveCellState('', 'Acero')).toBe('NUEVO_VALOR')
  })

  it('BORRADO cuando tenía contenido y ahora queda vacío', () => {
    expect(deriveCellState('Acero', '')).toBe('BORRADO')
  })

  it('MODIFICADO cuando ambos tienen contenido pero distinto', () => {
    expect(deriveCellState('Acero', 'Aluminio')).toBe('MODIFICADO')
  })

  it('preserva ceros iniciales y guiones -- "0123" y "0123-A" no son "vacíos" ni iguales entre sí', () => {
    expect(deriveCellState('0123', '0123-A')).toBe('MODIFICADO')
    expect(deriveCellState(null, '0123')).toBe('NUEVO_VALOR')
  })
})

describe('evaluateCampoValorPairs', () => {
  function pairsFrom(values: Record<string, string>) {
    return evaluateCampoValorPairs((logical) => values[logical] ?? '', 5)
  }

  it('no marca nada cuando todas las parejas están completas o vacías', () => {
    const pairs = pairsFrom({ campo1: 'Material', valor1: 'Acero' })
    expect(pairs.every((p) => !p.bloqueante && !p.huecoIntermedio)).toBe(true)
  })

  it('marca bloqueante cuando Campo tiene contenido y Valor está vacío', () => {
    const pairs = pairsFrom({ campo1: 'Material' })
    expect(pairs[0].bloqueante).toBe(true)
  })

  it('marca bloqueante cuando Valor tiene contenido y Campo está vacío', () => {
    const pairs = pairsFrom({ valor3: 'Acero' })
    expect(pairs[2].bloqueante).toBe(true)
  })

  it('marca hueco intermedio: completa -> vacía -> completa', () => {
    // CAMBIO DE REGLA (2026-08-13): ahora se marca la pareja VACÍA (la 2), que
    // es donde está el problema, y es BLOQUEANTE. Antes se marcaba la completa
    // que venía detrás (la 3) y no bloqueaba.
    const pairs = pairsFrom({ campo1: 'Material', valor1: 'Acero', campo3: 'Peso', valor3: '2kg' })
    expect(pairs[1].huecoIntermedio).toBe(true)
    expect(pairs[1].bloqueante).toBe(true)
    expect(pairs[2].huecoIntermedio).toBe(false) // la pareja completa está bien
    expect(pairs[2].bloqueante).toBe(false)
  })

  it('no marca hueco cuando las vacías están al final (sin nada completo después)', () => {
    const pairs = pairsFrom({ campo1: 'Material', valor1: 'Acero' })
    expect(pairs.every((p) => !p.huecoIntermedio)).toBe(true)
  })
})
