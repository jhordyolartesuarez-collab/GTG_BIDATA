import { describe, expect, it } from 'vitest'
import { itemsVisibles } from '../../components/layout/navItems'
import { esSoloLectura, rutaBasePorRol } from './rutas'

describe('rol IMPORTACIONES', () => {
  it('ve contenedores, productos y chats; nada del almacén ni de administración', () => {
    expect(itemsVisibles('IMPORTACIONES').map((i) => i.to))
      .toEqual(['/chats', '/ot-garantias', '/buscar', '/fotos-fuentes', '/mis-avisos', '/cuenta/contrasena'])
    expect(rutaBasePorRol('IMPORTACIONES')).toBe('/fotos-fuentes')
    expect(esSoloLectura('IMPORTACIONES')).toBe(true)
  })
})
