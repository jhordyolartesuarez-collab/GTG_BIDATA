// Con la PC apagada (docs/PLAN_BUZON_SUPABASE.md): la app lee la copia de productos directo de Supabase, y la de
// Operaciones por `operacionesSinPc.ts`. Solo existe en el build de Cloudflare (VITE_SUPABASE_URL/_ANON_KEY); en el build
// de la PC quedan vacías y este modo no aparece. Sin supabase-js: son llamadas HTTP.
import { ApiClientError } from './client'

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

// La sesión dura 1 h y se renueva sola: una descarga de madrugada dura más. Vive en la pestaña (sessionStorage), así
// recargar no obliga a escribir la contraseña con las manos ocupadas; al cerrarla se pierde.
interface Sesion { token: string; renovar: string; vence: number }
const CLAVE_SESION = 'gtg-sin-pc'
let sesion: Sesion | null = null
let renovando: Promise<string> | null = null
let alPerder: (() => void) | null = null
/** Avisa cuando la sesión ya no se puede renovar (le quitaron el acceso o pasó demasiado tiempo). */
export const alPerderSesion = (f: (() => void) | null) => { alPerder = f }

function recordar(r: { access_token: string; refresh_token?: string; expires_in?: number }): string {
  sesion = { token: r.access_token, renovar: r.refresh_token ?? '', vence: Date.now() + (r.expires_in ?? 3600) * 1000 }
  try { sessionStorage.setItem(CLAVE_SESION, JSON.stringify(sesion)) } catch { /* solo no se recuerda */ }
  return sesion.token
}

function olvidar() {
  sesion = null
  try { sessionStorage.removeItem(CLAVE_SESION) } catch { /* nada que borrar */ }
  alPerder?.()
}

/** Un token que sirve. Una sola renovación a la vez: cada token de renovación vale una vez. */
export async function tokenVigente(): Promise<string> {
  const s = sesion
  if (!s) throw new ApiClientError(401, 'SESION_VENCIDA', 'La sesión venció. Vuelve a entrar.')
  if (Date.now() < s.vence - 60_000) return s.token
  renovando ??= (async () => {
    const r = await fetch(`${URL_SUPABASE}/auth/v1/token?grant_type=refresh_token`, {
      method: 'POST',
      headers: { apikey: CLAVE_PUBLICA, 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: s.renovar }),
    }).catch(() => null)
    if (!r || r.status >= 500 || r.status === 429) throw new ApiClientError(0, 'SIN_INTERNET', 'Sin conexión a Internet.')
    if (!r.ok) {
      olvidar()
      throw new ApiClientError(401, 'SESION_VENCIDA', 'La sesión venció. Vuelve a entrar.')
    }
    return recordar((await r.json()) as { access_token: string })
  })().finally(() => { renovando = null })
  return renovando
}

/** La sesión de esta pestaña antes de recargar, si todavía vale. */
export async function retomarSesion(): Promise<string | null> {
  try {
    sesion ??= JSON.parse(sessionStorage.getItem(CLAVE_SESION) ?? 'null') as Sesion | null
    return sesion && await tokenVigente()
  } catch {
    return null
  }
}

/** Lee una tabla o, con `cuerpo`, agrega una fila y devuelve cómo quedó. */
export async function rest<T>(tabla: string, consulta: Record<string, string>, cuerpo?: unknown): Promise<T> {
  const url = new URL(`${URL_SUPABASE}/rest/v1/${tabla}`)
  for (const [k, v] of Object.entries(consulta)) url.searchParams.set(k, v)
  const headers = cabeceras(await tokenVigente())
  const r = await pedir(url.toString(), cuerpo === undefined ? { headers }
    : { method: 'POST', headers: { ...headers, Prefer: 'return=representation' }, body: JSON.stringify(cuerpo) },
  cuerpo === undefined ? 'leer la copia de internet' : 'guardar en internet')
  return (await r.json()) as T
}

/** ¿Esta persona entra a Operaciones? La lista la mantiene la PC (`operaciones_sin_pc.lectores`). */
export async function esOperaciones(): Promise<boolean> {
  try {
    return (await rest<unknown[]>('lectores_operaciones', { select: 'usuario' })).length > 0
  } catch (e) {
    if (e instanceof ApiClientError && e.status === 0) throw new LecturaError('Sin conexión a Internet.')
    return false // todavía sin la copia de Operaciones: el resto del modo sin PC sigue igual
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
  return recordar((await r.json()) as { access_token: string })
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

const cabeceras = (token: string) => ({
  apikey: CLAVE_PUBLICA, Authorization: `Bearer ${token}`, 'Content-Type': 'application/json',
})

async function pedir(url: string, init: RequestInit, que: string): Promise<Response> {
  const r = await fetch(url, init).catch(() => null)
  if (!r) throw new ApiClientError(0, 'SIN_INTERNET', 'Sin conexión a Internet.')
  if (r.status === 401) throw new ApiClientError(401, 'SESION_VENCIDA', 'La sesión venció. Vuelve a entrar.')
  if (!r.ok) throw new ApiClientError(r.status, `HTTP_${r.status}`, `No se pudo ${que} (error ${r.status}).`)
  return r
}
