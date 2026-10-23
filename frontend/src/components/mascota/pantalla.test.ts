import { describe, it, expect, afterEach } from 'vitest'
import { buscarElemento, capturarPantalla } from './pantalla'

describe('pantalla (ojos de la mascota)', () => {
  afterEach(() => { document.body.innerHTML = '' })

  it('captura lo que ve el usuario y nunca la propia mascota ni su chat', () => {
    document.body.innerHTML = `
      <main id="contenido"><h1>Control Packing UL</h1>
        <label for="n">Número</label><input id="n">
        <input type="password" aria-label="Contraseña">
        <button>Buscar modelos</button><a href="/fotos-fuentes/casos">Casos</a>
        <p role="alert">No se pudo cargar el packing.</p>
      </main>
      <div class="mascota-capa"><button>Modo Claude</button><textarea aria-label="Mensaje para Claude"></textarea></div>`
    expect(capturarPantalla('/fotos-fuentes')).toEqual({
      ruta: '/fotos-fuentes', titulo: 'Control Packing UL',
      avisos: ['Esta pantalla muestra un error: No se pudo cargar el packing.'],
      botones: ['Buscar modelos', 'Casos'], campos: ['Número'],
    })
  })

  it('encuentra por texto: primero exacto, si no el más específico', () => {
    document.body.innerHTML = `
      <main id="contenido"><div class="card-surface">Packing P2026-88 <button>Abrir</button></div>
        <button>Abrir en ventana propia</button></main>`
    expect(buscarElemento('abrir')?.textContent).toBe('Abrir')
    expect(buscarElemento('P2026-88')?.className).toBe('card-surface')
    expect(buscarElemento('no existe')).toBeNull()
  })
})
