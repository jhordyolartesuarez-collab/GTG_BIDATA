// Día, semana, mes o año con flechas para ir hacia atrás (Control Packing UL, 2026-12-19). Fechas «AAAA-MM-DD».
import { MESES, fechaCorta } from '../operaciones/comun'

export type Periodo = 'dia' | 'semana' | 'mes' | 'anio'
export const PERIODOS: [Periodo, string][] = [['dia', 'Hoy'], ['semana', 'Semana'], ['mes', 'Mes'], ['anio', 'Año']]

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** `atras`: 0 es el actual, 1 el anterior… La semana empieza el lunes. */
export function rango(periodo: Periodo, atras: number, hoy: Date): { desde: string; hasta: string; texto: string } {
  const [a, m, d] = [hoy.getFullYear(), hoy.getMonth(), hoy.getDate()]
  if (periodo === 'anio') return { desde: `${a - atras}-01-01`, hasta: `${a - atras}-12-31`, texto: String(a - atras) }
  if (periodo === 'mes') {
    const desde = new Date(a, m - atras, 1)
    return { desde: iso(desde), hasta: iso(new Date(a, m - atras + 1, 0)), texto: `${MESES[desde.getMonth()]} ${desde.getFullYear()}` }
  }
  if (periodo === 'semana') {
    const lunes = d - ((hoy.getDay() + 6) % 7) - atras * 7
    const [desde, hasta] = [iso(new Date(a, m, lunes)), iso(new Date(a, m, lunes + 6))]
    return { desde, hasta, texto: `${fechaCorta(desde)} – ${fechaCorta(hasta)}` }
  }
  const dia = iso(new Date(a, m, d - atras))
  return { desde: dia, hasta: dia, texto: fechaCorta(dia) }
}
