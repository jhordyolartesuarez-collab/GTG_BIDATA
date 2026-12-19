/** Bot de texto de la mascota ("Escríbeme", docs/MASCOTA.md): entiende pedidos escritos con
 * reglas, sin IA. `entender` es pura (frase -> intención); `responder` la ejecuta con la misma
 * API que usan las pantallas y la sesión de quien escribe: el servidor revalida cada permiso, así
 * que el bot nunca puede más que el rol del usuario. Nunca guarda nada: lleva, consulta y señala.
 *
 * Cómo entiende: normaliza el texto, saca los datos con patrones (modelo, packing, caso), y elige
 * la intención por frases clave tolerando una letra de error. Lo que no reconoce no lo inventa.
 * Para que entienda una forma nueva de pedir algo, se agrega su frase en SINONIMOS o VERBOS. */
import * as productsApi from '../../api/products'
import * as dashboardApi from '../../api/dashboard'
import * as almacenApi from '../../api/almacen'
import { coincide, textoBuscable, ubicacion } from '../../features/almacen/comun'
import { itemsVisibles, NAV_ITEMS } from '../layout/navItems'
import { buildProductEditUrl, buildTechnicalSheetUrl } from '../../utils/productRoutes'
import { normalizar } from './pantalla'

export type AccionMascota =
  | { tipo: 'navegar'; ruta: string }
  | { tipo: 'senalar'; texto: string; explicacion: string }

export type QueDeProducto = 'resumen' | 'falta' | 'ficha' | 'editar' | 'historial'

export type Intencion =
  | { tipo: 'ayuda' }
  | { tipo: 'ir'; ruta: string }
  | { tipo: 'producto'; que: QueDeProducto; modelo: string }
  | { tipo: 'sku'; que: QueDeProducto; sku: string }
  | { tipo: 'packing'; prefijo: string; numero: number; modelo?: string }
  | { tipo: 'fichas_packing'; prefijo: string; numero: number }
  | { tipo: 'repuestos'; q: string }
  | { tipo: 'senalar'; texto: string }
  | { tipo: 'nada' }

export interface Respuesta {
  texto: string
  acciones?: AccionMascota[]
  botones?: { etiqueta: string; ruta: string }[]
  /** false = no se entendió con reglas (el chat le pasa la frase a Gemini, si está encendido). */
  entendido?: false
}

/** Otras formas de nombrar cada pantalla del menú, además de su etiqueta. */
const SINONIMOS: Record<string, string[]> = {
  '/': ['dashboard', 'inicio', 'tablero general', 'resumen general', 'panel'],
  '/buscar': ['buscar', 'buscador', 'busqueda'],
  '/productos': ['lista', 'listado', 'productos', 'catalogo'],
  '/productos-grilla': ['grilla', 'edicion masiva'],
  '/agregar': ['agregar', 'alta de productos', 'nuevo producto'],
  '/historial': ['historial', 'guardados', 'operaciones guardadas'],
  '/operaciones': ['operaciones', 'descargas', 'tablero de descargas', 'contenedores'],
  '/operaciones/agenda': ['agenda', 'por descargar', 'vencimiento', 'sobre estadia'],
  '/operaciones/calidad': ['calidad de datos', 'datos que no cuadran', 'cajas pesadas'],
  '/administracion/fichas-togroup': ['togroup', 'fichas togroup', 'copilot', 'otras marcas', 'fichas de otras marcas'],
  '/fotos-fuentes': ['control packing', 'packing', 'packings', 'fotos de fuentes', 'fotos', 'packings descargados', 'excel de packings', 'fichas que faltan'],
  '/almacen': ['almacen', 'repuestos', 'stock'],
  '/almacen/solicitudes': ['solicitudes', 'pedidos de repuestos'],
  '/almacen/io': ['kardex', 'movimientos', 'ingresos', 'salidas'],
  '/almacen/hoja': ['hoja del almacen', 'excel del almacen', 'inventario', 'ordenar el almacen'],
  '/almacen/guia': ['guia de repuestos', 'guia de joel', 'repuestos usados', 'exportar salidas'],
  '/hibrido': ['hibrido'],
  '/administracion/actualizar-data': ['actualizar data'],
  '/administracion/importar-zk': ['importar zk'],
  '/administracion/conciliacion': ['conciliacion', 'conciliar'],
  '/administracion/migracion-columnas-calculadas': ['migracion', 'columnas calculadas'],
  '/dispositivos': ['dispositivos', 'celulares'],
  '/usuarios': ['usuarios', 'roles', 'permisos', 'quitar acceso'],
  '/estado': ['estado tecnico'],
  '/chats': ['chats', 'mensajes', 'conversaciones'],
  '/ot-garantias': ['ot en garantias', 'ordenes de trabajo', 'ot creadas', 'control de ot'],
  '/mis-avisos': ['mis avisos', 'avisos', 'notificaciones', 'silenciar', 'mi foto'],
  '/cuenta/contrasena': ['contrasena', 'cuenta', 'tema', 'modo oscuro'],
  '/ayuda': ['ayuda'],
}

const VERBOS_IR = ['lleva', 'llevame', 'ir', 'ir a', 'vamos', 'abre', 'abrir', 'abreme', 'muestrame', 'ensename', 'quiero ver', 've a']
/** Con un packing: «sube las fichas del packing 122» prepara el lote en Fichas TOGroup. */
const VERBOS_FICHAS = ['fichas', 'sube', 'subir', 'genera', 'generar', 'lote', 'togroup', 'prepara', 'preparar',
  'scrap', 'scrapea', 'scrapear', 'scrapeo']
const VERBOS_AYUDA = ['ayuda', 'ayudame', 'que puedes hacer', 'que sabes hacer', 'que haces', 'comandos', 'opciones', 'hola', 'buenas']
/** Por producto, en orden de prioridad: "corrige los errores de X" es editar, no "qué le falta". */
const VERBOS_PRODUCTO: [QueDeProducto, string[]][] = [
  ['historial', ['historial', 'guardados', 'quien guardo', 'quien cambio']],
  ['editar', ['edita', 'editar', 'editalo', 'corrige', 'corregir', 'modifica', 'modificar', 'cambia', 'cambiar']],
  ['falta', ['falta', 'faltan', 'pendiente', 'pendientes', 'error', 'errores', 'problema', 'problemas', 'incompleto']],
  ['ficha', ['ficha', 'ficha tecnica']],
]

/** Pantalla del menú que da acceso a cada destino con dato (mismo ProtectedRoute en router.tsx). */
const BASE: Record<QueDeProducto | 'packing', string> = {
  resumen: '/buscar', falta: '/buscar', ficha: '/buscar', editar: '/productos', historial: '/historial',
  packing: '/fotos-fuentes',
}

const palabras = (s: string) => normalizar(s).replace(/[^a-z0-9 ]/g, ' ').split(' ').filter(Boolean)

/** Errores para pasar de `a` a `b`: letra de más, de menos, cambiada, o dos vecinas al revés. */
function distancia(a: string, b: string): number {
  const d = Array.from({ length: a.length + 1 }, (_, i) => Array.from({ length: b.length + 1 }, (_, j) => (i ? (j ? 0 : i) : j)))
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1))
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1)
    }
  }
  return d[a.length][b.length]
}

/** Igual, o con un error en palabras de 5 letras o más (tipeo, plural). */
const parecida = (escrita: string, conocida: string) =>
  escrita === conocida || (conocida.length >= 5 && distancia(escrita, conocida) <= 1)

/** ¿Las palabras de `frase` aparecen seguidas en el texto? */
function contiene(texto: string[], frase: string): boolean {
  const f = palabras(frase)
  for (let i = 0; i + f.length <= texto.length; i++) {
    if (f.every((p, j) => parecida(texto[i + j], p))) return true
  }
  return false
}

const algunaEn = (texto: string[], frases: string[]) => frases.some((f) => contiene(texto, f))

/** La pantalla nombrada con la frase más larga ("solicitudes de repuestos" gana a "repuestos"). */
function destinoNombrado(texto: string[]): string | null {
  let mejor: { ruta: string; largo: number } | null = null
  for (const item of NAV_ITEMS) {
    for (const frase of [item.label, ...(SINONIMOS[item.to] ?? [])]) {
      const largo = palabras(frase).length
      if ((!mejor || largo > mejor.largo) && contiene(texto, frase)) mejor = { ruta: item.to, largo }
    }
  }
  return mejor?.ruta ?? null
}

/** «repuestos de bomba», «stock del ZJ5132-S», «almacén filtro de aire»: lo que sigue a la ÚLTIMA de estas
 * palabras es la búsqueda (así «almacén de repuestos», sin nada detrás, sigue siendo ir a la pantalla). */
const DISPARA_REPUESTOS = ['repuesto', 'repuestos', 'stock', 'almacen']
const CONECTORES = new Set(['de', 'del', 'con', 'para', 'que', 'tenga', 'tengan', 'diga', 'digan', 'el', 'la', 'los', 'las',
  'un', 'una', 'codigo', 'descripcion', 'sku', 'modelo', 'llamado', 'llamados'])

function busquedaDeRepuestos(texto: string): string | null {
  const t = texto.split(' ')
  for (let k = t.length - 1; k >= 0; k--) {
    if (!DISPARA_REPUESTOS.some((d) => parecida(t[k].replace(/[^a-z0-9]/g, ''), d))) continue
    let resto = t.slice(k + 1)
    while (resto.length && CONECTORES.has(resto[0])) resto = resto.slice(1)
    return resto.length ? resto.join(' ') : null
  }
  return null
}

const RE_PACKING = /\bp ?(20\d\d) ?- ?(\d{1,4})\b/
const RE_PACKING_NUMERO = /\bpacking (?:n[°º.o]? ?|numero |nro\.? ?|#)?(\d{1,4})\b/
/** El SKU es solo números (21040, 241208). */
const RE_SKU = /\b\d{4,6}\b/
/** Un código con letras y números (TWLC1256-SP-55, 8100B-S/24, TG10911576). */
const RE_MODELO = /(?<![a-z0-9])(?=[a-z0-9./-]*\d)(?=[a-z0-9./-]*[a-z])[a-z0-9][a-z0-9./-]{2,}[a-z0-9](?![a-z0-9])/
const RE_SENALAR = /^(?:donde (?:esta|estan|queda)|senala(?:me)?) (?:el |la |los |las )?(?:boton |campo |pestana )?(?:de )?(.+?)\??$/

/** Frase -> intención. Pura: sin red ni pantalla, para poder probarla frase por frase. */
export function entender(frase: string, anio = new Date().getFullYear()): Intencion {
  let texto = normalizar(frase).replace(/[¿?¡!,;]/g, ' ').replace(/\s+/g, ' ').trim()
  if (!texto) return { tipo: 'nada' }

  const packing = RE_PACKING.exec(texto)
  const packingNumero = packing ? null : RE_PACKING_NUMERO.exec(texto)
  if (packing || packingNumero) {
    texto = texto.replace((packing ?? packingNumero)![0], ' ')
    const prefijo = packing ? `P${packing[1]}` : `P${anio}`
    const numero = Number((packing ?? packingNumero)![packing ? 2 : 1])
    if (algunaEn(palabras(texto), VERBOS_FICHAS)) return { tipo: 'fichas_packing', prefijo, numero }
    const modelo = RE_MODELO.exec(texto)?.[0].toUpperCase()
    return { tipo: 'packing', prefijo, numero, modelo }
  }

  const repuestos = busquedaDeRepuestos(texto)
  if (repuestos) return { tipo: 'repuestos', q: repuestos }

  const w = palabras(texto)
  const que = VERBOS_PRODUCTO.find(([, frases]) => algunaEn(w, frases))?.[0] ?? 'resumen'
  const modelo = RE_MODELO.exec(texto)?.[0].toUpperCase()
  if (modelo) return { tipo: 'producto', que, modelo }
  const sku = RE_SKU.exec(texto)?.[0]
  if (sku) return { tipo: 'sku', que, sku }

  const destino = destinoNombrado(w)
  if (destino && algunaEn(w, VERBOS_IR)) return { tipo: 'ir', ruta: destino }
  const senalar = destino ? null : RE_SENALAR.exec(texto)
  if (senalar) return { tipo: 'senalar', texto: senalar[1] }
  if (algunaEn(w, VERBOS_AYUDA)) return { tipo: 'ayuda' }
  if (destino) return { tipo: 'ir', ruta: destino }
  return { tipo: 'nada' }
}

function ejemplos(puede: (ruta: string) => boolean): string[] {
  return [
    puede('/fotos-fuentes') && '«llévame a control packing»',
    puede('/fotos-fuentes') && '«packing 122»',
    puede('/administracion/fichas-togroup') && '«sube las fichas del packing 122»',
    puede('/buscar') && '«qué le falta a TWLC1256-SP-55»',
    puede('/buscar') && '«ficha de TWLC1256-SP-55»',
    puede('/buscar') && '«ficha 21040» (por SKU)',
    puede('/productos') && '«edita TWLC1256-SP-55»',
    puede('/almacen') && '«repuestos de bomba de agua»',
    puede('/almacen') && '«abre el kardex»',
    '«dónde está el botón Guardar»',
  ].filter((e): e is string => Boolean(e))
}

const nombreDe = (ruta: string) => NAV_ITEMS.find((i) => i.to === ruta)?.label ?? ruta
const fuera = (ruta: string): Respuesta => ({ texto: `«${nombreDe(ruta)}» no está en tu menú, así que no puedo llevarte.` })
const ir = (ruta: string, texto: string): Respuesta => ({ texto, acciones: [{ tipo: 'navegar', ruta }] })

export const responder = (frase: string, rol: string | undefined) => ejecutar(entender(frase), rol)

/** Ejecuta una intención (de las reglas o de una herramienta de Gemini) con los permisos del rol. */
export async function ejecutar(i: Intencion, rol: string | undefined): Promise<Respuesta> {
  const visibles = new Set(itemsVisibles(rol).map((x) => x.to))
  const puede = (ruta: string) => visibles.has(ruta)

  switch (i.tipo) {
    case 'nada':
      return { texto: `No te entendí. Prueba con: ${ejemplos(puede).slice(0, 4).join(', ')}.`, entendido: false }
    case 'ayuda':
      return {
        texto: `Te llevo a cualquier pantalla de tu menú (${itemsVisibles(rol).map((x) => x.label).join(', ')}), `
          + `te busco productos y te señalo botones. Por ejemplo: ${ejemplos(puede).join(', ')}.`,
      }
    case 'senalar':
      return { texto: 'Te lo señalo.', acciones: [{ tipo: 'senalar', texto: i.texto, explicacion: 'Aquí está.' }] }
    case 'ir': {
      const base = i.ruta.split('?')[0] // Gemini puede pedir la lista ya filtrada: /productos?pendiente=empaque
      return puede(base) ? ir(i.ruta, `Vamos a ${nombreDe(base)}.`) : fuera(base)
    }
    case 'packing': {
      if (!puede(BASE.packing)) return fuera(BASE.packing)
      const q = new URLSearchParams({ modo: 'packing', prefijo: i.prefijo, numero: String(i.numero) })
      if (i.modelo) q.set('modelo', i.modelo)
      return ir(`/fotos-fuentes?${q}`, `Abro el packing ${i.prefijo}-${i.numero}${i.modelo ? `, modelo ${i.modelo}` : ''}.`)
    }
    case 'repuestos':
      return puede('/almacen') ? repuestos(i.q) : fuera('/almacen')
    case 'fichas_packing': {
      const ruta = '/administracion/fichas-togroup'
      if (!puede(ruta)) return fuera(ruta)
      const p = `${i.prefijo}-${i.numero}`
      return ir(`${ruta}?${new URLSearchParams({ packing: p })}`,
        `Te dejo el packing ${p} listo en Fichas TOGroup. Pulsa «Iniciar lote»: scrapea los modelos nuevos y genera sus fichas.`)
    }
    case 'producto':
      return producto(i.que, i.modelo, puede)
    case 'sku': {
      if (!puede('/buscar')) return fuera('/buscar')
      const r = await productsApi.buscarPorSku(i.sku)
      if (!r.producto) return { texto: `No encontré ningún producto con SKU ${i.sku}.` }
      return producto(i.que, String(r.producto.modelo).toUpperCase(), puede)
    }
  }
}

async function producto(que: QueDeProducto, modelo: string, puede: (ruta: string) => boolean): Promise<Respuesta> {
  if (!puede(BASE[que])) return fuera(BASE[que])
  if (que === 'ficha') return ir(buildTechnicalSheetUrl(modelo), `Abro la ficha de ${modelo}.`)
  if (que === 'editar') return ir(buildProductEditUrl(modelo), `Abro ${modelo} en el editor.`)
  if (que === 'historial') return ir(`/historial?${new URLSearchParams({ modelo })}`, `Historial de ${modelo}.`)

  const [pagina, catalogo] = await Promise.all([
    productsApi.listarProductos({ page: 1, page_size: 5, q: modelo, q_campo: 'modelo' }),
    dashboardApi.catalogoFiltros(),
  ])
  const p = pagina.items.find((x) => x.modelo.toUpperCase() === modelo)
  if (!p) return { texto: `No encontré ningún producto con Modelo ${modelo}.` }

  const pendientes = catalogo.filter((c) => p.banderas.includes(c.id))
  const faltan = pendientes.length ? `Le falta: ${pendientes.map((c) => c.etiqueta).join(', ')}.` : 'No tiene pendientes.'
  const corregible = pendientes.find((c) => c.campo_editor)
  const botones = [
    puede('/productos') && corregible && { etiqueta: 'Llévame a corregirlo', ruta: buildProductEditUrl(p.modelo, corregible.id) },
    puede('/buscar') && { etiqueta: 'Ver ficha', ruta: buildTechnicalSheetUrl(p.modelo) },
    puede('/productos') && !corregible && { etiqueta: 'Editar', ruta: buildProductEditUrl(p.modelo) },
  ].filter((b): b is { etiqueta: string; ruta: string } => Boolean(b))

  if (que === 'falta') return { texto: `${p.modelo}: ${faltan}`, botones }
  const datos = [p.descripcion, p.marca && `marca ${p.marca}`, p.avance_actual && `avance ${p.avance_actual}`,
    p.vigente_actual, p.ft_web_actual && `FT.WEB ${p.ft_web_actual}`].filter(Boolean).join(' · ')
  return { texto: `${p.modelo}: ${datos}. ${faltan}`, botones }
}

/** Mismo filtro que la Consulta del almacén (código, SKU, modelo, familia, descripción). */
async function repuestos(q: string): Promise<Respuesta> {
  const { repuestos: todos } = await almacenApi.listarRepuestos()
  const hallados = todos.filter((r) => r.activo && coincide(textoBuscable(r), q.split(' ')))
  if (!hallados.length) return { texto: `No encontré repuestos con «${q}».` }
  const conStock = hallados.filter((r) => r.disponible > 0).length
  const lista = hallados.slice(0, 5).map((r) =>
    `• ${r.codigo} — ${r.descripcion} (${r.disponible > 0 ? `${r.disponible} ${r.unidad}` : 'agotado'}, ubic. ${ubicacion(r)})`)
  const uno = hallados.length === 1
  return {
    texto: `${hallados.length} repuesto${uno ? '' : 's'} con «${q}», ${conStock} con disponible:\n${lista.join('\n')}`
      + (hallados.length > 5 ? `\n… y ${hallados.length - 5} más.` : ''),
    botones: [
      { etiqueta: uno ? 'Ver en el almacén' : `Ver los ${hallados.length} en el almacén`, ruta: `/almacen?${new URLSearchParams({ q })}` },
      ...(uno ? [{ etiqueta: 'Kardex', ruta: `/almacen/kardex/${encodeURIComponent(hallados[0].codigo)}` }] : []),
    ],
  }
}
