import { describe, expect, it } from 'vitest'
import { evaluarHoja, movimientoEsquinas, UMBRALES_HOJA, type EntradaHoja } from './evaluarHoja'
import type { Punto } from './documentScanner'

// Cuadro vertical de celular (como el que manda la cámara al detector).
const CUADRO = { ancho: 480, alto: 640 }
const rect = (x0: number, y0: number, x1: number, y1: number): Punto[] => [
  { x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }, { x: x0, y: y1 },
]
// Una hoja bien puesta: llena el cuadro a lo ancho con margen y se ven las 4 esquinas.
const BIEN = rect(30, 40, 450, 600)
const entrada = (puntos: Punto[] | null, extra: Partial<EntradaHoja> = {}): EntradaHoja => ({
  puntos, cuadro: CUADRO, nitidez: 3000, pico: 3000, ...extra,
})

describe('evaluarHoja', () => {
  it('sin nada en el cuadro pide buscar la hoja', () => {
    const r = evaluarHoja(entrada(null), null)
    expect(r.estado).toBe('sin-hoja')
    expect(r.cobertura).toBe(0)
  })

  it('una hoja entera, de frente, quieta y nítida está lista', () => {
    const r = evaluarHoja(entrada(BIEN), BIEN)
    expect(r.estado).toBe('lista')
    expect(r.mensaje).toBe('Hoja lista ✓')
    expect(r.cobertura).toBeGreaterThan(0.85)
  })

  it('si una esquina toca el borde del cuadro, la hoja está cortada', () => {
    expect(evaluarHoja(entrada(rect(0, 40, 450, 600)), null).estado).toBe('incompleta')
    expect(evaluarHoja(entrada(rect(30, 40, 450, 640)), null).estado).toBe('incompleta')
    expect(evaluarHoja(entrada(rect(30, 3, 450, 600)), null).estado).toBe('incompleta')
  })

  it('una hoja chica en el cuadro pide acercarse', () => {
    const r = evaluarHoja(entrada(rect(120, 160, 360, 480)), null)
    expect(r.estado).toBe('lejos')
    expect(r.mensaje).toBe('Acerca el celular: la hoja debe llenar la pantalla.')
  })

  it('en un cuadro horizontal con la hoja vertical sugiere girar el celular', () => {
    const horizontal = { ancho: 640, alto: 480 }
    const r = evaluarHoja({ puntos: rect(250, 80, 390, 400), cuadro: horizontal, nitidez: 3000, pico: 3000 }, null)
    expect(r.estado).toBe('lejos')
    expect(r.mensaje).toBe('Gira el celular a vertical: así la hoja se ve más grande.')
  })

  it('la cobertura se mide contra lo que cabe: una hoja vertical que llena el alto del cuadro vertical alcanza', () => {
    // La hoja ocupa ~60 % del ANCHO pero ~93 % del ALTO: por su lado limitante llena el cuadro.
    expect(evaluarHoja(entrada(rect(90, 20, 390, 620)), null).estado).toBe('lista')
  })

  it('muy inclinada (un lado casi el doble de su opuesto) pide ponerse de frente', () => {
    const trapecio: Punto[] = [{ x: 120, y: 40 }, { x: 360, y: 40 }, { x: 450, y: 600 }, { x: 30, y: 600 }]
    expect(evaluarHoja(entrada(trapecio), null).estado).toBe('torcida')
  })

  it('una inclinación leve no molesta', () => {
    const leve: Punto[] = [{ x: 45, y: 40 }, { x: 435, y: 40 }, { x: 450, y: 600 }, { x: 30, y: 600 }]
    expect(evaluarHoja(entrada(leve), null).estado).toBe('lista')
  })

  it('si las esquinas se mueven respecto de la medición anterior, pide mantener firme', () => {
    const corrida = BIEN.map((p) => ({ x: p.x + 24, y: p.y + 14 }))
    expect(evaluarHoja(entrada(BIEN), corrida).estado).toBe('movida')
    // Un temblor mínimo no cuenta.
    expect(evaluarHoja(entrada(BIEN), BIEN.map((p) => ({ x: p.x + 2, y: p.y + 1 }))).estado).toBe('lista')
  })

  it('sin nitidez suficiente (absoluta o frente al mejor valor reciente) pide enfocar', () => {
    expect(evaluarHoja(entrada(BIEN, { nitidez: UMBRALES_HOJA.nitidezMin - 1, pico: 100 }), BIEN).estado).toBe('borrosa')
    // Nítida en absoluto, pero mucho menos que hace un momento (el enfoque se está yendo).
    expect(evaluarHoja(entrada(BIEN, { nitidez: 900, pico: 4000 }), BIEN).estado).toBe('borrosa')
    expect(evaluarHoja(entrada(BIEN, { nitidez: 2500, pico: 4000 }), BIEN).estado).toBe('lista')
  })

  it('si no se pudo medir la nitidez, no la exige', () => {
    expect(evaluarHoja(entrada(BIEN, { nitidez: null, pico: null }), BIEN).estado).toBe('lista')
  })

  it('el orden de los avisos: primero que se vea entera, luego tamaño, forma, quietud y enfoque', () => {
    // Cortada Y borrosa Y chica: lo primero es que se vea entera.
    expect(evaluarHoja(entrada(rect(0, 200, 200, 400), { nitidez: 1 }), null).estado).toBe('incompleta')
    // Chica Y borrosa: acercarse primero.
    expect(evaluarHoja(entrada(rect(120, 160, 360, 480), { nitidez: 1 }), null).estado).toBe('lejos')
  })

  it('movimientoEsquinas no depende del orden en que vengan las esquinas', () => {
    const desordenadas = [BIEN[2], BIEN[0], BIEN[3], BIEN[1]]
    expect(movimientoEsquinas(BIEN, desordenadas, CUADRO)).toBe(0)
  })
})
