import type { CopilotStatus, OtrasMarcasDetalle, OtrasMarcasGrupo, OtrasMarcasModelo } from '../../types/api'

/** Los tres textos que se escriben; presente = escrito y todavía sin guardar. */
export type Textos = { nota?: string; peso?: string; medida?: string }

export const GRUPOS: { tipo: OtrasMarcasGrupo; nombre: string }[] = [
  { tipo: 'ALLI', nombre: 'Producto' },
  { tipo: 'MAN', nombre: 'Manual' },
  { tipo: 'ESPEC', nombre: 'Especificaciones' },
]

/** `v` de un manual importado como PDF: no tiene miniatura. */
export const PDF = 'pdf'

export const CLASE_FOTOS = 'grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] gap-2.5'

/** "P2026-88" -> lo que piden las direcciones de fotos. */
export const capturaDe = (packingId: string) => {
  const corte = packingId.lastIndexOf('-')
  return { modo: 'packing' as const, prefijo: packingId.slice(0, corte), numero: Number(packingId.slice(corte + 1)) }
}

export const escogidas = (d: OtrasMarcasDetalle, tipo: OtrasMarcasGrupo) => d.grupos[tipo].filter((f) => f.escogida)

export const vacio = (t: Textos) => Object.keys(t).length === 0

/** La misma regla del servidor, que es quien decide al enviar; acá solo para avisar al instante. */
export function loQueFalta(nota: string, d: OtrasMarcasDetalle): string[] {
  const faltan: string[] = []
  if (!nota.trim() && escogidas(d, 'ESPEC').length === 0) faltan.push('nota o foto de especificaciones')
  if (escogidas(d, 'ALLI').length === 0) faltan.push('foto de producto')
  return faltan
}

/** El guardado de la nota y las fotos: el envío de varios espera a que termine. */
export const CLAVE_GUARDAR = ['otras-marcas', 'guardar']

export const claveBorrador = (packingId: string, modelo: string) => `otras-marcas:${packingId}:${modelo}`

/** Qué está pasando con un modelo ya enviado. */
export function textoEnIa(m: OtrasMarcasModelo, ia: string, s: CopilotStatus | undefined): string {
  if (m.en_cola) {
    if (s && !s.coordinador_corriendo) return `En cola, en pausa. ${s.ultimo_error ?? ''} Reanúdala arriba, en el cuadro de ${ia}.`
    if (s?.reservado_para_codigo) return `En cola: ${ia} espera tu respuesta en ${s.reservado_para_codigo}`
    return s?.modelo_activo ? `En cola: ${ia} va en ${s.modelo_activo}` : 'En cola'
  }
  const suyo = s?.batch_id_activo === m.batch_id && s?.modelo_activo === m.modelo.replaceAll('∕', '/')
  if (!suyo || !s?.paso) return `${ia} está separando los datos…`
  return s.paso_segundos == null ? s.paso : `${s.paso} · ${s.paso_segundos} s`
}

// Lo escrito que todavía no llegó al servidor sobrevive a una recarga o a un corte.
export function leerBorrador(clave: string): Textos {
  try {
    return JSON.parse(localStorage.getItem(clave) ?? '{}') as Textos
  } catch {
    return {}
  }
}

export function guardarBorrador(clave: string, t: Textos) {
  try {
    if (vacio(t)) localStorage.removeItem(clave)
    else localStorage.setItem(clave, JSON.stringify(t))
  } catch {
    // Sin espacio o navegación privada: queda el guardado en el servidor.
  }
}
