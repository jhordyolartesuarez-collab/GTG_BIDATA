import type { BadgeTone } from '../../components/common/StatusBadge'
import type { Alerta, EstadoDescarga, PackingOperaciones, Puntualidad } from '../../api/operaciones'

export const ESTADO: Record<EstadoDescarga, { label: string; tone: BadgeTone }> = {
  PENDIENTE: { label: 'Por descargar', tone: 'warning' },
  EN_CURSO: { label: 'En curso', tone: 'info' },
  DESCARGADO: { label: 'Descargado', tone: 'success' },
  // Ya pasó la fecha prevista o Calidad ya lo fotografió, y operaciones no lo registró.
  SIN_REGISTRO: { label: 'Sin registro', tone: 'neutral' },
}

export const PUNTUALIDAD: Record<Puntualidad, { label: string; tone: BadgeTone }> = {
  ANTES: { label: 'Antes', tone: 'info' },
  A_TIEMPO: { label: 'A tiempo', tone: 'success' },
  TARDE: { label: 'Fuera de fecha', tone: 'danger' },
}

/** Nombre corto de cada revisión de calidad de datos. */
export const ALERTA: Record<string, string> = {
  FECHA_ATRASADA: 'Fecha de descarga sin actualizar en importaciones',
  CAJAS_NO_CUADRAN: 'Cajas que no cuadran (hoja del año / GNRL)',
  KILOS_NO_CUADRAN: 'Kilos que no cuadran (hoja del año / GNRL)',
  KILOS_IMPOSIBLES: 'Kilos que no entran en los contenedores',
  CAJAS_DECIMALES: 'Cajas con decimales',
  SIN_GNRL: 'Sin líneas en GNRL',
  CONTEO_DIFERENTE: 'Lo contado no es lo de importaciones',
  SIN_PESO: 'Líneas sin cajas o sin peso',
  ALMACEN_NUMERICO: 'Almacén escrito como número',
  FECHA_TEXTO: 'Fechas escritas como texto',
}

export const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic']

/** «2026-11-02» -> «02 nov». */
export function fechaCorta(iso: string | null | undefined): string {
  if (!iso || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return iso ?? '—'
  return `${iso.slice(8, 10)} ${MESES[Number(iso.slice(5, 7)) - 1]}`
}

export const numero = (n: number | null | undefined, decimales = 0) =>
  n == null ? '—' : n.toLocaleString('es', { minimumFractionDigits: decimales, maximumFractionDigits: decimales })

export const toneladas = (p: PackingOperaciones) => ((p.importaciones?.kilos ?? p.gnrl?.kilos ?? 0) / 1000)
export const cajasDe = (p: PackingOperaciones) => p.registro?.cajas_contadas ?? p.importaciones?.cajas ?? p.gnrl?.cajas ?? 0

/** El mes al que pertenece un packing: el de su descarga o, si falta, el programado o la llegada. «2026-11». */
export const mesDe = (p: PackingOperaciones) =>
  (p.fecha_descarga ?? p.fecha_programada ?? p.importaciones?.llegada_callao ?? '').slice(0, 7)

export const errores = (alertas: Alerta[]) => alertas.filter((a) => a.nivel === 'error')

/** «P2026-108» -> «108». */
export const corto = (packingId: string) => packingId.replace(/^P\d{4}-/, '')

/** De dónde sale la fecha de un packing sin registrar. */
export function origenFecha(p: PackingOperaciones): string {
  if (p.fecha_calidad && p.fecha_calidad === p.fecha_descarga) return 'Calidad ya lo fotografió'
  const prevista = p.programada_de_importaciones ? 'según importaciones' : 'según lo programado'
  return p.fecha_calidad ? `${prevista} · fotos de Calidad: ${fechaCorta(p.fecha_calidad)}` : prevista
}

/** Margen hasta el vencimiento de la sobre estadía, como lo dice una persona. */
export function margen(dias: number | null): { texto: string; tone: BadgeTone } | null {
  if (dias == null) return null
  if (dias < 0) return { texto: `Venció hace ${-dias} día${dias === -1 ? '' : 's'}`, tone: 'danger' }
  if (dias === 0) return { texto: 'Vence hoy', tone: 'danger' }
  return { texto: `${dias} día${dias === 1 ? '' : 's'} de margen`, tone: dias <= 2 ? 'danger' : dias <= 5 ? 'warning' : 'success' }
}
