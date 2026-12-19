import { expect, it } from 'vitest'
import { rango } from './periodos'

it('día, semana (de lunes a domingo), mes y año, también hacia atrás', () => {
  const domingo = new Date(2026, 11, 20)
  expect(rango('dia', 1, domingo)).toEqual({ desde: '2026-12-19', hasta: '2026-12-19', texto: '19 dic' })
  expect(rango('semana', 0, domingo)).toEqual({ desde: '2026-12-14', hasta: '2026-12-20', texto: '14 dic – 20 dic' })
  expect(rango('semana', 3, domingo)).toMatchObject({ desde: '2026-11-23', hasta: '2026-11-29' })
  expect(rango('mes', 10, new Date(2026, 11, 31))).toEqual({ desde: '2026-02-01', hasta: '2026-02-28', texto: 'feb 2026' })
  expect(rango('anio', 1, domingo)).toEqual({ desde: '2025-01-01', hasta: '2025-12-31', texto: '2025' })
})
