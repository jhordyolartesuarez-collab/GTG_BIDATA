import { useMediaQuery } from './useMediaQuery'

/** Debajo de este ancho se prefiere una lista de tarjetas a una tabla ancha
 * -- el valor por defecto de `breakpointPx`, para no cambiar a ningún
 * llamador existente. */
const BREAKPOINT_PX = 768

export function usePantallaAngosta(breakpointPx: number = BREAKPOINT_PX): boolean {
  // fallback: true -- sin matchMedia se asume que SÍ cumple "min-width"
  // (pantalla ancha), para que la negación de abajo (angosta) dé `false`.
  return !useMediaQuery(`(min-width: ${breakpointPx}px)`, true)
}
