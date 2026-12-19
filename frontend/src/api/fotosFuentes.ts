import { ApiClientError, apiRequest, BASE_URL, fetchConEspera, ForbiddenError, NotAuthenticatedError } from './client'
import { emitUnauthenticated } from './authEvents'
import type { ConElMensaje, ExtrasMensaje, Leidos } from './misAvisos'
import { descargar } from './exports'
import type { SingleSearchResult } from '../types/api'

/** OBS: evidencia de la observación de calidad (carpeta propia). No es una
 * fuente TOGroup: no tiene PDF ni va a Copilot. */
export type TipoFuente = 'MAN' | 'ESPEC' | 'ALLI' | 'OBS'
export type Modo = 'packing' | 'independiente'
export type CategoriaEspec =
  | 'PLACA' | 'STICKER' | 'CAJA' | 'TABLA' | 'GRABADO' | 'ACCESORIOS' | 'ADVERTENCIAS' | 'MEDIDAS'

export const CATEGORIAS_ESPEC: CategoriaEspec[] = [
  'PLACA', 'STICKER', 'CAJA', 'TABLA', 'GRABADO', 'ACCESORIOS', 'ADVERTENCIAS', 'MEDIDAS',
]

export interface ClasificacionEspec {
  sin_placa: boolean
  nota: string
  fotos: Record<string, CategoriaEspec>
}

/** Fase 5: chips fijos de la mesa de revisión de calidad del packing --
 * nunca texto libre en los chips (ver `OBSERVACIONES_CHIPS`), solo la nota
 * de texto corto acompaña con detalle. */
export type ChipObservacion =
  | 'Accesorio faltante (CCA)' | 'Caja Rota (CCA)' | 'Observación de caja (CCA)' | 'Cambio de descripción (BIDATA)' | 'Data nueva (BIDATA)' | 'Diferencia de Diseño (ID)'
  | 'Agregar a la web (ID)' | 'Producto roto (CCA)' | 'Producto golpeado (CCA)' | 'Calidad Producto (CCA)'

/** En el orden en que se muestran (ObservacionChips los agrupa por área). */
export const OBSERVACIONES_CHIPS: ChipObservacion[] = [
  'Producto roto (CCA)', 'Producto golpeado (CCA)', 'Calidad Producto (CCA)', 'Caja Rota (CCA)', 'Observación de caja (CCA)', 'Accesorio faltante (CCA)',
  'Cambio de descripción (BIDATA)', 'Data nueva (BIDATA)',
  'Diferencia de Diseño (ID)', 'Agregar a la web (ID)',
]

/** QC-A: veredicto de calidad del modelo. Conjunto cerrado; ausente =
 * pendiente de revisar (los archivos anteriores a QC-A tampoco lo traen). */
export type Veredicto = 'CONFORME' | 'OBSERVACION'

export interface Observaciones {
  chips: ChipObservacion[]
  texto: string
  veredicto?: Veredicto
  /** Usuario de la SESIÓN que dio el veredicto (lo pone el servidor). */
  revisado_por?: string
  /** UTC, ISO 8601. */
  revisado_at?: string
  /** Solo OBSERVACION: se revisaron varias cajas y el problema estaba en algunas. Dato
   * del envío para los informes; nunca llega a Copilot. */
  cajas_revisadas?: number
  cajas_con_observacion?: number
  /** Una línea corta por motivo (2026-10-02); las revisiones anteriores solo traen `texto`. */
  detalles?: Partial<Record<ChipObservacion, string>>
}

/** Lo opcional de una observación: cajas y detalle por motivo. */
export interface Cajas {
  cajas_revisadas: string
  cajas_con_observacion: string
  detalles?: Partial<Record<ChipObservacion, string>>
}

/** "1 de 3 cajas revisadas" (o "3 cajas revisadas"); vacío sin datos -- igual que el servidor. */
export const textoCajas = (o: Observaciones) =>
  o.cajas_revisadas && o.cajas_con_observacion
    ? `${o.cajas_con_observacion} de ${o.cajas_revisadas} cajas revisadas`
    : o.cajas_revisadas ? `${o.cajas_revisadas} cajas revisadas` : ''

/** Peso y medidas del modelo; `null` = no medido. Vacío `{}` si nunca se guardó. */
export interface Medidas {
  peso_kg?: number | null
  /** "largo x ancho x alto" en cm, un solo campo. */
  medidas?: string | null
  registrado_por?: string
  /** El producto viene en varias cajas, cada una con lo suyo; `peso_kg` es entonces la suma. */
  cajas?: CajaProducto[]
}

export interface CajaProducto {
  id: string
  nombre: string
  peso_kg: number | null
  medidas: string | null
  /** Versión de cada foto suya entre las de Producto (ver `llegada_vs`). */
  fotos?: string[]
}

/** Quién puso, cambió, confirmó (otra persona, lo mismo) o quitó una observación; `datos` es lo que puso o lo que quitó. */
export interface CambioObservacion {
  usuario: string
  fecha: string
  accion: 'PUSO' | 'CAMBIO' | 'CONFIRMO' | 'QUITO'
  datos: Partial<Observaciones>
}

/** Fase 6: `versiones[i]` es la versión (`mtime_ns` como texto) de la foto
 * que se MUESTRA en el índice `i` -- pasarla a `miniaturaUrl` arma una URL
 * `immutable`. Cambia sola cuando llega una corregida o se reordena, aunque
 * el nombre de archivo no cambie. */
export interface EstadoCaptura {
  MAN: { fotos: number; importado: boolean; versiones: (string | null)[] }
  /** `categorias[i]` es la categoría (o `null`) de la foto en el índice `i`
   * -- se pone/cambia DESPUÉS de subir, nunca al momento de la toma. */
  ESPEC: {
    fotos: number; importado: boolean; versiones: (string | null)[]
    clasificacion: ClasificacionEspec; categorias: (CategoriaEspec | null)[]
  }
  ALLI: { fotos: number; importado: boolean; versiones: (string | null)[] }
  /** Opcional: un backend sin reiniciar todavía no lo manda. */
  OBS?: { fotos: number; importado: boolean; versiones: (string | null)[] }
  /** Fase 5: de toda la captura, no solo de ESPEC. */
  observaciones: Observaciones
  medidas?: Medidas
  /** Videos del modelo (`VIDEO/`), sin recodificar. `versiones`: para la URL que el celular guarda. */
  VIDEO?: { videos: number; versiones?: (string | null)[] }
  /** Videos de evidencia de la observación (`OBS/videos/`). Opcional: un backend sin reiniciar no lo manda. */
  VIDEO_OBS?: { videos: number; versiones?: (string | null)[] }
  existe_en_bd?: boolean
}

/** Solo la respuesta de `agregarFoto`: `indice_agregado` es la posición de
 * ESA foto -- en modo packing varios dispositivos suben al mismo modelo sin
 * candado, así que `estado[tipo].fotos - 1` recalculado más tarde podría
 * apuntar a la foto de otro dispositivo. */
export interface EstadoTrasAgregar extends EstadoCaptura {
  indice_agregado: number
}

/** `modelo` es siempre el RESUELTO (fase 2.1) -- `verCandado`/`tomarCandado`
 * aceptan un código crudo (modelo o SKU) y resuelven contra ZK antes de
 * tocar cualquier candado; nunca hay que usar el texto que tipeó el usuario
 * para nada más que esta primera llamada. */
export interface CandadoEstado {
  modelo: string
  tomado: boolean
  mio?: boolean
  device_id?: string
  tomado_at?: string
}

export interface ResolucionCodigo {
  codigo: string
  modelo: string | null
  error: string | null
}

/** Coordenadas de la captura: packing exige prefijo+número, independiente no
 * necesita nada más (el candado ya resuelve la carpeta del lado del servidor). */
export interface CapturaParams {
  modo: Modo
  prefijo?: string
  numero?: number
}

const query = ({ prefijo, numero }: CapturaParams) => ({ prefijo, numero })
const base = ({ modo }: CapturaParams, modelo: string) =>
  `/api/fotos-fuentes/${modo}/${encodeURIComponent(modelo)}`

export const listarModelosPacking = (prefijo: string, numero: number) =>
  apiRequest<{ modelos: string[] }>(`/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}`)

export type EstadoTarjeta = 'rojo' | 'verde' | 'ambar'

/** Fase 3, Tanda B: una tarjeta por modelo NEW del packing, en el orden de
 * ZK_ORDENAMIENTO.xlsx (no el del packing) -- `excel_row: null` = sin fila
 * en ZK, va al final. `tiene_referencia`/`tiene_llegada` evitan pedir una
 * imagen que no existe (Fase 5: dos fotos separadas, ver `fotoReferenciaUrl`/
 * `fotoLlegadaUrl`). `estado`: color de la mesa de revisión de calidad,
 * calculado en el servidor sobre la captura de ESTE packing (nunca sobre
 * `man`/`espec`/`alli`, que siguen siendo de la ÚLTIMA captura, sin cambios
 * desde Fase 4). */
/** Hoja GNRL del Excel DESCARGA CONTENEDORES (cantidades sumadas si el modelo se repite). */
export interface ImportacionModelo {
  descripcion: string | null
  unidad: string | null
  cantidad: number | null
  cajas: number | null
  por_caja: number | null
  largo: number | null
  ancho: number | null
  alto: number | null
  peso_caja: number | null
  peso_unidad: number | null
  nota: string | null
  filas: number
}

export interface TarjetaCatalogo {
  modelo: string
  sku: string | null
  descripcion: string | null
  excel_row: number | null
  tiene_referencia: boolean
  tiene_llegada: boolean
  /** Fase 6: `mtime_ns` de la foto fuente, como texto -- pasar tal cual a
   * `fotoReferenciaUrl`/`fotoLlegadaUrl` arma una URL `immutable` cacheable
   * un año. `null` si `tiene_referencia`/`tiene_llegada` es `false`. */
  referencia_v: string | null
  llegada_v: string | null
  /** Pasarela (2026-10-12): la versión de CADA foto de Referencia / Llegó, en orden (la 0 repite
   * `*_v`). Opcional: un backend sin reiniciar todavía no lo manda (entonces hay a lo sumo una). */
  referencia_vs?: (string | null)[]
  llegada_vs?: (string | null)[]
  estado: EstadoTarjeta
  observaciones: Observaciones
  /** Evidencia de la observación en ESTE packing (fotos OBS en orden + videos), para verla en la
   * tarjeta (2026-11-28). Opcional: un backend sin reiniciar todavía no la manda. */
  evidencia?: { versiones: (string | null)[]; videos: number }
  medidas?: Medidas
  /** Lo que dice importaciones de este modelo en este packing (hoja GNRL). Opcional: backend viejo. */
  importacion?: ImportacionModelo | null
  /** Medida ya tomada en otro packing (solo si en éste todavía no se midió). */
  medidas_previas?: (Medidas & { origen: string }) | null
  /** Fase 6: si este modelo está marcado NEW hoy -- en la vista "Solo
   * nuevos" siempre es `true` (es lo que la filtra); en "Todos" distingue
   * cuáles son nuevos de los que no. */
  es_new: boolean
  /** Repuesto ("-SP-" o FAMILIA de repuestos en ZK): calidad no lo revisa, el visor lo oculta. */
  es_repuesto?: boolean
  /** Conteo por tipo de la última captura (packing o independiente) -- 0 si
   * nunca se capturó. */
  man: number
  espec: number
  alli: number
  /** Videos de la misma captura. Opcional: un backend sin reiniciar todavía no lo manda. */
  video?: number
  /** Fotos de fuentes (MAN+ESPEC+ALLI) de la captura de ESTE packing. */
  fotos_packing: number
}

/** Sin MÁS de dos fotos de fuentes en el packing no se puede revisar un modelo
 * (2026-10-02). Lo hace cumplir el servidor (`MIN_FOTOS_VEREDICTO`); acá solo se avisa. */
export const MIN_FOTOS_VEREDICTO = 3

/** `todos`: Fase 6 -- por defecto (false) solo los modelos NEW de hoy
 * (comportamiento de siempre); `true` trae TODOS los modelos del packing,
 * NEW o no (la columna NEW se vuelve opcional del lado del servidor). */
/** Una llegada de un modelo en un packing (historial, 2026-11-07): la tarjeta del visor con los
 * conteos de ESE packing, cuándo se empezó a fotografiar y su evidencia. */
export interface LlegadaHistorial {
  packing_id: string
  prefijo: string
  numero: number
  /** Cuándo se creó la captura de ese packing (ISO, hora de la PC servidora). */
  creada_at: string | null
  tarjeta: TarjetaCatalogo
  evidencia: { fotos: number; videos: number }
}

export const historialLlegadas = (q: string) =>
  apiRequest<{ q: string; resultados: LlegadaHistorial[]; modelos: number; recortado: boolean }>(
    '/api/fotos-fuentes/historial', { query: { q } },
  )

/** Ficha técnica de un modelo en solo lectura, para todos los que revisan packings. */
export const fichaPacking = (modelo: string, signal?: AbortSignal) =>
  apiRequest<SingleSearchResult>('/api/fotos-fuentes/ficha', { query: { modelo }, signal })

export const catalogoPacking = (prefijo: string, numero: number, todos = false) =>
  apiRequest<{ tarjetas: TarjetaCatalogo[] }>(`/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/catalogo`, {
    query: todos ? { todos: 1 } : undefined,
  })

/** Para un <img src> directo, igual que `miniaturaUrl`. "Referencia"
 * (antigua): Fase 7, la foto real del repositorio SAFARI/AUTOPARTES por SKU
 * -- nunca una foto de BIGDATA.
 * `v`: pasar `referencia_v` de la tarjeta del catálogo -- con `v`, la URL
 * queda `immutable` (cacheable un año); sin él, cache corta de siempre. */
export const fotoReferenciaUrl = (modelo: string, grande = false, v?: string | null, original = false, i = 0) => {
  const url = new URL(`/api/fotos-fuentes/catalogo/${encodeURIComponent(modelo)}/referencia`, BASE_URL)
  if (grande) url.searchParams.set('grande', 'true')
  if (original) url.searchParams.set('original', 'true') // el archivo sin reducir (visor a tamaño original)
  if (v) url.searchParams.set('v', v)
  if (i > 0) url.searchParams.set('i', String(i)) // foto N de la pasarela (la 0 es la de siempre)
  return url.toString()
}

/** "Llegó" (nueva): la PRIMERA foto de Producto de la captura de ESTE
 * packing puntual -- nunca la última captura global. `v`: ver `fotoReferenciaUrl`. */
export const fotoLlegadaUrl = (
  prefijo: string, numero: number, modelo: string, grande = false, v?: string | null, original = false, i = 0,
) => {
  const url = new URL(
    `/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/catalogo/${encodeURIComponent(modelo)}/llegada`,
    BASE_URL,
  )
  if (grande) url.searchParams.set('grande', 'true')
  if (original) url.searchParams.set('original', 'true') // el archivo sin reducir (visor a tamaño original)
  if (v) url.searchParams.set('v', v)
  if (i > 0) url.searchParams.set('i', String(i)) // foto N de la pasarela (la 0 es la de siempre)
  return url.toString()
}

/** Tiempo real simple: `firma` cambia cuando cambia algo del packing (fotos, veredictos) y
 * `revisando` dice quién MÁS tiene abierto cada modelo ahora. */
export interface EstadoVivoPacking { firma: string; revisando: Record<string, string[]> }

export const vivoPacking = (prefijo: string, numero: number) =>
  apiRequest<EstadoVivoPacking>(`/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/vivo`)

/** "Estoy revisando este modelo" (se repite cada ~20 s); `salir` lo quita. Solo avisa, no bloquea. */
export const marcarRevisando = (prefijo: string, numero: number, modelo: string, salir = false) =>
  apiRequest<{ ok: boolean }>(
    `/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/revisando/${encodeURIComponent(modelo)}`,
    { method: 'POST', query: salir ? { salir: 'true' } : undefined },
  )

/** Descarga binaria (PDF) de un GET de este router. No pasa por `apiRequest`
 * (que hace `response.json()`), pero sí usa los mismos errores tipados y
 * `descargar` de exports.ts. El nombre de archivo lo arma el servidor (ya
 * saneado) -- acá solo se toma de Content-Disposition si es seguro, si no se
 * usa `nombreAlterno`. */
export async function descargarBinario(
  ruta: string, query: Record<string, string> | undefined, nombreAlterno: string, cuerpo?: unknown,
): Promise<void> {
  const url = new URL(ruta, BASE_URL)
  for (const [clave, valor] of Object.entries(query ?? {})) url.searchParams.set(clave, valor)
  let response: Response
  try {
    response = await fetchConEspera(url.toString(), cuerpo === undefined
      ? { credentials: 'include' }
      : { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) })
  } catch (err) {
    if (err instanceof ApiClientError) throw err // el candado de la mascota (client.ts)
    throw new ApiClientError(0, 'SIN_CONEXION', 'No se pudo conectar con el backend. Verifica que esté en ejecución.')
  }
  if (!response.ok) {
    // El error SÍ viene en JSON (envoltorio estándar); solo el éxito es binario.
    let codigo = `HTTP_${response.status}`
    let mensaje = `No se pudo descargar el archivo (HTTP ${response.status}).`
    try {
      const primero = (await response.json())?.errors?.[0]
      if (primero) { codigo = primero.codigo ?? codigo; mensaje = primero.mensaje ?? mensaje }
    } catch {
      // Sin JSON: se conserva el mensaje genérico de arriba.
    }
    if (response.status === 401) { emitUnauthenticated(); throw new NotAuthenticatedError(401, codigo, mensaje) }
    if (response.status === 403) throw new ForbiddenError(403, codigo, mensaje)
    throw new ApiClientError(response.status, codigo, mensaje)
  }
  const deCabecera = response.headers.get('content-disposition')?.match(/filename="([^"]+)"/)?.[1]
  const fileName = deCabecera && /^[A-Za-z0-9._-]+$/.test(deCabecera) ? deCabecera : nombreAlterno
  descargar({ blob: await response.blob(), fileName })
}

/** Versiones de peso de un informe (2026-10-09): `original` es el PDF de siempre;
 * `medio` y `bajo` llevan las fotos más livianas (nunca un ZIP). */
export type CalidadInforme = 'original' | 'medio' | 'bajo'

export interface OpcionPesoInforme {
  calidad: CalidadInforme
  etiqueta: string
  bytes: number
  /** false = estimado (se calcula sin armar el PDF). */
  exacto: boolean
}

/** Lo que pesaría cada versión del informe; solo vienen las más livianas que la original. */
export const opcionesPesoInforme = async (
  prefijo: string, numero: number, informe: 'marketing' | 'calidad',
  { areas = [], todos = false, repuestos = false }: { areas?: AreaInforme[]; todos?: boolean; repuestos?: Repuestos } = {},
  signal?: AbortSignal,
) =>
  (await apiRequest<{ opciones: OpcionPesoInforme[] }>(
    `/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/informe-opciones`,
    { query: { informe, ...(areas.length ? { area: areas.join(',') } : {}), ...(todos ? { todos: 'true' } : {}), ...(repuestos ? { repuestos: String(repuestos) } : {}) },
      signal },
  )).opciones

/** QC-B: informe PDF de control de calidad del packing (portada, observaciones
 * con evidencia, conformes y pendientes). Con hojas pendientes el servidor lo
 * marca PARCIAL (portada, pie de cada página y nombre del archivo). `todos`:
 * mismo alcance que la vista (solo NEW o todos los modelos). */
export const descargarInformePacking = (
  prefijo: string, numero: number, todos: boolean, calidad: CalidadInforme = 'original', repuestos: Repuestos = false,
) =>
  descargarBinario(
    `/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/informe`,
    { ...(todos ? { todos: 'true' } : {}), ...(calidad !== 'original' ? { calidad } : {}), ...(repuestos ? { repuestos: String(repuestos) } : {}) },
    `Informe_calidad_${prefijo}-${numero}.pdf`.replace(/[^A-Za-z0-9._-]+/g, '_'),
  )

export type AreaInforme = 'CCA' | 'BIDATA' | 'ID'

/** Repuestos en vista e informes: false = fuera, true = incluidos, 'solo' = solo repuestos (2026-11-03). */
export type Repuestos = boolean | 'solo'

/** Lo editado en la vista previa del informe (2026-10-07). Ausente = el texto de
 * siempre; vacío = se quita. Solo va en el PDF: nunca cambia lo guardado. */
export interface TextosInforme {
  titulo?: string
  subtitulo?: string
  modelos?: Record<string, ModeloEditado>
}

/** `quitado`: el modelo no va en este PDF; `fotos_quitadas`: `clave` de las fotos que no van (2026-11-19). */
export interface ModeloEditado {
  encabezado?: string; etiqueta?: string; notas?: string[]; quitado?: boolean; fotos_quitadas?: string[]
}

/** PDF horizontal "Producto nuevo & observaciones": una página por modelo, con las
 * fotos sin recomprimir. `areas`: solo los modelos con observaciones de esas áreas;
 * sin ellas, completo. `textos`: lo editado en la vista previa. */
export const descargarInformeMarketing = (
  prefijo: string, numero: number, areas: AreaInforme[] = [], textos?: TextosInforme, calidad: CalidadInforme = 'original',
  repuestos: Repuestos = false,
) =>
  descargarBinario(
    `/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/informe-marketing`,
    { ...(areas.length ? { area: areas.join(',') } : {}), ...(calidad !== 'original' ? { calidad } : {}), ...(repuestos ? { repuestos: String(repuestos) } : {}) },
    `Informe_marketing_${prefijo}-${numero}${areas.map((a) => `_${a}`).join('')}.pdf`.replace(/[^A-Za-z0-9._-]+/g, '_'),
    textos === undefined ? undefined : { textos },
  )

/** Un texto de la hoja, en píxeles de la página (A4 apaisado a 150 ppp). `anchor`
 * como en el PDF: "ms" centrado sobre la línea base, "ls" a la izquierda, "rs" a la
 * derecha, "mm" centrado en el medio. */
export interface TextoHoja {
  clave: 'titulo' | 'subtitulo' | 'encabezado' | 'etiqueta' | 'hoja' | 'nota' | 'sin_fotos' | 'observacion' | 'pie' | 'parcial'
  texto: string
  x: number
  y: number
  anchor: 'ms' | 'ls' | 'rs' | 'mm'
  tam: number
  color: string
  nota: number | null
}

export interface FotoHoja { tipo: TipoFuente; indice: number; v: string | null; clave: string; x: number; y: number; w: number; h: number }

export interface HojaInforme {
  indice: number
  modelo: string
  parte: number
  partes: number
  notas_recortadas: boolean
  textos: TextoHoja[]
  fotos: FotoHoja[]
}

export interface ModeloInforme {
  modelo: string
  sku: string
  encabezado: string
  encabezado_original: string
  etiqueta: string
  etiqueta_original: string
  notas: string[]
  notas_originales: string[]
}

export interface VistaPreviaInforme {
  ancho: number
  alto: number
  parcial: boolean
  nombre: string
  areas: AreaInforme[]
  portada: { titulo: string; titulo_original: string; subtitulo: string; subtitulo_original: string }
  modelos: ModeloInforme[]
  paginas: HojaInforme[]
}

/** Cada hoja tal cual saldrá en el PDF (misma maqueta del servidor), con los textos editados. */
export const vistaPreviaInforme = (
  prefijo: string, numero: number, areas: AreaInforme[], textos: TextosInforme, signal?: AbortSignal, repuestos: Repuestos = false,
) =>
  apiRequest<VistaPreviaInforme>(`/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/informe-marketing/vista-previa`, {
    method: 'POST', query: { ...(areas.length ? { area: areas.join(',') } : {}), ...(repuestos ? { repuestos: String(repuestos) } : {}) },
    body: { textos }, signal,
  })

/** Excel de pesos y medidas del packing (uno por packing, siempre al día). */
export const descargarExcelPesosMedidas = (prefijo: string, numero: number) =>
  descargarBinario(
    `/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/pesos-medidas`,
    undefined, `PESOS_MEDIDAS_${prefijo}-${numero}.xlsx`.replace(/[^A-Za-z0-9._-]+/g, '_'),
  )

export const verCandado = (modelo: string) =>
  apiRequest<CandadoEstado>(`/api/fotos-fuentes/candado/${encodeURIComponent(modelo)}`)

/** `nueva`: fase 3 -- por defecto (false) continúa la última captura
 * independiente ya existente para el modelo, si hay una; `true` ("Empezar
 * captura nueva" en la interfaz) fuerza una carpeta distinta. */
export const tomarCandado = (modelo: string, nueva = false) =>
  apiRequest<CandadoEstado>(`/api/fotos-fuentes/candado/${encodeURIComponent(modelo)}/tomar`, {
    method: 'POST', query: { nueva },
  })

export const liberarCandado = (modelo: string, forzar = false) =>
  apiRequest<{ liberado: boolean }>(`/api/fotos-fuentes/candado/${encodeURIComponent(modelo)}/liberar`, {
    method: 'POST', query: { forzar },
  })

/** Modo masivo (fase 2.1): resuelve varios Modelo/SKU contra ZK de una --
 * nunca toca ningún candado, solo lectura. */
export const resolverCodigosIndependiente = (codigos: string[]) =>
  apiRequest<{ resultados: ResolucionCodigo[] }>('/api/fotos-fuentes/independiente/resolver', {
    method: 'POST', body: { codigos },
  })

export const verEstado = (p: CapturaParams, modelo: string) =>
  apiRequest<EstadoCaptura>(base(p, modelo), { query: query(p) })

/** `motivo` (solo OBS): el motivo de observación del que es evidencia la foto. */
// Una subida colgada (red que se cae a medias) no puede dejar la cola esperando para siempre: al
// vencer, la petición falla como "sin conexión" y la cola la reintenta. Lo más lento medido fue 64 s.
const TOPE_FOTO_MS = 4 * 60_000
const TOPE_VIDEO_MS = 15 * 60_000
//: Una foto o un video que deja de subir 30 s se corta y la cola lo reintenta (ver `subirVigilando`).
const SIN_AVANCE_MS = 30_000
const conTiempo = (ms: number) => (typeof AbortSignal !== 'undefined' && 'timeout' in AbortSignal ? AbortSignal.timeout(ms) : undefined)

/** `fotoId`: identificador de ESTA foto elegido por el cliente. Si el servidor ya la recibió
 * (la respuesta se perdió y se reintenta), devuelve la misma posición en vez de duplicarla. */
export const agregarFoto = (
  p: CapturaParams, modelo: string, tipo: TipoFuente, foto: Blob, categoria?: string, motivo?: ChipObservacion, fotoId?: string, caja?: string,
) =>
  apiRequest<EstadoTrasAgregar>(`${base(p, modelo)}/${tipo}`, {
    method: 'POST', body: foto, signal: conTiempo(TOPE_FOTO_MS), sinAvanceMs: SIN_AVANCE_MS,
    query: { ...query(p), categoria, motivo, foto_id: fotoId, caja },
  })

/** Fase 2 (escáner en vivo): versión con corrección de perspectiva/contraste
 * de una foto YA subida -- `indice` es el `indice_agregado` que devolvió
 * `agregarFoto` para esa misma foto, nunca uno recalculado aparte. */
export const guardarCorregida = (p: CapturaParams, modelo: string, tipo: TipoFuente, indice: number, foto: Blob) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/${tipo}/${indice}/corregida`, { method: 'POST', body: foto, signal: conTiempo(TOPE_FOTO_MS), sinAvanceMs: SIN_AVANCE_MS, query: query(p) })

export const eliminarFoto = (p: CapturaParams, modelo: string, tipo: TipoFuente, indice: number) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/${tipo}/eliminar/${indice}`, { method: 'POST', query: query(p) })

/** Fase 3: reordena dos fotos ADYACENTES ya subidas ("arriba"/"abajo"). */
export const moverFoto = (p: CapturaParams, modelo: string, tipo: TipoFuente, indice: number, hacia: 'arriba' | 'abajo') =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/${tipo}/${indice}/mover`, { method: 'POST', query: { ...query(p), hacia } })

/** Fase 4: reclasifica una foto YA SUBIDA a otro grupo -- rearma los 2 PDF,
 * lleva su `corregida` si tiene, nunca inventa categoría al entrar a ESPEC. */
export const moverAGrupo = (p: CapturaParams, modelo: string, tipo: TipoFuente, indice: number, tipoDestino: TipoFuente) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/${tipo}/${indice}/mover-a-grupo`, {
    method: 'POST', query: { ...query(p), tipo_destino: tipoDestino },
  })

/** Fase 4: pone/cambia/borra (`categoria` vacío) la categoría de una foto
 * ESPEC ya subida -- ya no se elige al momento de la toma. */
export const establecerCategoriaEspec = (p: CapturaParams, modelo: string, indice: number, categoria: CategoriaEspec | '') =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/ESPEC/${indice}/categoria`, {
    method: 'POST', query: { ...query(p), categoria: categoria || undefined },
  })

export const importarManualPdf = (p: CapturaParams, modelo: string, pdf: Blob) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/MAN/pdf`, { method: 'POST', body: pdf, query: query(p) })

export const guardarNotaEspec = (p: CapturaParams, modelo: string, sinPlaca: boolean, nota: string) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/ESPEC/nota`, {
    method: 'POST', query: query(p), body: { sin_placa: sinPlaca, nota },
  })

/** Fase 5: observaciones de calidad al recibir (mesa de revisión del
 * packing) -- chips fijos + nota corta, de toda la captura (no solo ESPEC). */
export const guardarObservaciones = (p: CapturaParams, modelo: string, chips: ChipObservacion[], texto: string) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/observaciones`, {
    method: 'POST', query: query(p), body: { chips, texto },
  })

/** QC-A: veredicto de calidad de UN modelo. CONFORME = sin chips ni nota;
 * OBSERVACION exige al menos un chip (el servidor lo valida). Quién revisó y
 * cuándo lo decide el servidor, nunca se manda desde acá. PENDIENTE quita la
 * revisión hecha por error (el modelo vuelve a pendiente). */
export const guardarVeredicto = (
  p: CapturaParams, modelo: string, veredicto: Veredicto | 'PENDIENTE', chips: ChipObservacion[], texto: string, cajas?: Cajas,
) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/veredicto`, {
    method: 'POST', query: query(p), body: { veredicto, chips, texto, ...cajas },
  })

/** Historial de observaciones de ESTA captura, del más nuevo al más viejo. Solo lectura. */
export const historialObservaciones = (p: CapturaParams, modelo: string, signal?: AbortSignal) =>
  apiRequest<CambioObservacion[]>(`${base(p, modelo)}/observaciones/historial`, { query: query(p), signal })

/** Peso y medidas de UN modelo (vacío = no medido). En packing el servidor
 * deja al día el Excel de pesos y medidas del packing. `cajas`: viene en varias (`[]` = volvió a una sola). */
export const guardarMedidas = (
  p: CapturaParams, modelo: string,
  m: { peso_kg: string; medidas: string; cajas?: { id: string; nombre: string; peso_kg: string; medidas: string }[] },
) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/medidas`, { method: 'POST', query: query(p), body: m })

/** Video grabado con la cámara del celular, crudo (el servidor lo reconoce por sus bytes). */
/** Un video es de Producto (`VIDEO/`) o de Evidencia de la observación (`OBS/videos/`). */
export type GrupoVideo = 'VIDEO' | 'OBS'
const grupoQuery = (grupo: GrupoVideo) => (grupo === 'VIDEO' ? undefined : grupo)

export const agregarVideo = (p: CapturaParams, modelo: string, video: Blob, fotoId?: string, grupo: GrupoVideo = 'VIDEO') =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/VIDEO`, {
    method: 'POST', body: video, signal: conTiempo(TOPE_VIDEO_MS), sinAvanceMs: SIN_AVANCE_MS,
    query: { ...query(p), foto_id: fotoId, grupo: grupoQuery(grupo) },
  })

export const eliminarVideo = (p: CapturaParams, modelo: string, indice: number, grupo: GrupoVideo = 'VIDEO') =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/VIDEO/eliminar/${indice}`, {
    method: 'POST', query: { ...query(p), grupo: grupoQuery(grupo) },
  })

/** Pasa un video ya subido entre Producto y Evidencia. */
export const moverVideo = (p: CapturaParams, modelo: string, indice: number, grupo: GrupoVideo, destino: GrupoVideo) =>
  apiRequest<EstadoCaptura>(`${base(p, modelo)}/VIDEO/${indice}/mover-a-grupo`, {
    method: 'POST', query: { ...query(p), grupo, destino },
  })

/** Para un <video src> directo, igual que `miniaturaUrl`. Con `v` (la versión del estado) el
 * celular lo guarda: verlo otra vez no lo vuelve a bajar. */
export const videoUrl = (p: CapturaParams, modelo: string, indice: number, v?: string | null, grupo: GrupoVideo = 'VIDEO') => {
  const url = new URL(`${base(p, modelo)}/VIDEO/${indice}`, BASE_URL)
  if (p.prefijo) url.searchParams.set('prefijo', p.prefijo)
  if (p.numero !== undefined) url.searchParams.set('numero', String(p.numero))
  if (grupo !== 'VIDEO') url.searchParams.set('grupo', grupo)
  if (v) url.searchParams.set('v', v)
  return url.toString()
}

/** Para un <img src> directo -- nunca pasa por `apiRequest` (el navegador ya
 * manda la cookie de sesión solo en una petición del mismo origen). */
/** `v`: Fase 6 -- pasar `estado[tipo].versiones[indice]`. Con `v`, la URL
 * queda `immutable` (cacheable un año); sin él, `no-store` como siempre. */
export const miniaturaUrl = (p: CapturaParams, modelo: string, tipo: TipoFuente, indice: number, v?: string | null, grande = false) => {
  const url = new URL(`${base(p, modelo)}/${tipo}/${indice}/miniatura`, BASE_URL)
  if (p.prefijo) url.searchParams.set('prefijo', p.prefijo)
  if (p.numero !== undefined) url.searchParams.set('numero', String(p.numero))
  if (v) url.searchParams.set('v', v)
  if (grande) url.searchParams.set('grande', 'true') // 400 px (vista previa del informe)
  return url.toString()
}

/** La foto tal como está guardada (hasta 2000 px por lado), sin reducir: es lo que
 * abre el visor a tamaño original. `v`: igual que `miniaturaUrl`. */
export const fotoOriginalUrl = (p: CapturaParams, modelo: string, tipo: TipoFuente, indice: number, v?: string | null) => {
  const url = new URL(`${base(p, modelo)}/${tipo}/${indice}/original`, BASE_URL)
  if (p.prefijo) url.searchParams.set('prefijo', p.prefijo)
  if (p.numero !== undefined) url.searchParams.set('numero', String(p.numero))
  if (v) url.searchParams.set('v', v)
  return url.toString()
}

export type FotosPorHoja = 1 | 4 | 9

/** PDF (A4) con las fotos guardadas de `tipos`, en ese orden, `porHoja` por hoja y
 * cada una con su etiqueta («Producto 3»). Lo arma el servidor; solo lee. */
export const exportarPdf = (p: CapturaParams, modelo: string, tipos: TipoFuente[], porHoja: FotosPorHoja) =>
  descargarBinario(`${base(p, modelo)}/exportar-pdf`, {
    tipos: tipos.join(','), por_hoja: String(porHoja),
    ...(p.prefijo ? { prefijo: p.prefijo } : {}), ...(p.numero !== undefined ? { numero: String(p.numero) } : {}),
  }, `${modelo}_fotos.pdf`.replace(/[^A-Za-z0-9._-]+/g, '_'))

/** Chat del packing: un mensaje del equipo, opcionalmente sobre un modelo. */
export interface MensajeChat extends ExtrasMensaje {
  id: number
  modelo: string | null
  usuario: string
  texto: string
  /** UTC, ISO 8601. */
  creado_at: string
}

export const listarChat = (prefijo: string, numero: number) =>
  apiRequest<{ mensajes: MensajeChat[]; leidos?: Leidos }>(`/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/chat`)

/** Quién escribe lo pone el servidor (la sesión), nunca se manda desde acá. */
export const enviarChat = (prefijo: string, numero: number, texto: string, modelo: string | undefined, clienteId: string, con: ConElMensaje) =>
  apiRequest<MensajeChat>(`/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/chat`, {
    method: 'POST', body: { texto, modelo, cliente_id: clienteId, ...con },
  })

/** Avisos del chat en este dispositivo (equipo de calidad y administradores). */
export const obtenerClavePush = () => apiRequest<{ public_key: string }>('/api/fotos-fuentes/push/clave')

export const registrarPushChat = (subscription: PushSubscriptionJSON) =>
  apiRequest<{ ok: boolean }>('/api/fotos-fuentes/push/suscripcion', { method: 'POST', body: subscription })

/** Control Packing UL (2026-10-19): una fila por packing del dashboard de control. */
export interface PackingControl {
  packing_id: string
  prefijo: string
  numero: number
  emp: string | null
  proveedor: string | null
  /** Tiene carpeta en BIGDATA: estado, avance, fecha y supervisor salen del visor. */
  en_sistema: boolean
  origen: 'GTG BIDATA' | 'Revisión importada' | null
  estado: string
  /** Elegido a mano por un administrador; manda sobre el calculado. */
  estado_manual: string | null
  revisados: number | null
  total: number | null
  fecha_descarga: string | null
  supervisor: string | null
  /** Hoja del año del Excel de importaciones (fechas referenciales). Opcional: backend viejo. */
  llegada_callao?: string | null
  descarga_importaciones?: string | null
  /** Para cuándo se espera, si todavía no se descargó. Desde aquí, opcional: backend viejo. */
  descarga_prevista?: string | null
  /** false: solo se sabe que ya pasó la fecha prevista; nadie la registró ni la revisó. */
  descarga_confirmada?: boolean
  inicio_revision?: string | null
  /** El día del último veredicto, cuando ya no falta ninguno. */
  fin_revision?: string | null
  /** Modelos del packing (sin repuestos) y cuáles no tienen ficha en la base. null: no se sabe o no aplica. */
  fichas?: { total: number; faltan: FichaFaltante[] } | null
}

export interface FichaFaltante {
  modelo: string
  marca: string | null
  /** No es TOTAL ni JADEVER: su ficha se hace en «Otras marcas». */
  otra_marca: boolean
  motivo: 'NO_ESTA' | 'SIN_ESPECIFICACIONES'
  estado: 'FALTA' | 'LISTO_PARA_ENVIAR' | 'EN_IA' | 'DECIDE' | 'LISTA' | 'ERROR'
  /** El último lote donde se trabajó; null si hay que empezar. */
  batch_id: string | null
}

/** Un contenedor/factura del packing según la hoja del año ("2026"). */
export interface ContenedorImportacion {
  emp: string | null
  proveedor: string | null
  contenedores: number | null
  tipo_contenedor: number | null
  llegada_callao: string | null
  fecha_disponible: string | null
  sobre_estadia: number | null
  vencimiento: string | null
  orden_compra: string | null
  factura: string | null
  dua: string | null
  cajas: number | null
  kilos: number | null
  fecha_descarga: string | null
}

/** Lo que cambió en un packing respecto de la importación anterior. */
export interface CambiosPacking {
  entran: string[]
  salen: string[]
  cantidad: string[]
}

export function textoCambios(c: CambiosPacking) {
  return [
    c.entran.length ? `entran ${c.entran.join(', ')}` : '',
    c.salen.length ? `salen ${c.salen.join(', ')}` : '',
    c.cantidad.length ? `cambia la cantidad de ${c.cantidad.join(', ')}` : '',
  ].filter(Boolean).join(' · ')
}

export const importacionPacking = (prefijo: string, numero: number) =>
  apiRequest<{
    contenedores: ContenedorImportacion[]; cambios: CambiosPacking | null; modelos_excel: number; fuera_del_excel: string[]
  }>(`/api/fotos-fuentes/packing/${encodeURIComponent(prefijo)}/${numero}/importacion`)

/** Última importación del Excel DESCARGA CONTENEDORES (el sistema lee su propia copia). */
export interface ImportacionExcel {
  importado_por: string
  importado_at: string
  filas: number
  packings: number
  contenedores: number
  /** Líneas NEW; null: el Excel no trae esa columna (ni sin título). Ausente en las importaciones viejas. */
  nuevos?: number | null
  cambios: Record<string, CambiosPacking>
}

export const ultimaImportacionExcel = () =>
  apiRequest<ImportacionExcel | null>('/api/fotos-fuentes/importaciones/excel')

export const importarExcelImportaciones = (archivo: Blob) =>
  apiRequest<ImportacionExcel>('/api/fotos-fuentes/importaciones/excel', { method: 'POST', body: archivo })

/** GNRL con nuestros datos encima (descripción de la base, medidas y peso de calidad). */
export const descargarGnrlCorregido = (packing?: string) =>
  descargarBinario(
    `/api/fotos-fuentes/importaciones/gnrl-corregido${packing ? `?packing=${encodeURIComponent(packing)}` : ''}`,
    undefined, `GNRL_CORREGIDO${packing ? `_${packing}` : ''}.xlsx`.replace(/[^A-Za-z0-9._-]+/g, '_'),
  )

export const controlPackings = () =>
  apiRequest<{ packings: PackingControl[]; estados: string[] }>('/api/fotos-fuentes/control')

/** `null`: vuelve al estado que calcula el sistema (o al importado). Solo administradores. */
export const elegirEstadoPacking = (packingId: string, estado: string | null) =>
  apiRequest<{ ok: boolean }>(`/api/fotos-fuentes/control/${encodeURIComponent(packingId)}/estado`, {
    method: 'POST', query: estado ? { estado } : undefined,
  })
