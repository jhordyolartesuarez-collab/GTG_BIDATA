import { describe, expect, it } from 'vitest'
import { itemsVisibles } from '../../components/layout/navItems'
import { conversaEnPackings } from '../../components/chat/tema'
import { ROLES_TODOS, esSoloLectura, rutaBasePorRol } from './rutas'

describe('rol IMPORTACIONES', () => {
  it('ve contenedores, productos y chats; nada del almacén ni de administración', () => {
    expect(itemsVisibles('IMPORTACIONES').map((i) => i.to))
      .toEqual(['/chats', '/ot-garantias', '/buscar', '/fotos-fuentes', '/mis-avisos', '/cuenta/contrasena'])
    expect(rutaBasePorRol('IMPORTACIONES')).toBe('/fotos-fuentes')
    expect(esSoloLectura('IMPORTACIONES')).toBe(true)
  })
})

describe('chats (2026-12-19: todas las áreas)', () => {
  it('todos los roles tienen «Chats»; en los packings conversa quien los ve', () => {
    expect(ROLES_TODOS.filter((r) => !itemsVisibles(r).some((i) => i.to === '/chats'))).toEqual([])
    expect(ROLES_TODOS.filter((r) => !conversaEnPackings(r))).toEqual(['SOLICITANTE'])
  })
})

describe('rol OPERACIONES', () => {
  it('entra a sus descargas y conversa en los packings; packings y productos en lectura; nada del almacén', () => {
    expect(itemsVisibles('OPERACIONES').map((i) => i.to)).toEqual(['/chats', '/ot-garantias', '/operaciones', '/operaciones/agenda',
      '/operaciones/calidad', '/buscar', '/fotos-fuentes', '/mis-avisos', '/cuenta/contrasena'])
    expect(rutaBasePorRol('OPERACIONES')).toBe('/operaciones')
    expect(esSoloLectura('OPERACIONES')).toBe(true)
  })
})
