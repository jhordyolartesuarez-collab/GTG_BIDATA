import { describe, it, expect, beforeEach } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { MahoragaWheel } from './MahoragaWheel'
import { MARCA_VERSION_NUEVA, girarMahoraga } from './mahoraga'

describe('MahoragaWheel', () => {
  beforeEach(() => sessionStorage.clear())

  it('no se ve hasta que el sistema se adapta, gira una vez y desaparece', () => {
    render(<MahoragaWheel />)
    expect(screen.queryByTestId('mahoraga-wheel')).not.toBeInTheDocument()
    act(() => girarMahoraga())
    const rueda = screen.getByTestId('mahoraga-wheel')
    expect(rueda).toHaveAttribute('aria-hidden', 'true')
    // jsdom no define AnimationEvent: React escucha la variante con prefijo.
    fireEvent(rueda, new Event('webkitAnimationEnd', { bubbles: true }))
    expect(screen.queryByTestId('mahoraga-wheel')).not.toBeInTheDocument()
  })

  it('en un guardado frecuente sale discreta (esquina, sin tapar la pantalla)', () => {
    render(<MahoragaWheel />)
    act(() => girarMahoraga({ discreta: true }))
    expect(screen.getByTestId('mahoraga-wheel')).toHaveClass('mahoraga-wheel--discreta')
    act(() => girarMahoraga())
    expect(screen.getByTestId('mahoraga-wheel')).not.toHaveClass('mahoraga-wheel--discreta')
  })

  it('gira al cargar la versión nueva y consume la marca (una sola vez)', () => {
    sessionStorage.setItem(MARCA_VERSION_NUEVA, '1')
    render(<MahoragaWheel />)
    expect(screen.getByTestId('mahoraga-wheel')).toBeInTheDocument()
    expect(sessionStorage.getItem(MARCA_VERSION_NUEVA)).toBeNull()
  })
})
