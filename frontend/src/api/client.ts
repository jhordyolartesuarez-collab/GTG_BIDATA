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
  /** Informes lentos: ver `fetchConEspera`. */
  enSegundoPlano?: boolean
  /** Con `enSegundoPlano`: recibe el cuerpo de cada respuesta 202 mientras espera (p. ej. el paso en curso). */
  alAvanzar?: (datos: unknown) => void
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

/** Petición que el servidor puede hacer en segundo plano (2026-10-16): el proxy de
 * Netlify corta a los 26 s (HTTP 504) y un informe tarda más con el servidor ocupado.
 * Con la cabecera el servidor responde 202 al instante y aquí se pregunta cada 2 s
 * hasta tener la respuesta de siempre (PDF o JSON, o su error). */
export async function fetchConEspera(url: string, init: RequestInit, alAvanzar?: (datos: unknown) => void): Promise<Response> {
  const headers = new Headers(init.headers)
  headers.set('X-En-Segundo-Plano', '1')
  let response = await fetch(url, { ...init, headers })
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
    response = await (options.enSegundoPlano ? (u: string, i: RequestInit) => fetchConEspera(u, i, options.alAvanzar) : fetch)(url, {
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
    })
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err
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
      const esProblemaDeSesion = codigo === 'NO_AUTENTICADO' || codigo === 'SESION_EXPIRADA'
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
