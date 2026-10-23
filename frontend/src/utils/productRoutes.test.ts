import { describe, expect, it } from 'vitest'
import { buildCreateFromZkUrl, buildProductEditUrl, parseProductEditSearch } from './productRoutes'

describe('buildProductEditUrl', () => {
  it('codifica una barra en el Modelo', () => {
    expect(buildProductEditUrl('8100B-S/24')).toBe('/productos/editar?modelo=8100B-S%2F24')
  })

  it('codifica espacios', () => {
    expect(buildProductEditUrl('MODELO CON ESPACIOS')).toBe(
      '/productos/editar?modelo=MODELO+CON+ESPACIOS',
    )
  })

  it.each([
    ['MODELO+PLUS', '/productos/editar?modelo=MODELO%2BPLUS'],
    ['MODELO#HASH', '/productos/editar?modelo=MODELO%23HASH'],
    ['MODELO?QUERY', '/productos/editar?modelo=MODELO%3FQUERY'],
    ['MODELO%PERCENT', '/productos/editar?modelo=MODELO%25PERCENT'],
    ['MODELO&AMP', '/productos/editar?modelo=MODELO%26AMP'],
  ])('codifica %s', (modelo, expected) => {
    expect(buildProductEditUrl(modelo)).toBe(expected)
  })

  it('un modelo numérico simple produce una URL legible', () => {
    expect(buildProductEditUrl('241208')).toBe('/productos/editar?modelo=241208')
  })
})

describe('buildCreateFromZkUrl', () => {
  it('un solo modelo produce un único parámetro', () => {
    expect(buildCreateFromZkUrl(['241208'])).toBe('/productos/nuevo-desde-zk?modelo=241208')
  })

  it('N modelos producen `modelo` repetido, en el mismo orden', () => {
    expect(buildCreateFromZkUrl(['A', 'B', 'C'])).toBe(
      '/productos/nuevo-desde-zk?modelo=A&modelo=B&modelo=C',
    )
  })

  it('codifica una barra en un modelo del lote', () => {
    expect(buildCreateFromZkUrl(['8100B-S/24'])).toBe('/productos/nuevo-desde-zk?modelo=8100B-S%2F24')
  })

  it('sin modelos, ningún parámetro', () => {
    expect(buildCreateFromZkUrl([])).toBe('/productos/nuevo-desde-zk?')
  })
})

describe('parseProductEditSearch', () => {
  it('lee el modelo cuando está presente', () => {
    const params = new URLSearchParams('modelo=8100B-S%2F24')
    expect(parseProductEditSearch(params)).toEqual({ modelo: '8100B-S/24', pendiente: null })
  })

  it('devuelve null si falta el parámetro', () => {
    expect(parseProductEditSearch(new URLSearchParams(''))).toEqual({ modelo: null, pendiente: null })
  })

  it('devuelve null si el parámetro está vacío', () => {
    expect(parseProductEditSearch(new URLSearchParams('modelo='))).toEqual({ modelo: null, pendiente: null })
  })

  it('es el inverso de buildProductEditUrl para un modelo con barra', () => {
    const url = buildProductEditUrl('8100B-S/24')
    const search = url.split('?')[1]
    expect(parseProductEditSearch(new URLSearchParams(search))).toEqual({ modelo: '8100B-S/24', pendiente: null })
  })

  it('lleva y trae el pendiente a corregir (mascota, "Llévame a corregirlo")', () => {
    const search = buildProductEditUrl('8100B-S/24', 'peso').split('?')[1]
    expect(parseProductEditSearch(new URLSearchParams(search))).toEqual({ modelo: '8100B-S/24', pendiente: 'peso' })
  })
})
