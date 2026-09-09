import { describe, it, expect } from 'vitest'
import {
  ORIGEN_DASHBOARD,
  buildProductsUrl,
  contarFiltros,
  parseProductFilters,
  quitarFiltro,
} from './productFilters'

describe('buildProductsUrl', () => {
  it('sin filtros no ensucia la URL con una query vacía', () => {
    expect(buildProductsUrl({})).toBe('/productos')
  })

  it('un pendiente viaja como parámetro propio, no como texto libre', () => {
    expect(buildProductsUrl({ pendiente: ['medidas'] })).toBe('/productos?pendiente=medidas')
  })

  it('varios pendientes se repiten en vez de unirse con coma', () => {
    // "pendiente=medidas,peso" sería UN valor que el backend rechaza como id
    // desconocido -- el bug silencioso que esto evita.
    const url = buildProductsUrl({ pendiente: ['medidas', 'peso'] })
    expect(url).toContain('pendiente=medidas')
    expect(url).toContain('pendiente=peso')
    expect(url).not.toContain('medidas%2Cpeso')
  })

  it('combina grupos distintos en la misma URL', () => {
    const params = new URLSearchParams(
      buildProductsUrl({ marca: 'TILER', l_negocio: 'MAQUINARIA', pendiente: ['medidas'] }).split('?')[1],
    )
    expect(params.get('marca')).toBe('TILER')
    expect(params.get('l_negocio')).toBe('MAQUINARIA')
    expect(params.getAll('pendiente')).toEqual(['medidas'])
  })

  it('escapa valores con caracteres reservados', () => {
    const url = buildProductsUrl({ marca: 'A & B/C' })
    expect(url).not.toContain('A & B/C')
    expect(parseProductFilters(new URLSearchParams(url.split('?')[1])).marca).toBe('A & B/C')
  })

  it('marca el origen cuando se pide', () => {
    expect(buildProductsUrl({ marca: 'X' }, ORIGEN_DASHBOARD)).toContain('origen=dashboard')
    expect(buildProductsUrl({ marca: 'X' })).not.toContain('origen')
  })

  it('ida y vuelta: lo construido se vuelve a leer igual', () => {
    const filtros = {
      marca: 'TILER',
      familia: 'F1',
      subfamilia: 'SF1',
      l_negocio: 'MAQUINARIA',
      vigente_actual: 'VIGENTE',
      ft_web_actual: 'NO',
      con_errores: true,
      pendiente: ['medidas', 'peso'],
      q: 'texto',
    }
    const url = buildProductsUrl(filtros)
    expect(parseProductFilters(new URLSearchParams(url.split('?')[1]))).toEqual(filtros)
  })
})

describe('parseProductFilters', () => {
  it('ignora parámetros ajenos al filtro', () => {
    const f = parseProductFilters(new URLSearchParams('page=3&origen=dashboard&marca=X'))
    expect(f).toEqual({ marca: 'X' })
  })

  it('con_errores solo es true con el literal "true"', () => {
    expect(parseProductFilters(new URLSearchParams('con_errores=true')).con_errores).toBe(true)
    expect(parseProductFilters(new URLSearchParams('con_errores=1')).con_errores).toBeUndefined()
    expect(parseProductFilters(new URLSearchParams('con_errores=false')).con_errores).toBeUndefined()
  })

  it('descarta pendientes vacíos', () => {
    expect(parseProductFilters(new URLSearchParams('pendiente=&pendiente=medidas')).pendiente).toEqual([
      'medidas',
    ])
  })

  it('lee subfamilia, que la página antigua no leía', () => {
    expect(parseProductFilters(new URLSearchParams('subfamilia=01Antivuelcos')).subfamilia).toBe(
      '01Antivuelcos',
    )
  })
})

describe('quitarFiltro', () => {
  it('quita UN pendiente y conserva los demás filtros', () => {
    const antes = new URLSearchParams('marca=TILER&pendiente=medidas&pendiente=peso&page=4')
    const despues = quitarFiltro(antes, 'pendiente', 'medidas')
    expect(despues.getAll('pendiente')).toEqual(['peso'])
    expect(despues.get('marca')).toBe('TILER')
  })

  it('vuelve a la página 1: la 4 puede no existir con menos filtros', () => {
    const despues = quitarFiltro(new URLSearchParams('marca=X&page=4'), 'marca')
    expect(despues.get('page')).toBe('1')
    expect(despues.get('marca')).toBeNull()
  })

  it('no muta los parámetros de entrada', () => {
    const antes = new URLSearchParams('marca=X')
    quitarFiltro(antes, 'marca')
    expect(antes.get('marca')).toBe('X')
  })
})

describe('contarFiltros', () => {
  it('cuenta cada pendiente por separado', () => {
    expect(contarFiltros({})).toBe(0)
    expect(contarFiltros({ marca: 'X', pendiente: ['medidas', 'peso'] })).toBe(3)
    expect(contarFiltros({ con_errores: true })).toBe(1)
  })
})
