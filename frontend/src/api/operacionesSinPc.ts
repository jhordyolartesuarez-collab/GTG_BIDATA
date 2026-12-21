// Operaciones con la PC apagada (2026-12-21; docs/OPERACIONES.md, «Sin PC»). Las pantallas son las de siempre; aquí
// cambia de dónde leen y a dónde escriben: leen la copia que dejó la PC (`operaciones_copia`) con lo que todavía espera
// en el buzón encima, y cada registro va al buzón. Al encender, la PC lo aplica en su base y lo borra de internet
// (`operaciones_service.aplicar_envio`), con la hora en que Supabase lo recibió.
// Lo que se ve aquí es una vista previa: `operacionesSinPc.casos.json` comprueba en los dos lados que da lo mismo.
import { ApiClientError } from './client'
import { rest } from './supabaseLectura'
import type {
  AccionReloj, CamposRegistro, DetalleOperaciones, Fuente, PackingOperaciones, Registro, TableroOperaciones,
} from './operaciones'

type Valor = string | number | null
type Campos = Partial<Record<keyof CamposRegistro, Valor>>
export interface EnvioDescarga {
  id: number
  creado_at: string
  usuario: string
  payload: { packing_id: string; accion?: AccionReloj; campos?: Campos; antes?: Campos }
}

const CAMPOS: (keyof CamposRegistro)[] = ['fecha_programada', 'fecha_real', 'hora_inicio', 'hora_fin', 'pausa_min', 'personas',
  'cuadrilla', 'cajas_contadas', 'cajas_danadas', 'precinto', 'equipo', 'observaciones']
const VACIO: Registro = { fecha_programada: null, fecha_real: null, hora_inicio: null, hora_fin: null, pausa_min: 0, pausa_desde: null,
  personas: null, cuadrilla: null, cajas_contadas: null, cajas_danadas: null, precinto: null, equipo: null, observaciones: null }

/** La hora de Lima de un instante, como la escribe la PC: «2026-12-22T02:10:33.500000». */
export function limaDe(instante: string | number): string {
  const lima = new Date(instante).toLocaleString('sv-SE', { timeZone: 'America/Lima' }).replace(' ', 'T')
  return `${lima}.${(/\.(\d+)/.exec(String(instante))?.[1] ?? '').padEnd(6, '0').slice(0, 6)}`
}

const normal = (c: keyof CamposRegistro, v: Valor | undefined): Valor => (c === 'pausa_min' ? v || 0 : v === '' || v == null ? null : v)
const enCurso = (r: Registro) => Boolean(r.hora_inicio && !r.hora_fin)

/** Los mismos rechazos que `operaciones_service._cambios_reloj`. */
function revisarReloj(r: Registro, accion: AccionReloj): string | null {
  if (accion === 'iniciar') return enCurso(r) ? 'La descarga ya empezó.' : r.hora_fin ? 'Esta descarga ya terminó; corrige las horas en el formulario.' : null
  if (!enCurso(r)) return 'La descarga no está en curso.'
  if (accion === 'pausar') return r.pausa_desde ? 'Ya está en pausa.' : null
  return accion === 'reanudar' && !r.pausa_desde ? 'No está en pausa.' : null
}

/** El registro después de un envío. */
export function aplicarEnvio(previo: Registro | null, e: Pick<EnvioDescarga, 'creado_at' | 'usuario' | 'payload'>): Registro {
  const cuando = limaDe(e.creado_at)
  const r: Registro = { ...VACIO, ...previo, actualizado_por: e.usuario.toUpperCase(), actualizado_at: cuando }
  const { accion, campos } = e.payload
  if (!accion) {
    const n = { ...r, ...campos } as Registro
    return n.hora_fin || !n.hora_inicio ? { ...n, pausa_desde: null } : n
  }
  const [fecha, hora] = [cuando.slice(0, 10), cuando.slice(11, 16)]
  if (accion === 'iniciar') return { ...r, fecha_real: fecha, hora_inicio: hora, hora_fin: null, pausa_min: 0, pausa_desde: null }
  if (accion === 'pausar') return { ...r, pausa_desde: cuando }
  const pausa_min = r.pausa_desde ? r.pausa_min + Math.max(0, Math.round((Date.parse(cuando) - Date.parse(r.pausa_desde)) / 60_000)) : r.pausa_min
  return { ...r, pausa_min, pausa_desde: null, ...(accion === 'terminar' ? { hora_fin: hora } : {}) }
}

/** Un packing con ese registro, al día de hoy. Lo que se calcula con horas y personas lo pone la PC al encender. */
export function conRegistro(p: PackingOperaciones, registro: Registro | null, hoy: string): PackingOperaciones {
  const programada = registro?.fecha_programada ?? p.importaciones?.fecha_descarga ?? null
  const fechas = [programada && programada < hoy ? programada : null, p.fecha_calidad].filter(Boolean).sort()
  const real = registro?.fecha_real ?? fechas[0] ?? null
  const estado = registro?.fecha_real ? (enCurso(registro) ? 'EN_CURSO' : 'DESCARGADO') : real ? 'SIN_REGISTRO' : 'PENDIENTE'
  return conMargen({
    ...p, registro, estado, fecha_programada: programada,
    programada_de_importaciones: !registro?.fecha_programada && Boolean(programada),
    fecha_descarga: real, productividad: null, puntualidad: null, dias_vs_programada: null,
  }, hoy)
}

/** La copia es de cuando se apagó la PC: los días de margen se cuentan desde hoy. */
function conMargen(p: PackingOperaciones, hoy: string): PackingOperaciones {
  const vence = /^\d{4}-\d{2}-\d{2}$/.test(p.importaciones?.vencimiento ?? '') ? p.importaciones!.vencimiento! : null
  const hecho = p.estado === 'DESCARGADO' || p.estado === 'SIN_REGISTRO'
  return {
    ...p, margen_vencimiento: hecho || !vence ? null : Math.round((Date.parse(vence) - Date.parse(hoy)) / 86_400_000),
    sobre_estadia: Boolean(vence && (hecho ? p.fecha_descarga ?? '' : hoy) > vence),
  }
}

const NUEVO = (packing_id: string): PackingOperaciones => ({
  packing_id, importaciones: null, gnrl: null, registro: null, kilos: null, fecha_programada: null, programada_de_importaciones: false,
  productividad: null, alertas: [], estado: 'PENDIENTE', fecha_calidad: null, fecha_descarga: null, dias_vs_programada: null,
  puntualidad: null, margen_vencimiento: null, sobre_estadia: false,
})
const orden = (id: string) => Number(id.slice(1, 5)) * 10_000 + Number(id.slice(6))

/** El tablero de la copia con lo que todavía espera en el buzón. */
export function juntar(copia: Omit<TableroOperaciones, 'ahora'>, envios: EnvioDescarga[], ahora: string): TableroOperaciones {
  const hoy = ahora.slice(0, 10)
  const filas = new Map([...copia.packings, ...(copia.otros ?? [])].map((p) => [p.packing_id, conMargen(p, hoy)]))
  const porPacking = new Map<string, EnvioDescarga[]>()
  for (const e of envios) porPacking.set(e.payload.packing_id, [...(porPacking.get(e.payload.packing_id) ?? []), e])
  for (const [id, suyos] of porPacking) {
    const p = filas.get(id) ?? NUEVO(id)
    // La PC ya aplicó hasta aquí y todavía no los borró de internet: contarlos otra vez duplicaría las pausas.
    const yaAplicado = suyos.map((e) => limaDe(e.creado_at)).lastIndexOf(p.registro?.actualizado_at ?? '')
    const registro = suyos.slice(yaAplicado + 1).reduce<Registro | null>(aplicarEnvio, p.registro)
    const vacio = !registro || CAMPOS.every((c) => !registro[c])
    if (vacio && !p.importaciones && !p.gnrl) filas.delete(id)
    else filas.set(id, conRegistro(p, registro, hoy))
  }
  const todas = [...filas.values()].sort((a, b) => orden(b.packing_id) - orden(a.packing_id))
  const delAnio = (p: PackingOperaciones) => Number(p.packing_id.slice(1, 5)) === copia.anio
  // Solo se copia el año en curso: no se ofrece elegir otro.
  return { ...copia, anios: [copia.anio], hoy, ahora, packings: todas.filter(delAnio), otros: todas.filter((p) => !delAnio(p)) }
}

// --- Leer y enviar ----------------------------------------------------------------------------------------------

type Copia = { datos: Omit<TableroOperaciones, 'ahora'>; actualizado_at: string }
type Extras = Pick<DetalleOperaciones, 'pesadas' | 'total_pesadas' | 'contenido'>
const COPIA_MS = 60_000
let copia: (Copia & { leida: number }) | null = null
let vistos: number[] = []
/** Cuánto se adelanta o atrasa el reloj de este equipo: se corrige con la hora que Supabase le pone a cada envío. */
let desfase = 0

async function leer(): Promise<{ copia: Copia; envios: EnvioDescarga[] }> {
  const envios = await rest<EnvioDescarga[]>('buzon', { tipo: 'eq.DESCARGA', estado: 'eq.PENDIENTE', order: 'id', select: 'id,creado_at,usuario,payload' })
  // Si uno desapareció, la PC ya lo aplicó y rehízo la copia: la guardada no vale.
  const vencida = !copia || Date.now() - copia.leida > COPIA_MS || vistos.some((id) => !envios.some((e) => e.id === id))
  if (vencida) {
    const [fila] = await rest<Copia[]>('operaciones_copia', { clave: 'eq.tablero', select: 'datos,actualizado_at' })
    if (!fila) throw new ApiClientError(404, 'SIN_COPIA', 'Todavía no hay una copia de Operaciones en internet. La PC la deja sola cuando está encendida.')
    copia = { ...fila, leida: Date.now() }
  }
  vistos = envios.map((e) => e.id)
  return { copia: copia!, envios }
}

async function tablero(): Promise<TableroOperaciones> {
  const { copia: c, envios } = await leer()
  return juntar(c.datos, envios, limaDe(Date.now() + desfase).slice(0, 19))
}

async function buscar(packingId: string): Promise<{ t: TableroOperaciones; p: PackingOperaciones | undefined }> {
  const t = await tablero()
  return { t, p: [...t.packings, ...(t.otros ?? [])].find((x) => x.packing_id === packingId) }
}

async function enviar(previo: Registro | null, payload: EnvioDescarga['payload']): Promise<Registro> {
  const [fila] = await rest<EnvioDescarga[]>('buzon', { select: 'id,creado_at,usuario,payload' },
    { tipo: 'DESCARGA', payload, cliente_id: crypto.randomUUID() })
  desfase = Date.parse(fila.creado_at) - Date.now()
  vistos = [...vistos, fila.id]
  return aplicarEnvio(previo, fila)
}

export const sinPc: Fuente = {
  tablero,
  async detalle(packingId) {
    const { t, p } = await buscar(packingId)
    if (!p) throw new ApiClientError(404, 'SIN_COPIA', `${packingId} no está en la copia de internet. Se podrá abrir cuando la PC encienda.`)
    const [extras] = await rest<{ datos: Extras }[]>('operaciones_copia', { clave: `eq.${packingId}`, select: 'datos' })
    return { ...p, ahora: t.ahora, caja_pesada_kg: t.caja_pesada_kg, ...(extras?.datos ?? { pesadas: [], total_pesadas: 0, contenido: [] }) }
  },
  /** Como el servidor: lo que no viene queda vacío, y si alguien registró algo después de abrirla, 409. */
  async guardar(packingId, campos, base) {
    const reg = (await buscar(packingId)).p?.registro ?? null
    if (base !== (reg?.actualizado_at ?? '')) {
      throw new ApiClientError(409, 'CONFLICTO', `${reg?.actualizado_por ?? 'Alguien'} cambió esta descarga mientras la editabas. Se recargó lo último; revisa y vuelve a guardar.`)
    }
    const valor = (de: object | null, c: keyof CamposRegistro) => normal(c, (de as Campos | null)?.[c])
    const cambiados = CAMPOS.filter((c) => valor(campos, c) !== valor(reg, c))
    if (!cambiados.length) return reg ?? VACIO
    return enviar(reg, {
      packing_id: packingId, campos: Object.fromEntries(cambiados.map((c) => [c, valor(campos, c)])),
      antes: Object.fromEntries(cambiados.map((c) => [c, valor(reg, c)])),
    })
  },
  async reloj(packingId, accion) {
    const reg = (await buscar(packingId)).p?.registro ?? null
    const problema = revisarReloj(reg ?? VACIO, accion)
    if (problema) throw new ApiClientError(400, 'RELOJ', problema)
    return enviar(reg, { packing_id: packingId, accion })
  },
}

/** Para el aviso de arriba: de cuándo es la copia y cuántos registros esperan a la PC. */
export async function resumen(): Promise<{ copiaDe: string; pendientes: number }> {
  const { copia: c, envios } = await leer()
  return { copiaDe: limaDe(c.actualizado_at), pendientes: envios.length }
}
