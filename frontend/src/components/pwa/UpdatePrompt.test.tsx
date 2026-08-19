import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { UpdatePrompt } from './UpdatePrompt'
import { reportUnsavedChanges } from '../../app/unsavedChanges'

const updateServiceWorker = vi.fn().mockResolvedValue(undefined)
let needRefresh = false
const setNeedRefresh = vi.fn((v: boolean) => {
  needRefresh = v
})

vi.mock('virtual:pwa-register/react', () => ({
  useRegisterSW: () => ({
    needRefresh: [needRefresh, setNeedRefresh],
    offlineReady: [false, vi.fn()],
    updateServiceWorker,
  }),
}))

describe('UpdatePrompt', () => {
  beforeEach(() => {
    needRefresh = false
    updateServiceWorker.mockClear()
    setNeedRefresh.mockClear()
    reportUnsavedChanges('test', false)
  })

  it('no muestra nada si no hay actualizacion disponible', () => {
    render(<UpdatePrompt />)
    expect(screen.queryByText(/nueva versión/)).not.toBeInTheDocument()
  })

  it('muestra el aviso cuando needRefresh es true', () => {
    needRefresh = true
    render(<UpdatePrompt />)
    expect(screen.getByText(/Hay una nueva versión de GTG.BIDATA disponible/)).toBeInTheDocument()
  })

  it('actualiza directamente si no hay cambios locales sin auditar', async () => {
    needRefresh = true
    reportUnsavedChanges('test', false)
    render(<UpdatePrompt />)
    await userEvent.click(screen.getByRole('button', { name: 'Actualizar ahora' }))
    expect(updateServiceWorker).toHaveBeenCalledWith(true)
    expect(screen.queryByText(/Tienes cambios sin auditar/)).not.toBeInTheDocument()
  })

  it('pide confirmacion si hay cambios locales sin auditar antes de actualizar', async () => {
    needRefresh = true
    reportUnsavedChanges('test', true)
    render(<UpdatePrompt />)
    await userEvent.click(screen.getByRole('button', { name: 'Actualizar ahora' }))
    expect(updateServiceWorker).not.toHaveBeenCalled()
    expect(screen.getByText('Tienes cambios sin auditar')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Actualizar y perder cambios' }))
    expect(updateServiceWorker).toHaveBeenCalledWith(true)
  })

  it('cancelar la confirmacion no actualiza', async () => {
    needRefresh = true
    reportUnsavedChanges('test', true)
    render(<UpdatePrompt />)
    await userEvent.click(screen.getByRole('button', { name: 'Actualizar ahora' }))
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(updateServiceWorker).not.toHaveBeenCalled()
    expect(screen.queryByText('Tienes cambios sin auditar')).not.toBeInTheDocument()
  })

  it('mas tarde descarta el aviso sin actualizar', async () => {
    needRefresh = true
    render(<UpdatePrompt />)
    await userEvent.click(screen.getByRole('button', { name: 'Más tarde' }))
    expect(setNeedRefresh).toHaveBeenCalledWith(false)
    expect(updateServiceWorker).not.toHaveBeenCalled()
  })
})
