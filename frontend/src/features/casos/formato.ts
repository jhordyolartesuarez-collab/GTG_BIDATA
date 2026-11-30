// Textos compartidos de los casos: cómo se lee cada estado y cada evento.
import type { BadgeTone } from '../../components/common/StatusBadge'
import { ETIQUETAS_CAMPO, type EventoCaso } from '../../api/casos'

export const ESTADO_TEXTO: Record<string, string> = {
  REPORTADO: 'Reportado',
  EN_REVISION: 'En revisión',
  REQUIERE_INFORMACION: 'Requiere información',
  SOLUCION_MISMA_SEDE: 'Solución en la misma sede',
  MOVIMIENTO_SOLICITADO: 'Movimiento solicitado',
  MOVIMIENTO_APROBADO: 'Movimiento aprobado',
  MOVIMIENTO_RECHAZADO: 'Movimiento rechazado',
  EN_EJECUCION: 'En ejecución',
  INFORME_PENDIENTE: 'Informe pendiente',
  PENDIENTE_VISTO_BUENO: 'Pendiente de visto bueno',
  APROBADO: 'Aprobado',
  CERRADO: 'Cerrado',
}

export function tonoEstado(estado: string): BadgeTone {
  if (estado === 'CERRADO') return 'neutral'
  if (estado === 'APROBADO' || estado === 'MOVIMIENTO_APROBADO') return 'success'
  if (estado === 'MOVIMIENTO_RECHAZADO' || estado === 'REQUIERE_INFORMACION') return 'danger'
  if (estado === 'PENDIENTE_VISTO_BUENO' || estado === 'MOVIMIENTO_SOLICITADO' || estado === 'REPORTADO') return 'warning'
  return 'info'
}

export function tonoPrioridad(prioridad: string): BadgeTone {
  return prioridad === 'URGENTE' ? 'danger' : prioridad === 'ALTA' ? 'warning' : 'neutral'
}

export function fechaHora(iso: string | null | undefined): string {
  if (!iso) return '-'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('es', { dateStyle: 'short', timeStyle: 'short' })
}

const VERBO: Record<string, string> = {
  crear: 'abrió el caso',
  tomar_revision: 'tomó el caso en revisión',
  pedir_informacion: 'pidió información',
  responder_informacion: 'envió la información pedida',
  decidir_misma_sede: 'decidió solucionarlo en la misma sede',
  solicitar_movimiento: 'solicitó un movimiento entre sedes',
  aprobar_movimiento: 'aprobó el movimiento',
  rechazar_movimiento: 'rechazó el movimiento',
  iniciar_ejecucion: 'inició la ejecución',
  terminar_ejecucion: 'terminó la ejecución',
  enviar_informe: 'envió el informe al visto bueno',
  devolver_informe: 'devolvió el informe',
  dar_visto_bueno: 'dio el visto bueno final',
  cerrar: 'cerró el caso',
  cerrar_sin_tratamiento: 'cerró el caso sin tratamiento',
  editar_datos: 'cambió datos del caso',
  agregar_evidencia: 'agregó una foto de evidencia',
}

export function describirEvento(e: EventoCaso): string {
  if (e.tipo === 'COMENTARIO') return 'comentó'
  return VERBO[e.accion ?? ''] ?? (e.accion ?? e.tipo.toLowerCase())
}

function valor(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  if (v === true || v === 1) return 'sí'
  if (v === false || v === 0) return 'no'
  return String(v)
}

export function describirCambios(cambios: EventoCaso['cambios']): string[] {
  if (!cambios) return []
  return Object.entries(cambios).map(([campo, [antes, despues]]) =>
    `${ETIQUETAS_CAMPO[campo] ?? campo}: ${valor(antes)} → ${valor(despues)}`)
}

/** "@ml" justo antes del cursor -> la mención que se está escribiendo (casos y chat del almacén). */
export function mencionEnCurso(texto: string, cursor: number): { inicio: number; prefijo: string } | null {
  const m = /(^|\s)@([A-Za-z0-9_.-]{0,40})$/.exec(texto.slice(0, cursor))
  return m ? { inicio: cursor - m[2].length - 1, prefijo: m[2].toLowerCase() } : null
}

/** Parte un texto en trozos normales y menciones (@USUARIO de la lista). */
export function trozosConMenciones(texto: string, menciones: string[]): { texto: string; mencion: boolean }[] {
  if (!menciones.length) return [{ texto, mencion: false }]
  const nombres = new Set(menciones.map((m) => m.toLowerCase()))
  const trozos: { texto: string; mencion: boolean }[] = []
  let resto = 0
  for (const m of texto.matchAll(/@([A-Za-z0-9_.-]{2,40})/g)) {
    if (!nombres.has(m[1].toLowerCase())) continue
    if (m.index > resto) trozos.push({ texto: texto.slice(resto, m.index), mencion: false })
    trozos.push({ texto: m[0], mencion: true })
    resto = m.index + m[0].length
  }
  if (resto < texto.length) trozos.push({ texto: texto.slice(resto), mencion: false })
  return trozos
}
