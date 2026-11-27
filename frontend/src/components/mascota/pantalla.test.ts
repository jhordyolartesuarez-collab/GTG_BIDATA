import { describe, it, expect, afterEach } from 'vitest'
import { buscarElemento } from './pantalla'

describe('pantalla (ojos de la mascota)', () => {
  afterEach(() => { document.body.innerHTML = '' })

  it('encuentra por texto: primero exacto, si no el más específico', () => {
    document.body.innerHTML = `
      <div class="mascota-capa"><button>Abrir</button></div>
      <main id="contenido"><div class="card-surface">Packing P2026-88 <button>Abrir</button></div>
        <button>Abrir en ventana propia</button></main>`
    expect(buscarElemento('abrir')?.closest('.card-surface')).not.toBeNull() // nunca la propia mascota
    expect(buscarElemento('P2026-88')?.className).toBe('card-surface')
    expect(buscarElemento('no existe')).toBeNull()
  })
})
