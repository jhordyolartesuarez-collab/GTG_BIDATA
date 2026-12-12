import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { copilotCerebro } from '../../api/togroupPipeline'
import type { TogroupBatchEstadoLote, TogroupItemEstado } from '../../types/api'

/** Nombre de la IA elegida en Estado técnico, para los textos de esta pantalla
 *  (los estados internos siguen llamándose *_COPILOT). */
export function useNombreIa(): string {
  const q = useQuery({ queryKey: ['copilot', 'cerebro'], queryFn: ({ signal }) => copilotCerebro(signal) })
  const nombres: Record<string, string> = { aistudio: 'Google AI Studio', gemini: 'Gemini' }
  return nombres[q.data?.cerebro ?? ''] ?? 'Copilot'
}

/** «gemini-4-hydrogen» -> «Gemini 4 Hydrogen»; los demás nombres ya vienen legibles. */
export function nombreModeloIa(modelo: string): string {
  if (!modelo.startsWith('gemini-')) return modelo
  return modelo.split('-').map((p) => p.charAt(0).toUpperCase() + p.slice(1)).join(' ')
}

/** Texto de `ESTADO_ITEM` con la IA elegida en vez de "Copilot". */
export function textoEstadoItem(estado: TogroupItemEstado, ia: string): string {
  return ESTADO_ITEM[estado]?.texto.replace('Copilot', ia) ?? estado
}

/** Tarjeta que se abre al tocarla (2026-12-12): cerrada ocupa una línea. `aviso` es lo que hay que ver sin abrirla. */
export function TarjetaPlegable({ titulo, aviso, abierta, children }: {
  titulo: ReactNode; aviso?: ReactNode; abierta?: boolean; children: ReactNode
}) {
  return (
    <details className="card-surface min-w-0 text-sm" open={abierta}>
      <summary className="cursor-pointer">
        <h2 className="inline font-semibold">{titulo}</h2>
        {aviso && <span className="ml-2 text-xs text-[var(--color-text-muted)]">{aviso}</span>}
      </summary>
      <div className="mt-2 space-y-2">{children}</div>
    </details>
  )
}

export type ModoPanel = 'fuentes' | 'prompt'

// Lotes activos: se sigue consultando cada 3s. Terminales: se deja de pollear.
// INTERRUMPIDO/CANCELADO son terminales -- no se reintenta solo.
export const ESTADOS_ACTIVOS: TogroupBatchEstadoLote[] = ['CREANDO', 'RESOLVIENDO', 'SCRAPEANDO']

// Estados de ITEM que implican trabajo real de Copilot en curso -- el lote
// en sí queda en ESPERANDO_COPILOT durante toda esta etapa (fase 2B), así
// que el polling del lote solo no alcanza: hay que seguir consultando
// mientras CUALQUIER item esté en uno de estos.
export const ESTADOS_ITEM_COPILOT_ACTIVOS: TogroupItemEstado[] = [
  'ENVIANDO_COPILOT', 'PROCESANDO_COPILOT', 'LISTA_PARA_REANUDAR',
]

export const ESTADO_ITEM: Record<TogroupItemEstado, { icono: string; texto: string; tono: string }> = {
  NO_ENCONTRADO: { icono: '⛔', texto: 'No encontrado en ZK', tono: 'danger' },
  PENDIENTE: { icono: '⏳', texto: 'Pendiente', tono: 'info' },
  SCRAPEANDO: { icono: '🔎', texto: 'Scrapeando TOGroup', tono: 'info' },
  ESPERANDO_COPILOT: { icono: '🤖', texto: 'Esperando Copilot', tono: 'warning' },
  ENVIANDO_COPILOT: { icono: '📤', texto: 'Enviando a Copilot…', tono: 'info' },
  PROCESANDO_COPILOT: { icono: '⏱️', texto: 'Copilot respondiendo…', tono: 'info' },
  ESPERANDO_AUDITORIA: { icono: '❓', texto: 'Auditoría pendiente', tono: 'warning' },
  LISTA_PARA_REANUDAR: { icono: '⏳', texto: 'En cola (reanudar)', tono: 'warning' },
  LISTO: { icono: '✅', texto: 'Listo', tono: 'success' },
  ERROR: { icono: '❌', texto: 'Error', tono: 'danger' },
  ERROR_REQUIERE_REVISION: { icono: '⚠️', texto: 'Requiere revisión manual', tono: 'danger' },
  INTERRUMPIDO: { icono: '⏹️', texto: 'Interrumpido', tono: 'warning' },
}

export const TONOS: Record<string, string> = {
  success: 'border-[var(--color-success)] bg-[var(--color-success-bg)] text-[var(--color-success)]',
  info: 'border-[var(--color-info)] bg-[var(--color-info-bg)] text-[var(--color-info)]',
  warning: 'border-[var(--color-warning)] bg-[var(--color-warning-bg)] text-[var(--color-warning)]',
  danger: 'border-[var(--color-danger)] bg-[var(--color-danger-bg)] text-[var(--color-danger)]',
}

//: Código específico del corte 1.1/2A: el archivo real de contenedores no
//: tiene columna NEW hoy. Mensaje EXACTO pedido, sin el prefijo genérico de
//: ErrorBanner -- este caso tiene su propio banner más claro.
export const CODIGO_PACKING_SIN_NEW = 'TOGROUP_PACKING_SIN_COLUMNA_NEW'
export const MENSAJE_PACKING_SIN_NEW =
  'El archivo de contenedores no contiene la columna NEW requerida para filtrar este packing.'

export function Celda({ texto }: { texto: string | null }) {
  const limpio = (texto ?? '').trim()
  if (!limpio) return <em className="text-[var(--color-text-muted)]">—</em>
  return <span className="break-words">{limpio}</span>
}

/** Resumen seguro del hash de una fuente: solo un prefijo, nunca el hash
 * completo por defecto (misma regla que el resto de la aplicación). */
export function resumenHash(sha256: string | null | undefined): string {
  return sha256 ? `, sha256 ${sha256.slice(0, 12)}…` : ''
}

export function PackingSinNewBanner() {
  return (
    <div
      role="alert"
      className={`rounded-md border p-3 text-sm ${TONOS.warning}`}
    >
      {MENSAJE_PACKING_SIN_NEW}
    </div>
  )
}

/** Paralelización: advertencia progresiva antes de arrancar N workers (más
 * perfiles de Chrome de la MISMA cuenta de Copilot = más RAM/CPU y más
 * riesgo de que Copilot cierre la sesión más antigua por conflicto).
 * Gemini va por API: no abre Chrome, lo que comparten es el límite por minuto. */
export function advertenciaWorkers(n: number, porApi = false): string | null {
  if (porApi) {
    return n <= 2 ? null
      : 'Gemini acepta 5 envíos por minuto con Hydrogen y 15 con Flash Lite: con más de 2 a la vez, varios ' +
        'solo van a esperar su turno.'
  }
  if (n <= 1) return null
  const base =
    'Cada worker abre su propio Chrome con la MISMA cuenta de Copilot: más RAM/CPU por perfil, ' +
    'y Copilot puede cerrar la sesión más antigua si detecta conflicto en la cuenta.'
  if (n <= 3) return base
  return `${base} No recomendado salvo que ya verificaste que tu equipo soporta ${n} Chromes simultáneos y que la cuenta tolera esa cantidad de sesiones.`
}
