import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { PlantillaPersonalizadaCard } from './PlantillaPersonalizadaCard'
import * as api from '../../api/togroupPipeline'
import type { TogroupPlantillaPersonalizada } from '../../types/api'

vi.mock('../../api/togroupPipeline')

const PLANTILLA: TogroupPlantillaPersonalizada = {
  texto: 'plantilla base',
  actualizado_at: null,
  actualizado_por: null,
  personalizada: false,
}

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <PlantillaPersonalizadaCard batchId={null} items={[]} />
    </QueryClientProvider>,
  )
}

describe('PlantillaPersonalizadaCard', () => {
  beforeEach(() => {
    vi.mocked(api.plantillaPersonalizada).mockResolvedValue(PLANTILLA)
  })

  // Regresión real (2026-09-15, reportada por Jhordy con captura): el
  // textarea no tenía límite ni contador -- se podía escribir/pegar más de
  // 20000 caracteres sin aviso hasta que el backend lo rechazaba recién al
  // guardar (`body.texto: String should have at most 20000 characters`, ver
  // `TogroupPlantillaPersonalizadaRequest.texto` en
  // backend/app/models/togroup_pipeline.py). `maxLength` nativo trunca al
  // tipear Y al pegar -- elimina el problema de raíz sin lógica nueva.
  // Límite subido a 100000 el mismo día (Jhordy superó los 20000 en uso real).
  it('el textarea no acepta más de 100000 caracteres y muestra el contador', async () => {
    renderCard()
    const textarea = await screen.findByLabelText('Plantilla de prompt personalizada')
    expect(textarea).toHaveAttribute('maxlength', '100000')

    const user = userEvent.setup()
    await user.clear(textarea)
    await user.type(textarea, 'x'.repeat(30))
    expect(screen.getByText('30 / 100000 caracteres')).toBeInTheDocument()
  })

  it('la de repuestos lee y guarda su propia plantilla y solo prepara los -SP- del lote', async () => {
    vi.mocked(api.guardarPlantillaPersonalizada).mockResolvedValue(PLANTILLA)
    vi.mocked(api.prepararLoteConVersion).mockResolvedValue({ total: 1, fallidos: 0, codigos_fallidos: [] })
    const item = (codigo: string) => ({
      codigo_ingresado: codigo, modelo_resuelto: codigo, estado: 'ESPERANDO_COPILOT',
      prompt_preparado: true, copilot_envio_registrado: false,
    }) as never
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <PlantillaPersonalizadaCard batchId="b1" items={[item('TWLC1256-SP-55'), item('TAC0501')]} repuestos />
      </QueryClientProvider>,
    )
    await screen.findByLabelText('Plantilla de prompt de repuestos')
    expect(api.plantillaPersonalizada).toHaveBeenCalledWith(expect.anything(), true)

    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: /preparar los 1 item/ }))
    expect(api.guardarPlantillaPersonalizada).toHaveBeenCalledWith('plantilla base', true)
    // Un solo request para todo el lote (uno por item chocaba con el rate limit, 2026-11-04).
    expect(api.prepararLoteConVersion).toHaveBeenCalledTimes(1)
    expect(api.prepararLoteConVersion).toHaveBeenCalledWith('b1', ['TWLC1256-SP-55'], 'custom')
    expect(api.prepararItemConVersion).not.toHaveBeenCalled()
  })
})
