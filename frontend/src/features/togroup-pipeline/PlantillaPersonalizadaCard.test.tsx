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
})
