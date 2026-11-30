/** Mascota con Gemini (docs/MASCOTA.md, fases 5 y 6): lo que las reglas no entienden se lo pregunta a Gemini.
 * El servidor solo piensa; cada herramienta que Gemini pide se corre AQUÍ, con la sesión de quien escribe: la API
 * revalida cada permiso, así que nunca puede más que su rol. Lee cualquier consulta GET del catálogo, navega de
 * verdad, lee la pantalla, escribe en campos y pulsa lo que no es final. Nunca guarda: los botones finales los toca
 * la persona y el candado de `api/client.ts` frena cualquier escritura que dispare un gesto de la mascota.
 * Leer código: solo con MASCOTA_ARCHIVOS (lo exige el servidor). */
import { apiRequest } from '../../api/client'
import * as mascotaApi from '../../api/mascota'
import type { ContenidoGemini, ParteGemini } from '../../api/mascota'
import { describeApiError } from '../feedback/StateViews'
import { textoAyuda } from '../../features/help/ayudaContenido'
import { itemsVisibles } from '../layout/navItems'
import { ejecutar, type AccionMascota, type Intencion, type QueDeProducto, type Respuesta } from './comandos'
import { escribirEnCampo, leerPantalla, pulsar, type Escrito } from './pantalla'
import { prepararBorradores, type CambioLote } from './borradores'

const MAX_PASOS = 10
const MAX_CONVERSA = 30 // + hasta 2 por paso: queda bajo los 80 que acepta el servidor
const MAX_RESULTADO = 12_000

/** Mismo patrón que LECTURAS_EXCLUIDAS (mascota_gemini_service.py): flujos en vivo, archivos y la conciliación. */
const BLOQUEADAS = /\/stream$|\/image$|\/exportar(-pdf)?$|\/export\.xlsx$|\/pdf\/|\/informe(-marketing)?$|\/pesos-medidas$|\/gnrl-corregido$|\/referencia$|\/llegada$|\/VIDEO\/|\/miniatura$|\/original$|\/report\/|^\/api\/admin\/reconciliation|\/push\/clave$|vapid/

const texto = (v: unknown) => String(v ?? '').trim()
/** «2026» o vacío -> «P2026» / el año en curso. */
const prefijo = (v: unknown) => {
  const t = texto(v).toUpperCase()
  return /^\d{4}$/.test(t) ? `P${t}` : t || `P${new Date().getFullYear()}`
}
const que = (v: unknown): QueDeProducto =>
  (['resumen', 'falta', 'ficha', 'editar', 'historial'] as const).find((q) => q === v) ?? 'resumen'
const recortado = (s: string) => (s.length > MAX_RESULTADO ? `${s.slice(0, MAX_RESULTADO)}… [recortado: pide menos con page_size o filtros]` : s)
const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** Herramienta de Gemini -> intención de las reglas (mismos nombres que mascota_gemini_service.py). */
const INTENCIONES: Record<string, (a: Record<string, unknown>) => Intencion> = {
  ir_a_pantalla: (a) => ({ tipo: 'ir', ruta: texto(a.ruta) }),
  consultar_producto: (a) => ({ tipo: 'producto', que: que(a.que), modelo: texto(a.modelo).toUpperCase() }),
  consultar_por_sku: (a) => ({ tipo: 'sku', que: que(a.que), sku: texto(a.sku) }),
  buscar_repuestos: (a) => ({ tipo: 'repuestos', q: texto(a.texto).toLowerCase() }),
  abrir_packing: (a) => ({ tipo: 'packing', prefijo: prefijo(a.prefijo), numero: Number(a.numero), modelo: texto(a.modelo).toUpperCase() || undefined }),
  preparar_fichas_de_packing: (a) => ({ tipo: 'fichas_packing', prefijo: prefijo(a.prefijo), numero: Number(a.numero) }),
  abrir_caso: (a) => ({ tipo: 'caso', numero: Number(a.numero) }),
  senalar_en_pantalla: (a) => ({ tipo: 'senalar', texto: texto(a.texto) }),
}

/** Solo GET, solo /api/, nada del patrón bloqueado; el servidor revalida el permiso como en cualquier pantalla. */
async function consultarApi(ruta: string): Promise<Respuesta> {
  const camino = ruta.split('?')[0]
  if (!camino.startsWith('/api/') || camino.includes('..') || camino.startsWith('/api/mascota') || BLOQUEADAS.test(camino)) {
    return { texto: `«${ruta}» no es una lectura permitida: usa una ruta del catálogo.` }
  }
  return { texto: recortado(JSON.stringify(await apiRequest<unknown>(ruta, { signal: AbortSignal.timeout(15_000) }))) }
}

/** Después de navegar o pulsar: espera a que la pantalla nueva termine de cargar (máximo ~8 s). */
async function esperarPantalla(ruta?: string) {
  const destino = ruta?.split('?')[0]
  await esperar(500)
  for (let i = 0; i < 25; i++) {
    const llego = !destino || window.location.pathname === destino
    if (llego && !document.querySelector('#contenido .skeleton-loading, #contenido [aria-busy="true"]')) return
    await esperar(300)
  }
}

/** Lo que se ve en vivo en el chat por cada herramienta (fase 7A). Las de las reglas, escribir y pulsar ya dicen
 * qué hicieron (o por qué no): su primera línea es el paso, así nunca dice «hice» algo que no pasó. */
export function describirPaso(nombre: string, args: Record<string, unknown>, resultado: string): string {
  const fijo: Record<string, string> = {
    consultar_api: `Consulté ${texto(args.ruta)}`,
    leer_pantalla: 'Leí la pantalla',
    leer_archivo: `Leí ${texto(args.ruta)}`,
    buscar_en_codigo: `Busqué «${texto(args.texto)}» en el código`,
  }
  if (resultado.startsWith('Error:')) return `${fijo[nombre] ?? nombre.replaceAll('_', ' ')}: no se pudo (${resultado.slice(6).trim()})`
  const linea = fijo[nombre] ?? resultado.split('\n')[0].trim()
  return linea.length > 140 ? `${linea.slice(0, 139)}…` : linea
}

/** Fase 7B: un botón bajo la respuesta para abrir la pantalla que muestra lo mismo, sin llevar a nadie sin que lo
 * pida. Solo pantallas del menú del rol (con sus filtros), igual que `ir_a_pantalla`. */
function ofrecerPantalla(ruta: string, etiqueta: string, rol: string | undefined): Respuesta {
  const base = ruta.split('?')[0]
  const item = itemsVisibles(rol).find((i) => i.to === base)
  if (!item) return { texto: `«${base}» no está en el menú de la persona: no dejé el botón.` }
  const nombre = etiqueta || `Abrir ${item.label}`
  return { texto: `Dejé el botón «${nombre}».`, botones: [{ etiqueta: nombre, ruta }] }
}

async function herramienta(nombre: string, args: Record<string, unknown>, rol: string | undefined, escritos: Escrito[]): Promise<Respuesta> {
  switch (nombre) {
    case 'leer_archivo': return { texto: (await mascotaApi.leerArchivo(texto(args.ruta))).texto }
    case 'buscar_en_codigo': {
      const { coincidencias } = await mascotaApi.buscarEnCodigo(texto(args.texto))
      return { texto: coincidencias.join('\n') || 'Sin coincidencias.' }
    }
    case 'consultar_api': return consultarApi(texto(args.ruta))
    case 'leer_pantalla': return { texto: recortado(JSON.stringify(leerPantalla())) }
    case 'escribir_en_campo': return { texto: escribirEnCampo(texto(args.campo), String(args.valor ?? ''), (e) => escritos.push(e)) }
    case 'pulsar': {
      const dicho = pulsar(texto(args.texto))
      if (dicho.startsWith('Pulsé')) await esperarPantalla()
      return { texto: dicho }
    }
    case 'ofrecer_pantalla': return ofrecerPantalla(texto(args.ruta), texto(args.etiqueta), rol)
    case 'preparar_borradores': return prepararBorradores(Array.isArray(args.cambios) ? args.cambios as CambioLote[] : [], rol)
  }
  const intencion = INTENCIONES[nombre]
  return intencion ? ejecutar(intencion(args), rol) : { texto: `No conozco la herramienta «${nombre}».` }
}

/** La conversación empieza siempre en un mensaje de la persona (nunca a medias entre pedido y respuesta). */
function recortar(c: ContenidoGemini[]): ContenidoGemini[] {
  let r = c.slice(-MAX_CONVERSA)
  while (r.length && !(r[0].role === 'user' && r[0].parts.some((p) => p.text))) r = r.slice(1)
  return r
}

/** Un turno: pregunta, corre las herramientas que pida Gemini y vuelve con su respuesta final. Navegar se hace en
 * el momento (`actuar`, la mascota camina y lleva) para poder leer y escribir en la pantalla nueva; señalar queda
 * para el final (espera el «Entendido» de la persona). Cada paso se avisa en vivo (`alPaso`) y lo que escribió en
 * campos vuelve en `escritos`, para poder deshacerlo. */
export async function pensarConIa(conversa: ContenidoGemini[], frase: string, rol: string | undefined,
  actuar: (acciones: AccionMascota[]) => void = () => {}, alPaso: (paso: string) => void = () => {})
  : Promise<{ respuesta: Respuesta; conversa: ContenidoGemini[]; escritos: Escrito[] }> {
  let c = recortar([...conversa, { role: 'user', parts: [{ text: frase }] }])
  const pantallas = itemsVisibles(rol).map((i) => ({ ruta: i.to, nombre: i.label }))
  const ayuda = textoAyuda(rol)
  const alFinal: AccionMascota[] = []
  const botones: NonNullable<Respuesta['botones']> = []
  const escritos: Escrito[] = []
  let modelo: string | undefined // el que contestó el primer paso: el turno sigue con él
  for (let paso = 0; paso < MAX_PASOS; paso++) {
    const ruta_actual = `${window.location.pathname}${window.location.search}`
    const r = await mascotaApi.pensar({ contents: c, pantallas, ruta_actual, ayuda, modelo })
    const { content } = r
    if (paso === 0) {
      modelo = r.modelo
      if (r.respaldo) alPaso(`Pensé con ${r.nombre ?? r.modelo} (el modelo principal no respondió: sin cuota o saturado)`)
    }
    c = [...c, content]
    const llamadas = content.parts.filter((p) => p.functionCall)
    if (!llamadas.length) {
      const dicho = content.parts.filter((p) => p.text && !p.thought).map((p) => p.text).join('').trim()
      return { respuesta: { texto: dicho || 'Listo.', acciones: alFinal, botones }, conversa: c, escritos }
    }
    const respuestas: ParteGemini[] = []
    for (const { functionCall: f } of llamadas) {
      const r = await herramienta(f!.name, f!.args ?? {}, rol, escritos).catch((e: unknown) => ({ texto: `Error: ${describeApiError(e)}` }) as Respuesta)
      alPaso(describirPaso(f!.name, f!.args ?? {}, r.texto))
      for (const a of r.acciones ?? []) {
        if (a.tipo === 'senalar') { alFinal.push(a); continue }
        actuar([a])
        await esperarPantalla(a.ruta)
      }
      botones.push(...(r.botones ?? []).filter((b) => !botones.some((x) => x.ruta === b.ruta)))
      respuestas.push({ functionResponse: { name: f!.name, ...(f!.id ? { id: f!.id } : {}), response: { resultado: r.texto, botones: r.botones?.map((b) => b.etiqueta) ?? [] } } })
    }
    c = [...c, { role: 'user', parts: respuestas }]
  }
  return { respuesta: { texto: 'Me enredé con tantos pasos; pídemelo de otra forma.', acciones: alFinal, botones }, conversa: c, escritos }
}
