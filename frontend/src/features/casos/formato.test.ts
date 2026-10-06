import { describe, expect, it } from 'vitest'
import { describirCambios, describirEvento, trozosConMenciones } from './formato'
import { problemaDeArchivo } from './archivos'
import type { EventoCaso } from '../../api/casos'

describe('formato de casos', () => {
  it('marca solo las menciones reales (de la lista del servidor)', () => {
    expect(trozosConMenciones('Hola @JSERNA y @nadie, mira', ['JSERNA'])).toEqual([
      { texto: 'Hola ', mencion: false },
      { texto: '@JSERNA', mencion: true },
      { texto: ' y @nadie, mira', mencion: false },
    ])
    expect(trozosConMenciones('sin menciones', [])).toEqual([{ texto: 'sin menciones', mencion: false }])
  })

  it('describe los cambios con la etiqueta del campo', () => {
    expect(describirCambios({ cantidad: [null, 4], sin_ot: [0, 1], sede_destino: ['ATE CENTRAL', 'CANGALLO'] })).toEqual([
      'Cantidad observada: — → 4', 'Sin Orden de Trabajo: no → sí', 'Sede de destino: ATE CENTRAL → CANGALLO',
    ])
  })

  it('describe cada decisión en palabras', () => {
    const e = { tipo: 'DECISION', accion: 'dar_visto_bueno' } as EventoCaso
    expect(describirEvento(e)).toBe('dio el visto bueno final')
    expect(describirEvento({ ...e, tipo: 'COMENTARIO', accion: null })).toBe('comentó')
  })

  it('valida tipo y tamaño de las fotos antes de subirlas', () => {
    expect(problemaDeArchivo(new File(['x'], 'a.jpg', { type: 'image/jpeg' }))).toBeNull()
    expect(problemaDeArchivo(new File(['x'], 'a.pdf', { type: 'application/pdf' }))).toMatch(/no es una foto/)
    expect(problemaDeArchivo(new File([], 'b.png', { type: 'image/png' }))).toMatch(/vacía/)
    const grande = new File(['x'], 'c.webp', { type: 'image/webp' })
    Object.defineProperty(grande, 'size', { value: 26 * 1024 * 1024 })
    expect(problemaDeArchivo(grande)).toMatch(/25 MB/)
  })
})
