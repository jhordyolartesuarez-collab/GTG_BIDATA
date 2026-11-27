import { describe, it, expect, vi, beforeEach } from 'vitest'
import { entender, responder, type Intencion } from './comandos'
import * as productsApi from '../../api/products'
import * as dashboardApi from '../../api/dashboard'

vi.mock('../../api/products', () => ({ listarProductos: vi.fn(), buscarPorSku: vi.fn() }))
vi.mock('../../api/dashboard', () => ({ catalogoFiltros: vi.fn() }))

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

  it('por SKU busca primero su Modelo', async () => {
    vi.mocked(productsApi.buscarPorSku).mockResolvedValue({ producto: { modelo: 'th215456' } } as unknown as Awaited<ReturnType<typeof productsApi.buscarPorSku>>)
    expect((await responder('ficha 21040', 'CONTROL_CALIDAD')).acciones).toEqual([{ tipo: 'navegar', ruta: '/ficha?modelo=TH215456' }])
    vi.mocked(productsApi.buscarPorSku).mockResolvedValue({ producto: null } as unknown as Awaited<ReturnType<typeof productsApi.buscarPorSku>>)
    expect((await responder('ficha 99999', 'ADMINISTRADOR')).texto).toBe('No encontré ningún producto con SKU 99999.')
  })
})
