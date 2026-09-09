import { apiRequest } from './client'
import type {
  GlobalMigrationFilter,
  GlobalMigrationList,
  GlobalMigrationRowsPage,
  GlobalMigrationStatus,
} from '../types/api'

const BASE = '/api/admin/global-migration'

/** Listado barato: solo la base auxiliar, no abre ningún Excel. */
export function listar(signal?: AbortSignal) {
  return apiRequest<GlobalMigrationList>(BASE, { signal })
}

/** Auditoría global de SOLO LECTURA de las 7.622 filas (~9 s sobre el libro
 * real). No escribe nada, ni siquiera un temporal. */
export function auditar(motivo?: string) {
  return apiRequest<GlobalMigrationStatus>(`${BASE}/audit`, {
    method: 'POST',
    body: { motivo: motivo ?? null },
  })
}

/** Estado e historial. Idempotente y barato: es lo que hay que consultar si se
 * pierde la conexión durante una generación larga -- el trabajo del servidor
 * sigue igual. */
export function estado(operationId: string, signal?: AbortSignal) {
  return apiRequest<GlobalMigrationStatus>(`${BASE}/${encodeURIComponent(operationId)}`, { signal })
}

export function filas(
  operationId: string,
  params: { filtro?: GlobalMigrationFilter; pagina?: number; por_pagina?: number; busqueda?: string },
  signal?: AbortSignal,
) {
  return apiRequest<GlobalMigrationRowsPage>(`${BASE}/${encodeURIComponent(operationId)}/rows`, {
    query: params,
    signal,
  })
}

export function reporte<T>(operationId: string, nombre: string, signal?: AbortSignal) {
  return apiRequest<T>(
    `${BASE}/${encodeURIComponent(operationId)}/report/${encodeURIComponent(nombre)}`,
    { signal },
  )
}

/** Genera la copia candidata y la verifica. NUNCA toca producción: no existe
 * ningún endpoint de commit en esta fase. Tarda ~50 s sobre el libro real. */
export function generarCandidata(operationId: string) {
  return apiRequest<GlobalMigrationStatus>(
    `${BASE}/${encodeURIComponent(operationId)}/candidate`,
    { method: 'POST' },
  )
}
