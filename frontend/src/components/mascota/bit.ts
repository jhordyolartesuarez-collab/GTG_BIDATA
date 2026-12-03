/** Dibujo de Bit, la mascota (docs/MASCOTA.md): SVG propio y estático (nunca lleva texto del usuario). Los pies quedan en
 * (0, 0) y ocupa de y = -80 a 0. El motor mueve las clases `p-*` cuadro a cuadro. */
export const BIT_SVG = `
  <rect class="p-pieI" x="-13" y="-6" width="10" height="6" rx="2" fill="var(--m2)"/>
  <rect class="p-pieD" x="3" y="-6" width="10" height="6" rx="2" fill="var(--m2)"/>
  <g class="p-cuerpo">
    <rect x="-15" y="-33" width="30" height="27" rx="7" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
    <rect x="-8" y="-27" width="16" height="10" rx="2" fill="var(--m3)"/>
    <circle cx="-3.5" cy="-22" r="2" fill="var(--mascota-animo)"/><circle cx="3.5" cy="-22" r="2" fill="var(--mascota-brillo)" opacity=".6"/>
    <g class="p-brazoI"><path d="M-17,-28 L-17,-15" stroke="var(--m2)" stroke-width="4" stroke-linecap="round"/><circle cx="-17" cy="-13" r="3.2" fill="var(--m1)" stroke="var(--m2)"/></g>
    <g class="p-brazoD"><path d="M17,-28 L17,-15" stroke="var(--m2)" stroke-width="4" stroke-linecap="round"/><circle cx="17" cy="-13" r="3.2" fill="var(--m1)" stroke="var(--m2)"/></g>
    <g class="p-cabeza">
      <g class="p-antena"><path d="M0,-63 L0,-72" stroke="var(--m2)" stroke-width="2"/><circle cx="0" cy="-74" r="3.6" fill="var(--mascota-animo)"/></g>
      <rect x="-19" y="-63" width="38" height="30" rx="9" fill="var(--m1)" stroke="var(--m2)" stroke-width="1.5"/>
      <circle cx="-19" cy="-48" r="2.6" fill="var(--m2)"/><circle cx="19" cy="-48" r="2.6" fill="var(--m2)"/>
      <rect x="-14" y="-58" width="28" height="20" rx="5" fill="var(--m3)"/>
      <g class="p-pupilas"><rect x="-9.5" y="-54" width="5" height="7" rx="2" fill="var(--mascota-brillo)"/><rect x="4.5" y="-54" width="5" height="7" rx="2" fill="var(--mascota-brillo)"/></g>
      <g class="p-parpados"><rect x="-12" y="-55" width="10" height="10" fill="var(--m3)"/><rect x="2" y="-55" width="10" height="10" fill="var(--m3)"/></g>
      <path class="p-boca" fill="none" stroke-linecap="round" stroke-width="1.6"/>
    </g>
  </g>`

/** Altura desde la que bajan los párpados. */
export const OJO_ARRIBA = -54

export type Expresion = 'neutral' | 'feliz' | 'curiosa' | 'alerta' | 'preocupada'

export const BOCAS: Record<Expresion | 'plana', string> = {
  neutral: 'M-3,-42 Q0,-39.4 3,-42',
  feliz: 'M-4.5,-43 Q0,-36.5 4.5,-43',
  curiosa: 'M-3,-40.8 Q0.5,-42.8 3.5,-41.8',
  alerta: 'M-2.2,-41 a2.2,2.6 0 1,0 4.4,0 a2.2,2.6 0 1,0 -4.4,0',
  preocupada: 'M-4,-40 Q0,-44 4,-40',
  plana: 'M-2,-41 L2,-41',
}
