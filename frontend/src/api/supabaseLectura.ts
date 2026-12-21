// Modo solo lectura con la PC apagada (etapa 1 de docs/PLAN_BUZON_SUPABASE.md): la app lee la copia de
// productos directo de Supabase. Solo existe en el build de Netlify (VITE_SUPABASE_URL/_ANON_KEY); en el build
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
interface Sesion { usuario: string; token: string; renovar: string; vence: number }
const CLAVE_SESION = 'gtg-sin-pc'
let sesion: Sesion | null = null
let renovando: Promise<string> | null = null
let alPerder: (() => void) | null = null
/** Avisa cuando la sesión ya no se puede renovar (le quitaron el acceso o pasó demasiado tiempo). */
export const alPerderSesion = (f: (() => void) | null) => { alPerder = f }

function recordar(usuario: string, r: { access_token: string; refresh_token?: string; expires_in?: number }): string {
  sesion = { usuario, token: r.access_token, renovar: r.refresh_token ?? '', vence: Date.now() + (r.expires_in ?? 3600) * 1000 }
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
    return recordar(s.usuario, (await r.json()) as { access_token: string })
  })().finally(() => { renovando = null })
  return renovando
}

/** La sesión de esta pestaña antes de recargar, si todavía vale. */
export async function retomarSesion(): Promise<{ usuario: string; token: string } | null> {
  try {
    sesion ??= JSON.parse(sessionStorage.getItem(CLAVE_SESION) ?? 'null') as Sesion | null
    return sesion && { usuario: sesion.usuario, token: await tokenVigente() }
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
  return recordar(usuario, (await r.json()) as { access_token: string })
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
  tipo: 'VEREDICTO' | 'FOTO'
  /** En una FOTO solo vienen prefijo, numero y modelo (más el tipo de foto). */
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

// Etapa 3: fotos con la PC apagada. La lista de modelos es la copia que deja la PC (`packing_modelos`); cada foto
// sube al bucket privado `fotos-transito` y deja una fila FOTO en el buzón con su sha256. La PC la verifica, la
// guarda en la carpeta compartida y recién entonces la borra de internet. Los errores salen como ApiClientError
// para que la cola de siempre (useSubidaEvidencia) reintente sola lo que es de red.
export interface ModeloPacking {
  prefijo: string
  numero: number
  modelo: string
  es_new: boolean
  sku: string | null
  descripcion: string | null
}

async function pedir(url: string, init: RequestInit, que: string): Promise<Response> {
  const r = await fetch(url, init).catch(() => null)
  if (!r) throw new ApiClientError(0, 'SIN_INTERNET', 'Sin conexión a Internet.')
  if (r.status === 401) throw new ApiClientError(401, 'SESION_VENCIDA', 'La sesión venció. Vuelve a entrar.')
  if (!r.ok && r.status !== 409) throw new ApiClientError(r.status, `HTTP_${r.status}`, `No se pudo ${que} (error ${r.status}).`)
  return r
}

export async function modelosPackings(token: string): Promise<ModeloPacking[]> {
  const url = new URL(`${URL_SUPABASE}/rest/v1/packing_modelos`)
  url.searchParams.set('select', 'prefijo,numero,modelo,es_new,sku,descripcion')
  url.searchParams.set('order', 'numero.desc,orden')
  const r = await pedir(url.toString(), { headers: cabeceras(token) }, 'leer los packings')
  return (await r.json()) as ModeloPacking[]
}

const sha256 = async (b: Blob) =>
  [...new Uint8Array(await crypto.subtle.digest('SHA-256', await b.arrayBuffer()))].map((x) => x.toString(16).padStart(2, '0')).join('')

/** Mismo id de foto -> mismo cliente_id: reintentar después de una respuesta perdida no duplica la fila. */
const uuidDe = async (id: string) => {
  const h = await sha256(new Blob([id]))
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20, 32)}`
}

async function subirArchivo(token: string, ruta: string, b: Blob): Promise<string> {
  // Sin upsert (el usuario no puede pisar archivos): si ya estaba, es un reintento y basta. Storage lo
  // responde como 409 o como 400 {"statusCode":"409","error":"Duplicate"}.
  const r = await fetch(`${URL_SUPABASE}/storage/v1/object/fotos-transito/${ruta}`, {
    method: 'POST',
    headers: { apikey: CLAVE_PUBLICA, Authorization: `Bearer ${token}`, 'Content-Type': b.type || 'image/jpeg' },
    body: b,
  }).catch(() => null)
  if (!r) throw new ApiClientError(0, 'SIN_INTERNET', 'Sin conexión a Internet.')
  if (!r.ok && !(r.status === 409 || /Duplicate/i.test(await r.text().catch(() => '')))) {
    if (r.status === 401) throw new ApiClientError(401, 'SESION_VENCIDA', 'La sesión venció. Vuelve a entrar.')
    throw new ApiClientError(r.status, `HTTP_${r.status}`, `No se pudo subir la foto (error ${r.status}).`)
  }
  return sha256(b)
}

export async function subirFotoBuzon(
  token: string, usuario: string,
  f: { id: string; prefijo: string; numero: number; modelo: string; tipo: string; motivo?: string; file: Blob; corregida?: Blob },
): Promise<void> {
  const base = `${usuario.trim().toLowerCase()}/P${f.prefijo}-${f.numero}/${f.id}`
  const payload: Record<string, unknown> = {
    prefijo: f.prefijo, numero: f.numero, modelo: f.modelo, tipo: f.tipo, foto_id: f.id, motivo: f.motivo,
    ruta: `${base}.jpg`, sha256: await subirArchivo(token, `${base}.jpg`, f.file),
  }
  if (f.corregida) {
    payload.ruta_corregida = `${base}-c.jpg`
    payload.sha256_corregida = await subirArchivo(token, `${base}-c.jpg`, f.corregida)
  }
  await pedir(`${URL_SUPABASE}/rest/v1/buzon`, {
    method: 'POST',
    headers: { ...cabeceras(token), Prefer: 'return=minimal' },
    body: JSON.stringify({ tipo: 'FOTO', payload, cliente_id: await uuidDe(f.id) }),
  }, 'registrar la foto') // 409 = la fila ya estaba (reintento)
}

export async function misEnvios(token: string): Promise<Envio[]> {
  const url = new URL(`${URL_SUPABASE}/rest/v1/buzon`)
  url.searchParams.set('select', 'id,tipo,payload,estado,motivo,creado_at')
  url.searchParams.set('order', 'id.desc')
  url.searchParams.set('limit', '30')
  const r = await fetch(url, { headers: cabeceras(token) }).catch(() => null)
  if (!r) throw new LecturaError('Sin conexión a Internet.')
  if (r.status === 401) throw new LecturaError('La sesión venció. Vuelve a entrar.', true)
  if (!r.ok) throw new LecturaError(`No se pudieron leer tus envíos (error ${r.status}).`)
  return (await r.json()) as Envio[]
}
