import { describe, it, expect, afterEach } from 'vitest'
import { hasUnsavedChanges, onUnsavedChangesUpdate, reportUnsavedChanges } from './unsavedChanges'

describe('unsavedChanges', () => {
  afterEach(() => {
    reportUnsavedChanges('a', false)
    reportUnsavedChanges('b', false)
  })

  it('no hay cambios por defecto', () => {
    expect(hasUnsavedChanges()).toBe(false)
  })

  it('reporta true cuando una fuente tiene cambios', () => {
    reportUnsavedChanges('a', true)
    expect(hasUnsavedChanges()).toBe(true)
  })

  it('sigue en true si otra fuente todavia tiene cambios tras limpiar la primera', () => {
    reportUnsavedChanges('a', true)
    reportUnsavedChanges('b', true)
    reportUnsavedChanges('a', false)
    expect(hasUnsavedChanges()).toBe(true)
    reportUnsavedChanges('b', false)
    expect(hasUnsavedChanges()).toBe(false)
  })

  it('notifica a los oyentes con el valor agregado', () => {
    const seen: boolean[] = []
    const unsubscribe = onUnsavedChangesUpdate((v) => seen.push(v))
    reportUnsavedChanges('a', true)
    reportUnsavedChanges('a', false)
    unsubscribe()
    reportUnsavedChanges('a', true)
    expect(seen).toEqual([true, false])
  })
})
