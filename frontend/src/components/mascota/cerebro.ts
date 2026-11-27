/** Mascota con Gemini (docs/MASCOTA.md, fase 5): lo que las reglas no entienden se lo pregunta a Gemini.
 * El servidor solo piensa; cada herramienta que Gemini pide se corre AQUÍ, con `ejecutar` de las reglas y
 * la sesión de quien escribe: la API revalida cada permiso, así que nunca puede más que su rol, y nunca
 * guarda (lleva, consulta, deja listo y señala). Leer código: solo con MASCOTA_ARCHIVOS (lo exige el servidor). */
import * as mascotaApi from '../../api/mascota'
import type { ContenidoGemini, ParteGemini } from '../../api/mascota'
import { describeApiError } from '../feedback/StateViews'
import { textoAyuda } from '../../features/help/ayudaContenido'
import { itemsVisibles } from '../layout/navItems'
import { ejecutar, type AccionMascota, type Intencion, type QueDeProducto, type Respuesta } from './comandos'

const MAX_PASOS = 5
const MAX_CONVERSA = 24 // + hasta 2 por paso: queda bajo los 40 que acepta el servidor

const texto = (v: unknown) => String(v ?? '').trim()
/** «2026» o vacío -> «P2026» / el año en curso. */
const prefijo = (v: unknown) => {
  const t = texto(v).toUpperCase()
  return /^\d{4}$/.test(t) ? `P${t}` : t || `P${new Date().getFullYear()}`
}
const que = (v: unknown): QueDeProducto =>
  (['resumen', 'falta', 'ficha', 'editar', 'historial'] as const).find((q) => q === v) ?? 'resumen'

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

async function herramienta(nombre: string, args: Record<string, unknown>, rol: string | undefined): Promise<Respuesta> {
  if (nombre === 'leer_archivo') return { texto: (await mascotaApi.leerArchivo(texto(args.ruta))).texto }
  if (nombre === 'buscar_en_codigo') {
    const { coincidencias } = await mascotaApi.buscarEnCodigo(texto(args.texto))
    return { texto: coincidencias.join('\n') || 'Sin coincidencias.' }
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

/** Un turno: pregunta, corre las herramientas que pida Gemini y vuelve con su respuesta final. */
export async function pensarConIa(conversa: ContenidoGemini[], frase: string, rol: string | undefined)
  : Promise<{ respuesta: Respuesta; conversa: ContenidoGemini[] }> {
  let c = recortar([...conversa, { role: 'user', parts: [{ text: frase }] }])
  const contexto = {
    pantallas: itemsVisibles(rol).map((i) => ({ ruta: i.to, nombre: i.label })),
    ruta_actual: `${window.location.pathname}${window.location.search}`,
    ayuda: textoAyuda(rol),
  }
  const acciones: AccionMascota[] = []
  const botones: NonNullable<Respuesta['botones']> = []
  for (let paso = 0; paso < MAX_PASOS; paso++) {
    const { content } = await mascotaApi.pensar({ contents: c, ...contexto })
    c = [...c, content]
    const llamadas = content.parts.filter((p) => p.functionCall)
    if (!llamadas.length) {
      const dicho = content.parts.filter((p) => p.text && !p.thought).map((p) => p.text).join('').trim()
      return { respuesta: { texto: dicho || 'Listo.', acciones, botones }, conversa: c }
    }
    const respuestas: ParteGemini[] = []
    for (const { functionCall: f } of llamadas) {
      const r = await herramienta(f!.name, f!.args ?? {}, rol).catch((e: unknown) => ({ texto: `Error: ${describeApiError(e)}` }) as Respuesta)
      acciones.push(...(r.acciones ?? []))
      botones.push(...(r.botones ?? []).filter((b) => !botones.some((x) => x.ruta === b.ruta)))
      respuestas.push({ functionResponse: { name: f!.name, ...(f!.id ? { id: f!.id } : {}), response: { resultado: r.texto, botones: r.botones?.map((b) => b.etiqueta) ?? [] } } })
    }
    c = [...c, { role: 'user', parts: respuestas }]
  }
  return { respuesta: { texto: 'Me enredé con tantos pasos; pídemelo de otra forma.', acciones, botones }, conversa: c }
}
