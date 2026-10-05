/// <reference types="node" />
// Con OpenCV.js REAL (carga en ~100 ms; corre en el jsdom de siempre): escenas sintéticas de una cámara apuntando a
// una hoja, para probar lo que "typecheck pasa" no prueba -- que el escáner de verdad encuentra
// la hoja, la mide y la endereza (la lección de la Fase 5: nunca se había cargado en un
// navegador real).
import { createRequire } from 'node:module'
import { beforeAll, describe, expect, it } from 'vitest'
import { corregirPerspectiva, detectarHoja, type ImagenRaw } from './deteccionHoja'
import type { Punto } from './documentScanner'

/* eslint-disable @typescript-eslint/no-explicit-any */
let cv: any
// `require` y no `import`: el paquete exporta LA PROMESA de OpenCV (`module.exports = factory()`) y el
// interop de ESM que mete Vite la envuelve en un objeto "thenable" que no se puede esperar (el mismo
// problema que documenta scannerWorker.ts).
beforeAll(async () => { cv = await createRequire(import.meta.url)('@techstark/opencv-js') })

const ANCHO = 480
const ALTO = 640

interface Escena {
  /** Esquinas de la hoja (arriba-izq, arriba-der, abajo-der, abajo-izq) en el cuadro. */
  hoja?: Punto[]
  fondo?: number
  papel?: number
  desenfoque?: number
  sombra?: boolean
}

function aImagenRaw(mat: any): ImagenRaw {
  const rgba = new cv.Mat()
  cv.cvtColor(mat, rgba, cv.COLOR_RGB2RGBA)
  const img = { data: new Uint8ClampedArray(rgba.data), width: mat.cols, height: mat.rows }
  rgba.delete()
  return img
}

/** Una hoja con renglones de texto, dibujada plana y llevada a `esc.hoja` con una homografía. */
function escena(esc: Escena): ImagenRaw {
  const fondo = esc.fondo ?? 40
  const papel = esc.papel ?? 235
  const plano = new cv.Mat(800, 600, cv.CV_8UC3, new cv.Scalar(papel, papel, papel, 255))
  for (let y = 70; y < 760; y += 36) {
    cv.putText(plano, 'Manual de uso del equipo 0123456789', new cv.Point(40, y), cv.FONT_HERSHEY_SIMPLEX, 0.8, new cv.Scalar(20, 20, 20, 255), 2)
  }
  const lienzo = new cv.Mat(ALTO, ANCHO, cv.CV_8UC3, new cv.Scalar(fondo, fondo, fondo, 255))
  if (esc.hoja) {
    const origen = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, 600, 0, 600, 800, 0, 800])
    const destino = cv.matFromArray(4, 1, cv.CV_32FC2, esc.hoja.flatMap((p) => [p.x, p.y]))
    const M = cv.getPerspectiveTransform(origen, destino)
    cv.warpPerspective(plano, lienzo, M, new cv.Size(ANCHO, ALTO), cv.INTER_LINEAR, cv.BORDER_TRANSPARENT)
    origen.delete(); destino.delete(); M.delete()
  }
  if (esc.sombra) {
    // Luz despareja: se oscurece la mitad derecha de a poco.
    for (let x = 0; x < ANCHO; x++) {
      const k = 1 - 0.45 * (x / ANCHO)
      const col = lienzo.colRange(x, x + 1)
      col.convertTo(col, -1, k, 0)
      col.delete()
    }
  }
  if (esc.desenfoque) cv.GaussianBlur(lienzo, lienzo, new cv.Size(esc.desenfoque, esc.desenfoque), 0)
  plano.delete()
  const img = aImagenRaw(lienzo)
  lienzo.delete()
  return img
}

const rect = (x0: number, y0: number, x1: number, y1: number): Punto[] => [{ x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }, { x: x0, y: y1 }]

function distanciaMax(a: Punto[], b: Punto[]): number {
  // Emparejando cada esquina de `a` con la más cercana de `b`.
  return Math.max(...a.map((p) => Math.min(...b.map((q) => Math.hypot(p.x - q.x, p.y - q.y)))))
}

describe('detectarHoja (OpenCV real)', () => {
  it('encuentra una hoja clara sobre fondo oscuro, con sus 4 esquinas', () => {
    const real = rect(40, 40, 440, 600)
    const r = detectarHoja(cv, escena({ hoja: real }))
    expect(r.puntos).not.toBeNull()
    expect(distanciaMax(real, r.puntos!)).toBeLessThan(6)
  })

  it('encuentra la hoja aunque el fondo casi no contraste en bordes (mesa clara)', () => {
    const real = rect(50, 50, 430, 590)
    const r = detectarHoja(cv, escena({ hoja: real, fondo: 150, papel: 240 }))
    expect(r.puntos).not.toBeNull()
    expect(distanciaMax(real, r.puntos!)).toBeLessThan(8)
  })

  it('encuentra una hoja oscura (carátula) sobre una mesa clara', () => {
    const real = rect(50, 50, 430, 590)
    const r = detectarHoja(cv, escena({ hoja: real, fondo: 220, papel: 60 }))
    expect(r.puntos).not.toBeNull()
    expect(distanciaMax(real, r.puntos!)).toBeLessThan(8)
  })

  it('con la hoja girada y en perspectiva sigue encontrando las 4 esquinas', () => {
    const real: Punto[] = [{ x: 70, y: 60 }, { x: 420, y: 30 }, { x: 445, y: 590 }, { x: 40, y: 610 }]
    const r = detectarHoja(cv, escena({ hoja: real }))
    expect(r.puntos).not.toBeNull()
    expect(distanciaMax(real, r.puntos!)).toBeLessThan(10)
  })

  it('sin hoja en el cuadro no inventa una', () => {
    expect(detectarHoja(cv, escena({})).puntos).toBeNull()
  })

  it('una hoja desenfocada mide mucho menos nítida que la misma enfocada', () => {
    const real = rect(40, 40, 440, 600)
    const nitida = detectarHoja(cv, escena({ hoja: real })).nitidez
    const algo = detectarHoja(cv, escena({ hoja: real, desenfoque: 5 })).nitidez
    const muy = detectarHoja(cv, escena({ hoja: real, desenfoque: 11 })).nitidez
    console.log('nitidez enfocada / poco / muy desenfocada:', nitida.toFixed(0), algo.toFixed(0), muy.toFixed(0))
    expect(nitida).toBeGreaterThan(algo)
    expect(algo).toBeGreaterThan(muy)
  })
})

describe('corregirPerspectiva (OpenCV real)', () => {
  it('endereza la hoja al tamaño de su cuadrilátero', () => {
    const real: Punto[] = [{ x: 70, y: 60 }, { x: 420, y: 30 }, { x: 445, y: 590 }, { x: 40, y: 610 }]
    const out = corregirPerspectiva(cv, escena({ hoja: real }), real)
    expect(out.width).toBeGreaterThan(330)
    expect(out.height).toBeGreaterThan(540)
    expect(out.data.length).toBe(out.width * out.height * 4)
  })

  it('con luz despareja el papel queda parejo de lado a lado', () => {
    const real = rect(40, 40, 440, 600)
    const sinSombra = escena({ hoja: real })
    const conSombra = escena({ hoja: real, sombra: true })
    const medir = (img: ImagenRaw) => {
      const out = corregirPerspectiva(cv, img, real)
      // Brillo medio del margen izquierdo y del derecho (sin texto).
      const franja = (x0: number) => {
        let suma = 0, n = 0
        for (let y = 10; y < out.height - 10; y++) for (let x = x0; x < x0 + 8; x++) { suma += out.data[(y * out.width + x) * 4]; n++ }
        return suma / n
      }
      return { izq: franja(2), der: franja(out.width - 12) }
    }
    const antes = conSombra
    const a = antes.data
    const brilloSinCorregir = (x: number) => a[(300 * antes.width + x) * 4]
    const diferenciaOriginal = Math.abs(brilloSinCorregir(60) - brilloSinCorregir(420))
    const r = medir(conSombra)
    console.log('diferencia izq/der sin corregir:', diferenciaOriginal, ' corregida:', Math.abs(r.izq - r.der).toFixed(1), medir(sinSombra))
    expect(Math.abs(r.izq - r.der)).toBeLessThan(diferenciaOriginal / 2)
  })
})
