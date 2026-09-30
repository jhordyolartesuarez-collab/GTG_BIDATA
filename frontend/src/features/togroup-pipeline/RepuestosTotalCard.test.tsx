import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { RepuestosTotalCard } from './RepuestosTotalCard'
import * as api from '../../api/togroupPipeline'
import type { TogroupRepuestosTotalResultado } from '../../types/api'

vi.mock('../../api/togroupPipeline')

const RESULTADO: TogroupRepuestosTotalResultado = {
  fichas: [{
    modelo: 'TWLC1256-SP-55', descripcion: 'STATOR P/RANIRADORA TWLC1256',
    aplicacion: 'Texto de aplicación', recomendaciones: 'Texto de recomendaciones',
    observaciones: 'Texto de observaciones',
    campos: [{ campo: 'Modelo compatible', valor: 'TWLC1256' }, { campo: 'Peso', valor: '810 g' }],
    palabras: { aplicacion: 69, recomendaciones: 70, observaciones: 68 },
    estado: 'OK', advertencias: ['Sin compatibles en togroup: solo se lista el modelo propio.'],
  }],
  errores: [{ linea: 2, modelo: 'MAL', motivo: 'Faltan columnas' }],
  resumen: { recibidas: 2, generadas: 1, rechazadas: 1, a_revisar: 0 },
  tsv: 'TWLC1256-SP-55\tTexto',
}

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <RepuestosTotalCard />
    </QueryClientProvider>,
  )
}

describe('RepuestosTotalCard', () => {
  beforeEach(() => {
    vi.mocked(api.generarRepuestosTotal).mockResolvedValue(RESULTADO)
  })

  it('no permite generar sin texto', async () => {
    renderCard()
    await userEvent.click(screen.getByText('Repuestos TOTAL (ficha desde AMS + togroup)'))
    expect(screen.getByRole('button', { name: 'Generar fichas' })).toBeDisabled()
  })

  it('genera, muestra el resumen, los rechazos por fila y las palabras de cada texto', async () => {
    renderCard()
    const user = userEvent.setup()
    await user.click(screen.getByText('Repuestos TOTAL (ficha desde AMS + togroup)'))
    await user.type(screen.getByLabelText('Filas de repuestos TOTAL'), 'fila')
    await user.click(screen.getByRole('button', { name: 'Generar fichas' }))

    expect(api.generarRepuestosTotal).toHaveBeenCalledWith('fila')
    expect(await screen.findByText(/1 de 2 generadas/)).toBeInTheDocument()
    expect(screen.getByText(/Fila 2/)).toHaveTextContent('Faltan columnas')
    expect(screen.getByText(/69\/70\/68 palabras/)).toBeInTheDocument()
    expect(screen.getByText(/Sin compatibles en togroup/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Copiar 1 fila(s) para Excel' })).toBeInTheDocument()
  })

  it('al abrir una ficha muestra los tres textos y los pares Campo/Valor', async () => {
    renderCard()
    const user = userEvent.setup()
    await user.click(screen.getByText('Repuestos TOTAL (ficha desde AMS + togroup)'))
    await user.type(screen.getByLabelText('Filas de repuestos TOTAL'), 'fila')
    await user.click(screen.getByRole('button', { name: 'Generar fichas' }))
    await user.click(await screen.findByRole('button', { name: /TWLC1256-SP-55/ }))
    expect(screen.getByText('Texto de aplicación')).toBeInTheDocument()
    expect(screen.getByText('810 g')).toBeInTheDocument()
  })

  it('al editar el texto se descartan las fichas mostradas (no se copian fichas viejas)', async () => {
    renderCard()
    const user = userEvent.setup()
    await user.click(screen.getByText('Repuestos TOTAL (ficha desde AMS + togroup)'))
    const caja = screen.getByLabelText('Filas de repuestos TOTAL')
    await user.type(caja, 'fila')
    await user.click(screen.getByRole('button', { name: 'Generar fichas' }))
    expect(await screen.findByText(/1 de 2 generadas/)).toBeInTheDocument()
    await user.type(caja, 'x')
    expect(screen.queryByText(/1 de 2 generadas/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Copiar 1 fila/ })).not.toBeInTheDocument()
  })

  it('muestra el error de la API sin romper', async () => {
    vi.mocked(api.generarRepuestosTotal).mockRejectedValueOnce(new Error('Máximo 300 filas por vez.'))
    renderCard()
    const user = userEvent.setup()
    await user.click(screen.getByText('Repuestos TOTAL (ficha desde AMS + togroup)'))
    await user.type(screen.getByLabelText('Filas de repuestos TOTAL'), 'fila')
    await user.click(screen.getByRole('button', { name: 'Generar fichas' }))
    expect(await screen.findByText(/Máximo 300 filas/)).toBeInTheDocument()
  })
})
