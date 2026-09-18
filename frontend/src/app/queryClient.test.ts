import { describe, expect, it } from 'vitest'
import { ApiClientError, ForbiddenError, NotAuthenticatedError } from '../api/client'
import { queryClient } from './queryClient'

describe('queryClient retry por defecto', () => {
  const retry = queryClient.getDefaultOptions().queries?.retry as (failureCount: number, error: Error) => boolean

  it('nunca reintenta un 401 ni un 403 (no son transitorios)', () => {
    expect(retry(0, new NotAuthenticatedError(401, 'NO_AUTENTICADO', 'x'))).toBe(false)
    expect(retry(0, new ForbiddenError(403, 'SIN_PERMISO', 'x'))).toBe(false)
  })

  it('reintenta otros errores hasta 2 veces', () => {
    const error = new ApiClientError(500, 'ERROR_SERVIDOR', 'x')
    expect(retry(0, error)).toBe(true)
    expect(retry(1, error)).toBe(true)
    expect(retry(2, error)).toBe(false)
  })
})
