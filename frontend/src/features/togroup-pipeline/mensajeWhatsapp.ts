import type { DescripcionSolicitud } from '../../api/togroupPipeline'

const CABECERA = 'Buen día, @Jhon Rodriguez ASISTENTE DE IMPORTACIONES , cambiar la descripción'

/** Formato exacto pedido por el usuario (2026-09-29): 1 SKU en una línea,
 * varios con "de los siguientes SKU:" y una línea por SKU. */
export function mensajeWhatsapp(solicitudes: Pick<DescripcionSolicitud, 'sku' | 'modelo' | 'descripcion_nueva'>[]) {
  const linea = (s: (typeof solicitudes)[number]) => `SKU ${s.sku ?? s.modelo} a "${s.descripcion_nueva}"`
  if (solicitudes.length === 1) return `${CABECERA} del ${linea(solicitudes[0])}`
  return [`${CABECERA} de los siguientes SKU:`, ...solicitudes.map(linea)].join('\n')
}
