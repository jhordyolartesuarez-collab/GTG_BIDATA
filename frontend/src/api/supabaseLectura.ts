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
