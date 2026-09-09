// Reimportación de un .xlsx editado (fase 2026-08-26).
//
// El archivo viaja como CUERPO CRUDO, no como `multipart/form-data`: para un
// solo archivo el sobre de multipart no aporta nada y obligaba a añadir
// `python-multipart` al backend.
//
// Se usa `XMLHttpRequest` y no `fetch` por un único motivo: `fetch` no informa
// del progreso de SUBIDA. Un archivo de 500 productos ronda el megabyte y por
// una red lenta la espera se nota; una barra que no avanza es peor que ninguna.
import { ApiClientError, BASE_URL, ForbiddenError, NotAuthenticatedError } from './client'
import { emitUnauthenticated } from './authEvents'
import type { ImportAnalysis } from '../types/api'

export interface ProgresoSubida {
  /** 0-100, o null mientras el navegador no sabe cuánto pesa el total. */
  porcentaje: number | null
  /** El archivo ya se subió entero y el servidor está analizándolo. */
  analizando: boolean
}

function errorDeRespuesta(estado: number, texto: string): Error {
  let codigo = 'ERROR_DESCONOCIDO'
  let mensaje = `La importación falló (HTTP ${estado}).`
  try {
    const primero = JSON.parse(texto)?.errors?.[0]
    if (primero) {
      codigo = primero.codigo ?? codigo
      mensaje = primero.mensaje ?? mensaje
    }
  } catch {
    // Respuesta sin JSON: se conserva el mensaje genérico.
  }
  if (estado === 401) {
    emitUnauthenticated()
    return new NotAuthenticatedError(401, codigo, mensaje)
  }
  if (estado === 403) return new ForbiddenError(403, codigo, mensaje)
  return new ApiClientError(estado, codigo, mensaje)
}

export function analizarImportacion(
  archivo: File,
  onProgreso?: (progreso: ProgresoSubida) => void,
): { promesa: Promise<ImportAnalysis>; cancelar: () => void } {
  const xhr = new XMLHttpRequest()
  const promesa = new Promise<ImportAnalysis>((resolver, rechazar) => {
    xhr.open('POST', new URL('/api/exports/import/xlsx', BASE_URL).toString())
    xhr.withCredentials = true
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')

    xhr.upload.onprogress = (evento) => {
      onProgreso?.({
        porcentaje: evento.lengthComputable ? Math.round((evento.loaded / evento.total) * 100) : null,
        analizando: false,
      })
    }
    // Subida terminada: lo que queda es el análisis en el servidor, que no
    // tiene progreso medible. Se dice tal cual en vez de fingir una barra.
    xhr.upload.onload = () => onProgreso?.({ porcentaje: 100, analizando: true })

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolver(JSON.parse(xhr.responseText).data as ImportAnalysis)
        } catch {
          rechazar(new ApiClientError(xhr.status, 'RESPUESTA_INVALIDA', 'La respuesta del servidor no se pudo leer.'))
        }
        return
      }
      rechazar(errorDeRespuesta(xhr.status, xhr.responseText))
    }
    xhr.onerror = () =>
      rechazar(new ApiClientError(0, 'SIN_CONEXION', 'No se pudo contactar con el servidor.'))
    xhr.onabort = () => rechazar(new ApiClientError(0, 'CANCELADO', 'La importación se canceló.'))

    xhr.send(archivo)
  })
  return { promesa, cancelar: () => xhr.abort() }
}
