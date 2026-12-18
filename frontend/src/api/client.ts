// Cliente HTTP centralizado. Nunca se llama a fetch() directamente desde un
// componente ni se hardcodea la URL base en varios lugares -- todo pasa por
// aquí (sección 13 del encargo).
import { emitApiError } from './apiErrorEvents'
import { emitUnauthenticated } from './authEvents'

// En producción (build de origen único, ver docs/SINGLE_ORIGIN_ARCHITECTURE.md)
// VITE_API_BASE_URL se deja vacío a propósito (frontend/.env.production) --
// `|| window.location.origin` (no `??`) resuelve el caso de cadena vacía,
// no solo undefined, para que la API sea siempre relativa al mismo origen
// que sirvió el frontend, nunca una URL de desarrollo (127.0.0.1:8000)
// incrustada en el build. Exportado porque images.ts también construye URLs
// absolutas (para un <img src>, no vía fetch) -- un solo origen de verdad,
// nunca un segundo `?? 'http://127.0.0.1:8000'` que repita el mismo bug.
export const BASE_URL = import.meta.env.VITE_API_BASE_URL || window.location.origin

export class ApiClientError extends Error {
  readonly status: number
  readonly codigo: string
  readonly requestId: string | undefined

  constructor(status: number, codigo: string, mensaje: string, requestId?: string) {
    super(mensaje)
    this.name = 'ApiClientError'
    this.status = status
    this.codigo = codigo
    this.requestId = requestId
  }
}

/** Emitido cuando el backend responde 401 -- el llamador (ver useAuth) debe
 * limpiar el estado de sesión del frontend y redirigir a /login. */
export class NotAuthenticatedError extends ApiClientError {}

/** Emitido cuando el backend responde 403 -- sesión válida, sin permiso. */
export class ForbiddenError extends ApiClientError {}

interface RequestOptions {
  // PATCH se añadió con la administración de dispositivos (renombrar).
  method?: 'GET' | 'POST' | 'PATCH'
  /** `Blob` (foto/archivo) se envía crudo con su propio Content-Type; el resto, como JSON. */
  body?: unknown
  signal?: AbortSignal
  // `object` (no `Record<string, ...>`) a propósito: permite pasar
  // interfaces concretas de parámetros de query (p. ej. `ListarProductosParams`)
  // sin que TypeScript exija una firma de índice explícita en cada una.
  query?: object
  /** Recibe el cuerpo de cada respuesta 202 mientras espera (p. ej. el paso en curso). Ver `fetchConEspera`. */
  alAvanzar?: (datos: unknown) => void
  /** Subida de un `Blob` que se corta si pasa este tiempo sin avanzar (ver `subirVigilando`). */
  sinAvanceMs?: number
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const url = new URL(path, BASE_URL)
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === '') continue
      if (Array.isArray(value)) {
        // Parámetro REPETIDO (?pendiente=a&pendiente=b), que es como FastAPI
        // recibe una lista. Unirlos con coma daría un solo valor "a,b" que el
        // backend rechazaría como id desconocido. Se hace aquí, en el único
        // sitio por donde pasan todas las llamadas, y no en cada cliente.
        for (const item of value) {
          if (item !== undefined && item !== null && item !== '') {
            url.searchParams.append(key, String(item))
          }
        }
        continue
      }
      url.searchParams.set(key, String(value))
    }
  }
  return url.toString()
}

/** Candado de la mascota (docs/MASCOTA.md, fase 6): justo después de que la mascota pulse o escriba algo en la
 * pantalla, ninguna escritura sale por aquí; lo que dispare ese gesto (un botón que guarda de un toque, una lista que
 * guarda al cambiar) no se envía. Un toque o tecla real de la persona (`isTrusted`; los de la mascota no lo son)
 * lo abre al instante: guardar es siempre suyo. Fuera del candado: la propia mascota y los borradores y la vista
 * compartida, que se guardan solos (preparar el cambio sí es trabajo de la mascota), y la búsqueda masiva, que es
 * una lectura por POST (los borradores en lote de la fase 7D la usan).
 * ponytail: cubre todo lo que pasa por `fetchConEspera`; las descargas de exports.ts, las subidas por XHR y
 * Supabase no pasan por aquí, pero piden un archivo o la cámara, que la mascota no puede elegir. */
let mascotaActuoHasta = 0
export const marcarGestoDeMascota = (ms = 1500) => { mascotaActuoHasta = Date.now() + ms }
const LIBRES_DEL_CANDADO = /^\/api\/(mascota\/|drafts(\/|$)|admin\/togroup-pipeline\/vista$|products\/search-bulk$)/
if (typeof window !== 'undefined') {
  const abrir = (e: Event) => {
    if (e.isTrusted && !(e.target instanceof Element && e.target.closest('.mascota-capa'))) mascotaActuoHasta = 0
  }
  window.addEventListener('pointerdown', abrir, true)
  window.addEventListener('keydown', abrir, true)
}
function candadoDeMascota(url: string, method: string | undefined) {
  if ((method ?? 'GET') === 'GET' || Date.now() >= mascotaActuoHasta || LIBRES_DEL_CANDADO.test(new URL(url).pathname)) return
  throw new ApiClientError(423, 'MASCOTA_NO_GUARDA', 'La mascota no guarda, envía ni borra nada: ese toque es tuyo.')
}

/** Petición que el servidor puede pasar a segundo plano: el proxy de Netlify corta a
 * los 26 s (HTTP 504). Con la cabecera, lo que tarda más de 20 s (cualquier ruta,
 * `app.core.respuesta_en_segundo_plano`; los informes, al instante) responde 202 y aquí
 * se pregunta cada 2 s hasta tener la respuesta de siempre (PDF o JSON, o su error). */
export async function fetchConEspera(
  url: string, init: RequestInit, alAvanzar?: (datos: unknown) => void, sinAvanceMs?: number,
): Promise<Response> {
  candadoDeMascota(url, init.method)
  const headers = new Headers(init.headers)
  headers.set('X-En-Segundo-Plano', '1')
  let response = sinAvanceMs && init.body instanceof Blob
    ? await subirVigilando(url, { ...init, headers }, sinAvanceMs)
    : await fetch(url, { ...init, headers })
  if (response.status !== 202) return response
  const consulta = buildUrl((await response.json()).data.consulta)
  while (response.status === 202) {
    await new Promise<void>((resolve, reject) => {
      const espera = setTimeout(resolve, 2000)
      init.signal?.addEventListener('abort', () => { clearTimeout(espera); reject(init.signal?.reason) }, { once: true })
    })
    response = await fetch(consulta, { credentials: 'include', signal: init.signal })
    if (response.status === 202 && alAvanzar) alAvanzar((await response.clone().json()).data)
  }
  return response
}

//: Ya subida entera, lo que queda es la respuesta: el servidor contesta 202 a los 20 s si tarda más.
const ESPERA_RESPUESTA_MS = 120_000

/** Subida que se corta sola cuando deja de avanzar (2026-12-18). Con un corte breve de señal en el celular,
 * un fetch quedaba colgado hasta su tope (4 min una foto, 15 un video) sin dar error, y la cola de fotos
 * parecía trabada hasta recargar la página. XHR sí dice cuánto va subiendo: si pasa `sinAvanceMs` sin avanzar
 * (o 2 min esperando la respuesta), se corta con un error de red y la cola lo reintenta. */
function subirVigilando(url: string, init: RequestInit, sinAvanceMs: number): Promise<Response> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    let espera: ReturnType<typeof setTimeout> | undefined
    const terminar = (accion: () => void) => { clearTimeout(espera); accion() }
    const vigilar = (ms: number) => {
      clearTimeout(espera)
      espera = setTimeout(() => {
        xhr.abort()
        reject(new ApiClientError(0, 'SUBIDA_SIN_AVANCE', `Se cortó la señal: la subida no avanzó en ${Math.round(ms / 1000)} s.`))
      }, ms)
    }
    xhr.open(init.method ?? 'POST', url)
    xhr.withCredentials = true
    xhr.responseType = 'blob'
    new Headers(init.headers).forEach((valor, clave) => xhr.setRequestHeader(clave, valor))
    xhr.upload.onprogress = () => vigilar(sinAvanceMs)
    xhr.upload.onload = () => vigilar(ESPERA_RESPUESTA_MS)
    xhr.onload = () => terminar(() => resolve(new Response(xhr.response, { status: xhr.status })))
    xhr.onerror = () => terminar(() => reject(new TypeError('Failed to fetch')))
    init.signal?.addEventListener('abort', () => terminar(() => { xhr.abort(); reject(init.signal?.reason) }), { once: true })
    vigilar(sinAvanceMs)
    xhr.send(init.body as Blob)
  })
}

interface ApiEnvelope<T> {
  success: boolean
  data: T | null
  errors: { codigo: string; mensaje: string }[]
  warnings: string[]
  metadata: Record<string, unknown>
  request_id: string
}

/** Realiza una llamada a la API y devuelve el envoltorio completo
 * (success/data/errors/warnings/metadata/request_id) -- útil cuando el
 * llamador necesita `warnings`/`metadata` (p. ej. preview_id). Para el caso
 * común de "solo quiero `data`", usar `apiRequest`. */
export async function apiRequestFull<T>(path: string, options: RequestOptions = {}): Promise<ApiEnvelope<T>> {
  const url = buildUrl(path, options.query)
  let response: Response
  try {
    response = await fetchConEspera(url, {
      method: options.method ?? 'GET',
      credentials: 'include', // envía/recibe la cookie de sesión HttpOnly
      headers:
        options.body instanceof Blob
          ? { 'Content-Type': options.body.type || 'application/octet-stream' }
          : options.body !== undefined
            ? { 'Content-Type': 'application/json' }
            : undefined,
      body:
        options.body instanceof Blob
          ? options.body
          : options.body !== undefined
            ? JSON.stringify(options.body)
            : undefined,
      signal: options.signal,
    }, options.alAvanzar, options.sinAvanceMs)
  } catch (err) {
    if ((err as Error).name === 'AbortError' || err instanceof ApiClientError) throw err // AbortError o el candado
    const sinConexion = new ApiClientError(
      0,
      'SIN_CONEXION',
      'No se pudo conectar con el backend. Verifica que esté en ejecución.',
    )
    emitApiError(sinConexion, options.method ?? 'GET')
    throw sinConexion
  }

  let envelope: ApiEnvelope<T> | null = null
  try {
    envelope = (await response.json()) as ApiEnvelope<T>
  } catch {
    // respuesta sin cuerpo JSON (poco común) -- se maneja abajo por status_code
  }

  if (!response.ok) {
    const codigo = envelope?.errors?.[0]?.codigo ?? `HTTP_${response.status}`
    const mensaje = envelope?.errors?.[0]?.mensaje ?? `Error ${response.status} del servidor.`
    if (response.status === 401) {
      // Distingue "no hay sesión / sesión expirada" (debe limpiar el estado
      // global y redirigir a /login) de "credenciales incorrectas al hacer
      // login" o "cuenta bloqueada" (también 401, pero es un error de
      // FORMULARIO, no de sesión -- no debe disparar un logout global).
      const esProblemaDeSesion =
        codigo === 'NO_AUTENTICADO' || codigo === 'SESION_EXPIRADA' || codigo === 'FUERA_DE_HORARIO'
      if (esProblemaDeSesion) {
        emitUnauthenticated()
        throw new NotAuthenticatedError(response.status, codigo, mensaje, envelope?.request_id)
      }
      throw new ApiClientError(response.status, codigo, mensaje, envelope?.request_id)
    }
    const error =
      response.status === 403
        ? new ForbiddenError(response.status, codigo, mensaje, envelope?.request_id)
        : new ApiClientError(response.status, codigo, mensaje, envelope?.request_id)
    emitApiError(error, options.method ?? 'GET')
    throw error
  }

  if (!envelope) {
    throw new ApiClientError(
      response.status,
      'RESPUESTA_INVALIDA',
      'El servidor respondió sin un cuerpo válido.',
    )
  }
  return envelope
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const envelope = await apiRequestFull<T>(path, options)
  return envelope.data as T
}
