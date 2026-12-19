import { describe, expect, it } from 'vitest'
import type { PackingOperaciones } from '../../api/operaciones'
import { porConfirmar, yaDescargado } from './comun'

const p = (estado: PackingOperaciones['estado'], fecha_descarga: string | null) => ({ estado, fecha_descarga }) as PackingOperaciones

describe('packings descargados', () => {
  const hoy = '2026-12-19'
  it.each([
    ['lo registró operaciones', p('DESCARGADO', '2026-12-16'), true, false],
    ['pasó su fecha hace poco: falta confirmarlo, no se cuenta', p('SIN_REGISTRO', '2026-12-17'), false, true],
    ['justo 30 días: todavía se pide confirmar', p('SIN_REGISTRO', '2026-11-19'), false, true],
    ['de antes de que operaciones usara GTG', p('SIN_REGISTRO', '2026-06-10'), true, false],
    ['por descargar', p('PENDIENTE', null), false, false],
    ['en curso', p('EN_CURSO', '2026-12-19'), false, false],
  ])('%s', (_, fila, hecho, falta) => {
    expect([yaDescargado(fila, hoy), porConfirmar(fila, hoy)]).toEqual([hecho, falta])
  })
})
