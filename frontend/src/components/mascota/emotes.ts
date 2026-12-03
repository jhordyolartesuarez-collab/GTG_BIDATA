import type { Expresion } from './bit'

/** Números cómicos de Bit (docs/MASCOTA.md): bailes, gestos y piezas sueltas. Datos puros, sin DOM ni reloj: cada uno
 * es una función de segundos a pose, y `motor.ts` decide cuándo y la dibuja encima de su postura normal.
 * Todo cabe en ZONA_SHOW y termina en reposo (lo comprueba `emotes.test.ts`). */

/** x, y en unidades del dibujo; r en grados; sx, sy escala; c: gira sobre su centro y no sobre su articulación. */
export interface Parte { x?: number; y?: number; r?: number; sx?: number; sy?: number; c?: 1 }
/** Accesorio: además, su punto de giro y su opacidad. */
export interface Accesorio extends Parte { px?: number; py?: number; op?: number }
export type ParteId = 'R' | 'C' | 'H' | 'A' | 'I' | 'D' | 'i' | 'd'
type Boca = Expresion | 'plana'

/** R todo, C cuerpo, H cabeza (va dentro del cuerpo), A antena (dentro de la cabeza), I/D brazos, i/d pies. */
export interface Pose extends Partial<Record<ParteId, Parte>> {
  x1?: Accesorio
  x2?: Accesorio
  x3?: Accesorio
  /** Ojos y párpados (1 = cerrados). */
  o?: { x?: number; y?: number }
  par?: number
  /** Cara que reemplaza a los ojos y la boca (CARAS). */
  cara?: string | null
  boca?: Boca
  /** Color de la antena y de la luz del pecho. */
  an?: string | null
}

export type Efecto = 'nota' | 'chispas' | 'polvo' | 'polvito' | 'corazones' | 'tuercas' | 'humo' | 'humito' | 'gota' | 'gotas' | 'lagrima' | 'pop'

export interface Emote {
  id: string
  n: string
  /** Segundos que dura. */
  t: number
  p: (s: number) => Pose
  expr?: Expresion
  boca?: Boca
  an?: string
  /** Empieza y termina en reposo por sí mismo; sin esto, entra y sale mezclándose. */
  ya?: 1
  /** Los brazos van por delante de la cabeza. */
  al?: 1
  /** Efectos: segundo en que sale y cuál. */
  fx?: [number, Efecto][]
  /** Accesorios (SVG fijo, nunca texto del usuario): B detrás, C en el cuerpo, H en la cabeza, D en la mano, F delante. */
  x?: Partial<Record<'B' | 'C' | 'H' | 'D' | 'F', string>>
}

/** Punto de giro de cada parte y, para las que giran sueltas, su centro. */
export const PIVOTE: Record<ParteId, [number, number]> = { R: [0, 0], C: [0, -6], H: [0, -34], A: [0, -62], I: [-17, -28], D: [17, -28], i: [-8, 0], d: [8, 0] }
export const CENTRO: Record<ParteId, [number, number]> = { R: [0, -37], C: [0, -20], H: [0, -48], A: [0, -68], I: [-17, -20], D: [17, -20], i: [-8, -3], d: [8, -3] }
/** Lo que ocupa cualquier número, en unidades del dibujo: a cada lado y hacia arriba. */
export const ZONA_SHOW = { lado: 62, alto: 122 }

const TAU = Math.PI * 2
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v))
const suave = (u: number) => u * u * (3 - 2 * u)
const tramo = (s: number, a: number, b: number) => clamp((s - a) / (b - a), 0, 1)
const sen = (s: number, hz = 1, f = 0) => Math.sin((s * hz + f) * TAU)
const pos = (v: number) => Math.max(0, v)
/** Salto de alto h: 0 en los extremos. */
const arco = (u: number, h: number) => 4 * h * u * (1 - u)
/** Cuadros clave: t0, v0, t1, v1… con entrada y salida suaves. */
function K(s: number, ...p: number[]): number {
  if (s <= p[0]) return p[1]
  for (let i = 2; i < p.length; i += 2) if (s <= p[i]) return p[i - 1] + (p[i + 1] - p[i - 1]) * suave(tramo(s, p[i - 2], p[i]))
  return p[p.length - 1]
}
/** Cae y rebota: 0 -> 1. */
function cae(u: number): number {
  if (u >= 1) return 1
  const n = 7.5625
  const d = 2.75
  if (u < 1 / d) return n * u * u
  if (u < 2 / d) return n * (u - 1.5 / d) ** 2 + .75
  if (u < 2.5 / d) return n * (u - 2.25 / d) ** 2 + .9375
  return n * (u - 2.625 / d) ** 2 + .984375
}
/** Salta de golpe y vibra hasta quedarse: 0 -> 1. */
const boing = (u: number) => (u <= 0 ? 0 : u >= 1 ? 1 : 1 + 2 ** (-9 * u) * Math.sin((u * 9 - .75) * TAU / 3))
/** Cambia de golpe entre valores, como un robot de feria. */
function golpes(s: number, hz: number, a: number[]): number {
  const q = s * hz
  const i = Math.floor(q)
  const u = suave(Math.min(1, (q - i) / .3))
  return (i ? a[(i - 1) % a.length] : 0) * (1 - u) + a[i % a.length] * u
}
function cada(desde: number, hasta: number, paso: number, tipo: Efecto): [number, Efecto][] {
  const a: [number, Efecto][] = []
  for (let t = desde; t < hasta; t += paso) a.push([t, tipo])
  return a
}
const tuerca = (cx: number, cy: number, r = 4) => `<path d="${[0, 1, 2, 3, 4, 5].map((k) => `${k ? 'L' : 'M'}${(cx + r * Math.cos(k * TAU / 6)).toFixed(1)},${(cy + r * Math.sin(k * TAU / 6)).toFixed(1)}`).join('')}Z" fill="#b9812a" stroke="#6b4a12" stroke-width="1"/><circle cx="${cx}" cy="${cy}" r="${r * .42}" fill="#6b4a12"/>`
const ROSA = '#ff7d9c'

/** Caras que salen en la pantalla de Bit (x -14..14, y -58..-38). */
const TRAZO = 'fill="none" stroke="var(--mascota-brillo)" stroke-linecap="round" stroke-linejoin="round"'
const trazo = (d: string, w = 2) => `<path d="${d}" ${TRAZO} stroke-width="${w}"/>`
const espiral = (cx: number) => trazo(`M${cx},-50 a1.2,1.2 0 0 1 2,1 a2.6,2.6 0 0 1 -4.6,.6 a4,4 0 0 1 4.6,-5.4 a5,5 0 0 1 4,5.6`, 1.3)
const punto = (cx: number) => `<circle cx="${cx}" cy="-48" r="1.9" fill="var(--mascota-brillo)"/>`
export const CARAS: Record<string, string> = {
  risa: `${trazo('M-10,-49 L-7,-53 L-4,-49 M4,-49 L7,-53 L10,-49')}<path d="M-5,-45.5 Q0,-36.5 5,-45.5 Z" fill="var(--mascota-brillo)"/>`,
  corazones: `<path d="M-7,-45.5 C-14,-50 -10.5,-56 -7,-52.6 C-3.5,-56 0,-50 -7,-45.5 Z M7,-45.5 C0,-50 3.5,-56 7,-52.6 C10.5,-56 14,-50 7,-45.5 Z" fill="${ROSA}"/>${trazo('M-3.5,-43 Q0,-39.6 3.5,-43', 1.6)}`,
  llora: `${trazo('M-11,-51 Q-7,-47 -4,-51 M4,-51 Q7,-47 11,-51')}${trazo('M-5,-40.5 Q0,-46 5,-40.5', 1.6)}`,
  mareo: `${espiral(-7.5)}${espiral(5.5)}${trazo('M-5,-42 q1.7,-2.4 3.4,0 t3.4,0 t3.4,0', 1.4)}`,
  susto: `<circle cx="-7" cy="-51" r="4.4" ${TRAZO} stroke-width="1.6"/><circle cx="7" cy="-51" r="4.4" ${TRAZO} stroke-width="1.6"/><circle cx="-7" cy="-51" r="1.3" fill="var(--mascota-brillo)"/><circle cx="7" cy="-51" r="1.3" fill="var(--mascota-brillo)"/><ellipse cx="0" cy="-42" rx="2" ry="2.6" ${TRAZO} stroke-width="1.5"/>`,
  equis: `${trazo('M-10,-54 L-5,-48 M-5,-54 L-10,-48 M5,-54 L10,-48 M10,-54 L5,-48')}${trazo('M-4,-42 L4,-42', 1.6)}`,
  carga: `<rect x="-11" y="-51" width="22" height="7" rx="3" ${TRAZO} stroke-width="1.4"/>`,
  azul: `<rect x="-14" y="-58" width="28" height="20" rx="5" fill="#1668d8"/><circle cx="-8" cy="-51.5" r="1.3" fill="#fff"/><circle cx="-8" cy="-45.5" r="1.3" fill="#fff"/><path d="M-.5,-43.5 Q-6,-48.5 -.5,-53.5" fill="none" stroke="#fff" stroke-width="1.7" stroke-linecap="round"/><path d="M4,-52 h7 M4,-48.5 h5 M4,-45 h7" stroke="#fff" stroke-width="1.1" opacity=".8"/>`,
  nada: ' ',
  puntos1: punto(-6),
  puntos2: punto(-6) + punto(0),
  puntos3: punto(-6) + punto(0) + punto(6),
  guino: `<rect x="-9.5" y="-54" width="5" height="7" rx="2" fill="var(--mascota-brillo)"/>${trazo('M4,-50 Q7,-53 10,-50')}${trazo('M-3,-44 Q1,-39.5 5,-44.5', 1.6)}`,
  fuerza: `${trazo('M-11,-54 L-5,-51 L-11,-48 M11,-54 L5,-51 L11,-48')}${trazo('M-5,-43 l2.5,2 l2.5,-2 l2.5,2 l2.5,-2', 1.4)}`,
}
const puntos = (s: number) => `puntos${1 + Math.floor(s * 4) % 3}`

export const EMOTES: Emote[] = [
  /* ---------------- BAILES ---------------- */
  { id: 'robot', n: 'El robot', t: 4.2, fx: cada(.4, 4, 1.2, 'nota'),
    p: (s) => ({
      I: { r: golpes(s, 2.4, [90, 90, 20, 150, 90, 8]) }, D: { r: -golpes(s, 2.4, [20, 150, 90, 90, 90, 8]) },
      H: { r: golpes(s, 2.4, [0, 14, -14, 0, 16, -16]) }, C: { r: golpes(s, 2.4, [0, -6, 6, -6, 6, 0]) },
      o: { x: golpes(s, 2.4, [2, -2]) }, d: { y: golpes(s, 2.4, [0, -4, 0, 0]) }, i: { y: golpes(s, 2.4, [0, 0, 0, -4]) },
    }) },
  { id: 'ola', n: 'La ola', t: 4, boca: 'feliz', fx: cada(.5, 3.6, 1.1, 'nota'),
    p: (s) => ({
      I: { r: 55 + 50 * sen(s, .9) }, C: { r: 5 * sen(s, .9, -.12) }, H: { r: 12 * sen(s, .9, -.25), y: -2 - 2 * sen(s, .9, -.25) },
      A: { r: 28 * sen(s, .9, -.35) }, D: { r: -55 - 50 * sen(s, .9, -.5) },
    }) },
  { id: 'lunar', n: 'Paso lunar', t: 4, boca: 'curiosa', fx: cada(.6, 3.6, 1, 'nota'),
    p: (s) => ({
      R: { x: K(s, .1, 0, 1.8, -24, 2.1, -24, 3.8, 0) }, o: { x: s < 1.95 ? 3 : -3 },
      C: { r: K(s, 0, 0, .3, 5, 1.8, 5, 2.1, -5, 3.6, -5, 3.9, 0) }, H: { y: -1.5 * Math.abs(sen(s, 1.5)) },
      i: { x: 5 * sen(s, 1.5), y: -3 * pos(sen(s, 1.5, .25)) }, d: { x: -5 * sen(s, 1.5), y: -3 * pos(-sen(s, 1.5, .25)) },
      I: { r: 25 + 15 * sen(s, 1.5) }, D: { r: -25 + 15 * sen(s, 1.5) },
    }) },
  { id: 'cumbia', n: 'Cumbia', t: 4, boca: 'feliz', fx: cada(.3, 3.8, .9, 'nota'),
    p: (s) => ({
      C: { x: 5 * sen(s, 1.1), r: 7 * sen(s, 1.1) }, H: { r: -13 * sen(s, 1.1) },
      i: { y: -4 * pos(sen(s, 1.1)), x: 2 * sen(s, 1.1) }, d: { y: -4 * pos(-sen(s, 1.1)), x: 2 * sen(s, 1.1) },
      I: { r: 70 + 35 * sen(s, 2.2) }, D: { r: -70 + 35 * sen(s, 2.2) }, A: { r: 20 * sen(s, 2.2) },
    }) },
  { id: 'marinera', n: 'Marinera', t: 4.6, boca: 'feliz', fx: cada(.5, 4, 1.3, 'nota'),
    x: { D: '<g class="x1"><path d="M17,-13 q5,4 9,0 l3,12 q-6,-3 -13,2 z" fill="#fff" stroke="#b8b2a4" stroke-width=".8"/></g>' },
    p: (s) => ({
      D: { r: -150 + 28 * sen(s, 1.4) }, x1: { r: 35 * sen(s, 1.4, -.2), px: 17, py: -13 }, I: { r: 42 },
      R: { x: 8 * sen(s, .45), sx: s > 1.9 && s < 2.5 ? Math.cos(tramo(s, 1.9, 2.5) * TAU) : 1 },
      C: { r: 5 * sen(s, .7) }, H: { r: -7 * sen(s, .7) }, i: { y: -4 * pos(sen(s, 3)) }, d: { y: -4 * pos(-sen(s, 3)) },
    }) },
  { id: 'trompo', n: 'Trompo', t: 4.4, boca: 'feliz', ya: 1, fx: [[.5, 'polvo'], [4, 'polvo']],
    p: (s) => ({
      R: {
        c: 1, r: K(s, .1, 0, .6, 180, 3.6, 180, 4, 360), y: -arco(tramo(s, .1, .6), 14) - arco(tramo(s, 3.6, 4), 12) - K(s, .5, 0, .6, 4, 3.6, 4, 3.7, 0),
        sx: s > .7 && s < 3.5 ? Math.cos(suave(tramo(s, .7, 3.5)) * TAU * 7) : 1,
      },
      I: { r: K(s, .4, 8, .8, 95, 3.4, 95, 4, 8) }, D: { r: K(s, .4, -8, .8, -95, 3.4, -95, 4, -8) },
      i: { x: K(s, .4, 0, .8, -5, 3.4, -5, 4, 0) }, d: { x: K(s, .4, 0, .8, 5, 3.4, 5, 4, 0) },
    }) },
  { id: 'caballito', n: 'El caballito', t: 4, boca: 'feliz', al: 1, fx: cada(.4, 3.8, .8, 'polvito'),
    p: (s) => ({
      R: { y: -9 * Math.abs(sen(s, 1.25)), x: 4 * sen(s, .62) }, I: { r: s < 2 ? -48 + 10 * sen(s, 2.5) : 35 },
      D: { r: s < 2 ? 48 + 10 * sen(s, 2.5) : -160 + 35 * sen(s, 2.5) },
      i: { x: -5 * pos(sen(s, 1.25)), y: -2 * pos(sen(s, 1.25)) }, d: { x: 5 * pos(-sen(s, 1.25)), y: -2 * pos(-sen(s, 1.25)) },
      C: { r: 5 * sen(s, 1.25) }, A: { r: -22 * sen(s, 1.25, -.1) },
    }) },
  { id: 'hilo', n: 'El hilo dental', t: 3.6, boca: 'curiosa', al: 1, fx: cada(.4, 3.4, 1, 'nota'),
    p: (s) => ({
      I: { r: 52 * sen(s, 1.7) }, D: { r: 52 * sen(s, 1.7) }, C: { x: 5 * sen(s, 1.7), r: -4 * sen(s, 1.7) },
      H: { r: 6 * sen(s, 1.7), y: -1.5 * Math.abs(sen(s, 1.7)) }, A: { r: 25 * sen(s, 1.7, -.15) },
    }) },
  { id: 'disco', n: 'Discoteca', t: 5, boca: 'feliz', fx: cada(.8, 4.6, .9, 'nota'),
    x: {
      B: '<g class="x2"><path d="M0,-97 L-52,-40 L-38,-32 Z" fill="#ffd54a" opacity=".45"/><path d="M0,-97 L52,-40 L38,-32 Z" fill="#5ee3cb" opacity=".45"/><path d="M0,-97 L-34,-10 L-18,-8 Z" fill="#ff7d9c" opacity=".35"/></g>',
      F: '<g class="x1"><path d="M0,-118 L0,-104" stroke="var(--m2)" stroke-width="1"/><circle cx="0" cy="-97" r="8" fill="#dfe6ec" stroke="#56636e"/><path d="M-8,-97 h16 M-6.5,-101.5 h13 M-6.5,-92.5 h13 M0,-105 v16 M-4,-104 v14 M4,-104 v14" stroke="#8b98a3" stroke-width=".7"/><circle cx="-3" cy="-100" r="1.5" fill="#fff"/></g>',
    },
    p: (s) => ({
      x1: { y: K(s, 0, -4, .7, 0, 4.4, 0, 5, -4), op: K(s, 0, 0, .5, 1, 4.5, 1, 5, 0) }, x2: { op: s > .7 && s < 4.3 ? .55 + .45 * sen(s, 2) : 0, r: 9 * sen(s, .8), px: 0, py: -97 },
      D: { r: golpes(s, 2, [-160, 35]) }, I: { r: golpes(s, 2, [40, 40, 150, 40]) }, C: { x: golpes(s, 2, [4, -4]), r: golpes(s, 2, [6, -6]) },
      H: { r: golpes(s, 2, [-9, 9]) }, an: ['#ff7d9c', '#ffd54a', '#5ee3cb', '#7ea3ff'][Math.floor(s * 4) % 4],
    }) },
  { id: 'twist', n: 'Twist', t: 4, boca: 'feliz', fx: cada(.5, 3.6, 1, 'nota'),
    p: (s) => ({
      R: { sx: 1 - .22 * Math.abs(sen(s, .8)), sy: K(s, .4, 1, 1.8, .76, 2.4, .76, 3.6, 1) }, C: { r: 9 * sen(s, 1.6) }, H: { r: -13 * sen(s, 1.6) },
      I: { r: 45 + 30 * sen(s, 1.6) }, D: { r: -45 + 30 * sen(s, 1.6) }, i: { r: 22 * sen(s, 1.6) }, d: { r: 22 * sen(s, 1.6) },
    }) },
  { id: 'rock', n: 'Rocanrol', t: 4.4, boca: 'feliz', al: 1, fx: [...cada(.3, 3.4, .7, 'nota'), [3.6, 'chispas']],
    x: { F: '<g class="x1"><path d="M-2,-19 L24,-33" stroke="#4e3a28" stroke-width="3.2" stroke-linecap="round"/><rect x="22" y="-38" width="8" height="5" rx="1.5" transform="rotate(-28 26 -35)" fill="#231f1a"/><path d="M-6,-24 C-1,-27 5,-21 2,-16 C0,-12 2,-8 -5,-7 C-13,-6 -15,-14 -11,-17 C-9,-19 -11,-21 -6,-24 Z" fill="#c62f35" stroke="#7a1a1f" stroke-width="1"/><circle cx="-4" cy="-15.5" r="2.6" fill="#231f1a"/></g>' },
    p: (s) => ({
      x1: { r: 5 * sen(s, 2.2), px: 0, py: -18, op: K(s, 0, 0, .2, 1, 4.1, 1, 4.4, 0) },
      I: { r: s > 3.4 ? K(s, 3.4, -25, 3.6, 165, 4.2, 165, 4.4, 8) : -32 + 22 * sen(s, 4.4) }, D: { r: -35 + 8 * sen(s, 2.2) },
      H: { y: 2 * Math.abs(sen(s, 2.2)), r: s < 3.4 ? 19 * sen(s, 2.2) : -14 }, A: { r: -45 * sen(s, 2.2, -.15) }, C: { r: 4 * sen(s, 1.1) },
      d: { y: -4 * pos(sen(s, 2.2)) }, cara: s > 3.4 ? 'risa' : null,
    }) },
  { id: 'gusano', n: 'El gusano', t: 4.6, boca: 'feliz', ya: 1, fx: [[.7, 'polvo'], ...cada(1, 3.8, .7, 'polvito'), [4.4, 'polvo']],
    p: (s) => {
      const k = K(s, .7, 0, 1, 1, 3.7, 1, 4, 0), w = (f: number) => -k * 11 * pos(sen(s, 1.35, f)), h = w(0), c = w(-.2)
      return {
        R: { c: 1, r: K(s, .2, 0, .7, 88, 4, 88, 4.4, 0), y: K(s, .2, 0, .7, 14, 4, 14, 4.4, 0), x: 5 * k * sen(s, .7) },
        C: { x: c }, H: { x: h - c, r: k * 12 * sen(s, 1.35, .1) }, i: { x: w(-.4) }, d: { x: w(-.45) },
        I: { r: 8 + k * (25 + 20 * sen(s, 1.35)) }, D: { r: -8 - k * (140 + 20 * sen(s, 1.35)) },
      }
    } },

  /* ---------------- GESTOS ---------------- */
  { id: 'ayno', n: '¡Ay, no!', t: 3, al: 1, expr: 'preocupada', ya: 1,
    p: (s) => ({
      D: { r: K(s, .1, -8, .4, 148, 2.4, 148, 2.8, -8) }, par: s > .25 && s < 2.5 ? 1 : 0,
      H: { y: K(s, .35, 0, .45, 2.5, 2.4, 2.5, 2.7, 0), r: K(s, .3, 0, .5, 9, 2.4, 9, 2.7, 0) + (s > .9 && s < 2.2 ? 6 * sen(s - .9, 1.54) : 0) },
      A: { r: K(s, .4, 0, .7, 55, 2.3, 55, 2.7, 0) }, C: { sy: K(s, .4, 1, .6, .95, 2.4, .95, 2.7, 1) },
    }) },
  { id: 'risa', n: 'Ataque de risa', t: 4.2, al: 1, ya: 1, fx: [[1.75, 'polvo']],
    p: (s) => {
      const k = K(s, 1.4, 0, 1.7, 1, 3.5, 1, 3.9, 0), ja = K(s, .1, 0, .3, 1, 3.5, 1, 3.8, 0)
      return {
        cara: s > .15 && s < 3.8 ? 'risa' : null, R: { c: 1, r: -88 * k, y: 17 * k - 2.5 * ja * Math.abs(sen(s, 4)) },
        H: { r: -8 * ja + 4 * ja * sen(s, 4) }, I: { r: 8 - 46 * ja }, D: { r: -8 + 46 * ja },
        i: { y: 4 * k * sen(s, 3.5), x: -2 * k }, d: { y: -4 * k * sen(s, 3.5), x: 2 * k }, C: { sy: 1 + .03 * ja * sen(s, 4) },
      }
    } },
  { id: 'amor', n: 'Enamorado', t: 3.6, an: ROSA, fx: [[.4, 'corazones'], [1.3, 'corazones'], [2.2, 'corazones']],
    p: (s) => ({
      cara: 'corazones', R: { y: -11 * suave(tramo(s, .2, .9)) * (1 - suave(tramo(s, 2.9, 3.4))) + 1.5 * sen(s, 1), r: 5 * sen(s, .6) },
      I: { r: -38 }, D: { r: 38 }, H: { r: 9 * sen(s, .6) }, i: { r: 18 * sen(s, 1.2), y: 1 }, d: { r: -18 * sen(s, 1.2), y: 1 },
      C: { sx: 1 + .03 * sen(s, 2.4), sy: 1 + .03 * sen(s, 2.4) },
    }) },
  { id: 'llanto', n: 'Llanto a chorros', t: 4, ya: 1, fx: cada(.4, 2.6, .12, 'lagrima'),
    x: { B: '<ellipse class="x1" cx="0" cy="0" rx="34" ry="3.6" fill="#6db8ea" opacity=".85"/>' },
    p: (s) => {
      const ll = s > .4 && s < 2.6
      return {
        cara: s < 2.9 ? 'llora' : null, boca: 'alerta', x1: { sx: K(s, .5, 0, 2.6, 1, 3.3, 1, 3.8, 0), sy: K(s, .5, 0, 1.2, 1, 3.3, 1, 3.8, 0), px: 0, py: 0 },
        H: { r: s < 2.7 ? 5 * sen(s, 2) * tramo(s, 0, .3) : K(s, 2.7, 0, 3, 9, 3.6, 9, 3.9, 0), y: ll ? 1 + sen(s, 4) : 0 },
        I: { r: K(s, .1, 8, .4, 120, 2.6, 120, 2.9, 8) + (ll ? 10 * sen(s, 4) : 0) }, D: { r: K(s, .1, -8, .4, -120, 2.6, -120, 2.9, -8) - (ll ? 10 * sen(s, 4) : 0) },
        o: { y: s > 2.9 ? 3 : 0 }, C: { sy: 1 + (ll ? .03 * sen(s, 4) : 0) },
      }
    } },
  { id: 'mareo', n: 'Mareado', t: 4, fx: [[3.5, 'chispas']],
    x: { F: ['x1', 'x2', 'x3'].map((c) => `<path class="${c}" d="M0,-76 l1.6,3.4 3.7,.4 -2.8,2.5 .8,3.7 -3.3,-1.9 -3.3,1.9 .8,-3.7 -2.8,-2.5 3.7,-.4 z" fill="#ffc93c" stroke="#a3812f" stroke-width=".6"/>`).join('') },
    p: (s) => {
      const e = (f: number) => { const a = (s * .9 + f) * TAU, z = .75 + .25 * Math.sin(a); return { x: 24 * Math.cos(a), y: 4 * Math.sin(a) + 4, op: s < .3 || s > 3.5 ? 0 : 1, sx: z, sy: z, px: 0, py: -70 } }
      return {
        cara: s < 3.4 ? 'mareo' : null, x1: e(0), x2: e(.33), x3: e(.66), R: { r: 9 * sen(s, .55), x: 7 * sen(s, .55, .1) },
        H: { r: 14 * sen(s, .75) + (s > 3.3 ? 14 * sen(s, 6) : 0) }, A: { r: 30 * sen(s, .75, -.2) },
        i: { y: -3 * pos(sen(s, 1.1)) }, d: { y: -3 * pos(-sen(s, 1.1)) }, I: { r: 45 + 20 * sen(s, .7) }, D: { r: -45 + 20 * sen(s, .7) },
      }
    } },
  { id: 'susto', n: '¡Qué susto!', t: 3, expr: 'alerta', ya: 1, fx: [[.25, 'gotas'], [.85, 'polvo'], [2.2, 'humo']],
    p: (s) => {
      const tiembla = s > .8 && s < 1.9
      return {
        cara: s > .15 && s < 2 ? 'susto' : null, boca: 'feliz',
        R: { y: -arco(tramo(s, .15, .8), 24), x: tiembla ? 1.6 * sen(s, 14) : 0, sy: K(s, 0, 1, .12, .85, .25, 1.12, .75, 1.05, .85, .86, 1, 1) },
        A: { sy: K(s, .12, 1, .25, 1.7, 1.8, 1.7, 2.1, 1), r: tiembla ? 7 * sen(s, 11) : 0 },
        I: { r: K(s, .12, 8, .25, 165, .8, 165, 1, 40, 1.9, 40, 2.1, 8) }, D: { r: K(s, .12, -8, .25, -165, .8, -165, 1, -40, 1.9, -40, 2.1, -8) },
        C: { sy: K(s, 2, 1, 2.3, 1.05, 2.8, .97, 3, 1) },
      }
    } },
  { id: 'lentes', n: 'Lentes oscuros', t: 3.6, boca: 'curiosa', ya: 1, fx: [[1.05, 'chispas']],
    x: { H: '<g class="x1"><path d="M-17,-55 L17,-55 L16,-51 C15,-45 3,-45 2,-51.5 L-2,-51.5 C-3,-45 -15,-45 -16,-51 Z" fill="#14171a" stroke="#000" stroke-width=".8"/><path d="M-13,-53 l4,0 l-3,4 z M5,-53 l4,0 l-3,4 z" fill="#fff" opacity=".35"/></g>' },
    p: (s) => ({
      x1: { y: -50 + 50 * cae(tramo(s, .15, .95)) - K(s, 3, 0, 3.5, 52), op: s < .1 || s > 3.4 ? 0 : 1, r: K(s, .1, -14, .6, 0), px: 0, py: -50 },
      H: { y: s > .4 && s < .55 ? 2 : 0, r: K(s, 1, 0, 1.3, -9, 2.6, -9, 3, 0) + (s > 1.4 && s < 2.4 ? 4 * sen(s - 1.4, 2) : 0) },
      D: { r: K(s, 1, -8, 1.3, -70, 2.6, -70, 3, -8) }, I: { r: K(s, 1, 8, 1.3, 40, 2.6, 40, 3, 8) }, C: { r: K(s, 1, 0, 1.3, -5, 2.6, -5, 3, 0) },
    }) },
  { id: 'estornudo', n: 'Estornudo', t: 3.2, expr: 'preocupada', ya: 1, fx: [[1.5, 'tuercas'], [1.5, 'humo']],
    p: (s) => ({
      H: { r: K(s, .1, 0, .4, -11, .6, -4, 1, -20, 1.35, -24, 1.48, 24, 1.8, 18, 2.2, 0), y: K(s, 1.35, 0, 1.48, 3, 2, 0) },
      A: { r: s < 1.35 ? 10 * sen(s, 9) : K(s, 1.4, 0, 1.5, -60, 1.8, 30, 2.2, 0) }, R: { x: K(s, 1.45, 0, 1.6, -9, 2.3, -9, 2.8, 0) },
      C: { sy: K(s, .1, 1, 1.35, 1.09, 1.5, .88, 1.8, 1) }, par: s > .9 && s < 1.9 ? 1 : 0, boca: s < 1.9 ? 'alerta' : 'neutral',
      I: { r: K(s, 1.35, 8, 1.5, 60, 2, 8) }, D: { r: K(s, 2.1, -8, 2.3, 130, 2.5, 120, 2.6, 135, 2.9, -8) },
    }) },
  { id: 'carga', n: 'Cargando… 99 %', t: 5, an: '#ffc93c', ya: 1, fx: [[4.1, 'chispas']],
    x: { H: '<rect class="x1" x="-10" y="-50" width="20" height="5" rx="2" fill="var(--mascota-brillo)"/>' },
    p: (s) => {
      const pie = s > 1.8 && s < 3.7 ? Math.abs(sen(s, 1.6)) : 0
      return {
        cara: s < 4 ? 'carga' : s < 4.8 ? 'risa' : null, x1: { sx: K(s, .1, .02, 1.3, .9, 3.8, .9, 3.95, 1), px: -10, py: -48, op: s < 4 && s > .05 ? 1 : 0 },
        I: { r: K(s, 1.5, 8, 1.8, 45, 3.7, 45, 3.9, 160, 4.6, 160, 4.9, 8) }, D: { r: K(s, 1.5, -8, 1.8, -45, 3.7, -45, 3.9, -160, 4.6, -160, 4.9, -8) },
        d: { r: -12 * pie, y: -3 * pie }, H: { r: K(s, 1.8, 0, 2.1, 10, 2.7, 10, 3, -8, 3.6, -8, 3.9, 0) }, R: { y: -arco(tramo(s, 4, 4.5), 14) },
      }
    } },
  { id: 'pantallazo', n: 'Pantallazo azul', t: 5, ya: 1, al: 1, fx: [[2.35, 'chispas'], [4.4, 'chispas']],
    p: (s) => ({
      cara: s < .8 ? null : s < 2.4 ? 'azul' : s < 2.9 ? 'nada' : s < 4.1 ? puntos(s) : s < 4.8 ? 'guino' : null, I: { r: K(s, .1, 8, .6, 120, 2.3, 120, 2.7, 8) },
      R: { r: K(s, .8, 0, 1, 11, 2.35, 11, 2.5, -4, 2.8, 0) }, H: { r: K(s, .85, 0, .95, -7, 2.3, -7, 2.4, 12, 2.6, 0), x: s > 2.35 && s < 2.6 ? 2 * sen(s, 12) : 0 },
      D: { r: K(s, 1.7, -8, 2.1, -60, 2.35, 165, 2.55, 150, 2.9, -8) }, A: { r: s < .8 ? 0 : s < 2.4 ? 25 : K(s, 2.4, 60, 3, 0) },
      an: s > .8 && s < 2.4 ? '#1668d8' : s >= 2.4 && s < 4.1 ? '#6d6656' : '#5bb36b',
    }) },
  { id: 'comer', n: 'Merienda', t: 4, al: 1, ya: 1, fx: [[3.1, 'humo']],
    x: { D: `<g class="x1">${tuerca(17, -9, 4.2)}</g>` },
    p: (s) => {
      const masca = s > 1.15 && s < 2.6
      return {
        x1: { op: s > .3 && s < 1.15 ? 1 : 0 }, D: { r: K(s, .2, -8, .5, -50, .8, -50, 1.1, 138, 1.5, 138, 1.8, -8) }, o: { x: s < 1 ? 3 : 0, y: s < 1 ? 1 : 2 },
        H: { sy: masca ? 1 - .05 * Math.abs(sen(s, 2.6)) : 1, r: masca ? 4 * sen(s, 1.3) : K(s, 2.6, 0, 2.8, -12, 3, -12, 3.1, 8, 3.4, 0) },
        C: { sx: K(s, 2.4, 1, 2.7, 1.12, 3.05, 1.12, 3.2, 1) },
        boca: s < .9 ? 'feliz' : s < 1.2 ? 'alerta' : masca ? (Math.floor(s * 5) % 2 ? 'plana' : 'curiosa') : s < 3 ? 'neutral' : s < 3.4 ? 'alerta' : 'feliz',
      }
    } },
  { id: 'malabar', n: 'Malabarista', t: 4.6, boca: 'curiosa', fx: [[4.05, 'chispas']],
    x: { F: ['x1', 'x2', 'x3'].map((c) => `<g class="${c}">${tuerca(0, 0)}</g>`).join('') },
    p: (s) => {
      const b = (f: number) => { const q = s * 1.1 + f, i = Math.floor(q), u = q - i, l = i % 2 ? 1 : -1; return { x: l * (23 - 46 * u), y: -30 - arco(u, 62), op: s > 3.7 ? 0 : 1 } }
      return {
        x1: b(0), x2: b(.33),
        x3: s > 3.6 ? { x: K(s, 4, 0, 4.4, 24), y: s < 4 ? -96 + 24 * tramo(s, 3.6, 4) ** 2 : -72 + 68 * cae(tramo(s, 4, 4.5)), op: 1 } : b(.66),
        I: { r: 70 + 22 * sen(s, 1.1) }, D: { r: -70 + 22 * sen(s, 1.1) }, H: { r: s < 3.7 ? 7 * sen(s, 1.1) : 0, y: s > 4 && s < 4.15 ? 3 : 0 },
        o: { x: 2.5 * sen(s, 1.1), y: -2.5 }, cara: s > 4 && s < 4.45 ? 'equis' : null,
      }
    } },
  { id: 'chicle', n: 'Bomba de chicle', t: 4.2, ya: 1, fx: [[2.3, 'pop']],
    x: { H: `<g class="x1"><circle cx="0" cy="-41" r="10" fill="${ROSA}" stroke="#d94d73" stroke-width=".8"/><ellipse cx="-4" cy="-45" rx="2.4" ry="1.6" fill="#fff" opacity=".7"/></g><g class="x2"><path d="M-12,-52 q4,-6 9,-3 q6,-5 11,0 q7,3 3,9 q3,7 -5,7 q-6,4 -10,0 q-9,1 -8,-6 q-5,-3 0,-7 z" fill="${ROSA}"/></g>` },
    p: (s) => {
      const z = s < 2.3 ? K(s, .4, 0, .9, .45, 1.1, .35, 1.6, .95, 1.8, .85, 2.3, 1.9) : 0, mira = s > 1 && s < 2.3
      return {
        x1: { sx: z, sy: z, px: 0, py: -41 }, x2: { op: s > 2.3 && s < 3.5 ? 1 : 0, y: K(s, 2.8, 0, 3.5, 4) }, o: { x: mira ? -1.5 : 0, y: mira ? 2 : 0 },
        H: { r: K(s, .4, 0, 2.2, -6, 2.3, 0), x: s > 3.1 && s < 3.6 ? 3 * sen(s, 8) : 0 },
        C: { sy: K(s, .3, 1, .6, 1.06, .9, .97, 1.2, 1.06, 1.6, .97, 1.8, 1.06, 2.3, .95, 2.5, 1) }, R: { y: -arco(tramo(s, 2.3, 2.6), 6) },
        I: { r: K(s, 2.25, 8, 2.35, 100, 3, 100, 3.4, 8) }, D: { r: K(s, 2.25, -8, 2.35, -100, 3, -100, 3.4, -8) }, boca: s > 3.5 ? 'feliz' : 'plana',
      }
    } },
  { id: 'pesas', n: 'Levanta pesas', t: 4.4, al: 1, ya: 1, fx: [...cada(1, 2.6, .3, 'gota'), [3.15, 'polvo']],
    x: { F: '<g class="x1"><path d="M-30,0 H30" stroke="#231f1a" stroke-width="2.4"/><rect x="-35" y="-9" width="6" height="18" rx="2" fill="#56636e" stroke="#231f1a"/><rect x="29" y="-9" width="6" height="18" rx="2" fill="#56636e" stroke="#231f1a"/><rect x="-39" y="-6" width="4" height="12" rx="1.5" fill="#8f2f34"/><rect x="35" y="-6" width="4" height="12" rx="1.5" fill="#8f2f34"/></g>' },
    p: (s) => {
      const alto = K(s, 1.9, 0, 2.4, 1, 2.9, 1, 3.05, 0), medio = K(s, .5, 0, 1, 1, 2.9, 1, 3.05, 0), hace = s > .9 && s < 2.9
      return {
        x1: {
          y: (s < 2.9 ? K(s, .5, -9, 1, -30, 1.9, -33, 2.4, -76, 2.9, -76) : -76 + 67 * cae(tramo(s, 2.9, 3.5))) + (hace ? .9 * sen(s, 11) : 0),
          r: s > 2.4 && s < 2.9 ? 4 * sen(s, 5) : 0, px: 0, py: 0, op: K(s, 0, 0, .2, 1, 4, 1, 4.3, 0),
        },
        I: { r: 8 + 62 * medio + 105 * alto }, D: { r: -8 - 62 * medio - 105 * alto }, cara: hace ? 'fuerza' : s >= 2.9 && s < 3.4 ? 'susto' : s >= 3.4 && s < 4.2 ? 'risa' : null,
        C: { sy: 1 - .06 * medio + .04 * alto }, R: { x: hace ? sen(s, 13) : 0, y: -arco(tramo(s, 3.1, 3.4), 7) }, an: hace ? '#ff5a4f' : null,
      }
    } },
  { id: 'selfi', n: 'Selfi', t: 3.4, ya: 1, fx: [[1.6, 'chispas']],
    x: { D: '<g class="x1"><rect x="12" y="-14" width="10" height="16" rx="2" fill="#14171a" stroke="#000"/><circle cx="17" cy="-9" r="1.6" fill="#5ee3cb"/></g>', F: '<circle class="x2" cx="0" cy="-45" r="34" fill="#fff"/>' },
    p: (s) => ({
      x1: { op: K(s, .1, 0, .3, 1, 2.6, 1, 2.9, 0) }, x2: { op: s > 1.6 ? K(s, 1.6, .9, 2, 0) : 0 }, D: { r: K(s, .1, -8, .6, -128, 2.5, -128, 3, -8) },
      I: { r: K(s, .7, 8, 1, 145, 2.3, 145, 2.7, 8) }, H: { r: K(s, .6, 0, 1, 14, 2.3, 14, 2.7, 0) }, C: { r: K(s, .6, 0, 1, 6, 2.3, 6, 2.7, 0) },
      o: { x: 2, y: -2 }, cara: s > .9 && s < 2.4 ? 'guino' : null,
    }) },
  { id: 'heroe', n: 'Superhéroe', t: 4.2, boca: 'feliz', ya: 1, fx: [[.6, 'polvo'], [3.05, 'polvo'], [3.1, 'chispas']],
    x: { B: '<path class="x1" d="M-13,-32 L13,-32 C20,-18 22,-8 18,-1 Q9,-6 0,-1 Q-9,-6 -18,-1 C-22,-8 -20,-18 -13,-32 Z" fill="#c62f35" stroke="#7a1a1f" stroke-width="1"/>' },
    p: (s) => {
      const v = K(s, .6, 0, 1.2, 1, 2.5, 1, 3, 0)
      return {
        x1: { op: K(s, .1, 0, .3, 1, 3.8, 1, 4.1, 0), sx: 1.15 + .06 * sen(s, 3), sy: 1 + .08 * sen(s, 2.3) + .1 * v, r: 8 * v * sen(s, 1), px: 0, py: -32 },
        R: { y: -30 * v + 1.5 * v * sen(s, 1.5), r: 8 * v * sen(s, .7), sy: K(s, .3, 1, .55, .82, .7, 1.1, 1, 1, 2.95, 1, 3.05, .8, 3.3, 1) },
        D: { r: K(s, .4, -8, .6, -20, .8, -175, 2.6, -175, 3, -60, 3.7, -45, 4, -8) }, I: { r: K(s, .4, 8, .6, 20, .9, 25, 3, 45, 3.7, 45, 4, 8) },
        i: { x: 2 * v, y: 2 * v, r: 25 * v }, d: { x: -2 * v, y: 2 * v, r: 25 * v }, H: { r: -6 * v },
      }
    } },

  /* ---------------- PIEZAS SUELTAS ---------------- */
  { id: 'cae', n: 'Se le cae la cabeza', t: 5, ya: 1, fx: [[.75, 'polvo'], [4.3, 'chispas']],
    p: (s) => {
      const u = tramo(s, 3.7, 4.3), k = 1 - suave(u), busca = s > .9 && s < 3.6
      return {
        H: { c: 1, x: K(s, .3, 0, .8, 22, 1.5, 34) * k, y: 31 * cae(tramo(s, .3, 1.1)) * k - arco(u, 34), r: s < 3.7 ? K(s, .3, 0, .8, 120, 1.5, 372) : 372 - 12 * suave(u) },
        A: { r: K(s, .7, 0, .9, 40, 1.5, -10, 2, 0) }, I: { r: busca ? 75 + 45 * sen(s, 1.3) : 8 }, D: { r: busca ? -75 + 45 * sen(s, 1.1) : s < 3.6 ? -8 : K(s, 3.6, -100, 3.8, -120, 4.4, -8) },
        C: { r: busca ? 7 * sen(s, .6) : 0 }, o: { x: -2.5, y: s > 1.2 && s < 3.7 ? -2 : 0 }, cara: s > .3 && s < 1.6 ? 'mareo' : null,
        boca: s > 4.2 ? 'feliz' : 'preocupada', R: { sy: K(s, 4.25, 1, 4.35, .88, 4.6, 1) },
      }
    } },
  { id: 'resorte', n: 'Caja de sorpresa', t: 4, ya: 1, al: 1, fx: [[.35, 'chispas'], [3.35, 'polvito']],
    x: { C: '<path class="x1" d="M0,-34 L-6,-37 L6,-41 L-6,-45 L6,-49 L-6,-53 L6,-57 L0,-60" fill="none" stroke="#8b98a3" stroke-width="2.2" stroke-linejoin="round"/>' },
    p: (s) => {
      const h = s < 2.5 ? 26 * boing(tramo(s, .3, 1.7)) : K(s, 2.5, 26, 2.8, 14, 2.95, 17, 3.3, 0), w = s > .4 && s < 2.5 ? 15 * Math.exp(.4 - s) : 0
      return {
        x1: { sy: pos(h / 25), px: 0, py: -34, op: h > 1 ? 1 : 0, r: w * .5 * sen(s, 1.6) }, H: { y: -h, r: w * sen(s, 1.6), x: w * .4 * sen(s, 1.6) },
        A: { r: w * 2 * sen(s, 1.6, -.2) }, cara: s > .3 && s < 1.5 ? 'susto' : null,
        I: { r: K(s, .3, 8, .5, 110, 1.4, 60, 2.2, 60, 2.5, 168, 3.3, 140, 3.6, 8) }, D: { r: K(s, .3, -8, .5, -110, 1.4, -60, 2.2, -60, 2.5, -168, 3.3, -140, 3.6, -8) },
        C: { sy: K(s, 3.2, 1, 3.35, .88, 3.6, 1) }, boca: s > 3.3 ? 'feliz' : 'alerta', o: { y: s > 1.6 && s < 2.6 ? 2.5 : 0 },
      }
    } },
  { id: 'desarma', n: 'Se desarma todo', t: 5.6, ya: 1, fx: [[.65, 'polvo'], [.8, 'tuercas'], [3.1, 'polvito'], [3.6, 'chispas'], [4.7, 'chispas']],
    p: (s) => {
      const c = cae(tramo(s, .4, 1)), sube = (t0: number) => (s < t0 ? c : 1 - boing(tramo(s, t0, t0 + .5)))
      const cf = sube(2.5), cp = sube(2.9), ca = sube(3.3), cd = sube(3.7), an = sube(4.6), u = tramo(s, 4, 4.5), ch = s < 4 ? c : 1 - suave(u)
      return {
        C: { y: 6 * cp, r: -8 * cp }, i: { x: -16 * cf, r: -35 * cf }, d: { x: 18 * cf, r: 40 * cf },
        I: { c: 1, x: -17 * ca, y: 12 * ca, r: 8 + 78 * ca }, D: { c: 1, x: 20 * cd, y: 11 * cd, r: -8 - 82 * cd },
        H: { c: 1, x: -2 * ch, y: 14 * ch - arco(u, 22), r: 20 * ch }, A: { c: 1, x: 24 * an, y: 18 * an, r: 100 * an },
        cara: s > .4 && s < 1.5 ? 'equis' : null, boca: s > 5 ? 'feliz' : 'preocupada', par: (s > 1.7 && s < 1.8) || (s > 2 && s < 2.1) ? 1 : 0,
        o: { x: s < 2.4 ? 0 : s < 3.7 ? -3 : s < 4.2 ? 3 : 0 }, R: { y: -arco(tramo(s, 5, 5.4), 8) },
      }
    } },
  { id: 'malabarcabeza', n: 'Malabares con su cabeza', t: 4.6, ya: 1, fx: [[4.1, 'chispas']],
    p: (s) => {
      const xs = [0, 18, -18, 18, -18, 0], q = clamp((s - .4) / .72, 0, 4.9999), i = Math.floor(q), u = q - i, a = xs[i], b = xs[i + 1], juega = s > .4 && s < 4
      return {
        H: juega ? { c: 1, x: a + (b - a) * u, y: -arco(u, 26) - 6 * Math.min(1, q, 5 - q), r: i > 0 && i < 4 ? Math.sign(b - a) * 360 * u : 0 } : {},
        I: { r: juega ? 135 + 22 * sen(s, .7) : 8 }, D: { r: juega ? -135 + 22 * sen(s, .7) : -8 }, cara: s > 1.8 && s < 4.3 ? 'mareo' : null,
        C: { r: juega ? 4 * sen(s, .7) : 0 }, boca: 'feliz', A: { r: juega ? 25 * sen(s, 1.4) : 0 },
      }
    } },
  { id: 'helicoptero', n: 'Cabeza helicóptero', t: 5, ya: 1, fx: [[.9, 'polvito'], [4.4, 'chispas']],
    x: { H: '<g class="x1"><ellipse cx="0" cy="-76" rx="19" ry="2.2" fill="var(--m2)" opacity=".85"/><ellipse cx="-11" cy="-76" rx="8" ry="1.4" fill="#e6ebef"/></g>' },
    p: (s) => {
      const v = K(s, .9, 0, 2, 1, 3.4, 1, 4.3, 0), vuela = v > .3
      return {
        x1: { sx: Math.cos(s * 34), px: 0, py: -76, op: K(s, .2, 0, .5, 1, 4.2, 1, 4.5, 0) }, H: { y: -25 * v, x: 15 * v * sen(s, .42, -.25), r: 9 * v * sen(s, .42, .05) },
        D: { r: vuela ? -145 + 28 * sen(s, 2.4) : -8 }, I: { r: vuela ? 35 : 8 }, C: { r: vuela ? 3 * sen(s, 1.2) : 0 }, o: { y: vuela ? 2.6 : -1.5 },
        boca: v > .2 ? 'feliz' : 'curiosa', R: { sy: K(s, 4.25, 1, 4.35, .9, 4.6, 1) },
      }
    } },
  { id: 'boomerang', n: 'Brazo bumerán', t: 4, ya: 1, fx: [[.75, 'polvito'], [2.95, 'chispas']],
    p: (s) => {
      const u = tramo(s, .75, 2.95), f = u > 0 && u < 1, v = (1 - Math.cos(u * TAU)) / 2
      return {
        D: f ? { c: 1, x: 30 * Math.sin(u * TAU) - 17 * v, y: -34 * v, r: -110 + 1100 * u } : { r: s <= .75 ? K(s, .1, -8, .5, 60, .75, -110) : K(s, 2.95, -90, 3.4, -8) },
        C: { r: K(s, .1, 0, .5, 10, .75, -12, 1.2, 0, 2.85, 0, 2.98, 10, 3.4, 0) }, H: { r: f ? 8 * Math.sin(u * TAU) : 0 },
        o: { x: f ? 3 * Math.sin(u * TAU) : 1, y: f ? -2.6 * Math.sin(u * Math.PI) : 0 }, R: { x: K(s, 2.93, 0, 3, -4, 3.4, 0) }, boca: s > 3 ? 'feliz' : 'curiosa', I: { r: f ? 40 : 8 },
      }
    } },
  { id: 'basquet', n: 'Básquet con su cabeza', t: 5, ya: 1, fx: [...cada(.95, 3, .62, 'polvito'), [4.1, 'chispas']],
    p: (s) => {
      const en = K(s, .3, 0, .64, 1), bota = s > .64 && s < 3.12, q = ((s - .64) / .62) % 1, alto = bota ? Math.abs(Math.cos(q * Math.PI)) : 1, u = tramo(s, 3.2, 4.05), tira = s >= 3.2
      return {
        H: { c: 1, x: tira ? 30 * (1 - u) : 30 * en, y: tira ? 7 * (1 - u) - arco(u, 40) : bota ? 33 - 26 * alto : 7 * en - arco(en, 8), r: tira ? 360 * u : 8 * en * sen(s, .8) },
        D: { r: tira ? K(s, 3.2, -70, 3.35, -165, 4, -165, 4.4, -8) : -8 - 42 * en - 45 * en * alto }, I: { r: tira ? K(s, 3.2, 20, 3.35, 150, 4.6, 150, 4.9, 8) : 20 },
        C: { r: tira ? 0 : 6 * en, sy: bota ? .97 + .03 * alto : 1 }, R: { y: -arco(tramo(s, 3.2, 3.6), 9) - arco(tramo(s, 4.1, 4.5), 10) },
        cara: bota ? 'susto' : s > 4.1 && s < 4.8 ? 'risa' : null,
      }
    } },
  { id: 'cambiados', n: 'Se pone mal las piezas', t: 5.2, ya: 1, fx: [[1.15, 'polvito'], [4.3, 'chispas']],
    p: (s) => {
      const k = K(s, .4, 0, 1.15, 1, 3.5, 1, 4.2, 0), h = arco(k, 12), listo = k > .95, no = s >= 2.7 && s < 3.4
      return {
        I: { c: 1, x: 17 * k - h, y: -56 * k, r: 8 + 172 * k + (listo ? 22 * sen(s, 1.6) : 0) }, A: { c: 1, x: -23 * k - h, y: 47 * k, r: -140 * k + (listo ? 25 * sen(s, 1.6) : 0) },
        o: { x: s < 1.3 ? 0 : s < 2 ? -3.4 : 0, y: s > 1.3 && s < 2 ? 2 : s >= 2 && s < 2.6 ? -3 : 0 }, H: { r: K(s, 1.2, 0, 1.4, -8, 1.9, -8, 2.1, 0) + (no ? 12 * sen(s - 2.7, 2.86) : 0) },
        D: { r: K(s, 2.1, -8, 2.3, -60, 2.6, -60, 2.8, -8) }, boca: s < 1.2 ? 'neutral' : s < 3.5 ? 'preocupada' : 'feliz',
      }
    } },
  { id: 'alreves', n: 'Cabeza al revés', t: 4.6, ya: 1, al: 1, fx: [[3.35, 'chispas']],
    p: (s) => ({
      H: { c: 1, r: s < 3.2 ? K(s, .3, 0, .6, 40, .8, 35, 1.2, 180, 2.3, 180, 2.6, 195, 2.8, 178, 3.1, 205, 3.2, 200) : 200 + 160 * boing(tramo(s, 3.2, 3.9)) },
      I: { r: K(s, 1.9, 8, 2.3, 162, 3.5, 150, 3.9, 8) }, D: { r: K(s, 1.9, -8, 2.3, -162, 3.5, -150, 3.9, -8) },
      par: (s > 1.5 && s < 1.6) || (s > 1.75 && s < 1.85) ? 1 : 0, C: { r: s > 2.4 && s < 3.2 ? 3 * sen(s, 4) : 0 }, cara: s > 2.4 && s < 3.3 ? 'fuerza' : null, boca: s > 3.5 ? 'feliz' : 'preocupada',
    }) },
  { id: 'pies', n: 'Los pies se van solos', t: 5.2, ya: 1, fx: [[2.6, 'polvo'], [4.4, 'polvito']],
    p: (s) => {
      const x = K(s, .3, 0, 2, 34, 3, 34, 4, 0), an = (s > .3 && s < 2) || (s > 3 && s < 4) ? 1 : 0, cz = s < 2.4 ? 0 : s < 4 ? 6 * cae(tramo(s, 2.4, 2.8)) : 6 * (1 - suave(tramo(s, 4.1, 4.3)))
      const cayo = s > 2 && s < 2.5, llama = s > 3 && s < 4, mira = s > .8 && s < 1.6
      return {
        i: { x: x + an * 4 * sen(s, 3), y: -an * 4 * pos(sen(s, 3, .25)) }, d: { x: x - an * 4 * sen(s, 3), y: -an * 4 * pos(-sen(s, 3, .25)) },
        C: { y: cz - arco(tramo(s, 4, 4.35), 14) + (s > .8 && s < 2.3 ? 1.2 * sen(s, 1.2) : 0), sy: K(s, 2.65, 1, 2.75, .85, 3, 1) },
        o: { x: mira ? 3 : 0, y: s > 1.6 && s < 2.3 ? 3 : 0 }, cara: s > 2 && s < 2.9 ? 'susto' : null, H: { r: mira ? 8 : 0 }, boca: s > 4.2 ? 'feliz' : 'preocupada',
        I: { r: cayo ? 150 + 15 * sen(s, 8) : llama ? 60 : 8 }, D: { r: cayo ? -150 - 15 * sen(s, 8) : llama ? -100 + 25 * sen(s, 3) : -8 },
      }
    } },
  { id: 'explota', n: '¡Pum!', t: 4.4, ya: 1, fx: [[.9, 'chispas'], [.9, 'humo'], [2.75, 'polvo'], [2.75, 'chispas']],
    p: (s) => {
      const e = s < .9 ? 0 : s < 2.3 ? 1 - Math.exp(-(s - .9) * 7) : 1 - tramo(s, 2.3, 2.75) ** 3, infla = s < .9 ? K(s, .2, 0, .88, 1) : 0, f = 1 + .04 * sen(s, .7)
      return {
        R: { sx: 1 + .16 * infla, sy: 1 + .1 * infla, x: infla * 1.5 * sen(s, 13) }, C: { y: -8 * e }, H: { c: 1, y: -12 * e * f, x: 3 * e, r: 24 * e },
        A: { c: 1, y: -6 * e, x: -26 * e * f, r: -120 * e }, I: { c: 1, x: -28 * e * f, y: -16 * e, r: 8 + 160 * e }, D: { c: 1, x: 28 * e * f, y: -10 * e, r: -8 - 200 * e },
        i: { x: -26 * e * f, y: -8 * e, r: -60 * e }, d: { x: 26 * e * f, y: -6 * e, r: 70 * e }, cara: s < .2 ? null : s < .9 ? 'fuerza' : s < 2.4 ? 'susto' : s < 3.6 ? 'mareo' : null, boca: 'feliz',
      }
    } },
  { id: 'orbita', n: 'Sistema solar', t: 5, ya: 1, fx: [[.6, 'chispas'], [4.4, 'chispas']],
    p: (s) => {
      const w = K(s, .3, 0, 1, 1, 3.9, 1, 4.5, 0)
      const o = (f: number, cx: number, cy: number, sube: number): Parte => { const a = (s * .55 + f) * TAU; return { c: 1, x: w * (32 * Math.cos(a) - cx), y: w * (-32 + 17 * Math.sin(a) - cy + sube), r: w * 25 * sen(s, .8, f) } }
      const I = o(.2, -17, -20, 10), D = o(.4, 17, -20, 10)
      return { C: { y: -10 * w }, H: o(0, 0, -48, 10), I: { ...I, r: 8 + (I.r ?? 0) }, D: { ...D, r: -8 + (D.r ?? 0) }, i: o(.6, -8, -3, 0), d: o(.8, 8, -3, 0), cara: w > .5 ? 'mareo' : null, boca: 'feliz' }
    } },
  { id: 'pulga', n: 'Antena pulga', t: 5, ya: 1, fx: [...[.95, 1.6, 2.6, 3.2].map((t): [number, Efecto] => [t, 'polvito']), [4.3, 'chispas']],
    p: (s) => {
      const T = [.3, .95, 1.6, 2.6, 3.2, 4.2], X = [0, 24, 32, -24, -32, 0], Y = [0, 60, 60, 60, 60, 0], S = [0, 14, 8, 22, 8, 22]
      let x = 0, y = 0
      for (let i = 1; i < T.length; i++) if (s > T[i - 1]) { const u = tramo(s, T[i - 1], T[i]); x = X[i - 1] + (X[i] - X[i - 1]) * u; y = Y[i - 1] + (Y[i] - Y[i - 1]) * u - arco(u, S[i]) }
      const l = clamp(x / 8, -1, 1), caza = s > 1 && s < 3.9
      return {
        A: { c: 1, x, y, r: s > .3 && s < 4.2 ? 8 * sen(s, 3) : 0 }, o: { x: caza ? 3 * l : 0, y: caza ? 2.5 : -1 }, D: { r: caza && l > 0 ? -70 + 30 * sen(s, 2.5) : -8 },
        I: { r: caza && l < 0 ? 70 + 30 * sen(s, 2.5) : 8 }, boca: s > 4.3 ? 'feliz' : s > .5 ? 'alerta' : 'neutral', R: { sy: K(s, 4.15, 1, 4.25, .93, 4.5, 1) }, C: { r: caza ? 4 * l : 0 },
      }
    } },
  { id: 'periscopio', n: 'Se desenrosca', t: 5, ya: 1, fx: [[4.5, 'chispas']],
    x: { C: '<g class="x1"><rect x="-5" y="-62" width="10" height="30" fill="#8b98a3" stroke="#56636e" stroke-width=".8"/><path d="M-6,-58 L6,-55 M-6,-53 L6,-50 M-6,-48 L6,-45 M-6,-43 L6,-40 M-6,-38 L6,-35" stroke="#56636e" stroke-width="1.6"/></g>' },
    p: (s) => {
      const v = K(s, .3, 0, 1.6, 1, 3.2, 1, 4.4, 0), gira = (s > .3 && s < 1.6) || (s > 3.2 && s < 4.4)
      return {
        x1: { y: 24 * (1 - v), op: v > .03 ? 1 : 0 }, H: { y: -24 * v, sx: gira ? Math.cos(v * TAU * 4) : 1 }, o: { x: s < 1.7 ? 0 : s < 2.4 ? -3.6 : s < 3.1 ? 3.6 : 0 },
        par: s > 2.35 && s < 2.45 ? 1 : 0, boca: 'curiosa', I: { r: gira ? 30 : 8 }, D: { r: gira ? -30 : -8 },
      }
    } },
  { id: 'torre', n: 'Se arma mal', t: 5.4, ya: 1, fx: [[.95, 'polvo'], [4.5, 'polvo'], [4.6, 'chispas']],
    p: (s) => {
      const k = K(s, .3, 0, .95, 1, 3.8, 1, 4.45, 0), lado = Math.sin(k * Math.PI), listo = k > .9
      return {
        C: { y: -30 * k - arco(k, 4) }, H: { y: 63 * k, x: lado * 32 }, i: { y: -69 * k, x: lado * -24, r: 180 * k }, d: { y: -69 * k, x: lado * -18, r: -180 * k },
        A: { r: 70 * k }, I: { r: 8 + (listo ? 60 + 30 * sen(s, 1) : 0) }, D: { r: -8 - (listo ? 60 + 30 * sen(s, 1) : 0) },
        o: { y: listo && s > 1.6 && s < 2.6 ? -3 : 0, x: s > 2.6 && s < 3.4 ? 3 * sen(s, 1.4) : 0 }, boca: s < 1 ? 'neutral' : s < 3.8 ? 'preocupada' : 'feliz',
        par: (s > 1.3 && s < 1.4) || (s > 2.6 && s < 2.7) ? 1 : 0,
      }
    } },
  { id: 'ojos', n: 'Se le caen los ojos', t: 4.6, ya: 1, al: 1, fx: [[3.6, 'chispas']],
    p: (s) => {
      const rueda = s > .9 && s < 3.14 ? Math.sin((s - .9) * 2.805) : 0, sue = s > .7 && s < 3
      return {
        o: { x: 4.4 * rueda, y: s < 3.2 ? 8 * cae(tramo(s, .4, 1)) : 8 - 8 * boing(tramo(s, 3.2, 3.8)) }, H: { r: 15 * rueda, y: K(s, 3.05, 0, 3.15, 3, 3.3, -3, 3.6, 0) }, A: { r: -20 * rueda },
        I: { r: sue ? 80 + 25 * sen(s, 2) : s < 1 ? 8 : K(s, 3, 60, 3.2, 150, 3.5, 8) }, D: { r: sue ? -80 + 25 * sen(s, 1.7) : s < 1 ? -8 : K(s, 3, -60, 3.2, -150, 3.5, -8) }, boca: s > .4 && s < 3.3 ? 'alerta' : 'feliz',
      }
    } },
  { id: 'globo', n: 'Cabeza de globo', t: 5, ya: 1, fx: [...cada(2.9, 4, .2, 'humito'), [4.4, 'chispas']],
    p: (s) => {
      const u = tramo(s, 2.8, 4), loco = s > 2.8 && s < 4, f = s < 2.8 ? K(s, .2, 0, .7, .4, .9, .32, 1.5, 1) : 1 - u, v = s < 2.8 ? K(s, 1.3, 0, 2.1, 1) : 0, l = loco ? Math.sin(u * Math.PI) : 0
      const z = 1 + .42 * f - .15 * l
      return {
        H: { c: 1, sx: z, sy: z, y: -6 * f - 14 * l, x: 26 * Math.sin(u * TAU * 2) * (1 - u * .4) * l, r: 45 * Math.sin(u * TAU * 2 + .8) * (1 - u) * l },
        R: { y: s < 2.8 ? -18 * v + 1.5 * sen(s, 1) * v : -18 * (1 - cae(tramo(s, 2.8, 3.5))), r: 6 * v * sen(s, .5) }, cara: s > .2 && s < 1.6 ? 'fuerza' : loco ? 'susto' : null,
        i: { r: 20 * v * sen(s, 1.5) }, d: { r: -20 * v * sen(s, 1.5) }, I: { r: 8 + 30 * v + (loco ? 112 + 20 * sen(s, 5) : 0) }, D: { r: -8 - 30 * v - (loco ? 112 + 20 * sen(s, 5) : 0) }, boca: s > 4 ? 'feliz' : 'alerta',
      }
    } },
]
