import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ejecutar, entender, responder, type Intencion } from './comandos'
import * as productsApi from '../../api/products'
import * as dashboardApi from '../../api/dashboard'
import * as almacenApi from '../../api/almacen'

vi.mock('../../api/products', () => ({ listarProductos: vi.fn(), buscarPorSku: vi.fn() }))
vi.mock('../../api/dashboard', () => ({ catalogoFiltros: vi.fn() }))
vi.mock('../../api/almacen', () => ({ listarRepuestos: vi.fn() }))

describe('entender (frase -> intención, sin IA)', () => {
  const casos: [string, Intencion][] = [
    ['Llévame a CONTROL de packing!', { tipo: 'ir', ruta: '/fotos-fuentes' }],
    ['abre el kardex', { tipo: 'ir', ruta: '/almacen/io' }],
    ['solicitudes de repuestos', { tipo: 'ir', ruta: '/almacen/solicitudes' }],
    ['almacén de repuestos', { tipo: 'ir', ruta: '/almacen' }],
    ['llevame al hisotrial', { tipo: 'ir', ruta: '/historial' }], // error de tipeo
    ['abre la ayuda', { tipo: 'ir', ruta: '/ayuda' }],
    ['ayuda', { tipo: 'ayuda' }],
    ['hola, ¿qué puedes hacer?', { tipo: 'ayuda' }],
    ['¿qué le falta a twlc1256-sp-55?', { tipo: 'producto', que: 'falta', modelo: 'TWLC1256-SP-55' }],
    ['ficha de 8100B-S/24.', { tipo: 'producto', que: 'ficha', modelo: '8100B-S/24' }],
    ['corrige los errores de TG10911576', { tipo: 'producto', que: 'editar', modelo: 'TG10911576' }],
    ['quién cambió TG10911576', { tipo: 'producto', que: 'historial', modelo: 'TG10911576' }],
    ['TG10911576', { tipo: 'producto', que: 'resumen', modelo: 'TG10911576' }],
    ['ficha 23419', { tipo: 'sku', que: 'ficha', sku: '23419' }],
    ['revisa el 23419', { tipo: 'sku', que: 'resumen', sku: '23419' }],
    ['packing P2025-88', { tipo: 'packing', prefijo: 'P2025', numero: 88, modelo: undefined }],
    ['abre el packing 122 en TWLC1256-SP-55', { tipo: 'packing', prefijo: 'P2026', numero: 122, modelo: 'TWLC1256-SP-55' }],
    ['caso #45', { tipo: 'caso', numero: 45 }],
    ['sube las fichas del packing 122', { tipo: 'fichas_packing', prefijo: 'P2026', numero: 122 }],
    ['prepara el scrap para el packing 117', { tipo: 'fichas_packing', prefijo: 'P2026', numero: 117 }],
    ['genera el lote de P2025-88', { tipo: 'fichas_packing', prefijo: 'P2025', numero: 88 }],
    ['muéstrame repuestos de bomba de agua', { tipo: 'repuestos', q: 'bomba de agua' }],
    ['stock del ZJ5132-S', { tipo: 'repuestos', q: 'zj5132-s' }],
    ['repuetos con descripción filtro', { tipo: 'repuestos', q: 'filtro' }], // error de tipeo
    ['¿Dónde está el botón Guardar?', { tipo: 'senalar', texto: 'guardar' }],
    ['', { tipo: 'nada' }],
    ['cuéntame un chiste', { tipo: 'nada' }],
  ]
  it.each(casos)('%s', (frase, esperado) => {
    expect(entender(frase, 2026)).toEqual(esperado)
  })
})

describe('responder (con el poder del rol, nunca más)', () => {
  beforeEach(() => vi.clearAllMocks())

  it('no lleva a una pantalla que el rol no tiene en su menú', async () => {
    expect((await responder('llévame al historial', 'CONTROL_CALIDAD')).acciones).toBeUndefined()
    expect((await responder('llévame al historial', 'ADMINISTRADOR')).acciones).toEqual([{ tipo: 'navegar', ruta: '/historial' }])
    expect((await responder('edita TG10911576', 'MARKETING')).texto).toMatch(/no está en tu menú/)
  })

  it('dice qué le falta con el catálogo del servidor y ofrece llevar al campo', async () => {
    vi.mocked(productsApi.listarProductos).mockResolvedValue({
      items: [{ modelo: 'TG10911576', banderas: ['sin_aplicacion'] }],
    } as unknown as Awaited<ReturnType<typeof productsApi.listarProductos>>)
    vi.mocked(dashboardApi.catalogoFiltros).mockResolvedValue([
      { id: 'sin_aplicacion', etiqueta: 'Aplicación', campo_editor: 'aplicacion' },
      { id: 'sin_peso', etiqueta: 'Peso', campo_editor: null },
    ] as unknown as Awaited<ReturnType<typeof dashboardApi.catalogoFiltros>>)
    const r = await responder('qué le falta a tg10911576', 'ADMINISTRADOR')
    expect(r.texto).toBe('TG10911576: Le falta: Aplicación.')
    expect(r.botones?.[0]).toEqual({ etiqueta: 'Llévame a corregirlo', ruta: '/productos/editar?modelo=TG10911576&pendiente=sin_aplicacion' })
  })

  it('fichas de un packing: deja el packing listo en Fichas TOGroup, nunca inicia el lote', async () => {
    expect((await responder('sube las fichas del packing 122', 'ADMINISTRADOR')).acciones)
      .toEqual([{ tipo: 'navegar', ruta: '/administracion/fichas-togroup?packing=P' + new Date().getFullYear() + '-122' }])
    expect((await responder('sube las fichas del packing 122', 'CONTROL_CALIDAD')).texto).toMatch(/no está en tu menú/)
    expect((await responder('cuéntame un chiste', 'ADMINISTRADOR')).entendido).toBe(false)
  })

  it('por SKU busca primero su Modelo', async () => {
    vi.mocked(productsApi.buscarPorSku).mockResolvedValue({ producto: { modelo: 'th215456' } } as unknown as Awaited<ReturnType<typeof productsApi.buscarPorSku>>)
    expect((await responder('ficha 21040', 'CONTROL_CALIDAD')).acciones).toEqual([{ tipo: 'navegar', ruta: '/ficha?modelo=TH215456' }])
    vi.mocked(productsApi.buscarPorSku).mockResolvedValue({ producto: null } as unknown as Awaited<ReturnType<typeof productsApi.buscarPorSku>>)
    expect((await responder('ficha 99999', 'ADMINISTRADOR')).texto).toBe('No encontré ningún producto con SKU 99999.')
  })

  it('repuestos: filtra como la Consulta del almacén y lleva a ella con la búsqueda', async () => {
    const r = (codigo: string, descripcion: string, disponible: number) =>
      ({ codigo, descripcion, disponible, unidad: 'UND', activo: true, estante: 'A', fila: '2', sku: null, modelo: null, familia: null, subfamilia: null, marca: null })
    vi.mocked(almacenApi.listarRepuestos).mockResolvedValue({
      repuestos: [r('ZJ5132-S', 'Bomba de agua', 3), r('ZJ9000', 'Filtro de aire', 0), r('ZJ5133', 'Bomba de aceite', 0)],
    } as unknown as Awaited<ReturnType<typeof almacenApi.listarRepuestos>>)
    const varios = await responder('repuestos de bomba', 'SOLICITANTE')
    expect(varios.texto).toMatch(/^2 repuestos con «bomba», 1 con disponible/)
    expect(varios.botones).toEqual([{ etiqueta: 'Ver los 2 en el almacén', ruta: '/almacen?q=bomba' }])
    const uno = await responder('stock de zj5132s', 'SOLICITANTE')
    expect(uno.texto).toContain('ZJ5132-S — Bomba de agua (3 UND, ubic. A-2)')
    expect(uno.botones?.[1]).toEqual({ etiqueta: 'Kardex', ruta: '/almacen/kardex/ZJ5132-S' })
    expect((await responder('repuestos de bomba', 'MARKETING')).texto).toMatch(/no está en tu menú/)
  })
})

describe('ir con filtros (Gemini lleva a la lista ya filtrada)', () => {
  it('acepta la query si la pantalla está en el menú del rol', async () => {
    const r = await ejecutar({ tipo: 'ir', ruta: '/productos?pendiente=empaque' }, 'ADMINISTRADOR')
    expect(r.acciones).toEqual([{ tipo: 'navegar', ruta: '/productos?pendiente=empaque' }])
    expect((await ejecutar({ tipo: 'ir', ruta: '/productos?pendiente=empaque' }, 'SOLICITANTE')).acciones).toBeUndefined()
  })
})
