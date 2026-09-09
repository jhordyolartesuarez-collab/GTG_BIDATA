import { apiRequest } from './client'
import type {
  AvailabilityResponse,
  Classification,
  PendingOperationsResponse,
  ReauthResponse,
  ReconciliationDiagnosis,
  ResolutionAction,
  ResolveResponse,
} from '../types/api'

/** Listado del Centro de conciliación. No lee los Excel en el servidor, así
 * que responde rápido incluso con la red lenta. */
export function pendientes(signal?: AbortSignal) {
  return apiRequest<PendingOperationsResponse>('/api/admin/reconciliation/pending', { signal })
}

/** Diagnóstico completo de UNA operación. Es de solo lectura e idempotente:
 * repetirlo no cambia nada, así que un reintento del navegador tras perder la
 * conexión es inofensivo. Tarda algunos segundos (lee el libro real). */
export function diagnosticar(operationId: string, signal?: AbortSignal) {
  return apiRequest<ReconciliationDiagnosis>(
    `/api/admin/reconciliation/${encodeURIComponent(operationId)}`,
    { signal },
  )
}

/** Verifica la contraseña actual y devuelve un token de un solo uso. La
 * contraseña no se guarda en ningún estado del frontend más allá de esta
 * llamada. */
export function reautenticar(operationId: string, password: string) {
  return apiRequest<ReauthResponse>(
    `/api/admin/reconciliation/${encodeURIComponent(operationId)}/reauthenticate`,
    { method: 'POST', body: { password } },
  )
}

export function resolver(
  operationId: string,
  input: {
    token: string
    confirmacion: string
    motivo: string
    accion: ResolutionAction
    clasificacion_vista: Classification
  },
) {
  return apiRequest<ResolveResponse>(
    `/api/admin/reconciliation/${encodeURIComponent(operationId)}/resolve`,
    { method: 'POST', body: input },
  )
}

/** Botón "Comprobar nuevamente". Nunca crea una operación ni consume la
 * auditoría: pulsarlo veinte veces deja el sistema igual que no pulsarlo. */
export function comprobarDisponibilidad(previewId?: string) {
  return apiRequest<AvailabilityResponse>('/api/save/check-availability', {
    method: 'POST',
    body: { preview_id: previewId ?? null },
  })
}
