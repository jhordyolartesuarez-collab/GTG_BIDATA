import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import * as api from '../../api/almacen'
import { ReferenciaGarantias } from './ReferenciaGarantias'

vi.mock('../../api/almacen', async (original) => ({
  ...(await original<typeof import('../../api/almacen')>()),
  consultarGarantias: vi.fn(),
}))

function pintar(tipo: string, numero: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><ReferenciaGarantias tipo={tipo} numero={numero} /></QueryClientProvider>)
}

describe('OT/TK desde Garantías', () => {
  beforeEach(() => vi.clearAllMocks())

  it('muestra producto, problema y repuestos de la OT', async () => {
    vi.mocked(api.consultarGarantias).mockResolvedValue({
      disponible: true,
      referencia: {
        tipo: 'OT', numero: 'OT0000003064', estado: 'EN PROCESO', tecnico: 'JPEREZ', ticket: 'TK0000007866', sku: '6900123',
        producto: 'TALADRO 13MM', marca: 'SAFARI', cantidad: '1', problema: 'No enciende', solucion: '', fecha: '',
        repuestos: [{ codigo: '10016', descripcion: 'CEPILLO DE CARBON', cantidad: '2' }],
      },
    })
    pintar('OT', 'OT3064')
    const ficha = await screen.findByRole('region', { name: 'OT0000003064 en Garantías' })
    expect(ficha).toHaveTextContent('TALADRO 13MM')
    expect(ficha).toHaveTextContent('No enciende')
    expect(ficha).toHaveTextContent('2 × CEPILLO DE CARBON')
    expect(api.consultarGarantias).toHaveBeenCalledWith('OT', '3064', expect.anything())
  })

  it('avisa si no existe y no muestra nada si la conexión está apagada o es una nota', async () => {
    vi.mocked(api.consultarGarantias).mockResolvedValue({ disponible: true, referencia: null })
    pintar('TK', '999')
    expect(await screen.findByRole('status')).toHaveTextContent('No encontramos el TK 999')

    vi.mocked(api.consultarGarantias).mockResolvedValue({ disponible: false, motivo: 'apagado', referencia: null })
    const { container } = pintar('OT', '3064')
    await vi.waitFor(() => expect(api.consultarGarantias).toHaveBeenCalledTimes(2))
    expect(container).toBeEmptyDOMElement()
    pintar('NOTA', '3064')
    expect(api.consultarGarantias).toHaveBeenCalledTimes(2)
  })
})
