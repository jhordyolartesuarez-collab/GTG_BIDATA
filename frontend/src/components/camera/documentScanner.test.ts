import { describe, expect, it } from 'vitest'
import { ordenarEsquinas } from './documentScanner'

describe('ordenarEsquinas', () => {
  it('ordena 4 puntos desordenados como arriba-izq, arriba-der, abajo-der, abajo-izq', () => {
    // approxPolyDP puede devolver los puntos en cualquier orden sobre el
    // contorno -- acá empiezan por abajo-der y van en sentido antihorario,
    // a propósito, para no coincidir por casualidad con el orden esperado.
    const desordenados = [
      { x: 100, y: 90 }, // abajo-der
      { x: 100, y: 10 }, // arriba-der
      { x: 10, y: 10 }, // arriba-izq
      { x: 10, y: 90 }, // abajo-izq
    ]

    const [arribaIzq, arribaDer, abajoDer, abajoIzq] = ordenarEsquinas(desordenados)

    expect(arribaIzq).toEqual({ x: 10, y: 10 })
    expect(arribaDer).toEqual({ x: 100, y: 10 })
    expect(abajoDer).toEqual({ x: 100, y: 90 })
    expect(abajoIzq).toEqual({ x: 10, y: 90 })
  })
})
