import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { describeApiError, ErrorBanner, EmptyState, Skeleton } from './StateViews'
import { ApiClientError } from '../../api/client'

describe('describeApiError', () => {
  it('traduce 401 a un mensaje de sesión', () => {
    expect(describeApiError(new ApiClientError(401, 'NO_AUTENTICADO', 'x'))).toMatch(/sesión/i)
  })
  it('traduce 403 a un mensaje de permiso', () => {
    expect(describeApiError(new ApiClientError(403, 'ACCESO_DENEGADO', 'x'))).toMatch(/permiso/i)
  })
  it('403 DISPOSITIVO_NO_AUTORIZADO usa el mensaje real del backend, no el genérico', () => {
    expect(
      describeApiError(new ApiClientError(403, 'DISPOSITIVO_NO_AUTORIZADO', 'Vuelve a iniciar sesión.')),
    ).toBe('Vuelve a iniciar sesión.')
  })
  it('traduce 409 incluyendo el mensaje original', () => {
    expect(describeApiError(new ApiClientError(409, 'CONFLICTO', 'ya existe'))).toMatch(/Conflicto: ya existe/)
  })
  it('traduce 422 incluyendo el mensaje original', () => {
    expect(describeApiError(new ApiClientError(422, 'ENTRADA_INVALIDA', 'campo requerido'))).toMatch(/Datos inválidos: campo requerido/)
  })
  it('traduce 503 incluyendo el mensaje original', () => {
    expect(describeApiError(new ApiClientError(503, 'ERROR_LECTURA_EXCEL', 'no disponible'))).toMatch(/no disponible/)
  })
  it('traduce fallo de conexión (status 0)', () => {
    expect(describeApiError(new ApiClientError(0, 'SIN_CONEXION', 'x'))).toMatch(/conectar con el backend/i)
  })
  it('usa el mensaje de un Error genérico', () => {
    expect(describeApiError(new Error('algo raro'))).toBe('algo raro')
  })
})

describe('ErrorBanner', () => {
  it('muestra el mensaje traducido y el request_id para soporte', () => {
    render(<ErrorBanner error={new ApiClientError(422, 'ENTRADA_INVALIDA', 'campo requerido', 'req-123')} />)
    expect(screen.getByRole('alert')).toHaveTextContent('Datos inválidos: campo requerido')
    expect(screen.getByText(/req-123/)).toBeInTheDocument()
  })

  it('llama a onRetry al hacer click en Reintentar', async () => {
    const { default: userEvent } = await import('@testing-library/user-event')
    const onRetry = vi.fn()
    render(<ErrorBanner error={new Error('x')} onRetry={onRetry} />)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })
})

describe('EmptyState', () => {
  it('muestra título y descripción', () => {
    render(<EmptyState title="Sin resultados" description="Ajusta los filtros" />)
    expect(screen.getByText('Sin resultados')).toBeInTheDocument()
    expect(screen.getByText('Ajusta los filtros')).toBeInTheDocument()
  })
})

describe('sistema de movimiento -- StateViews (docs/GTG_BIDATA_MOTION_SYSTEM.md)', () => {
  it('Skeleton conserva el tamaño fijo pasado por className -- nunca causa layout shift al reemplazarse', () => {
    const { container } = render(<Skeleton className="h-24 w-2/3" />)
    const el = container.firstElementChild as HTMLElement
    expect(el).toHaveClass('skeleton-loading')
    expect(el).toHaveClass('h-24')
    expect(el).toHaveClass('w-2/3')
    // Sigue siendo puramente decorativo para lectores de pantalla.
    expect(el).toHaveAttribute('aria-hidden', 'true')
  })

  it('ErrorBanner lleva la clase de destello de error del sistema de movimiento', () => {
    render(<ErrorBanner error={new Error('x')} />)
    expect(screen.getByRole('alert')).toHaveClass('error-feedback')
  })
})
