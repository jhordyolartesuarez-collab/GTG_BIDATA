import { apiRequest } from './client'
import type { SafeSaveResult } from '../types/api'

export function prepare(previewId: string, usuario: string) {
  return apiRequest<SafeSaveResult>('/api/save/prepare', {
    method: 'POST',
    body: { preview_id: previewId, usuario },
  })
}

/** Ejercita el pipeline completo (lock -> respaldo -> temporal -> escritor
 * XML -> verificación) sobre una copia AISLADA del servidor -- nunca sobre
 * el Excel original. Ver docs/SAFE_SAVE_PIPELINE.md sección 21. */
export function dryRun(previewId: string, usuario: string) {
  return apiRequest<SafeSaveResult>('/api/save/dry-run', {
    method: 'POST',
    body: { preview_id: previewId, usuario },
  })
}

/** Guardado REAL sobre el Excel configurado en el servidor. El destino nunca
 * viaja en la petición: lo decide `settings.EXCEL_PATH` del backend, validado
 * por `production_path_guard`. Responde 503 si el doble candado
 * (`WRITE_ENABLED` + `ALLOW_ORIGINAL_REPLACEMENT`) no está habilitado. */
export function commit(previewId: string, usuario: string, revisado?: 'REVISADO') {
  return apiRequest<SafeSaveResult>('/api/save/commit', {
    method: 'POST',
    body: { preview_id: previewId, usuario, ...(revisado ? { revisado } : {}) },
  })
}

/** `true` solo si este build fue compilado con el guardado real habilitado.
 * Es una guardia de INTERFAZ, no de seguridad: el backend decide igualmente
 * (503 si sus interruptores están en false). Sirve para no ofrecer un botón
 * que el servidor va a rechazar. */
export const REAL_SAVE_ENABLED = import.meta.env.VITE_ENABLE_REAL_SAVE === 'true'
