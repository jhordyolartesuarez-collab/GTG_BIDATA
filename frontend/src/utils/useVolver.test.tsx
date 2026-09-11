import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { useVolver } from './useVolver'

function Pagina({ nombre }: { nombre: string }) {
  const volver = useVolver()
  return (
    <div>
      <p>Estoy en {nombre}</p>
      <button onClick={() => volver()}>volver</button>
    </div>
  )
}

function renderConEntradas(initialEntries: string[], initialIndex?: number) {
  return render(
    <MemoryRouter initialEntries={initialEntries} initialIndex={initialIndex}>
      <Routes>
        <Route path="/origen" element={<Pagina nombre="origen" />} />
        <Route path="/destino" element={<Pagina nombre="destino" />} />
        <Route path="/buscar" element={<p>Estoy en buscar</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('useVolver', () => {
  it('en la primera entrada de la pestaña navega al fallback', async () => {
    renderConEntradas(['/origen'])
    await userEvent.click(screen.getByRole('button', { name: 'volver' }))
    expect(await screen.findByText('Estoy en buscar')).toBeInTheDocument()
  })

  it('después de un push, vuelve atrás en el historial', async () => {
    renderConEntradas(['/origen', '/destino'], 1)
    expect(screen.getByText('Estoy en destino')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'volver' }))
    expect(await screen.findByText('Estoy en origen')).toBeInTheDocument()
  })
})
