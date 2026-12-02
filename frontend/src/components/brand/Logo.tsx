/** Isotipo original de GTG.BIDATA (fase de identidad "Racionalismo cartesiano
 * contemporáneo", 2026-08-06, ver docs/GTG_BIDATA_VISUAL_SYSTEM.md).
 *
 * Construcción: un círculo abierto trazado a compás (arco mayor) que se lee
 * como "G" -- el travesaño dorado que cierra la abertura hacia el centro es
 * el crossbar clásico de la letra G, y a la vez representa un eje/radio de
 * construcción geométrica. Dos ejes cartesianos muy tenues cruzan detrás del
 * círculo (retícula/método). Un punto dorado en el origen cierra la lectura
 * "construcción geométrica" sin volverse un objeto religioso ni un retrato
 * histórico -- ninguna referencia literal a Descartes ni a un escudo.
 *
 * Recurso único reutilizado por Login/AppShell (header, sidebar, drawer
 * móvil) -- nunca copiado. `public/favicon.svg` y los iconos PWA
 * (scripts/generate_pwa_icons.py) replican la misma geometría para contextos
 * que no pueden usar React/CSS variables. */
export function Logo({ size = 32, className = '' }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      role="img"
      aria-label="GTG.BIDATA"
      className={className}
    >
      <line x1="32" y1="6" x2="32" y2="58" stroke="var(--grid-line)" strokeWidth="1" />
      <line x1="6" y1="32" x2="58" y2="32" stroke="var(--grid-line)" strokeWidth="1" />
      <path
        d="M 50.02 19.38 A 22 22 0 1 0 50.02 44.62"
        stroke="var(--color-info)"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
      <line
        x1="50.02"
        y1="32"
        x2="33.5"
        y2="32"
        stroke="var(--color-accent-gold)"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
      <circle cx="32" cy="32" r="2.75" fill="var(--color-accent-gold)" />
    </svg>
  )
}
