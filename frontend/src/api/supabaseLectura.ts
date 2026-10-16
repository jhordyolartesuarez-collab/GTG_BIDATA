// Modo solo lectura con la PC apagada (etapa 1 de docs/PLAN_BUZON_SUPABASE.md): la app lee la copia de
// productos directo de Supabase. Solo existe en el build de Netlify (VITE_SUPABASE_URL/_ANON_KEY); en el build
// de la PC quedan vacías y este modo no aparece. Sin supabase-js: son dos llamadas HTTP.
const URL_SUPABASE = (import.meta.env.VITE_SUPABASE_URL ?? '').replace(/\/$/, '')
const CLAVE_PUBLICA = import.meta.env.VITE_SUPABASE_ANON_KEY ?? ''

export const lecturaDisponible = Boolean(URL_SUPABASE && CLAVE_PUBLICA)

/** Debe coincidir con `correo()` de backend/app/services/supabase_lectura.py. */
export function correoLectura(usuario: string): string {
  return `${usuario.trim().toLowerCase()}@gtg-bidata.invalid`
}

export type Producto = Record<string, string | null>

export class LecturaError extends Error {
  readonly sesionVencida: boolean
  constructor(mensaje: string, sesionVencida = false) {
    super(mensaje)
    this.sesionVencida = sesionVencida
  }
}

export async function iniciarSesionLectura(usuario: string, contrasena: string): Promise<string> {
  const r = await fetch(`${URL_SUPABASE}/auth/v1/token?grant_type=password`, {
    method: 'POST',
    headers: { apikey: CLAVE_PUBLICA, 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: correoLectura(usuario), password: contrasena }),
  }).catch(() => null)
  if (!r) throw new LecturaError('Sin conexión a Internet.')
  if (r.status === 400)
    throw new LecturaError(
      'Usuario o contraseña incorrectos. Si nunca entraste con la PC encendida desde este cambio, hazlo una vez primero.',
    )
  if (!r.ok) throw new LecturaError(`No se pudo iniciar sesión (error ${r.status}).`)
  return ((await r.json()) as { access_token: string }).access_token
}

/** Busca por modelo, SKU o descripción (contiene, sin distinguir mayúsculas). */
export async function buscarProductos(token: string, texto: string): Promise<Producto[]> {
  // Comas, paréntesis y comodines romperían el filtro `or=` de PostgREST.
  const t = texto.trim().replace(/[,()*%\\]/g, ' ')
  const url = new URL(`${URL_SUPABASE}/rest/v1/productos`)
  url.searchParams.set('select', '*')
  url.searchParams.set('order', 'modelo')
  url.searchParams.set('limit', '50')
  if (t) url.searchParams.set('or', `(modelo.ilike.*${t}*,sku.ilike.*${t}*,descripcion_corta.ilike.*${t}*)`)
  const r = await fetch(url, { headers: { apikey: CLAVE_PUBLICA, Authorization: `Bearer ${token}` } }).catch(
    () => null,
  )
  if (!r) throw new LecturaError('Sin conexión a Internet.')
  if (r.status === 401) throw new LecturaError('La sesión venció. Vuelve a entrar.', true)
  if (!r.ok) throw new LecturaError(`No se pudo buscar (error ${r.status}).`)
  return (await r.json()) as Producto[]
}

// Buzón (etapa 2): el veredicto de calidad queda en Supabase y la PC lo aplica al encender
// (backend/app/services/supabase_buzon.py). Quién lo envía sale del token, nunca de aquí.
export interface Veredicto {
  prefijo: string
  numero: number
  modelo: string
  veredicto: 'CONFORME' | 'OBSERVACION'
  chips: string[]
  texto: string
}

export interface Envio {
  id: number
  payload: Veredicto
  estado: 'PENDIENTE' | 'APLICADO' | 'RECHAZADO'
  motivo: string | null
  creado_at: string
}

const cabeceras = (token: string) => ({
  apikey: CLAVE_PUBLICA, Authorization: `Bearer ${token}`, 'Content-Type': 'application/json',
})

/** `clienteId` se repite al reintentar el MISMO envío: la tabla lo rechaza dos veces (409) y no se duplica. */
export async function enviarVeredicto(token: string, v: Veredicto, clienteId: string): Promise<void> {
  const r = await fetch(`${URL_SUPABASE}/rest/v1/buzon`, {
    method: 'POST',
    headers: { ...cabeceras(token), Prefer: 'return=minimal' },
    body: JSON.stringify({ tipo: 'VEREDICTO', payload: v, cliente_id: clienteId }),
  }).catch(() => null)
  if (!r) throw new LecturaError('Sin conexión a Internet. Tu revisión sigue aquí; vuelve a enviarla.')
  if (r.status === 401) throw new LecturaError('La sesión venció. Vuelve a entrar.', true)
  if (r.status === 409) return // ya había llegado
  if (!r.ok) throw new LecturaError(`No se pudo enviar (error ${r.status}).`)
}

export async function misEnvios(token: string): Promise<Envio[]> {
  const url = new URL(`${URL_SUPABASE}/rest/v1/buzon`)
  url.searchParams.set('select', 'id,payload,estado,motivo,creado_at')
  url.searchParams.set('order', 'id.desc')
  url.searchParams.set('limit', '30')
  const r = await fetch(url, { headers: cabeceras(token) }).catch(() => null)
  if (!r) throw new LecturaError('Sin conexión a Internet.')
  if (r.status === 401) throw new LecturaError('La sesión venció. Vuelve a entrar.', true)
  if (!r.ok) throw new LecturaError(`No se pudieron leer tus envíos (error ${r.status}).`)
  return (await r.json()) as Envio[]
}
