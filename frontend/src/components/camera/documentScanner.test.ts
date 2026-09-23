import { describe, expect, it } from 'vitest'
import { escalarPuntosDeteccion, ordenarEsquinas } from './documentScanner'

describe('escalarPuntosDeteccion', () => {
  it('escala del tamaño reducido de detección al tamaño real del video', () => {
    const puntos = [{ x: 32, y: 24 }, { x: 288, y: 216 }]
    // Frame de detección 320x240 -> video real 1280x960 (factor 4 en ambos ejes)
    const escalados = escalarPuntosDeteccion(puntos, { ancho: 320, alto: 240 }, { ancho: 1280, alto: 960 })
    expect(escalados).toEqual([{ x: 128, y: 96 }, { x: 1152, y: 864 }])
  })

  it('escala cada eje de forma independiente cuando la proporción no coincide', () => {
    const puntos = [{ x: 10, y: 10 }]
    const escalados = escalarPuntosDeteccion(puntos, { ancho: 100, alto: 100 }, { ancho: 200, alto: 400 })
    expect(escalados).toEqual([{ x: 20, y: 40 }])
  })
})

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
