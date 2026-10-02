import { describe, expect, it } from 'vitest'
import { OBSERVACIONES_CHIPS } from '../../api/fotosFuentes'
import { sugerenciasParaChips } from './sugerenciasFotos'

describe('sugerenciasParaChips', () => {
  it('sin chips devuelve la lista genérica', () => {
    expect(sugerenciasParaChips([])).toEqual(['Producto completo', 'Placa o etiqueta', 'Accesorios'])
  })

  it('las sugerencias salen de los chips marcados, sin repetir', () => {
    const s = sugerenciasParaChips(['Caja Rota (CCA)', 'Cambio de descripción (BIDATA)'])
    expect(s).toContain('Primer plano del daño')
    expect(s).toContain('Placa o etiqueta técnica legible')
    expect(s).not.toContain('Interior de la caja vacía')
    expect(new Set(s).size).toBe(s.length)
  })

  it('los 4 chips fijos tienen sugerencias propias', () => {
    expect(OBSERVACIONES_CHIPS).toEqual([
      'Accesorio faltante (CCA)', 'Caja Rota (CCA)', 'Observación de caja (CCA)', 'Cambio de descripción (BIDATA)', 'Diferencia de Diseño (ID)', 'Agregar a la web (ID)',
    ])
    for (const c of OBSERVACIONES_CHIPS) expect(sugerenciasParaChips([c]).length).toBeGreaterThan(1)
  })
})
