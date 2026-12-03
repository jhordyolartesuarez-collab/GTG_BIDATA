import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useState } from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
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
  return <OtrasMarcasTab destino={destino} onDestino={setDestino} />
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

  it('con el servidor sin reiniciar lo dice en vez de dar un error', async () => {
    vi.mocked(api.otrasMarcasPackings).mockRejectedValue(new ApiClientError(404, 'X', 'Not Found'))
    abrir()
    expect(await screen.findByText(/Falta reiniciar el servidor/)).toBeInTheDocument()
  })
})
