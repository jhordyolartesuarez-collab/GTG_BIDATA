import { describe, expect, it } from 'vitest'
import { mensajeWhatsapp } from './mensajeWhatsapp'

describe('mensajeWhatsapp', () => {
  it('un SKU en una línea, varios con una línea por SKU', () => {
    const a = { sku: '22564', modelo: 'M1', descripcion_nueva: 'PISTOLA P/PINTAR' }
    const b = { sku: null, modelo: 'M2', descripcion_nueva: 'TALADRO' }
    expect(mensajeWhatsapp([a])).toBe(
      'Buen día, @Jhon Rodriguez ASISTENTE DE IMPORTACIONES , cambiar la descripción del SKU 22564 a "PISTOLA P/PINTAR"',
    )
    expect(mensajeWhatsapp([a, b])).toBe(
      'Buen día, @Jhon Rodriguez ASISTENTE DE IMPORTACIONES , cambiar la descripción de los siguientes SKU:\n' +
        'SKU 22564 a "PISTOLA P/PINTAR"\nSKU M2 a "TALADRO"',
    )
  })
})
