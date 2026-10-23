/** Personajes de la mascota (docs/MASCOTA.md). Cada uno es un SVG propio y
 * estático (nunca lleva texto del usuario) con el mismo "esqueleto" de clases
 * `p-*`, que el motor mueve cuadro a cuadro: los pies quedan en (0, 0) y el
 * personaje ocupa de y = -80 a 0. Los colores salen de --m1/--m2/--m3, que el
 * motor apunta a la paleta del personaje (Mascota.css). */

export type PersonajeId = 'pulpo' | 'bit' | 'lupa' | 'miso' | 'gota'
type Punto = [number, number]

export interface Personaje {
  nombre: string
  especie: string
  /** patas: camina; saltos: avanza rebotando; tentaculos: el motor dibuja `.p-tentaculo` en cada cuadro. */
  andar: 'patas' | 'saltos' | 'tentaculos'
  elasticidad: number
  paleta: string
  ojoArriba: number
  boca: [number, number, number]
  bocaColor: string
  /** Separación y altura de las cejas (solo se ven en la cara maquiavélica del modo Claude). */
  cejas: [number, number]
  pivotes: Record<'cabeza' | 'orejaI' | 'orejaD' | 'cola' | 'brazoI' | 'brazoD', Punto>
  svg: string
}

/** Raíz y punta de cada tentáculo del pulpo (el motor los ondula). */
export const TENTACULOS: { raiz: Punto; punta: Punto }[] = [
  { raiz: [-12, -22], punta: [-21, -1] },
  { raiz: [-4, -21], punta: [-7, 0] },
  { raiz: [4, -21], punta: [7, 0] },
  { raiz: [12, -22], punta: [21, -1] },
]

const OJOS_GRANDES = (cx: number, cy: number, rx: number, ry: number, pupila: number, color: string) => `
  <ellipse cx="${-cx}" cy="${cy}" rx="${rx}" ry="${ry}" fill="var(--mascota-ojo)"/><ellipse cx="${cx}" cy="${cy}" rx="${rx}" ry="${ry}" fill="var(--mascota-ojo)"/>
  <g class="p-pupilas"><circle cx="${-cx}" cy="${cy}" r="${pupila}" fill="var(--mascota-pupila)"/><circle cx="${cx}" cy="${cy}" r="${pupila}" fill="var(--mascota-pupila)"/>
    <circle cx="${-cx + 1.1}" cy="${cy - 1.4}" r="1" fill="var(--mascota-ojo)"/><circle cx="${cx + 1.1}" cy="${cy - 1.4}" r="1" fill="var(--mascota-ojo)"/></g>
  <g class="p-parpados"><ellipse cx="${-cx}" cy="${cy}" rx="${rx + .4}" ry="${ry + .4}" fill="${color}"/><ellipse cx="${cx}" cy="${cy}" rx="${rx + .4}" ry="${ry + .4}" fill="${color}"/></g>`

export const PERSONAJES: Record<PersonajeId, Personaje> = {
  pulpo: {
    nombre: 'Pulpo', especie: 'pulpo', andar: 'tentaculos', elasticidad: 1.4, paleta: 'pulpo', ojoArriba: -45, boca: [0, -29, .9], bocaColor: 'var(--m2)', cejas: [7.5, -47],
    pivotes: { cabeza: [0, -26], orejaI: [0, -66], orejaD: [0, -66], cola: [0, 0], brazoI: [-16, -28], brazoD: [16, -28] },
    svg: `
      <g class="p-cola"></g><g class="p-pieI"></g><g class="p-pieD"></g>
      ${TENTACULOS.map(() => `<g class="p-tentaculo"><path fill="none" stroke="var(--m1)" stroke-width="6.5" stroke-linecap="round"/><path fill="none" stroke="var(--m3)" stroke-width="2.2" stroke-linecap="round" stroke-dasharray="0.1 3.4"/></g>`).join('')}
      <g class="p-cuerpo">
        <path class="p-brazoI" d="M-16,-28 C-25,-22 -27,-12 -20,-7" fill="none" stroke="var(--m1)" stroke-width="6" stroke-linecap="round"/>
        <path class="p-brazoD" d="M16,-28 C25,-22 27,-12 20,-7" fill="none" stroke="var(--m1)" stroke-width="6" stroke-linecap="round"/>
        <g class="p-cabeza">
          <g class="p-orejaI"></g><g class="p-orejaD"></g>
          <path d="M-19,-30 C-23,-53 -12,-67 0,-67 C12,-67 23,-53 19,-30 C15,-20 -15,-20 -19,-30 Z" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
          <ellipse cx="-8" cy="-58" rx="3.2" ry="5.5" fill="var(--m3)" opacity=".55" transform="rotate(-25 -8 -58)"/>
          <circle cx="8" cy="-60" r="1.9" fill="var(--m2)" opacity=".35"/><circle cx="13" cy="-51" r="2.4" fill="var(--m2)" opacity=".35"/><circle cx="-14" cy="-47" r="1.6" fill="var(--m2)" opacity=".35"/>
          ${OJOS_GRANDES(7.5, -38, 5.6, 6.6, 3.2, 'var(--m1)')}
          <circle cx="-14" cy="-31" r="2.6" fill="var(--mascota-mejilla)" opacity=".6"/><circle cx="14" cy="-31" r="2.6" fill="var(--mascota-mejilla)" opacity=".6"/>
          <path class="p-boca" fill="none" stroke-linecap="round" stroke-width="1.5"/>
        </g>
      </g>`,
  },
  bit: {
    nombre: 'Bit', especie: 'robot', andar: 'patas', elasticidad: .7, paleta: 'bit', ojoArriba: -54, boca: [0, -42, 1], bocaColor: 'var(--mascota-brillo)', cejas: [7, -56],
    pivotes: { cabeza: [0, -34], orejaI: [0, -62], orejaD: [0, -62], cola: [0, 0], brazoI: [-17, -28], brazoD: [17, -28] },
    svg: `
      <g class="p-cola"></g>
      <rect class="p-pieI" x="-13" y="-6" width="10" height="6" rx="2" fill="var(--m2)"/>
      <rect class="p-pieD" x="3" y="-6" width="10" height="6" rx="2" fill="var(--m2)"/>
      <g class="p-cuerpo">
        <rect x="-15" y="-33" width="30" height="27" rx="7" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
        <rect x="-8" y="-27" width="16" height="10" rx="2" fill="var(--m3)"/>
        <circle cx="-3.5" cy="-22" r="2" fill="var(--mascota-animo)"/><circle cx="3.5" cy="-22" r="2" fill="var(--mascota-brillo)" opacity=".6"/>
        <g class="p-brazoI"><path d="M-17,-28 L-17,-15" stroke="var(--m2)" stroke-width="4" stroke-linecap="round"/><circle cx="-17" cy="-13" r="3.2" fill="var(--m1)" stroke="var(--m2)"/></g>
        <g class="p-brazoD"><path d="M17,-28 L17,-15" stroke="var(--m2)" stroke-width="4" stroke-linecap="round"/><circle cx="17" cy="-13" r="3.2" fill="var(--m1)" stroke="var(--m2)"/></g>
        <g class="p-cabeza">
          <g class="p-orejaI"><path d="M0,-63 L0,-72" stroke="var(--m2)" stroke-width="2"/><circle cx="0" cy="-74" r="3.6" fill="var(--mascota-animo)"/></g>
          <g class="p-orejaD"></g>
          <rect x="-19" y="-63" width="38" height="30" rx="9" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
          <circle cx="-19" cy="-48" r="2.6" fill="var(--m2)"/><circle cx="19" cy="-48" r="2.6" fill="var(--m2)"/>
          <rect x="-14" y="-58" width="28" height="20" rx="5" fill="var(--m3)"/>
          <g class="p-pupilas"><rect x="-9.5" y="-54" width="5" height="7" rx="2" fill="var(--mascota-brillo)"/><rect x="4.5" y="-54" width="5" height="7" rx="2" fill="var(--mascota-brillo)"/></g>
          <g class="p-parpados"><rect x="-12" y="-55" width="10" height="10" fill="var(--m3)"/><rect x="2" y="-55" width="10" height="10" fill="var(--m3)"/></g>
          <path class="p-boca" fill="none" stroke-linecap="round" stroke-width="1.6"/>
        </g>
      </g>`,
  },
  lupa: {
    nombre: 'Lupa', especie: 'búho detective', andar: 'patas', elasticidad: 1, paleta: 'lupa', ojoArriba: -50.5, boca: [0, -31, .55], bocaColor: 'var(--m2)', cejas: [8, -53],
    pivotes: { cabeza: [0, -38], orejaI: [-14, -50], orejaD: [14, -50], cola: [0, -6], brazoI: [-18, -36], brazoD: [18, -36] },
    svg: `
      <path class="p-cola" d="M-7,-8 L0,3 L7,-8 Z" fill="var(--m2)"/>
      <ellipse class="p-pieI" cx="-7" cy="-2" rx="5.5" ry="2.6" fill="var(--mascota-pico)"/>
      <ellipse class="p-pieD" cx="7" cy="-2" rx="5.5" ry="2.6" fill="var(--mascota-pico)"/>
      <g class="p-cuerpo">
        <ellipse cx="0" cy="-26" rx="21" ry="25" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
        <ellipse cx="0" cy="-17" rx="13" ry="13" fill="var(--m3)"/>
        <path d="M-6,-22 l3,3 l3,-3 l3,3 l3,-3 M-6,-15 l3,3 l3,-3 l3,3 l3,-3" stroke="var(--m1)" stroke-width="1.2" fill="none"/>
        <path class="p-brazoI" d="M-18,-36 C-27,-28 -25,-14 -16,-9 C-19,-20 -17,-28 -18,-36 Z" fill="var(--m2)"/>
        <path class="p-brazoD" d="M18,-36 C27,-28 25,-14 16,-9 C19,-20 17,-28 18,-36 Z" fill="var(--m2)"/>
        <g class="p-cabeza">
          <path class="p-orejaI" d="M-18,-47 L-20,-63 L-8,-53 Z" fill="var(--m2)"/>
          <path class="p-orejaD" d="M18,-47 L20,-63 L8,-53 Z" fill="var(--m2)"/>
          <ellipse cx="0" cy="-44" rx="20" ry="15" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
          <circle cx="-8" cy="-44" r="8.6" fill="var(--m3)"/><circle cx="8" cy="-44" r="8.6" fill="var(--m3)"/>
          ${OJOS_GRANDES(8, -44, 6, 6, 3.4, 'var(--m1)')}
          <circle cx="8" cy="-44" r="7.6" fill="none" stroke="var(--color-accent-gold)" stroke-width="1.3"/>
          <path d="M15,-41 Q18,-30 13,-24" fill="none" stroke="var(--color-accent-gold)" stroke-width=".8"/>
          <path d="M-3,-38 L3,-38 L0,-33 Z" fill="var(--mascota-pico)"/>
          <path class="p-boca" fill="none" stroke-linecap="round" stroke-width="1.2"/>
        </g>
      </g>`,
  },
  miso: {
    nombre: 'Miso', especie: 'gato', andar: 'patas', elasticidad: 1.1, paleta: 'miso', ojoArriba: -52, boca: [0, -37, 1], bocaColor: 'var(--m2)', cejas: [7, -53.5],
    pivotes: { cabeza: [0, -32], orejaI: [-9, -55], orejaD: [9, -55], cola: [-12, -12], brazoI: [-11, -26], brazoD: [11, -26] },
    svg: `
      <path class="p-cola" d="M-12,-12 C-27,-14 -31,-30 -24,-41" stroke="var(--m2)" stroke-width="5" fill="none" stroke-linecap="round"/>
      <ellipse class="p-pieI" cx="-8" cy="-3" rx="7" ry="4" fill="var(--m2)"/>
      <ellipse class="p-pieD" cx="8" cy="-3" rx="7" ry="4" fill="var(--m2)"/>
      <g class="p-cuerpo">
        <ellipse cx="0" cy="-18" rx="17" ry="15" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
        <ellipse cx="0" cy="-15" rx="10" ry="9" fill="var(--m3)"/>
        <path class="p-brazoI" d="M-11,-26 L-11,-13" stroke="var(--m2)" stroke-width="5.5" stroke-linecap="round"/>
        <path class="p-brazoD" d="M11,-26 L11,-13" stroke="var(--m2)" stroke-width="5.5" stroke-linecap="round"/>
        <g class="p-cabeza">
          <path class="p-orejaI" d="M-17,-50 L-14,-67 L-3,-56 Z" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5" stroke-linejoin="round"/>
          <path class="p-orejaD" d="M17,-50 L14,-67 L3,-56 Z" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5" stroke-linejoin="round"/>
          <ellipse cx="0" cy="-45" rx="19" ry="16" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
          <path d="M-5,-60 l2,5 M0,-61 l0,5 M5,-60 l-2,5" stroke="var(--m2)" stroke-width="1.4" stroke-linecap="round"/>
          ${OJOS_GRANDES(7, -46, 4.6, 5.6, 2.8, 'var(--m1)')}
          <circle cx="-12" cy="-39" r="2.6" fill="var(--mascota-mejilla)" opacity=".6"/><circle cx="12" cy="-39" r="2.6" fill="var(--mascota-mejilla)" opacity=".6"/>
          <path d="M-1.5,-40.5 L1.5,-40.5 L0,-38.8 Z" fill="var(--mascota-mejilla)"/>
          <path d="M-10,-39 L-20,-41 M-10,-37.5 L-20,-36 M10,-39 L20,-41 M10,-37.5 L20,-36" stroke="var(--m2)" stroke-width=".7"/>
          <path class="p-boca" fill="none" stroke-linecap="round" stroke-width="1.4"/>
        </g>
      </g>`,
  },
  gota: {
    nombre: 'Gota', especie: 'slime', andar: 'saltos', elasticidad: 1.9, paleta: 'gota', ojoArriba: -30, boca: [0, -15, 1], bocaColor: 'var(--m2)', cejas: [8, -32],
    pivotes: { cabeza: [0, -20], orejaI: [0, -49], orejaD: [0, -49], cola: [0, 0], brazoI: [-21, -20], brazoD: [21, -20] },
    svg: `
      <g class="p-cola"></g><g class="p-pieI"></g><g class="p-pieD"></g>
      <g class="p-cuerpo">
        <path class="p-brazoI" d="M-21,-20 L-21,-12" stroke="var(--m2)" stroke-width="6" stroke-linecap="round"/>
        <path class="p-brazoD" d="M21,-20 L21,-12" stroke="var(--m2)" stroke-width="6" stroke-linecap="round"/>
        <path d="M0,-50 C11,-50 24,-31 24,-15 C24,-4 14,0 0,0 C-14,0 -24,-4 -24,-15 C-24,-31 -11,-50 0,-50 Z" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
        <ellipse cx="-11" cy="-33" rx="3.2" ry="6.5" fill="var(--m3)" opacity=".8" transform="rotate(28 -11 -33)"/>
        <g class="p-cabeza">
          <g class="p-orejaI"><path d="M0,-49 Q-1,-57 2,-61" stroke="var(--m2)" stroke-width="2" fill="none"/><path d="M2,-61 Q11,-66 13,-57 Q6,-55 2,-61 Z" fill="var(--mascota-hoja)"/></g>
          <g class="p-orejaD"></g>
          ${OJOS_GRANDES(8, -24, 5, 6, 3, 'var(--m1)')}
          <circle cx="-14" cy="-16" r="2.6" fill="var(--mascota-mejilla)" opacity=".55"/><circle cx="14" cy="-16" r="2.6" fill="var(--mascota-mejilla)" opacity=".55"/>
          <path class="p-boca" fill="none" stroke-linecap="round" stroke-width="1.5"/>
        </g>
      </g>`,
  },
}

export const PERSONAJE_POR_DEFECTO: PersonajeId = 'bit'
export const esPersonaje = (v: unknown): v is PersonajeId => typeof v === 'string' && v in PERSONAJES

export type Expresion = 'neutral' | 'feliz' | 'curiosa' | 'alerta' | 'preocupada' | 'dormida' | 'maquiavelica'

export function trazoBoca(e: Expresion, [x, y, k]: [number, number, number]): string {
  switch (e) {
    case 'feliz': return `M${x - 4.5 * k},${y - k} Q${x},${y + 5.5 * k} ${x + 4.5 * k},${y - k}`
    case 'alerta': return `M${x - 2.2 * k},${y + k} a${2.2 * k},${2.6 * k} 0 1,0 ${4.4 * k},0 a${2.2 * k},${2.6 * k} 0 1,0 ${-4.4 * k},0`
    case 'preocupada': return `M${x - 4 * k},${y + 2 * k} Q${x},${y - 2 * k} ${x + 4 * k},${y + 2 * k}`
    case 'curiosa': return `M${x - 3 * k},${y + 1.2 * k} Q${x + .5 * k},${y - .8 * k} ${x + 3.5 * k},${y + .2 * k}`
    case 'dormida': return `M${x - 2 * k},${y + k} L${x + 2 * k},${y + k}`
    case 'maquiavelica': return `M${x - 4 * k},${y + .3 * k} Q${x - .5 * k},${y + 2.6 * k} ${x + 4.5 * k},${y - 2 * k}`
    default: return `M${x - 3 * k},${y} Q${x},${y + 2.6 * k} ${x + 3 * k},${y}`
  }
}

/** Cejas en pico (cara maquiavélica): el motor las agrega a la cabeza del personaje. */
export function trazoCejas([dx, y]: [number, number]): string {
  return `M${-dx - 5},${y - 1.5} L${-dx + 4},${y + 1.5} M${dx + 5},${y - 1.5} L${dx - 4},${y + 1.5}`
}

/** Laptop del modo Claude, de espaldas a quien mira: la tapa tapa la parte baja del cuerpo. */
export const LAPTOP = `
  <ellipse cx="0" cy="-30" rx="17" ry="9" fill="var(--mascota-brillo)" opacity=".18"/>
  <rect x="-16" y="-20" width="32" height="19" rx="2.5" fill="#3a3f45" stroke="#1f2327" stroke-width="1.2"/>
  <text x="0" y="-8.5" text-anchor="middle" font-family="ui-monospace, monospace" font-size="7" font-weight="700" fill="var(--mascota-brillo)">&lt;/&gt;</text>
  <rect x="-19" y="-1.5" width="38" height="2.5" rx="1.2" fill="#2a2e33"/>`
