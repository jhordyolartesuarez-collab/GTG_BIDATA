import { describe, it, expect, afterEach } from 'vitest'
import { buscarElemento, escribirEnCampo, leerPantalla, pulsar } from './pantalla'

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

describe('manos de la mascota (fase 6)', () => {
  afterEach(() => { document.body.innerHTML = '' })
  const pintar = () => {
    document.body.innerHTML = `
      <main id="contenido"><h1>Editar producto</h1>
        <label for="peso">Peso (kg)</label><input id="peso" value="1">
        <label for="clave">Clave</label><input id="clave" type="password" value="secreta">
        <label for="linea">Línea</label><select id="linea"><option value="a">Audio</option><option value="t">Televisores</option></select>
        <label><input type="checkbox" id="web"> Mostrar en la web</label>
        <button>Guardar cambios</button><button>Sin observaciones</button><button>Siguiente modelo</button>
        <a href="/api/exports/x.xlsx">Descargar</a>
      </main>`
  }

  it('lee la pantalla con los valores, nunca una contraseña', () => {
    pintar()
    const p = leerPantalla()
    expect(p.titulo).toBe('Editar producto')
    expect(p.campos).toContainEqual({ campo: 'Peso (kg)', tipo: 'text', valor: '1' })
    expect(p.campos).toContainEqual({ campo: 'Línea', tipo: 'lista', valor: 'Audio', opciones: ['Audio', 'Televisores'] })
    expect(JSON.stringify(p)).not.toContain('secreta')
  })

  it('escribe en campos, listas y casillas avisando a React', () => {
    pintar()
    const cambios: string[] = []
    document.addEventListener('input', (e) => cambios.push((e.target as HTMLInputElement).id))
    expect(escribirEnCampo('peso', '2.5')).toBe('Escribí «2.5» en «Peso (kg)».')
    expect((document.getElementById('peso') as HTMLInputElement).value).toBe('2.5')
    expect(cambios).toContain('peso')
    expect(escribirEnCampo('línea', 'televisores')).toBe('Elegí «Televisores» en «Línea».')
    expect(escribirEnCampo('mostrar en la web', 'sí')).toBe('Marqué «Mostrar en la web».')
    expect((document.getElementById('web') as HTMLInputElement).checked).toBe(true)
    expect(escribirEnCampo('clave', 'x')).toMatch(/No encontré/) // las contraseñas no son campos para ella
  })

  it('pulsa lo que no es final; los botones finales y las descargas los toca la persona', () => {
    pintar()
    let siguiente = 0
    buscarElemento('Siguiente modelo')!.addEventListener('click', () => siguiente++)
    expect(pulsar('siguiente modelo')).toBe('Pulsé «Siguiente modelo».')
    expect(siguiente).toBe(1)
    expect(pulsar('guardar cambios')).toMatch(/botón final/)
    expect(pulsar('sin observaciones')).toMatch(/botón final/)
    expect(pulsar('descargar')).toMatch(/lo abre la persona/)
  })

  it('en «Usuarios» no lee la pantalla ni pulsa nada que cambie el acceso de alguien', () => {
    document.body.innerHTML = `<main id="contenido"><h1>Usuarios</h1><p>BETO MARKETING</p><button>Cambiar rol</button>
      <button>Desactivar</button><button>Activar</button><button aria-label="Dar permiso MASCOTA a BETO">Dar permiso</button>
      <button>Quitar permiso</button></main>`
    for (const b of ['cambiar rol', 'desactivar', 'activar', 'dar permiso', 'quitar permiso']) expect(pulsar(b)).toMatch(/botón final/)
    window.history.pushState({}, '', '/usuarios')
    expect(JSON.stringify(leerPantalla())).not.toContain('BETO')
    window.history.pushState({}, '', '/')
  })
})
