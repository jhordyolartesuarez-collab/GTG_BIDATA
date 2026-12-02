import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { guardarRuta, olvidarRuta, volverALaUltimaRuta } from './ultimaRuta'

const PACKING = { pathname: '/fotos-fuentes', search: '?modo=packing&prefijo=P2026&numero=88' }
const instalada = (si: boolean) => vi.stubGlobal('matchMedia', () => ({ matches: si }))
const abrir = (en = '/') => {
  history.replaceState(null, '', en)
  volverALaUltimaRuta()
  return location.pathname + location.search
}

beforeEach(() => {
  localStorage.clear()
  instalada(true)
})
afterEach(() => vi.unstubAllGlobals())

it('la app instalada vuelve a la última pantalla con su packing', () => {
  guardarRuta(PACKING)
  expect(abrir()).toBe('/fotos-fuentes?modo=packing&prefijo=P2026&numero=88')
})

it('un enlace directo manda sobre lo recordado', () => {
  guardarRuta(PACKING)
  expect(abrir('/almacen/solicitudes/5')).toBe('/almacen/solicitudes/5')
})

it('no recuerda el login ni la plantilla sin menú; cerrar sesión lo olvida', () => {
  guardarRuta(PACKING)
  guardarRuta({ pathname: '/login', search: '' })
  guardarRuta({ pathname: '/fotos-fuentes/plantilla', search: '?x=1' })
  expect(abrir()).toContain('numero=88')
  olvidarRuta()
  expect(abrir()).toBe('/')
})

it('en el navegador normal no cambia nada', () => {
  guardarRuta(PACKING)
  instalada(false)
  expect(abrir()).toBe('/')
})
