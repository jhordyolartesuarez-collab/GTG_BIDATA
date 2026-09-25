// Exportación de productos a XLSX.
//
// A diferencia del resto de la API, la respuesta NO es JSON sino el archivo,
// así que no puede pasar por `apiRequest` (que hace `response.json()`). Se usa
// `fetch` directo, pero reutilizando `BASE_URL` y los errores tipados del
// cliente central -- nunca una URL base propia ni un manejo de errores aparte.
import { ApiClientError, BASE_URL, ForbiddenError, NotAuthenticatedError } from './client'
import { emitUnauthenticated } from './authEvents'
import type { ProductFilters } from '../utils/productFilters'

export type SelectionMode = 'SELECCIONADOS' | 'TODOS_LOS_ENCONTRADOS'

export interface ExportRequest {
  selection_mode: SelectionMode
  /** Modelos. Son REFERENCIAS: el servidor los busca primero en el libro
   * real y, si un Modelo no está ahí, en ZK_ORDENAMIENTO.xlsx (ALTA DESDE
   * ZK) -- rechaza los que no aparezcan en ninguno de los dos. Nunca se
   * envían filas completas. */
  identificadores?: string[]
  filtros?: ProductFilters
  workspace_id?: string
}

export interface ExportResult {
  blob: Blob
  fileName: string
  exportId: string
  totalRows: number
}

export interface ExportSummary {
  export_id: string
  usuario: string
  created_at: string
  expires_at: string
  file_name: string
  total_rows: number
  estado: string
  selection_mode: string
  filters_summary: string | null
  reimported_at: string | null
  source_fingerprint: string
}

const NOMBRE_POR_DEFECTO = 'GTG_BIDATA_EDICION.xlsx'

/** Saca el nombre de Content-Disposition. Si viniera algo raro se usa el
 * nombre por defecto: el nombre lo decide el servidor, pero el navegador no
 * debe escribir en disco lo que diga una cabecera sin mirar. */
function nombreDeCabecera(disposicion: string | null): string {
  const encontrado = disposicion?.match(/filename="([^"]+)"/)?.[1]
  if (!encontrado) return NOMBRE_POR_DEFECTO
  return /^[A-Za-z0-9._-]+$/.test(encontrado) ? encontrado : NOMBRE_POR_DEFECTO
}

export async function exportarProductos(
  peticion: ExportRequest,
  signal?: AbortSignal,
): Promise<ExportResult> {
  const response = await fetch(new URL('/api/exports/products/xlsx', BASE_URL).toString(), {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(peticion),
    signal,
  })

  if (!response.ok) {
    // El error SÍ viene en JSON (envoltorio estándar); solo el éxito es binario.
    let codigo = 'ERROR_DESCONOCIDO'
    let mensaje = `La exportación falló (HTTP ${response.status}).`
    try {
      const cuerpo = await response.json()
      const primero = cuerpo?.errors?.[0]
      if (primero) {
        codigo = primero.codigo ?? codigo
        mensaje = primero.mensaje ?? mensaje
      }
    } catch {
      // Respuesta sin JSON: se conserva el mensaje genérico de arriba.
    }
    if (response.status === 401) {
      emitUnauthenticated()
      throw new NotAuthenticatedError(401, codigo, mensaje)
    }
    if (response.status === 403) throw new ForbiddenError(403, codigo, mensaje)
    throw new ApiClientError(response.status, codigo, mensaje)
  }

  return {
    blob: await response.blob(),
    fileName: nombreDeCabecera(response.headers.get('content-disposition')),
    exportId: response.headers.get('x-gtg-export-id') ?? '',
    totalRows: Number(response.headers.get('x-gtg-export-rows') ?? '0'),
  }
}

/** Entrega el archivo al usuario. El object URL se revoca siempre: no hacerlo
 * mantiene el blob (hasta varios MB) vivo mientras dure la pestaña. */
export function descargar(resultado: Pick<ExportResult, 'blob' | 'fileName'>): void {
  const url = URL.createObjectURL(resultado.blob)
  try {
    const enlace = document.createElement('a')
    enlace.href = url
    enlace.download = resultado.fileName
    document.body.appendChild(enlace)
    enlace.click()
    enlace.remove()
  } finally {
    // Un `revokeObjectURL` inmediato corta la descarga en algunos
    // navegadores; un tick basta para que el click ya se haya procesado.
    setTimeout(() => URL.revokeObjectURL(url), 0)
  }
}
