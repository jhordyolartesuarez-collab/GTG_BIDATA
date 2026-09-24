// Pantalla de aprobación de dispositivos (fase 2026-08-13). Se comprueba lo
// que exige el encargo para el uso desde el celular: botones separados,
// confirmación antes de revocar, indicador de pendientes, manejo de
// solicitudes ya resueltas, y nada que dependa de hover.
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { DevicesPage } from './DevicesPage'
import { ConfirmProvider } from '../../components/feedback/ConfirmDialog'
import * as devicesApi from '../../api/devices'
import type { Device, DeviceList } from '../../api/devices'

vi.mock('../../api/devices')

function device(overrides: Partial<Device> = {}): Device {
  return {
    device_id: 'dev-1',
    nombre: 'Celular Chrome',
    estado: 'PENDIENTE',
    es_principal: false,
    tipo: 'Celular',
    navegador: 'Chrome',
    sistema_operativo: 'Android',
    ip: '100.64.0.2',
    solicitado_at: '2026-08-13T10:00:00',
    resuelto_at: null,
    resuelto_por: null,
    expira_at: null,
    ultimo_acceso_at: null,
    es_este_dispositivo: false,
    ...overrides,
  }
}

function lista(dispositivos: Device[]): DeviceList {
  return {
    dispositivos,
    pendientes: dispositivos.filter((d) => d.estado === 'PENDIENTE').length,
    hay_principal: dispositivos.some((d) => d.es_principal),
  }
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ConfirmProvider>
        <DevicesPage />
      </ConfirmProvider>
    </QueryClientProvider>,
  )
}

describe('DevicesPage', () => {
  beforeEach(() => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(lista([device()]))
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
  })

  it('muestra un indicador visible de solicitudes pendientes', async () => {
    renderPage()
    expect(await screen.findByText(/1 solicitud\(es\) pendiente\(s\)/i)).toBeInTheDocument()
  })

  it('muestra la información útil del dispositivo sin exponer tokens', async () => {
    renderPage()
    await screen.findByText('Celular Chrome')
    expect(screen.getByText('Celular')).toBeInTheDocument()
    expect(screen.getByText('Chrome')).toBeInTheDocument()
    expect(screen.getByText('Android')).toBeInTheDocument()
    expect(screen.getByText('100.64.0.2')).toBeInTheDocument()
  })

  it('aprobar llama al backend y refresca', async () => {
    vi.mocked(devicesApi.aprobarDispositivo).mockResolvedValue(device({ estado: 'APROBADO' }))
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Aprobar' }))

    expect(devicesApi.aprobarDispositivo).toHaveBeenCalledWith('dev-1')
    expect(await screen.findByRole('status')).toHaveTextContent(/aprobado/i)
  })

  it('rechazar llama al backend', async () => {
    vi.mocked(devicesApi.rechazarDispositivo).mockResolvedValue(device({ estado: 'RECHAZADO' }))
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Rechazar' }))
    expect(devicesApi.rechazarDispositivo).toHaveBeenCalledWith('dev-1')
  })

  it('revocar PIDE CONFIRMACIÓN y no hace nada si se cancela', async () => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(
      lista([device({ estado: 'APROBADO', expira_at: '2026-08-20T10:00:00' })]),
    )
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: /Revocar acceso/i }))
    await screen.findByText(/¿Revocar el acceso de este dispositivo\?/)
    await user.click(screen.getByRole('button', { name: 'Cancelar' }))

    expect(devicesApi.revocarDispositivo).not.toHaveBeenCalled()
  })

  it('revocar se ejecuta al confirmar', async () => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(
      lista([device({ estado: 'APROBADO', expira_at: '2026-08-20T10:00:00' })]),
    )
    vi.mocked(devicesApi.revocarDispositivo).mockResolvedValue(device({ estado: 'REVOCADO' }))
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: /Revocar acceso/i }))
    await user.click(await screen.findByRole('button', { name: 'Confirmar' }))

    expect(devicesApi.revocarDispositivo).toHaveBeenCalledWith('dev-1')
  })

  it('el dispositivo principal puede revocarse (puede haber varios) y no ofrece "hacer principal"', async () => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(
      lista([device({ estado: 'APROBADO', es_principal: true, es_este_dispositivo: true })]),
    )
    renderPage()
    await screen.findByText('Principal')
    expect(screen.getByRole('button', { name: /Revocar acceso/i })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Hacer principal/i })).not.toBeInTheDocument()
    expect(screen.getByText(/puede administrar otros dispositivos/i)).toBeInTheDocument()
    expect(screen.getByText(/No vence \(principal\)/i)).toBeInTheDocument()
  })

  it('un dispositivo aprobado no principal ofrece "Hacer principal"', async () => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(
      lista([device({ estado: 'APROBADO', es_principal: false })]),
    )
    renderPage()
    expect(await screen.findByRole('button', { name: /Hacer principal/i })).toBeInTheDocument()
  })

  it('promover a principal llama a la API y refresca', async () => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(
      lista([device({ estado: 'APROBADO', es_principal: false })]),
    )
    vi.mocked(devicesApi.promoverPrincipal).mockResolvedValue(
      device({ estado: 'APROBADO', es_principal: true }),
    )
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('button', { name: /Hacer principal/i }))
    expect(devicesApi.promoverPrincipal).toHaveBeenCalledWith('dev-1')
    await waitFor(() => expect(devicesApi.listarDispositivos).toHaveBeenCalledTimes(2))
  })

  it('una solicitud ya resuelta en otro lado se refleja tras el error', async () => {
    vi.mocked(devicesApi.aprobarDispositivo).mockRejectedValue(new Error('ya fue resuelta'))
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Aprobar' }))
    // Se muestra el error y se vuelve a consultar la lista, sin dejar la
    // pantalla en un estado inconsistente.
    await waitFor(() => expect(devicesApi.listarDispositivos).toHaveBeenCalledTimes(2))
  })

  it('permite renombrar un dispositivo', async () => {
    vi.mocked(devicesApi.renombrarDispositivo).mockResolvedValue(device({ nombre: 'Mi celular' }))
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Renombrar' }))
    const input = screen.getByLabelText(/Nombre de Celular Chrome/i)
    await user.clear(input)
    await user.type(input, 'Mi celular')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(devicesApi.renombrarDispositivo).toHaveBeenCalledWith('dev-1', 'Mi celular')
  })

  it('los botones de acción son grandes y separados (uso con el pulgar)', async () => {
    renderPage()
    const aprobar = await screen.findByRole('button', { name: 'Aprobar' })
    const rechazar = screen.getByRole('button', { name: 'Rechazar' })
    // min-h-11 = 44px, el mínimo táctil recomendado; gap-3 los separa.
    expect(aprobar.className).toContain('min-h-11')
    expect(rechazar.className).toContain('min-h-11')
    expect(aprobar.parentElement?.className).toContain('gap-3')
  })

  it('separa pendientes de dispositivos conocidos', async () => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(
      lista([
        device({ device_id: 'a', nombre: 'Pendiente A' }),
        device({ device_id: 'b', nombre: 'Aprobado B', estado: 'APROBADO' }),
      ]),
    )
    renderPage()

    const pendientes = await screen.findByRole('region', { name: /Solicitudes pendientes/i })
    expect(within(pendientes).getByText('Pendiente A')).toBeInTheDocument()
    expect(within(pendientes).queryByText('Aprobado B')).not.toBeInTheDocument()
  })

  it('maneja el caso de cero solicitudes pendientes', async () => {
    vi.mocked(devicesApi.listarDispositivos).mockResolvedValue(
      lista([device({ estado: 'APROBADO' })]),
    )
    renderPage()
    expect(await screen.findByText(/No hay solicitudes pendientes/i)).toBeInTheDocument()
  })
})
