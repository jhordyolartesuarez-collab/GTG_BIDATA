import { describe, expect, it } from 'vitest'
import {
  escalaAjuste, escalaReal, limitarDesplazamiento, limitarZoom, zoomAlrededorDe, zoomOriginal, ZOOM_MAX, type Medidas,
} from './zoomPan'

// Pantalla de celular vertical y una foto guardada de 2000 x 1500 px.
const m: Medidas = { ancho: 400, alto: 800, imgAncho: 2000, imgAlto: 1500 }

describe('zoomPan', () => {
  it('el ajuste hace entrar la imagen entera', () => {
    expect(escalaAjuste(m)).toBeCloseTo(0.2) // limita el ancho: 400 / 2000
    expect(escalaReal(m, 1)).toBeCloseTo(0.2)
  })

  it('con medidas todavía desconocidas no divide por cero', () => {
    expect(escalaAjuste({ ancho: 0, alto: 0, imgAncho: 0, imgAlto: 0 })).toBe(1)
  })

  it('tamaño original es 1 píxel de la foto por píxel de pantalla', () => {
    const z = zoomOriginal(m)
    expect(z).toBeCloseTo(5)
    expect(escalaReal(m, z)).toBeCloseTo(1)
  })

  it('una foto más chica que la pantalla no se "achica" por debajo del ajuste', () => {
    const chica: Medidas = { ancho: 1000, alto: 1000, imgAncho: 200, imgAlto: 100 }
    expect(zoomOriginal(chica)).toBe(1)
  })

  it('el zoom queda entre el ajuste y el máximo', () => {
    expect(limitarZoom(0.3)).toBe(1)
    expect(limitarZoom(50)).toBe(ZOOM_MAX)
    expect(limitarZoom(3)).toBe(3)
  })

  it('con la imagen entera a la vista no hay desplazamiento posible', () => {
    expect(limitarDesplazamiento(m, 1, 120, -80)).toEqual({ x: 0, y: 0 })
  })

  it('ampliada, los bordes de la imagen no se separan de los del contenedor', () => {
    // A 1:1 la imagen mide 2000 x 1500 sobre 400 x 800: sobran 800 px a cada lado en X y 350 en Y.
    expect(limitarDesplazamiento(m, 5, 5000, 5000)).toEqual({ x: 800, y: 350 })
    expect(limitarDesplazamiento(m, 5, -5000, -5000)).toEqual({ x: -800, y: -350 })
  })

  it('al acercar con un dedo en un punto, ese punto de la imagen no se mueve', () => {
    const antes = { zoom: 1, x: 0, y: 0 }
    const px = 50 // cerca del centro: sin que el tope de bordes mueva la imagen
    const py = 20
    const despues = zoomAlrededorDe(m, antes, 4, px, py)
    // El punto de la imagen bajo el dedo: (p - t) / s. Tiene que ser el mismo antes y después.
    const bajoElDedo = (v: { zoom: number; x: number; y: number }) => [(px - v.x) / escalaReal(m, v.zoom), (py - v.y) / escalaReal(m, v.zoom)]
    expect(bajoElDedo(despues)[0]).toBeCloseTo(bajoElDedo(antes)[0], 5)
    expect(bajoElDedo(despues)[1]).toBeCloseTo(bajoElDedo(antes)[1], 5)
  })

  it('volver al ajuste recentra la imagen', () => {
    const ampliada = zoomAlrededorDe(m, { zoom: 1, x: 0, y: 0 }, 4, 150, 100)
    expect(zoomAlrededorDe(m, ampliada, 1, 0, 0)).toEqual({ zoom: 1, x: 0, y: 0 })
  })
})
