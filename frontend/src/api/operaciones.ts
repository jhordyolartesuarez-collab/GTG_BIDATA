// Operaciones (2026-12-18; docs/OPERACIONES.md): descargas de contenedores. Lo de importaciones llega leído del
// Excel (nunca se escribe); lo de operaciones vive en la base auxiliar.
import { apiRequest } from './client'

export type EstadoDescarga = 'PENDIENTE' | 'EN_CURSO' | 'DESCARGADO' | 'SIN_REGISTRO'
export type Puntualidad = 'ANTES' | 'A_TIEMPO' | 'TARDE'

export interface Importaciones {
  emp: string | null
  proveedor: string | null
  contenedores: number | null
  tipo_contenedor: string | null
  llegada_callao: string | null
  fecha_disponible: string | null
  vencimiento: string | null
  fecha_descarga: string | null
  almacen: string | null
  cajas: number | null
  kilos: number | null
}

export interface Gnrl {
  lineas: number
  unidades: number
  cajas: number
  kilos: number
  /** Cajas de más de `caja_pesada_kg` kg. */
  pesadas: number
  caja_max: number
  sin_peso: number
  decimales: number
  /** Líneas marcadas NEW; null: el Excel vino sin el título de esa columna. */
  nuevos: number | null
  marcas: Record<string, number>
}

export interface Registro {
  fecha_programada: string | null
  fecha_real: string | null
  hora_inicio: string | null
  hora_fin: string | null
  pausa_min: number
  pausa_desde?: string | null
  personas: number | null
  cuadrilla: 'PROPIA' | 'EXTERNA' | null
  cajas_contadas: number | null
  cajas_danadas: number | null
  precinto: string | null
  equipo: string | null
  observaciones: string | null
  actualizado_por?: string | null
  actualizado_at?: string | null
}

export interface Alerta {
  codigo: string
  nivel: 'error' | 'aviso'
  texto: string
}

export interface PackingOperaciones {
  packing_id: string
  importaciones: Importaciones | null
  gnrl: Gnrl | null
  registro: Registro | null
  /** Los de GNRL o, si son imposibles, los de la hoja del año. */
  kilos: number | null
  fecha_programada: string | null
  programada_de_importaciones: boolean
  productividad: {
    horas: number
    cajas_hora: number
    unidades_hora: number | null
    kilos_hora: number | null
    cajas_persona_hora: number | null
    unidades_persona_hora: number | null
    kilos_persona_hora: number | null
  } | null
  alertas: Alerta[]
  estado: EstadoDescarga
  /** Desde cuándo Calidad tiene fotos de los productos (solo se busca en lo previsto desde hace 30 días). */
  fecha_calidad: string | null
  /** La real (operaciones) o, sin registro, la primera entre la prevista que ya pasó y la de Calidad; null si falta descargar. */
  fecha_descarga: string | null
  dias_vs_programada: number | null
  puntualidad: Puntualidad | null
  /** Días hasta el vencimiento de la sobre estadía (negativo: ya venció); solo si falta descargar. */
  margen_vencimiento: number | null
  sobre_estadia: boolean
}

export interface TableroOperaciones {
  anio: number
  anios: number[]
  hoy: string
  ahora: string
  caja_pesada_kg: number
  /** De cuándo es el Excel de importaciones que lee GTG. */
  excel_de: string
  packings: PackingOperaciones[]
  /** De otros años, pero todavía en la agenda. Falta mientras el servidor no se actualiza. */
  otros?: PackingOperaciones[]
}

export interface DetalleOperaciones extends PackingOperaciones {
  ahora: string
  caja_pesada_kg: number
  pesadas: { codigo: string; descripcion: string | null; cajas: number; kg_caja: number }[]
  total_pesadas: number
  /** Las líneas de GNRL, de la que más pesa a la que menos. */
  contenido: { codigo: string; descripcion: string | null; marca: string | null; nuevo: boolean; unidades: number; cajas: number; kg_caja: number; kilos: number }[]
}

export type CamposRegistro = Omit<Registro, 'pausa_desde' | 'actualizado_por' | 'actualizado_at'>
export type AccionReloj = 'iniciar' | 'pausar' | 'reanudar' | 'terminar'

/** De dónde salen y a dónde van los datos cuando no es el servidor: con la PC apagada, `api/operacionesSinPc.ts`. */
export interface Fuente {
  tablero: () => Promise<TableroOperaciones>
  detalle: (packingId: string) => Promise<DetalleOperaciones>
  guardar: (packingId: string, campos: Partial<CamposRegistro>, base: string) => Promise<Registro>
  reloj: (packingId: string, accion: AccionReloj) => Promise<Registro>
}
let sinPc: Fuente | null = null
export const usarSinPc = (fuente: Fuente | null) => { sinPc = fuente }
export const esSinPc = () => sinPc !== null

const P = '/api/operaciones'
export const CLAVE = ['operaciones']

export const tablero = (anio: number | undefined, signal?: AbortSignal) =>
  sinPc ? sinPc.tablero() : apiRequest<TableroOperaciones>(P, { signal, query: anio ? { anio } : undefined })
export const detalle = (packingId: string, signal?: AbortSignal) =>
  sinPc ? sinPc.detalle(packingId) : apiRequest<DetalleOperaciones>(`${P}/packing/${encodeURIComponent(packingId)}`, { signal })
/** `base`: el `actualizado_at` que se vio al abrir; si otro guardó antes, el servidor responde 409 y no pisa nada. */
export const guardar = (packingId: string, campos: Partial<CamposRegistro>, base: string | null) =>
  sinPc ? sinPc.guardar(packingId, campos, base ?? '') : apiRequest<Registro>(`${P}/packing/${encodeURIComponent(packingId)}`, { method: 'POST', body: { ...campos, base: base ?? '' } })
/** Solo una fecha, con lo demás del registro como está (el servidor guarda todo junto). */
export const ponerFecha = (p: PackingOperaciones, campo: 'fecha_real' | 'fecha_programada', fecha: string) =>
  guardar(p.packing_id, { ...p.registro, [campo]: fecha }, p.registro?.actualizado_at ?? '')
/** Deja la descarga como si no se hubiera registrado; solo queda la fecha programada (el servidor vacía lo que no se manda). */
export const retirar = (p: PackingOperaciones) =>
  guardar(p.packing_id, { fecha_programada: p.registro?.fecha_programada ?? null }, p.registro?.actualizado_at ?? '')
/** Un packing por descargar que importaciones todavía no puso en su Excel. Si ya tenía algo registrado, 409. */
export const agregar = (packingId: string, fechaProgramada: string) => guardar(packingId, { fecha_programada: fechaProgramada }, '')
/** Quita de la agenda uno agregado a mano (todo vacío: el servidor deja de contarlo). */
export const quitar = (p: PackingOperaciones) => guardar(p.packing_id, {}, p.registro?.actualizado_at ?? '')
export const reloj = (packingId: string, accion: AccionReloj) =>
  sinPc ? sinPc.reloj(packingId, accion) : apiRequest<Registro>(`${P}/packing/${encodeURIComponent(packingId)}/reloj`, { method: 'POST', body: { accion } })
