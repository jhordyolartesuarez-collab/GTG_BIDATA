import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { PreviewToolbar } from './PreviewToolbar'

function baseProps(overrides: Partial<Parameters<typeof PreviewToolbar>[0]> = {}) {
  return {
    esMobil: false,
    vista: 'ACTUAL' as const,
    onVistaChange: vi.fn(),
    tieneCambios: true,
    modo: 'REVISION' as const,
    onModoChange: vi.fn(),
    zoom: 1,
    onZoomIn: vi.fn(),
    onZoomOut: vi.fn(),
    onZoomTo100: vi.fn(),
    onFitToWidth: vi.fn(),
    onFitToPage: vi.fn(),
    canZoomIn: true,
    canZoomOut: true,
    fullscreen: false,
    onToggleFullscreen: vi.fn(),
    onOpenInNewTab: vi.fn(),
    onClose: vi.fn(),
    ...overrides,
  }
}

describe('PreviewToolbar - barra de escritorio (esMobil=false)', () => {
  it('muestra todos los controles en una sola barra', () => {
    render(<PreviewToolbar {...baseProps()} />)
    expect(screen.getByRole('button', { name: 'Ajustar al ancho' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ajustar a página' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Zoom al 100%' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Revisión' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Más opciones')).not.toBeInTheDocument()
  })
})

describe('PreviewToolbar - barra móvil compacta (esMobil=true)', () => {
  it('la fila primaria no envuelve ni tiene scroll horizontal', () => {
    const { container } = render(<PreviewToolbar {...baseProps({ esMobil: true })} />)
    const fila = container.firstElementChild as HTMLElement
    expect(fila.className).toContain('flex-nowrap')
    expect(fila.className).not.toContain('flex-wrap')
    expect(fila.className).not.toContain('overflow-x-auto')
  })

  it('controles primarios visibles: vista, zoom, cerrar; los secundarios NO están sueltos', () => {
    render(<PreviewToolbar {...baseProps({ esMobil: true })} />)
    expect(screen.getByRole('radio', { name: 'Actual' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Alejar' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Acercar' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cerrar vista previa' })).toBeInTheDocument()
    // "Zoom al 100%" es primario (decisión de Jhordy), a diferencia de
    // Ajustar al ancho/página que sí quedan detrás de "⋯".
    expect(screen.getByRole('button', { name: 'Zoom al 100%' })).toBeInTheDocument()
    // Secundarios: solo existen dentro del menú "⋯", que empieza cerrado.
    expect(screen.queryByRole('button', { name: 'Ajustar al ancho' })).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Revisión' })).not.toBeInTheDocument()
  })

  it('el menú "⋯" abre y expone los controles secundarios, y un click los ejecuta y cierra el menú', async () => {
    const user = userEvent.setup()
    const onFitToWidth = vi.fn()
    render(<PreviewToolbar {...baseProps({ esMobil: true, onFitToWidth })} />)

    const trigger = screen.getByRole('button', { name: 'Más opciones' })
    expect(trigger).toHaveAttribute('aria-expanded', 'false')
    await user.click(trigger)
    expect(trigger).toHaveAttribute('aria-expanded', 'true')

    const item = screen.getByRole('menuitem', { name: 'Ajustar al ancho' })
    await user.click(item)
    expect(onFitToWidth).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('"Zoom al 100%" es primario: no está en el menú "⋯", y su click llama a onZoomTo100 sin abrir el menú', async () => {
    const user = userEvent.setup()
    const onZoomTo100 = vi.fn()
    render(<PreviewToolbar {...baseProps({ esMobil: true, onZoomTo100 })} />)

    await user.click(screen.getByRole('button', { name: 'Zoom al 100%' }))
    expect(onZoomTo100).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    expect(screen.queryByRole('menuitem', { name: 'Zoom al 100%' })).not.toBeInTheDocument()
  })

  it('Escape dentro del menú lo cierra sin cerrar toda la vista previa', async () => {
    const user = userEvent.setup()
    const onClose = vi.fn()
    render(<PreviewToolbar {...baseProps({ esMobil: true, onClose })} />)

    await user.click(screen.getByRole('button', { name: 'Más opciones' }))
    expect(screen.getByRole('menu')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(onClose).not.toHaveBeenCalled()
  })

  it('con edicionDisponible pero modoEdicion apagado, solo el toggle "Editar en ficha" es primario', () => {
    render(
      <PreviewToolbar
        {...baseProps({ esMobil: true, edicionDisponible: true, modoEdicion: false, onToggleModoEdicion: vi.fn() })}
      />,
    )
    expect(screen.getByRole('button', { name: 'Editar en ficha' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Deshacer' })).not.toBeInTheDocument()
  })

  it('con modoEdicion activo, deshacer/rehacer/cambios pendientes quedan en la fila primaria', () => {
    render(
      <PreviewToolbar
        {...baseProps({
          esMobil: true,
          edicionDisponible: true,
          modoEdicion: true,
          onToggleModoEdicion: vi.fn(),
          onUndo: vi.fn(),
          onRedo: vi.fn(),
          canUndo: true,
          canRedo: false,
          cambiosPendientes: 3,
        })}
      />,
    )
    expect(screen.getByRole('button', { name: 'Editando en ficha' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Deshacer' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Rehacer' })).toBeDisabled()
    expect(screen.getByLabelText('3 cambio(s) pendiente(s)')).toBeInTheDocument()
  })
})
