import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useState } from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, useLocation } from 'react-router-dom'
import * as api from '../../api/togroupPipeline'
import * as productsApi from '../../api/products'
import { ApiClientError } from '../../api/client'
import { OtrasMarcasTab, type DestinoOtrasMarcas } from './OtrasMarcasTab'
import type { OtrasMarcasDetalle, OtrasMarcasLista, OtrasMarcasModelo, TogroupBatchEstado } from '../../types/api'

vi.mock('../../api/togroupPipeline')
vi.mock('../../api/products')

const PACKING = { packing_id: 'P2026-91', prefijo: 'P2026', numero: 91, emp: null, proveedor: 'Proveedor', fecha_descarga: null }
const MODELO: OtrasMarcasModelo = {
  modelo: 'EJ-1', marca: 'Marca A', sku: '1', descripcion: 'Taladro', motivo: 'SIN_ESPECIFICACIONES',
  faltan: ['nota o foto de especificaciones', 'foto de producto'], estado: 'FALTA', batch_id: null, error: null,
}
const LISTA: OtrasMarcasLista = {
  packing_id: 'P2026-91', prefijo: 'P2026', numero: 91, modelos: [MODELO], sin_fotos: ['EJ-9'], de_togroup: 12, con_ficha: 3,
}
const foto = (v: string, packing_id = 'P2026-91', escogida = false) => ({ packing_id, indice: 0, v, escogida })
const DETALLE: OtrasMarcasDetalle = {
  packing_id: 'P2026-91', modelo: 'EJ-1', nota: '', peso: '2.1', medida: '', medido_por_cca: { peso: '2.1', medida: null },
  grupos: { ALLI: [foto('a1'), foto('a2')], MAN: [], ESPEC: [foto('e1')] }, faltan: MODELO.faltan,
  anteriores: [{ packing_id: 'P2026-88', nota: 'nota vieja', fotos: { ALLI: 2, MAN: 0, ESPEC: 0 } }], batch_id: null,
}

function Pantalla() {
  const [destino, setDestino] = useState<DestinoOtrasMarcas | null>(null)
  const { pathname, search } = useLocation()
  return <><OtrasMarcasTab destino={destino} onDestino={setDestino} /><output data-testid="ruta">{pathname + search}</output></>
}
function abrir() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <MemoryRouter><QueryClientProvider client={client}><Pantalla /></QueryClientProvider></MemoryRouter>,
  )
}

describe('Otras marcas', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    vi.mocked(api.otrasMarcasPackings).mockResolvedValue([PACKING])
    vi.mocked(api.otrasMarcasLista).mockResolvedValue(LISTA)
    vi.mocked(api.otrasMarcasDetalle).mockResolvedValue(DETALLE)
    vi.mocked(api.otrasMarcasGuardar).mockResolvedValue({ guardado_en: 'x' })
    vi.mocked(api.copilotCerebro).mockResolvedValue({ cerebro: 'gemini' } as never)
  })

  it('lista los sin ficha, la nota se guarda sola y solo se envía lo completo, tras la vista previa', async () => {
    vi.mocked(api.otrasMarcasEnviar).mockResolvedValue({ batch_id: 'b1', enviados: 1, omitidos: [] })
    const user = userEvent.setup()
    abrir()
    expect(await screen.findByText(/12 de TOTAL y JADEVER/)).toBeInTheDocument()
    const nota = await screen.findByLabelText('Nota')

    // Sin nada escogido, la vista previa no deja enviar.
    await user.click(screen.getByRole('button', { name: 'Ver vista previa' }))
    expect(screen.getByText(/No se puede enviar/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Enviar a la IA' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Volver a editar' }))

    await user.type(nota, '800w')
    await waitFor(() => expect(api.otrasMarcasGuardar).toHaveBeenCalledWith(PACKING, 'EJ-1', { nota: '800w' }), { timeout: 3000 })
    await user.click(screen.getByRole('button', { name: 'Producto 2' }))
    await waitFor(() => expect(api.otrasMarcasGuardar).toHaveBeenCalledWith(
      PACKING, 'EJ-1', { fotos: { ALLI: [{ p: 'P2026-91', v: 'a2' }] } }))
    expect(screen.getByRole('button', { name: 'Producto 2' })).toHaveAttribute('aria-pressed', 'true')

    await user.click(screen.getByRole('button', { name: 'Ver vista previa' }))
    const previa = screen.getByRole('dialog', { name: /Esto recibe Gemini/ })
    expect(within(previa).getByText('800w')).toBeInTheDocument()
    expect(within(previa).getByText(/Sin medida aparte/)).toBeInTheDocument()
    await user.click(within(previa).getByRole('button', { name: 'Enviar a la IA' }))
    await waitFor(() => expect(api.otrasMarcasEnviar).toHaveBeenCalledWith(PACKING, ['EJ-1']))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('encola de una vez todos los listos, de a pocos, y cuenta lo que quedó afuera', async () => {
    const listos = [1, 2, 3, 4, 5, 6].map((n): OtrasMarcasModelo => ({
      ...MODELO, modelo: `OK-${n}`, faltan: [], estado: n === 6 ? 'ERROR' : 'LISTO_PARA_ENVIAR',
    }))
    vi.mocked(api.otrasMarcasLista).mockResolvedValue({
      ...LISTA, modelos: [...listos, { ...MODELO, modelo: 'YA-1', faltan: [], estado: 'EN_IA', en_cola: true }, MODELO],
    })
    vi.mocked(api.otrasMarcasEnviar)
      .mockResolvedValueOnce({ batch_id: 'b1', enviados: 3, omitidos: [{ modelo: 'OK-4', motivo: 'Ya está en la IA.' }] })
      .mockRejectedValueOnce(new ApiClientError(422, 'X', 'OK-6: Falta foto de producto.'))
    localStorage.setItem('otras-marcas:P2026-91:OK-2', JSON.stringify({ nota: 'sin guardar' }))
    const user = userEvent.setup()
    abrir()
    await user.click(await screen.findByRole('checkbox', { name: 'Elegir todos los listos (6)' }))
    expect(screen.getByText('En cola')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Enviar 6 a la cola de Gemini' }))
    // OK-2 tiene la nota sin guardar: nunca sale con la nota vieja.
    await waitFor(() => expect(api.otrasMarcasEnviar).toHaveBeenCalledTimes(2))
    expect(vi.mocked(api.otrasMarcasEnviar).mock.calls.map((c) => c[1])).toEqual([['OK-1', 'OK-3', 'OK-4', 'OK-5'], ['OK-6']])
    expect(await screen.findByText('3 en la cola de Gemini.')).toBeInTheDocument()
    expect(screen.getByText('OK-4: Ya está en la IA.')).toBeInTheDocument()
    expect(screen.getByText('OK-6: Falta foto de producto.')).toBeInTheDocument()
    expect(screen.getByText(/^OK-2: Tiene cambios sin guardar/)).toBeInTheDocument()
  })

  it('un modelo en cola dice por quién va la IA, y el que va dice en qué paso está', async () => {
    const enIa: OtrasMarcasModelo = { ...MODELO, faltan: [], estado: 'EN_IA', batch_id: 'b2', en_cola: true }
    vi.mocked(api.otrasMarcasLista).mockResolvedValue({
      ...LISTA, modelos: [enIa, { ...enIa, modelo: 'EJ∕2', batch_id: 'b1', en_cola: false }],
    })
    vi.mocked(api.copilotEstado).mockResolvedValue({
      coordinador_corriendo: true, modelo_activo: 'EJ/2', batch_id_activo: 'b1', paso: 'Esperando a Gemini', paso_segundos: 7,
    } as never)
    const user = userEvent.setup()
    abrir()
    expect(await screen.findByText('En cola: Gemini va en EJ/2')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /EJ∕2/ }))
    expect(await screen.findByText('Esperando a Gemini · 7 s')).toBeInTheDocument()
  })

  it('lo escrito sobrevive si el servidor no guarda', async () => {
    vi.mocked(api.otrasMarcasGuardar).mockRejectedValue(new ApiClientError(503, 'X', 'caído'))
    const { unmount } = abrir()
    fireEvent.change(await screen.findByLabelText('Nota'), { target: { value: 'no perder' } })
    expect(await screen.findByText(/No se guardó/, {}, { timeout: 3000 })).toBeInTheDocument()
    unmount()
    abrir()
    expect(await screen.findByLabelText('Nota')).toHaveValue('no perder')
  })

  it('trae de un packing anterior solo lo elegido, y por defecto no pisa mi nota', async () => {
    vi.mocked(api.otrasMarcasDetalle).mockResolvedValue({ ...DETALLE, nota: 'mi nota' })
    vi.mocked(api.otrasMarcasTraer).mockResolvedValue({
      ...DETALLE, nota: 'mi nota\n\nnota vieja',
      grupos: { ...DETALLE.grupos, ALLI: [...DETALLE.grupos.ALLI, foto('v1', 'P2026-88', true)] },
    })
    const user = userEvent.setup()
    abrir()
    await user.click(await screen.findByRole('button', { name: 'Usar un packing anterior' }))
    expect(screen.getByRole('checkbox', { name: 'Manual (0 fotos)' })).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: 'Producto (2 fotos)' }))
    await user.click(screen.getByRole('button', { name: 'Usar lo elegido' }))
    expect(api.otrasMarcasTraer).toHaveBeenCalledWith(
      PACKING, 'EJ-1', { desde: 'P2026-88', grupos: ['ALLI'], con_nota: true, reemplazar_nota: false })
    expect(await screen.findByText('Fotos traídas de P2026-88')).toBeInTheDocument()
    expect(screen.getByLabelText('Nota')).toHaveValue('mi nota\n\nnota vieja')
  })

  it('con la ficha lista muestra lo que irá a la grilla y la envía', async () => {
    vi.mocked(api.otrasMarcasLista).mockResolvedValue({ ...LISTA, modelos: [{ ...MODELO, estado: 'LISTA', batch_id: 'b1' }] })
    vi.mocked(api.estado).mockResolvedValue({
      batch_id: 'b1', modo: 'otras_marcas', items: [{
        codigo_ingresado: 'EJ-1', modelo_resuelto: 'EJ-1', estado: 'LISTO', especificaciones: 'Potencia;800 W',
        peso: '2,1 kg', auditorias: [],
      }],
    } as unknown as TogroupBatchEstado)
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({ resultados: [] } as never)
    const user = userEvent.setup()
    abrir()
    expect(await screen.findByText('800 W')).toBeInTheDocument()
    expect(screen.getByText('2,1 kg')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Enviar a grilla' }))
    await waitFor(() => expect(productsApi.busquedaMasiva).toHaveBeenCalledWith({ textoPegado: 'EJ-1', tipo: 'modelo' }))
  })

  it('envía varias fichas listas de una vez: las que no están en la base van juntas al alta', async () => {
    const lista = (modelo: string, batch_id: string): OtrasMarcasModelo =>
      ({ ...MODELO, modelo, faltan: [], estado: 'LISTA', motivo: 'NO_ESTA', batch_id })
    vi.mocked(api.otrasMarcasLista).mockResolvedValue({ ...LISTA, modelos: [lista('EJ-1', 'b1'), lista('EJ-2', 'b2'), MODELO] })
    vi.mocked(api.estado).mockImplementation(async (id) => ({
      batch_id: id, items: [{ codigo_ingresado: id === 'b1' ? 'EJ-1' : 'EJ-2', modelo_resuelto: null, estado: 'LISTO', auditorias: [] }],
    }) as unknown as TogroupBatchEstado)
    vi.mocked(productsApi.busquedaMasiva).mockResolvedValue({
      resultados: ['EJ-1', 'EJ-2'].map((m) => ({ entrada_original: m, estado: 'NO_ENCONTRADO', producto: null })),
    } as never)
    const user = userEvent.setup()
    abrir()
    await user.click(await screen.findByRole('checkbox', { name: 'Elegir todas las fichas listas (2)' }))
    await user.click(screen.getByRole('button', { name: 'Enviar 2 a grilla o alta' }))
    await waitFor(() => expect(screen.getByTestId('ruta')).toHaveTextContent('/productos/nuevo-desde-zk?modelo=EJ-1&modelo=EJ-2'))
    expect(productsApi.busquedaMasiva).toHaveBeenCalledWith({ textoPegado: 'EJ-1\nEJ-2', tipo: 'modelo' })
  })

  it('con el servidor sin reiniciar lo dice en vez de dar un error', async () => {
    vi.mocked(api.otrasMarcasPackings).mockRejectedValue(new ApiClientError(404, 'X', 'Not Found'))
    abrir()
    expect(await screen.findByText(/Falta reiniciar el servidor/)).toBeInTheDocument()
  })
})
