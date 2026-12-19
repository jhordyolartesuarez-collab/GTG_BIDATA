import { describe, expect, it } from 'vitest'
import { itemsVisibles } from '../../components/layout/navItems'
import { ROLES_CHAT_PACKING, esSoloLectura, rutaBasePorRol } from './rutas'

describe('rol IMPORTACIONES', () => {
  it('ve contenedores, productos y chats; nada del almacén ni de administración', () => {
    expect(itemsVisibles('IMPORTACIONES').map((i) => i.to))
      .toEqual(['/chats', '/ot-garantias', '/buscar', '/fotos-fuentes', '/mis-avisos', '/cuenta/contrasena'])
    expect(rutaBasePorRol('IMPORTACIONES')).toBe('/fotos-fuentes')
    expect(esSoloLectura('IMPORTACIONES')).toBe(true)
  })
})

describe('rol OPERACIONES', () => {
  it('entra a sus descargas; packings y productos solo en lectura; nada del almacén ni chats', () => {
    expect(itemsVisibles('OPERACIONES').map((i) => i.to)).toEqual(['/ot-garantias', '/operaciones', '/operaciones/agenda',
      '/operaciones/calidad', '/buscar', '/fotos-fuentes', '/mis-avisos', '/cuenta/contrasena'])
    expect(ROLES_CHAT_PACKING).not.toContain('OPERACIONES')
    expect(rutaBasePorRol('OPERACIONES')).toBe('/operaciones')
    expect(esSoloLectura('OPERACIONES')).toBe(true)
  })
})
