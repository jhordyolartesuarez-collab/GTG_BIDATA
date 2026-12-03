import { describe, it, expect } from 'vitest'
import { BOCAS } from './bit'
import { CARAS, EMOTES, type Parte, type Pose } from './emotes'

const PARTES = ['R', 'C', 'H', 'A', 'I', 'D', 'i', 'd'] as const
const instantes = (t: number) => Array.from({ length: Math.ceil(t / .02) + 1 }, (_, i) => Math.min(t, i * .02))
const giro = (r: number) => Math.abs(((r + 180) % 360 + 360) % 360 - 180)
/** Lo lejos que está una parte de su sitio (los brazos descansan a 8 grados). */
const fuera = (k: string, p: Parte | undefined) => p === undefined ? 0
  : Math.max(Math.abs(p.x ?? 0), Math.abs(p.y ?? 0), giro((p.r ?? (k === 'I' ? 8 : k === 'D' ? -8 : 0)) - (k === 'I' ? 8 : k === 'D' ? -8 : 0)) / 10, Math.abs((p.sx ?? 1) - 1) * 10, Math.abs((p.sy ?? 1) - 1) * 10)

describe('números de Bit', () => {
  it('son 45, sin repetir', () => {
    expect(EMOTES).toHaveLength(45)
    expect(new Set(EMOTES.map((e) => e.id)).size).toBe(45)
  })

  it.each(EMOTES.map((e) => [e.id, e] as const))('%s: pose válida en todo momento', (_id, e) => {
    for (const s of instantes(e.t)) {
      const pose: Pose = e.p(s)
      for (const p of Object.values(pose)) {
        if (p && typeof p === 'object') for (const v of Object.values(p)) expect(Number.isFinite(v)).toBe(true)
      }
      if (pose.cara) expect(CARAS).toHaveProperty(pose.cara)
      if (pose.boca) expect(BOCAS).toHaveProperty(pose.boca)
      // ZONA_SHOW: nada se va más lejos de lo que se comprueba que está libre
      expect(Math.abs(pose.R?.x ?? 0)).toBeLessThanOrEqual(30)
      expect(-(pose.R?.y ?? 0)).toBeLessThanOrEqual(34)
    }
    for (const [t] of e.fx ?? []) expect(t).toBeLessThan(e.t)
  })

  // los que no se mezclan al entrar y salir tienen que empezar y terminar en su sitio
  it.each(EMOTES.filter((e) => e.ya).map((e) => [e.id, e] as const))('%s: empieza y termina armado', (_id, e) => {
    for (const s of [0, e.t - .001]) {
      const pose = e.p(s)
      for (const k of PARTES) expect([k, s, fuera(k, pose[k]) < 1.6]).toEqual([k, s, true])
      if (s > 0) expect(pose.cara ?? null).toBeNull()
    }
  })
})
