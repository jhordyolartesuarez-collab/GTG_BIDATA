import { beforeEach, describe, expect, it, vi } from 'vitest'
import { prepararBorradores } from './borradores'
import * as productsApi from '../../api/products'
import { guardarBorrador } from '../../api/drafts'
import { clearSearchWorkspace, getSearchWorkspace, saveLocalChanges } from '../../features/search/searchWorkspace'
import type { BulkSearchResponse } from '../../types/api'

vi.mock('../../api/products', () => ({ busquedaMasiva: vi.fn() }))
vi.mock('../../api/drafts', () => ({ guardarBorrador: vi.fn().mockResolvedValue({}), descartarBorrador: vi.fn().mockResolvedValue({}) }))

const producto = (modelo: string) => ({
  modelo, sku: '1', descripcion: 'Vieja', marca: 'TOTAL', aplicacion: '', recomendaciones: '', observaciones: '',
  especificaciones: [{ numero: 1, campo: 'Voltaje', valor: '220V' }],
  caracteristicas: [{ numero: 3, carac: 'PESO', valor: '1 kg', valor_header: 'Valor.3' }],
})
const respuesta = (...modelos: string[]) => ({
  resultados: modelos.map((m) => (m.startsWith('NO')
    ? { entrada_original: m, estado: 'NO_ENCONTRADO', producto: null }
    : { entrada_original: m, estado: 'ENCONTRADO_POR_MODELO', producto: producto(m) })),
}) as unknown as BulkSearchResponse

describe('borradores en lote (fase 7D)', () => {
  beforeEach(() => { clearSearchWorkspace(); vi.mocked(productsApi.busquedaMasiva).mockReset(); window.history.pushState({}, '', '/') })

  it('solo el administrador', async () => {
    const r = await prepararBorradores([{ modelo: 'ZJ1', campo: 'Marca', valor: 'X' }], 'CONTROL_CALIDAD')
    expect(r.texto).toMatch(/solo del administrador/)
    expect(productsApi.busquedaMasiva).not.toHaveBeenCalled()
  })

  it('deja borradores sobre el que ya había, por etiqueta del editor o de la característica, y arma la lista', async () => {
    saveLocalChanges('ZJ1', { modelo: 'ZJ1', observaciones: 'a medias' })
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue(respuesta('ZJ1', 'NO1'))
    const r = await prepararBorradores([
      { modelo: 'ZJ1', campo: 'Descripción', valor: 'Nueva' },
      { modelo: 'ZJ1', campo: 'Peso', valor: '2.5 kg' },
      { modelo: 'ZJ1', campo: 'Color', valor: 'rojo' },
      { modelo: 'NO1', campo: 'Marca', valor: 'X' },
    ], 'ADMINISTRADOR')
    const form = getSearchWorkspace().cambiosLocales.ZJ1
    expect(form).toMatchObject({ descripcion: 'Nueva', valorpunto3: '2.5 kg', observaciones: 'a medias', marca: 'TOTAL', valor1: '220V' })
    expect(getSearchWorkspace().cambiosLocalesInfo.ZJ1.origen).toBe('Mascota')
    expect(guardarBorrador).toHaveBeenLastCalledWith('ZJ1', form, 'Mascota')
    expect(getSearchWorkspace().resultados.map((x) => x.entrada_original)).toEqual(['ZJ1'])
    expect(r.texto).toContain('ZJ1: Descripción «Vieja» → «Nueva»; Peso «1 kg» → «2.5 kg»')
    expect(r.texto).toContain('«ZJ1» no tiene el campo «Color».')
    expect(r.texto).toContain('No encontré «NO1».')
    expect(r.botones).toEqual([{ etiqueta: 'Revisar en la grilla', ruta: '/productos-grilla?origen=workspace' }])
  })

  it('no toca el modelo abierto en el editor ni la lista si no dejó nada', async () => {
    window.history.pushState({}, '', '/productos/editar?modelo=ZJ1')
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue(respuesta('ZJ1'))
    const r = await prepararBorradores([{ modelo: 'ZJ1', campo: 'Marca', valor: 'X' }], 'ADMINISTRADOR')
    expect(r.texto).toBe('No dejé ningún borrador.\n«ZJ1» está abierto en el editor: ese cámbialo en la pantalla.')
    expect(getSearchWorkspace().cambiosLocales).toEqual({})
    expect(getSearchWorkspace().resultados).toEqual([])
  })
})
