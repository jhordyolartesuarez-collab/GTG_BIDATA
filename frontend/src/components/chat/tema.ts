// Cómo se ve un chat (docs/CHATS.md). El servidor guarda solo estos nombres, por persona y por chat.
import type { CSSProperties } from 'react'
import { urlFoto, type AjustesChat, type ColorChat, type FondoChat, type LetraChat } from '../../api/misAvisos'
import { ROLES_ALMACEN, ROLES_CHAT_PACKING, ROLES_PRODUCTOS } from '../../features/auth/rutas'

export type TipoChat = 'packing' | 'solicitud'

export const COLORES: Record<ColorChat, { nombre: string; valor: string }> = {
  tinta: { nombre: 'Tinta', valor: '#1c3c5e' },
  verde: { nombre: 'Verde', valor: '#1f8f55' },
  azul: { nombre: 'Azul', valor: '#0a84c9' },
  morado: { nombre: 'Morado', valor: '#7a4bb0' },
  rosa: { nombre: 'Rosa', valor: '#d6336c' },
  naranja: { nombre: 'Naranja', valor: '#d4551c' },
  dorado: { nombre: 'Dorado', valor: '#a3812f' },
  turquesa: { nombre: 'Turquesa', valor: '#0b8f8f' },
}
export const FONDOS: Record<Exclude<FondoChat, 'foto'>, string> = { dibujos: 'Dibujos', cuadros: 'Cuadros', puntos: 'Puntos', liso: 'Liso' }
export const LETRAS: Record<LetraChat, { nombre: string; tam: string }> = {
  chica: { nombre: 'Chica', tam: '13px' },
  normal: { nombre: 'Normal', tam: '15px' },
  grande: { nombre: 'Grande', tam: '18px' },
}

/** Sin personalizar: los packings en tinta y las solicitudes en dorado, para distinguirlos de un vistazo. */
export const colorDe = (tipo: TipoChat, color: AjustesChat['color']) =>
  COLORES[color ?? (tipo === 'packing' ? 'tinta' : 'dorado')].valor

/** Lo que la persona eligió para este chat, o lo de siempre. */
export const estiloDelChat = (tipo: TipoChat, a: AjustesChat | undefined) => ({
  fondo: a?.fondo === 'foto' && !a.foto_fondo ? 'dibujos' : a?.fondo ?? 'dibujos',
  variables: {
    '--c': colorDe(tipo, a?.color), '--letra': LETRAS[a?.letra ?? 'normal'].tam,
    ...(a?.foto_fondo && { '--foto-fondo': `url("${urlFoto(a.foto_fondo)}")` }),
  } as CSSProperties,
})

export const conversaEnPackings = (rol: string | undefined) => ROLES_CHAT_PACKING.includes(rol ?? '')

export const veProductos = (rol: string | undefined) => ROLES_PRODUCTOS.includes(rol ?? '')

export const veAlmacen = (rol: string | undefined) => ROLES_ALMACEN.includes(rol ?? '')

export const ICONO: Record<TipoChat, string> = { packing: '📦', solicitud: '🔧' }

const DE_PERSONAS = ['#b5481f', '#7a4bb0', '#0b7f86', '#b3306f', '#1f7a3d', '#2a62b5', '#8a6a1c', '#a32f3f']

/** El mismo color siempre para la misma persona, en todos los chats. */
export function colorDePersona(usuario: string): string {
  let n = 0
  for (const letra of usuario) n = (n * 31 + letra.charCodeAt(0)) % 9973
  return DE_PERSONAS[n % DE_PERSONAS.length]
}

const dias = (d: Date) => Math.round(
  (new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86_400_000)

/** «Hoy», «Ayer», «lunes» o la fecha: el separador de días de la conversación. */
export function diaTexto(iso: string): string {
  const d = new Date(iso)
  const hace = dias(d)
  if (hace === 0) return 'Hoy'
  if (hace === 1) return 'Ayer'
  if (hace > 1 && hace < 7) return d.toLocaleDateString('es', { weekday: 'long' })
  return d.toLocaleDateString('es', { day: 'numeric', month: 'long', year: 'numeric' })
}

export const horaTexto = (iso: string) => new Date(iso).toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' })

/** En la lista: la hora si es de hoy; si no, el día. */
export function cuandoTexto(iso: string): string {
  const d = new Date(iso)
  const hace = dias(d)
  if (hace === 0) return horaTexto(iso)
  if (hace === 1) return 'ayer'
  if (hace > 1 && hace < 7) return d.toLocaleDateString('es', { weekday: 'short' })
  return d.toLocaleDateString('es', { day: '2-digit', month: '2-digit', year: '2-digit' })
}
